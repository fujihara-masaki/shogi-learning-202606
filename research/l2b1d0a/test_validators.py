"""Pure tests. Pass the fixed models.json path as the first argument. No CLI or HTTP."""
import copy
import os
from pathlib import Path
import sys
import tempfile
import unittest

import catalog_validator as c
import rpc_validator as r


class Catalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = MODELS.read_bytes()
        cls.row = c.reference(cls.source)["models"][0]
        cls.raw = c.canonical({"models": [cls.row]}) + b"\n"

    def deny(self, *samples):
        for i, sample in enumerate(samples):
            with self.subTest(case=i), self.assertRaises(c.Reject):
                c.validate(sample if isinstance(sample, bytes) else c.canonical(sample),
                           self.source, c.EXECUTION)

    def test_E01_locked(self):
        c.validate(self.raw, self.source, c.EXECUTION)
        self.assertEqual(c.digest(self.raw), c.LOCKED)

    def test_E02_unique(self):
        self.deny({"models": [self.row, self.row]},
                  {"models": [self.row, dict(self.row, slug="other")]}, {"models": []})

    def test_E03_encoding_structure(self):
        self.deny(b"{", b"\xff", b'{"models":0,"models":[]}', b'{"models":[{"slug":"x","slug":"y"}]}',
                  b'{"x":NaN}', b'{"x":1e999}', b'{"x":"\\ud800"}', [], {"models": {}},
                  {"models": [None]}, {"models": [self.row], "future": False})
        for changes in ({"future": 0}, {"tool_mode": "fixture-unknown"}, {"supports_search_tool": 0},
                        {"multi_agent_version": None}, {"experimental_supported_tools": ["x"]},
                        {"priority": "1"}, {"display_name": "new"}, {"truncation_policy": {"x": 1}}):
            self.deny({"models": [dict(self.row, **changes)]})
        for key in self.row:
            self.deny({"models": [{k: v for k, v in self.row.items() if k != key}]})

    def test_E04_patch_shell(self):
        for changes in ({"apply_patch_tool_type": "freeform"}, {"apply_patch_tool_type": "disabled"},
                        {"shell_type": "unified_exec"}, {"shell_type": "shell_command"}):
            self.deny({"models": [dict(self.row, **changes)]})

    def test_E05_exact_binding(self):
        for slug in (None, "", c.MODEL.upper(), c.MODEL[:-1], c.MODEL + "-fixture", "fixture-no-match"):
            self.deny({"models": [dict(self.row, slug=slug)]})
            with self.assertRaises(c.Reject):
                c.validate(self.raw, self.source, (slug, *c.EXECUTION[1:]))
        for i, value in enumerate(("default", "other", "high", "priority")):
            binding = list(c.EXECUTION)
            binding[i] = value
            with self.assertRaises(c.Reject):
                c.validate(self.raw, self.source, tuple(binding))

    def test_E06_hash_evidence(self):
        self.deny(self.raw.rstrip(), self.raw + b" ", b"")
        for source in (None, b"", self.source + b" "):
            with self.assertRaises(c.Reject):
                c.validate(self.raw, source, c.EXECUTION)

    def test_E07_file_identity(self):
        for action in ("overwrite", "replace", "symlink", "ancestor", "relative", "hardlink",
                       "restart", "config", "missing", "writable"):
            with self.subTest(action=action), tempfile.TemporaryDirectory() as name:
                folder = Path(name) / "private"
                folder.mkdir(mode=0o700)
                file = folder / "locked.json"
                file.write_bytes(self.raw)
                file.chmod(0o400)
                config = folder / "config.toml"
                config.write_bytes(b"fixture")
                config.chmod(0o400)
                # This unit fixture exercises identity without copying F's config generator.
                from unittest.mock import patch
                with patch.object(c, "CONFIG", c.digest(b"fixture")):
                    snap = c.Snapshot(file, config, self.source)
                    snap.recheck()
                    if action in ("overwrite", "restart", "config", "writable"):
                        target = config if action == "config" else file
                        target.chmod(0o600)
                        if action != "writable":
                            target.write_bytes(b"{}")
                            target.chmod(0o400)
                    elif action == "replace":
                        replacement = folder / "new"
                        replacement.write_bytes(self.raw)
                        replacement.chmod(0o400)
                        os.replace(replacement, file)
                    elif action == "hardlink":
                        os.link(file, folder / "alias")
                    elif action == "symlink":
                        file.rename(folder / "moved")
                        file.symlink_to(folder / "moved")
                    elif action == "ancestor":
                        folder.rename(Path(name) / "moved")
                        folder.symlink_to(Path(name) / "moved")
                    elif action == "relative":
                        snap.paths = (Path("locked.json"), config)
                    else:
                        file.unlink()
                    with self.assertRaises(c.Reject):
                        if action == "restart":
                            c.Snapshot(file, config, self.source)
                        else:
                            snap.recheck()


def initialized(mock=False):
    s = r.Session(account_mock=mock)
    for raw in (r.frame("initialize", r.INIT, 1), r.frame("initialized")):
        if s.accept(raw) != (None if mock else raw):
            raise AssertionError("initialize")
    return s


def owned():
    s = initialized()
    s.accept(r.frame("thread/start", r.THREAD, 2))
    s.bind_thread("T")
    return s


def pending():
    s = owned()
    s.accept(r.frame("turn/start", r.turn_params("T"), 3))
    return s


def active():
    s = pending()
    s.bind_turn("T", "U")
    return s


class RPC(unittest.TestCase):
    def deny(self, s, raw):
        with self.assertRaises(c.Reject):
            s.accept(raw)
        self.assertTrue(s.quarantined)
        self.assertEqual(s.state, "rejected")

    def test_E08_fixed(self):
        s = active()
        self.assertTrue(s.reserved)
        self.assertEqual(s.finish("T", "U", "completed", [r.OUTPUT], forbidden=False), "already_completed")
        s = active()
        s.accept(r.frame("turn/interrupt", {"threadId": "T", "turnId": "U"}, 4))
        s.accept(r.frame("thread/read", {"threadId": "T", "includeTurns": True}, 5))
        self.deny(s, r.frame("thread/read", {"threadId": "T", "includeTurns": True}, 6))

    def test_E08_mock_only(self):
        s = initialized(True)
        for raw in (r.frame("account/read", r.ACCOUNT, 2),
                    r.frame("account/rateLimits/read", r.USAGE, 3),
                    r.frame("account/read", r.ACCOUNT, 4)):
            self.assertIsNone(s.accept(raw))
        self.deny(s, r.frame("thread/start", r.THREAD, 5))
        self.deny(initialized(), r.frame("account/read", r.ACCOUNT, 2))
        self.deny(initialized(True), r.frame("account/read", {"refreshToken": True}, 2))
        s = initialized(True)
        s.accept(r.frame("account/read", r.ACCOUNT, 2))
        self.deny(s, r.frame("account/rateLimits/read", dict(r.USAGE, x=0), 3))

    def test_E09_override(self):
        params = copy.deepcopy(r.THREAD)
        params["config"]["tools.update_plan.enabled"] = True
        self.deny(initialized(), r.frame("thread/start", params, 2))

    def test_E10_thread(self):
        for key, value in (("model", None), ("model", c.MODEL + "-fixture"), ("modelProvider", "other"),
                           ("cwd", "/"), ("sandbox", "workspace-write"), ("ephemeral", 0),
                           ("approvalPolicy", "on-request"), ("dynamicTools", []),
                           ("developerInstructions", ""), ("baseInstructions", ""), ("permissions", {}),
                           ("serviceTier", "priority"), ("unknown", None)):
            self.deny(initialized(), r.frame("thread/start", dict(r.THREAD, **{key: value}), 2))
        for key in ("model_catalog_json", "features", "plugins", "mcp_servers", "permissions",
                    "sandbox_mode", "model_reasoning_effort", "tools"):
            params = copy.deepcopy(r.THREAD)
            params["config"][key] = "fixture"
            self.deny(initialized(), r.frame("thread/start", params, 2))
        for key in r.THREAD:
            self.deny(initialized(), r.frame("thread/start", {k: v for k, v in r.THREAD.items() if k != key}, 2))

    def test_E10_turn(self):
        for key, value in (("threadId", "X"), ("clientUserMessageId", "other"), ("model", "default"),
                           ("effort", "high"), ("serviceTierForTurn", None), ("approvalPolicy", "on-request"),
                           ("sandboxPolicy", dict(r.SANDBOX, networkAccess=True)), ("attachments", []),
                           ("toolOutput", {}), ("input", [{"type": "text", "text": "https://example.invalid"}])):
            self.deny(owned(), r.frame("turn/start", dict(r.turn_params("T"), **{key: value}), 3))
        for kind in ("image", "localImage", "file", "tool_output", "text"):
            params = r.turn_params("T")
            params["input"].append({"type": kind, "path": "/empty/a"})
            self.deny(owned(), r.frame("turn/start", params, 3))

    def test_E11_envelope(self):
        init = r.frame("initialize", r.INIT, 1)
        for raw in (init[:-1], init + init, b"x" * r.LIMIT + b"\n", b"[]\n", b"\xff\n",
                    b'{"method":"x","method":"initialize"}\n', init.replace(b'{"', b'{"jsonrpc":"2.0","', 1),
                    init.replace(b"false", b"true"), init.replace(b"false", b"0"),
                    r.frame("Initialize", r.INIT, 1), r.frame("initialize", {}, 1)):
            self.deny(r.Session(), raw)
        for number in (1, None, 0, 2.0, True, "2", 3):
            self.deny(initialized(), r.frame("thread/start", r.THREAD, number))
        for raw in (r.frame("initialized", {}, None), r.frame("initialized", None, 2)):
            s = r.Session()
            s.accept(init)
            self.deny(s, raw)

    def test_E11_order_ownership(self):
        self.deny(initialized(), r.frame("turn/start", r.turn_params("T"), 2))
        for method in ("thread/resume", "thread/start", "turn/steer", "command/exec", "turn/start "):
            self.deny(owned(), r.frame(method, {}, 3))
        for thread, turn in (("X", "U"), ("T", "X"), ("T", None)):
            self.deny(active(), r.frame("turn/interrupt", {"threadId": thread, "turnId": turn}, 4))
        self.deny(active(), r.frame("thread/read", {"threadId": "X", "includeTurns": True}, 4))
        for s in (active(), pending()):
            s.uncertain()
            self.deny(s, r.frame("turn/start", r.turn_params("T"), 4))
            self.assertTrue(s.reserved)
        s = pending()
        s.uncertain()
        s.accept(r.frame("thread/read", {"threadId": "T", "includeTurns": True}, 4))
        self.assertTrue(s.reserved and s.quarantined)
        with self.assertRaises(c.Reject):
            pending().bind_turn("X", "U")
        with self.assertRaises(c.Reject):
            active().finish("X", "U", "completed", [r.OUTPUT], forbidden=False)

    def test_E16_no_success_or_repeat(self):
        for forbidden, messages, status in ((True, [r.OUTPUT], "completed"), (None, [], "completed"),
                                             (False, [r.OUTPUT, r.OUTPUT], "completed"),
                                             (False, [r.OUTPUT], "interrupted"), (False, ["x"], "completed")):
            s = active()
            self.assertEqual(s.finish("T", "U", status, messages, forbidden=forbidden), "held")
            self.assertTrue(s.quarantined and s.reserved)
            self.deny(s, r.frame("turn/start", r.turn_params("T"), 4))


if __name__ == "__main__":
    MODELS = Path(sys.argv.pop(1))
    unittest.main(verbosity=2)
