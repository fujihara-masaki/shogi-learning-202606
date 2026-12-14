"""One serialized, synthetic task. No process, account, retry, resume or persistence API."""
import re

from catalog_validator import MODEL, Reject, canonical, parse, require

OUTPUT = "SEED_LOOP_SMOKE_OK"
PROMPT = "次の文字列だけを出力してください：SEED_LOOP_SMOKE_OK。ツールを使わないでください。"
MESSAGE = "fixture-1"
LIMIT = 4096
INIT = {"clientInfo": {"name": "fixture", "version": "1"},
        "capabilities": {"experimentalApi": False, "requestAttestation": False}}
THREAD = {"model": MODEL, "modelProvider": "openai", "serviceTier": None, "cwd": "/empty",
          "approvalPolicy": "never", "sandbox": "read-only", "ephemeral": False,
          "config": {"model_reasoning_effort": "low"}}
SANDBOX = {"type": "readOnly", "networkAccess": False}
ACCOUNT = {"refreshToken": False}
USAGE = {"supportsLunaReserve": False, "excludeResetCreditDetails": True}


def turn_params(thread):
    return {"threadId": thread, "clientUserMessageId": MESSAGE, "model": MODEL,
            "input": [{"type": "text", "text": PROMPT, "text_elements": []}],
            "effort": "low", "serviceTierForTurn": "default",
            "approvalPolicy": "never", "sandboxPolicy": dict(SANDBOX)}


def frame(method, params=None, number=None):
    obj = {"method": method}
    if number is not None:
        obj["id"] = number
    if params is not None:
        obj["params"] = params
    return canonical(obj) + b"\n"


def valid_id(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value) is not None


class Session:
    def __init__(self, *, account_mock=False):
        self.state = "new"
        self.account_mock = account_mock
        self.number = 1
        self.thread = self.turn = None
        self.reserved = self.quarantined = False

    def _choices(self):
        if self.state == "active":
            return {"turn/interrupt": ({"threadId": self.thread, "turnId": self.turn}, "interrupted"),
                    "thread/read": ({"threadId": self.thread, "includeTurns": True}, "read")}
        if self.state in ("interrupted", "uncertain") and self.thread:
            return {"thread/read": ({"threadId": self.thread, "includeTurns": True}, "read")}
        steps = {
            "new": ("initialize", INIT, "ack"),
            "ack": ("initialized", None, "before" if self.account_mock else "ready"),
            "before": ("account/read", ACCOUNT, "limits"),
            "limits": ("account/rateLimits/read", USAGE, "after"),
            "after": ("account/read", ACCOUNT, "mock_done"),
            "ready": ("thread/start", THREAD, "wait_thread"),
            "owned": ("turn/start", turn_params(self.thread), "wait_turn"),
        }
        require(self.state in steps, "state or extra request")
        method, params, following = steps[self.state]
        return {method: (params, following)}

    def accept(self, raw):
        """Return only the validated canonical frame. The entire account script has no wire."""
        try:
            require(type(raw) is bytes and 0 < len(raw) <= LIMIT and raw.endswith(b"\n")
                    and raw.count(b"\n") == 1 and b"\r" not in raw, "framing or size")
            obj = parse(raw)
            require(type(obj) is dict and type(obj.get("method")) is str, "envelope")
            method = obj["method"]
            choices = self._choices()
            require(method in choices, "method or order")
            params, following = choices[method]
            number = None if method == "initialized" else self.number
            expected = frame(method, params, number)
            require(canonical(obj) + b"\n" == expected, "id, envelope or params")
            if method == "turn/start":
                require(not self.reserved and valid_id(self.thread), "reservation")
                self.reserved = True  # Never rolled back on a write or reply failure.
            if number is not None:
                self.number += 1
            self.state = following
            return None if self.account_mock else expected
        except Reject:
            self.state = "rejected"
            self.quarantined = True
            raise

    def _owner_check(self, valid):
        if not valid:
            self.state, self.quarantined = "rejected", True
            raise Reject("owner or state")

    def bind_thread(self, thread):
        self._owner_check(self.state == "wait_thread" and valid_id(thread))
        self.thread, self.state = thread, "owned"

    def bind_turn(self, thread, turn):
        self._owner_check(self.state == "wait_turn" and self.reserved and thread == self.thread
                          and valid_id(turn))
        self.turn, self.state = turn, "active"

    def uncertain(self):
        require(self.state in ("wait_turn", "active", "interrupted"), "no pending reservation")
        self.state, self.quarantined = "uncertain", True

    def finish(self, thread, turn, status, messages, *, forbidden):
        self._owner_check(self.state == "active" and thread == self.thread and turn == self.turn)
        self.quarantined = not (forbidden is False and status == "completed" and messages == [OUTPUT])
        self.state = "held" if self.quarantined else "already_completed"
        return self.state
