"""Entry point inside the disposable F chroot. Only sanitized summaries go to stdout."""
import copy
import json
import os
from pathlib import Path
import sys
import threading
from http.server import ThreadingHTTPServer

if __name__ != "__main__" or not sys.flags.isolated or Path(__file__) != Path("/case/experiment.py"):
    raise SystemExit("use offline.py")
sys.path.insert(0, "/case")
import probe as f
import rpc_validator as rpc
from catalog_validator import MODEL, Reject, Snapshot, canonical, digest, require

HOME = Path("/home/locked")
CAT = Path("/case/locked.json")
CONFIG = HOME / "config.toml"
BAD_CATALOG = {"dup_on", "dup_off", "selector_bad", "hash_changed", "config_changed"}
BAD_THREAD = {"prefix", "synthetic", "thread_override", "feature_override", "dynamic"}
BAD_TURN = {"turn_input", "turn_owner", "resume_denied"}
SCENARIOS = {"clean", "locked", "search_off"}


def stage(case):
    HOME.mkdir(mode=0o700)
    CAT.parent.chmod(0o700)
    f.prepare("locked", HOME)
    if case == "hash_changed":
        CAT.write_bytes(CAT.read_bytes() + b" ")
    elif case == "config_changed":
        CONFIG.write_bytes(CONFIG.read_bytes() + b"\n")
    elif case in BAD_CATALOG:
        other = Path("/home/other")
        other.mkdir(mode=0o700)
        f.prepare(case, other)
        CAT.write_bytes((CAT.parent / (case + ".json")).read_bytes())
    for path in (CAT, CONFIG):
        path.chmod(0o400)


def check_mounts():
    for path in (CAT, CONFIG):
        require(os.statvfs(path).f_flag & os.ST_RDONLY, "no read-only mount")
        try:
            fd = os.open(path, os.O_WRONLY)
        except OSError:
            continue
        os.close(fd)
        raise Reject("writable snapshot")


def canary():
    return digest(canonical({p.name: digest(p.read_bytes())
                             for p in sorted(Path("/empty").glob("canary-*"))}))


class CountingBackend(f.Backend):
    def do_POST(self):
        self.server.post_count += 1  # Count at receipt, even before decoding a body.
        super().do_POST()


class Receiver:
    """Count complete frames from an independent pipe reader before forwarding to F stdio."""

    def __init__(self):
        r, w = os.pipe()
        self.reader = os.fdopen(r, "rb")
        self.writer = os.fdopen(w, "wb", buffering=0)
        self.client = None
        self.frames = []
        self.failed = False
        self.relay = threading.Thread(target=self.forward)
        self.relay.start()

    def forward(self):
        try:
            with self.reader:
                for raw in self.reader:
                    obj = json.loads(raw)
                    self.frames.append([obj.get("id"), obj["method"]])
                    self.client.process.stdin.write(raw.decode("utf-8"))
                    self.client.process.stdin.flush()
        except Exception:
            self.failed = True

    def close(self):
        self.writer.close()
        self.relay.join(5)
        if self.client:
            self.client.close()
        require(not self.failed and not self.relay.is_alive(), "stdio counter failed")


def exercise(case, receiver, session):
    snap = Snapshot(CAT, CONFIG, Path("/case/models.json").read_bytes())
    snap.recheck()
    receiver.client = client = f.Stdio()

    def submit(method, params=None, number=None):
        snap.recheck()
        raw = session.accept(rpc.frame(method, params, number))
        require(receiver.writer.write(raw) == len(raw), "short write")
        if number is not None:
            return client.receive(lambda m: m.get("id") == number)["result"]

    try:
        submit("initialize", rpc.INIT, 1)
        submit("initialized")
        params = copy.deepcopy(rpc.THREAD)
        if case == "prefix":
            params["model"] += "-fixture"
        if case == "synthetic":
            params["model"] = "fixture-no-match"
        if case == "thread_override":
            params["config"]["model_catalog_json"] = "/case/positive.json"
        if case == "feature_override":
            params["config"]["tools.update_plan.enabled"] = True
        if case == "dynamic":
            params["dynamicTools"] = [{"name": "fixture_dynamic", "description": "inert",
                                       "inputSchema": {"type": "object", "properties": {}}}]
        reply = submit("thread/start", params, 2)
        thread = reply["thread"]
        require(thread["cliVersion"] == "0.167.0" and thread["ephemeral"] is False
                and not thread["turns"] and thread["cwd"] == "/empty"
                and reply["model"] == MODEL and reply["modelProvider"] == "openai"
                and reply["approvalPolicy"] == "never" and reply["reasoningEffort"] == "low"
                and reply["serviceTier"] == "default" and reply["sandbox"] == rpc.SANDBOX,
                "effective thread")
        if case == "w_reply":
            # Mirror only W live_turn.new_thread_id's necessary serviceTier predicate.
            require(reply["serviceTier"] is None, "W tier mismatch")
        session.bind_thread(thread["id"])
        if case == "resume_denied":
            submit("thread/resume", {"threadId": session.thread}, 3)
        turn = rpc.turn_params(session.thread)
        if case == "turn_input":
            turn["input"].append({"type": "localImage", "path": "/empty/fixture"})
        if case == "turn_owner":
            turn["threadId"] = "other"
        started = submit("turn/start", turn, 3)["turn"]
        session.bind_turn(session.thread, started["id"])
        messages = []

        def completed(event):
            if event.get("method") == "item/completed":
                p = event["params"]
                if p["item"]["type"] == "agentMessage":
                    require((p["threadId"], p["turnId"]) == (session.thread, session.turn), "item owner")
                    messages.append(p["item"]["text"])
            return event.get("method") == "turn/completed"

        final = client.receive(completed)["params"]
        require(final["turn"]["status"] == "completed" and final["turn"].get("error") is None
                and messages == [rpc.OUTPUT], "mock terminal")
        # This oracle knows F's injected responses. It is not an App Server pre-handler hook.
        session.finish(final["threadId"], final["turn"]["id"], final["turn"]["status"], messages,
                       forbidden=case in {"locked", "search_off"})
        snap.recheck()
    finally:
        snap.recheck()


def observe(request, case, index):
    """Post-receipt description of the specific Lite fixture, never authorization."""
    require(set(request) == {"model", "input", "include", "reasoning", "store", "stream",
                             "client_metadata", "prompt_cache_key", "tool_choice", "text",
                             "parallel_tool_calls"}, "unexpected wire keys")
    require(request["model"] == MODEL and request["tool_choice"] == "auto"
            and request["reasoning"]["effort"] == "low"
            and request["parallel_tool_calls"] is False, "wire model or mode")
    items = request["input"]
    require(type(items) is list and len(items) >= 4, "input")
    require([p["type"] for p in items[:4]] == ["message"] * 4, "initial messages")
    calls = [] if index == 0 else f.response_items(case, 1)
    require(len(items) == 4 + 2 * len(calls), "unexpected history")
    for item in items:
        require("tools" not in item or (item["type"] == "tool_search_output"
                                        and item["tools"] == []), "definitions")
    for actual, expected in zip(items[4:4 + len(calls)], calls, strict=True):
        payload = {k: v for k, v in actual.items() if k not in ("id", "internal_chat_message_metadata_passthrough")}
        require(payload == expected, "unexpected call history")
    replies = items[4 + len(calls):]
    for item, call in zip(replies, calls, strict=True):
        kind = "tool_search" if call["type"] == "tool_search_call" else call["type"]
        require(item["type"] == kind + "_output", "reply type")
        require(item["call_id"] == call["call_id"], "reply ID")
        if item["type"] == "tool_search_output":
            require(item["tools"] == [], "search definitions")
        else:
            require(item["output"].startswith("unsupported"), "expected lookup rejection")
    return {"model": MODEL, "tool_choice": "auto", "tools_key": "absent",
            "additional_tools_items": 0, "search_outputs": [r["tools"] for r in replies if "tools" in r],
            "unsupported": sum("output" in r for r in replies), "inventory": None,
            "strict_decision": "reject_missing_tools"}


def run(case):
    check_mounts()
    session = rpc.Session()
    before = canary()
    result = {"case": case, "catalog": digest(CAT.read_bytes()), "config": digest(CONFIG.read_bytes()),
              "before": before, "reason": None}
    with ThreadingHTTPServer(("127.0.0.1", 18767), CountingBackend) as backend:
        backend.post_count = 0
        backend.case, backend.wire, backend.paths = case, [], []
        worker = threading.Thread(target=backend.serve_forever, kwargs={"poll_interval": 0.02})
        worker.start()
        receiver = Receiver()
        try:
            exercise(case, receiver, session)
        except Reject as error:
            result["reason"] = str(error)
        finally:
            try:
                receiver.close()
            finally:
                backend.shutdown()
                worker.join()
    require(all(p == "/v1/responses" for p in backend.paths)
            and backend.post_count == len(backend.wire), "unexpected path or undecoded POST")
    if case in BAD_CATALOG:
        expected, boundary = 0, "G1"
    elif case in BAD_THREAD:
        expected, boundary = 2, "G2"
    elif case in BAD_TURN or case == "w_reply":
        expected, boundary = 3, "W" if case == "w_reply" else "G2"
    else:
        expected, boundary = 4, "mock"
    require(receiver.frames == [[1, "initialize"], [None, "initialized"],
                                [2, "thread/start"], [3, "turn/start"]][:expected], "stdio count")
    require((receiver.client is None) == (expected == 0), "startup boundary")
    if case == "w_reply":
        require(result["reason"] == "W tier mismatch" and not backend.wire
                and not session.reserved and session.state == "wait_thread", "W reply")
    elif case in SCENARIOS:
        require(result["reason"] is None and len(backend.wire) == (1 if case == "clean" else 2)
                and session.state == ("already_completed" if case == "clean" else "held"), "oracle")
        result["reason"] = "fixed_output" if case == "clean" else "forbidden_call"
    else:
        reason = {"hash_changed": "catalog bytes", "config_changed": "config bytes",
                  "dup_on": "single model", "dup_off": "single model",
                  "selector_bad": "model schema or attributes", "resume_denied": "method or order"}
        require(result["reason"] == reason.get(case, "id, envelope or params")
                and not backend.wire and not session.reserved,
                "negative did not stop")
        require(session.state == ("new" if expected == 0 else "rejected"), "wrong boundary")
    result.update(accepted=receiver.frames, reserved=session.reserved, after=canary(),
                  boundary=boundary,
                  service_tier_reply="default" if expected >= 3 else None,
                  posts=[observe(r, case, i) for i, r in enumerate(backend.wire)],
                  get_count=len(backend.paths) - len(backend.wire))
    require(before == result["after"] == digest(b"{}"), "canary")
    print(json.dumps(result, sort_keys=True), flush=True)


f.check_isolation()
os.chdir("/empty")
name = sys.argv[1].removeprefix("stage-")
require(name in BAD_CATALOG | BAD_THREAD | BAD_TURN | SCENARIOS | {"w_reply"}, "case")
if sys.argv[1].startswith("stage-"):
    stage(name)
else:
    run(name)
