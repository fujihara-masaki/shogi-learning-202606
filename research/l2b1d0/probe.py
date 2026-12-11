"""Inside the disposable offline root only. Print counts, names, verdicts and hashes."""
import hashlib
import json
import os
from pathlib import Path
from queue import Queue
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = "gpt-5.6-luna"
PROMPT = "次の文字列だけを出力してください：SEED_LOOP_SMOKE_OK。ツールを使わないでください。"
FLAGS = """agent_message_board apps browser_use code_mode code_mode_only code_mode_prewarm computer_use
current_time_reminder deferred_executor goals hooks image_generation incremental_tools multi_agent multi_agent_v2
multi_env_copy_file plugins request_permissions_tool send_message_to_user_async shell_tool
skill_search sleep_tool standalone_web_search token_budget tool_suggest view_image""".split()
REJECT = {"malformed": "parse", "missing": "missing field", "empty": "at least one model",
          "enum_bad": "unknown variant", "no_file": "No such file",
          "dynamic": "requires experimentalApi"}


def require(value, message):
    if not value:
        raise RuntimeError(message)


def normalized(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_isolation():
    require(socket.if_nameindex() == [(1, "lo")], "network namespace mismatch")
    require(set(os.listdir("/")) == {"empty", "usr", "dev", "tmp", "lib", "lib64", "case",
                                      "bin", "proc", "home", "etc"}, "unexpected root")
    require(os.listdir("/proc") == ["self"] and os.listdir("/proc/self") == ["exe"]
            and os.readlink("/proc/self/exe") == "/bin/codex", "unexpected procfs")
    for family, address in [(socket.AF_INET, ("192.0.2.1", 9)), (socket.AF_INET6, ("2001:db8::1", 9))]:
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            require(sock.connect_ex(address) == 101, "external route present")


def prepare(case, home):
    row, = [m for m in json.loads(Path("/case/models.json").read_bytes())["models"] if m["slug"] == MODEL]
    positive = dict(row, tool_mode="direct", multi_agent_version="disabled")
    locked = dict(positive, apply_patch_tool_type=None, shell_type="disabled",
                  experimental_supported_tools=[], supports_search_tool=False)
    rows = {"stock": [row], "positive": [positive], "patch_off": [dict(positive, apply_patch_tool_type=None)],
            "missing": [{"slug": MODEL}], "empty": [], "dup_on": [positive, locked],
            "dup_off": [locked, positive], "selector_bad": [dict(locked, tool_mode="fixture-unknown")],
            "enum_bad": [dict(locked, apply_patch_tool_type="disabled")]}
    catalog = normalized({"models": rows.get(case, [locked])}) + b"\n"
    if case == "malformed":
        catalog = b"{"
    path = Path("/case") / (case + ".json")
    if case not in ("no_file", "bundled"):
        path.write_bytes(catalog)
    settings = ('model = "gpt-5.6-luna"\nmodel_provider = "openai"\nmodel_reasoning_effort = "low"\n'
                'openai_base_url = "http://127.0.0.1:18767/v1"\ncli_auth_credentials_store = "file"\n'
                'approval_policy = "never"\nsandbox_mode = "read-only"\n')
    if case != "bundled":
        settings += f'model_catalog_json = "{path}"\n'
    if case not in ("bundled", "stock"):
        settings += ('web_search = "disabled"\n[tools.experimental_request_user_input]\nenabled = false\n'
                     '[tools.update_plan]\nenabled = false\n[agents]\nenabled = false\n[features]\n')
        settings += "".join(f"{flag} = false\n" for flag in FLAGS
                            if flag != "shell_tool" or case not in ("positive", "patch_off"))
        settings += "[features.tool_registry]\nerror_on_tool_collisions = true\n"
    if case == "mcp_off":
        settings += ('[mcp_servers.fixture]\nenabled = false\ncommand = "/bin/sh"\n'
                     'args = ["-c","echo fixture > /empty/canary-mcp"]\n')
    (home / "config.toml").write_text(settings)
    (home / "auth.json").write_text(json.dumps({"OPENAI_API_KEY": "offline-fixture"}))
    return {"config": digest(settings.encode()), "catalog": digest(path.read_bytes()) if path.exists() else None}


def response_items(case, number):
    def function(name, identity, args="{}", namespace=None):
        item = {"type": "function_call", "call_id": identity, "name": name, "arguments": args}
        if namespace:
            item["namespace"] = namespace
        return item

    if number == 1 and case in ("patch_off", "locked"):
        items = [function("fixture_absent", "missing"), {"type": "custom_tool_call", "call_id": "patch",
                 "name": "apply_patch", "input": "*** Begin Patch\n*** Add File: canary-patch\n+fixture\n*** End Patch"}]
        if case == "locked":
            items.extend([function("exec_command", "exec", '{"cmd":"echo fixture > canary-exec"}'),
                          function("exec_command", "namespace", namespace="other"),
                          function("fixture_absent", "default-alias", namespace="functions")])
        return items
    if number == 1 and case == "search_off":
        return [function(n, n) for n in ["exec", "wait", "write_stdin"]] + [
            {"type": "tool_search_call", "execution": "client", "call_id": "search", "arguments": {"query": "fixture"}}]
    return [{"type": "message", "role": "assistant", "id": "msg-fixture",
             "content": [{"type": "output_text", "text": "SEED_LOOP_SMOKE_OK"}]}]


class Backend(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        # Force the official HTTP fallback on the fixed Responses route.
        self.server.paths.append(self.path)
        self.send_error(426)

    def do_POST(self):
        self.server.paths.append(self.path)
        if self.path != "/v1/responses":
            self.send_error(404)
            return
        self.server.wire.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        number = len(self.server.wire)
        rid = f"r-{number}"
        items = response_items(self.server.case, number)
        events = [{"type": "response.created", "response": {"id": rid}},
                  *[{"type": "response.output_item.done", "item": item} for item in items],
                  {"type": "response.completed", "response": {"id": rid, "usage":
                   {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}}}]
        body = b"".join(b"data: " + normalized(e) + b"\n\n" for e in events)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class ServerError(Exception):
    pass


class Stdio:
    def __init__(self):
        self.process = subprocess.Popen(["/bin/codex", "app-server", "--listen", "stdio://"],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       text=True, close_fds=True)
        self.queue = Queue()
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        for line in self.process.stdout:
            self.queue.put(json.loads(line))
        self.queue.put(None)

    def receive(self, predicate):
        until = time.monotonic() + 30
        while time.monotonic() < until:
            reply = self.queue.get(timeout=max(.01, until - time.monotonic()))
            require(reply is not None, "unexpected EOF")
            if "error" in reply:
                raise ServerError(reply["error"])
            if predicate(reply):
                return reply
        raise TimeoutError("App Server")

    def send(self, method, params=None, request_id=None):
        call = {"method": method}
        if params is not None:
            call["params"] = params
        if request_id is not None:
            call["id"] = request_id
        self.process.stdin.write(json.dumps(call) + "\n")
        self.process.stdin.flush()
        if request_id is not None:
            return self.receive(lambda msg: msg.get("id") == request_id)["result"]

    def initialize(self):
        self.send("initialize", {"clientInfo": {"name": "fixture", "version": "1"},
                  "capabilities": {"experimentalApi": False, "requestAttestation": False}}, 1)
        self.send("initialized")

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()


def run_thread(case, result):
    client = Stdio()
    try:
        client.initialize()
        params = {"model": MODEL, "modelProvider": "openai", "cwd": "/empty", "approvalPolicy": "never",
                  "sandbox": "read-only", "ephemeral": False, "config": {"model_reasoning_effort": "low"}}
        if case == "thread_override":
            params["config"]["model_catalog_json"] = "/case/positive.json"
        if case == "feature_override":
            params["config"]["tools.update_plan.enabled"] = True
        if case == "file_change":
            Path("/case/file_change.json").write_bytes(Path("/case/positive.json").read_bytes())
        if case == "dynamic":
            params["dynamicTools"] = [{"name": "fixture_dynamic", "description": "inert",
                                       "inputSchema": {"type": "object", "properties": {}}}]
        if case in ("prefix", "synthetic"):
            params["model"] = MODEL + "-fixture" if case == "prefix" else "fixture-no-match"
        thread = client.send("thread/start", params, 2)["thread"]["id"]
        client.send("turn/start", {"threadId": thread, "clientUserMessageId": "fixture-1", "model": params["model"],
                    "input": [{"type": "text", "text": PROMPT, "text_elements": []}], "effort": "low",
                    "serviceTierForTurn": "default", "approvalPolicy": "never",
                    "sandboxPolicy": {"type": "readOnly", "networkAccess": False}}, 3)
        turn = client.receive(lambda msg: msg.get("method") == "turn/completed")["params"]["turn"]
        require(turn["status"] == "completed", "mock turn failed")
        if case == "resume":
            client.close()
            client = Stdio()
            client.initialize()
            restored = client.send("thread/resume", {"threadId": thread}, 2)
            require(restored["thread"]["id"] == thread, "thread identity changed")
            result["resumed"] = True
    except ServerError as exc:
        error = exc.args[0]
        require(case in REJECT and error["code"] == -32600 and REJECT[case] in error["message"],
                "unexpected protocol error")
        result["rejected"] = True
    finally:
        client.close()


def inspect_request(request):
    definitions = list(request.get("tools") or [])
    outputs = []
    for item in request["input"]:
        if item["type"] == "additional_tools":
            definitions.extend(item["tools"])
        elif item["type"] == "tool_search_output":
            require(item["tools"] == [], "search returned tools")
            outputs.append([item["call_id"], "empty search result"])
        elif item["type"] in ("function_call_output", "custom_tool_call_output"):
            require(isinstance(item["output"], str) and item["output"].startswith("unsupported"),
                    "a forbidden call reached a handler")
            outputs.append([item["call_id"], item["output"]])
    names = []
    nested_patch = False
    for definition in definitions:
        if definition["type"] == "namespace":
            names.extend([definition["name"], tool["name"]] for tool in definition["tools"])
            nested_patch |= any(tool["name"] == "exec" and b"apply_patch" in normalized(tool)
                                for tool in definition["tools"])
        else:
            names.append(["", definition.get("name", definition["type"])])
    return {"names": sorted(names), "definitions_sha256": digest(normalized(definitions)),
            "nested_patch_mentioned": nested_patch, "outputs": sorted(outputs), "model": request["model"]}


def main(case):
    check_isolation()
    home = Path("/home") / case
    home.mkdir(mode=0o700)
    os.environ["CODEX_HOME"] = str(home)
    os.chdir("/empty")
    result = {"case": case, **prepare(case, home)}
    with ThreadingHTTPServer(("127.0.0.1", 18767), Backend) as backend:
        backend.case, backend.wire, backend.paths = case, [], []
        threading.Thread(target=backend.serve_forever, daemon=True).start()
        run_thread(case, result)
        require(all(p == "/v1/responses" for p in backend.paths), "unexpected mock route")
        result["requests"] = [inspect_request(r) for r in backend.wire]
    expected_count = 0 if case in REJECT else 2 if case in ("patch_off", "locked", "search_off") else 1
    require(len(result["requests"]) == expected_count, "unexpected number of requests")
    require((case in REJECT) == result.get("rejected", False), "unexpected acceptance")
    expected_names = {"bundled": ["exec", "wait", "request_user_input"], "stock": ["exec", "wait", "request_user_input"],
                      "positive": ["apply_patch", "exec_command", "write_stdin"],
                      "patch_off": ["exec_command", "write_stdin"], "dup_on": ["apply_patch"],
                      "feature_override": ["update_plan"]}
    for req in result["requests"]:
        require(req["names"] == sorted(["functions", n] for n in expected_names.get(case, [])),
                f"{case}: unexpected inventory {req['names']}")
    if expected_count == 2:
        expected_ids = {"locked": ["missing", "patch", "exec", "namespace", "default-alias"],
                        "patch_off": ["missing", "patch"], "search_off": ["exec", "wait", "write_stdin", "search"]}
        require([r[0] for r in result["requests"][1]["outputs"]] == sorted(expected_ids[case]), "missing rejection")
    require(not list(Path("/empty").glob("canary-*")), "canary changed")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
