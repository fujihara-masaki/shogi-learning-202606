"""Real AT2a pipeline with fixed responses. No package registry or browser download here."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import dependencies_demo
import test_prepare
import dependencies as deps
import listeners
import locations
import python_process
import resolution as res
import reviews
import storage
from copy_check import Failure
from test_inquiry import SECRET


def write(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(obj), encoding="utf-8")


def pip_report(versions, installed=False):
    return {"version": "1", "install": [
        {"metadata": {"name": name, "version": version}, "requested": installed or name in res.MINIMUM,
         "is_direct": installed, "is_yanked": False, "download_info": {
             "url": f"https://files.pythonhosted.org/packages/{name}-{version}.whl",
             "archive_info": {"hashes": {"sha256": "a" * 64}}}}
        for name, version in versions.items()]}


class Offline(unittest.TestCase):
    def setUp(self):
        self.case = test_prepare.Preparation()
        self.case.option = "-PrepareDependencies"
        self.case.materials = dependencies_demo.materials()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.run_prepare = self.case.run_prepare
        self.versions = dict(res.MINIMUM, indirect="1.2")
        self.calls = []
        self.hook = lambda *args: None
        self.enterContext(patch.object(deps, "node_tools", return_value=(Path(sys.executable),) * 2))
        self.enterContext(patch.object(deps.Install, "command", autospec=True, side_effect=self.respond))
        self.enterContext(patch.object(res, "browser_info", return_value=deps.BROWSER))
        self.enterContext(patch.object(res, "windows_version", return_value=deps.BROWSER["Chromium"]))
        # Keep the fixture small. The full real lock is checked separately.
        plan = res.npm_plan

        def small(*args):
            return {k: v for k, v in plan(*args).items() if "playwright" in k}

        self.enterContext(patch.object(res, "npm_plan", small))

    def respond(self, install, command, *args, **kwargs):
        install.guard()
        self.calls.append(command)
        self.hook(install, command, args)
        if command == "Node":
            return b'["24.15.0", "win32", "x64"]'
        if command == "npm":
            return b"11.4.2"
        if command == "venv":
            install.python.parent.mkdir()
            install.python.touch()
            (install.venv / "pyvenv.cfg").touch()
        if command == "versions":
            packages = self.versions if (install.tmp / "installed.json").exists() else {}
            return json.dumps([sys.version.split()[0], [["pip", "25.0"], *packages.items()]])
        if command == "pip" and args[0] == "install":
            installed = "--dry-run" not in args
            if installed:
                self.assertIn("--require-hashes", args)
                self.assertIn("--no-index", args)
            write(args[args.index("--report") + 1], pip_report(self.versions, installed))
        if command == "npm ci":
            self.assertIn("--ignore-scripts", args)
            self.assertEqual(kwargs["kind"], "npm")
            packages = res.read(install.front / "package-lock.json")["packages"]
            entries = {name: packages[name] for name in install.planned["npm"]}
            write(install.front / "node_modules/.package-lock.json", {"packages": entries})
            for path, item in entries.items():
                write(install.front / path / "package.json",
                      dict(item, name=path.removeprefix("node_modules/")))
            (install.front / "node_modules/playwright/cli.js").touch()
        if command == "Playwright":
            return b"Version 1.61.0"
        if command == "Chromium":
            self.assertEqual(args, (install.front / "node_modules/playwright/cli.js", "install", "chromium"))
            for name, folder in (("chrome", "chromium"), ("chrome-headless-shell", "chromium_headless_shell")):
                root = install.browsers / (folder + "-1228")
                win = os.name == "nt"
                dest = root / (name + ("-win64" if win else "-linux64"))
                dest.mkdir(parents=True)
                (dest / (name + (".exe" if win else ""))).write_bytes(b"fixture")
                (root / "INSTALLATION_COMPLETE").touch()
        if command == "browser version":
            return b"Chromium 149.0.7827.55"

    def test_same_review_new_copy_and_transitive_update(self):
        before = self.case.review.read_bytes()
        first = self.run_prepare(0)
        second = self.run_prepare(0)
        self.versions["indirect"] = "1.3"
        third = self.run_prepare(0)
        self.assertEqual(self.case.review.read_bytes(), before)
        self.assertEqual(len({d["id"] for d in (first, second, third)}), 3)
        prior = None
        for d, status in zip((first, second, third), ("初回・比較元なし", "同一環境", "同一ソース・環境差あり")):
            self.assertEqual(d["decision"], res.FINISHED)
            self.assertEqual(d["dependencies"]["planned"], d["dependencies"]["actual"])
            diff = d["dependencies"]["comparison"]
            self.assertEqual((diff["status"], diff["previous_id"]), (status, prior))
            self.assertTrue(all(s["exit_code"] == 0 and "used_delta" in s for s in d["stages"].values()))
            prior = d["id"]
        self.assertEqual(diff["changes"], ["indirect 1.2 → 1.3"])

    def test_corrupt_history_is_not_first(self):
        first = self.run_prepare(0)
        path = self.case.root / "runs" / first["id"] / "ledger.json"
        path.write_bytes(b"{")
        self.calls.clear()
        self.assertIn("記録", self.run_prepare(2)["reason"])
        self.assertFalse(self.calls)

    def test_no_space_before_dependencies(self):
        with patch.object(deps, "free", side_effect=Failure("空き容量不足")):
            self.assertIn("容量", self.run_prepare(3)["reason"])
        self.assertFalse(self.calls)

    def test_missing_python_and_failed_membership_stop_before_seed(self):
        for name in ("venv", "probe"):
            def fail(_, command, args):
                if command == name:
                    raise Failure("Python なし" if name == "venv" else python_process.GUARD_ERROR)
            self.hook = fail
            self.run_prepare(3)
            self.assertNotIn("seed", self.calls)

    def test_reject_unapproved_wheel_before_install(self):
        self.versions["pytest"] = "7.0"
        self.run_prepare(2)
        self.assertEqual(self.calls.count("pip"), 1)
        self.assertNotIn("npm ci", self.calls)

    def test_installed_metadata_mismatch_stops_next_step(self):
        def replaced(install, command, args):
            if command == "pip" and args[0] == "check":
                self.versions["indirect"] = "1.9"
        self.hook = replaced
        data = self.run_prepare(2)
        self.assertIn("実体", data["reason"])
        self.assertNotIn("npm ci", self.calls)

    def test_unconfirmed_runtime_stop_blocks_installation_and_reuse(self):
        def lost(install, command, args):
            if command == "probe":
                install.data["children"].append({"pid": 123, "command": "probe", "stopped": False})
                raise Failure("実体確認失敗")
        self.hook = lost
        data = self.run_prepare(6)
        self.assertEqual(data["reason"], "実体確認失敗")
        self.assertEqual(data["stop"], "停止未完了")
        self.assertNotIn("seed", self.calls)
        self.assertTrue((self.case.root / ".preparing").exists())
        self.assertEqual(self.run_prepare(6)["stop"], "停止未完了")

    def test_update_after_resolution(self):
        def change(install, command, args):
            if command == "pip":
                self.case.pr["base"]["sha"] = "1" * 40
        self.hook = change
        self.run_prepare(2)
        self.assertEqual(self.calls.count("pip"), 1)

    def test_revoke_after_pip(self):
        def revoke(install, command, args):
            if command == "pip" and args[0] == "check":
                write(self.case.review, dict(self.case.record, revoked_at=reviews.utc_now()))
        self.hook = revoke
        self.run_prepare(2)
        self.assertNotIn("npm ci", self.calls)

    def test_protected_folder_replaced(self):
        def replace(install, command, args):
            if command == "probe":
                self.case.previous.rename(self.case.local / "old")
                self.case.previous.mkdir()
        self.hook = replace
        self.run_prepare(3)
        self.assertNotIn("pip", self.calls)
        self.assertFalse(list(self.case.previous.iterdir()))

    def test_post_install_tracking_and_extra_output(self):
        for name in ("tracked", "ignored/extra", "backend/other", "frontend/.npmrc"):
            def dirty(install, command, args):
                if command == "Chromium":
                    write(install.repo / name, {})
            self.hook = dirty
            with self.subTest(name=name):
                data = self.run_prepare(2 if name.endswith(".npmrc") else 3)
                self.assertNotEqual(data["decision"], res.FINISHED)

    def test_download_failure_and_interrupt_preserve_guards(self):
        for name, error, code in (("pip", KeyboardInterrupt(), 5), ("npm ci", Failure("lock 不一致"), 3),
                                  ("Chromium", Failure("取得失敗"), 3)):
            def fail(install, command, args):
                if command == name:
                    raise error
            self.hook = fail
            with self.subTest(name=name):
                data = self.run_prepare(code)
                self.assertEqual(data["stages"]["最終照合"]["state"], "未実施")
                self.assertTrue(data["stages"]["最終照合"]["reason"])
                self.assertEqual(data["stop"], "終了確認済み")
                self.assertFalse(list(self.case.normal.iterdir()) + list(self.case.previous.iterdir()))

    def test_save_error_keeps_initial_failure(self):
        def fail(install, command, args):
            if command == "Chromium":
                raise Failure("取得失敗")
        self.hook = fail
        original = locations.write
        failed = False

        def once(path, content):
            nonlocal failed
            if path.name == "result.json" and not failed:
                failed = True
                raise OSError
            original(path, content)

        with patch.object(locations, "write", once):
            self.assertEqual(self.run_prepare(7)["reason"], "取得失敗")


class Policy(unittest.TestCase):
    def test_only_reviewed_inputs_and_no_config_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, blob in dependencies_demo.materials().items():
                (root / name).parent.mkdir(exist_ok=True)
                (root / name).write_bytes(blob)
            res.inputs(root)
            expected = res.npm_plan(root / "frontend", "win32", "x64")
            self.assertIn("node_modules/@rolldown/binding-win32-x64-msvc", expected)
            for name in ["package.json", "frontend/.npmrc", "frontend/npm-shrinkwrap.json", "pip.ini", *res.INPUTS]:
                path = root / name
                previous = path.read_bytes() if path.exists() else None
                path.write_bytes(b"override")
                with self.assertRaises(Failure):
                    res.inputs(root)
                if previous:
                    path.write_bytes(previous)
                else:
                    path.unlink()
            lock = root / "frontend/package-lock.json"
            packages = res.read(lock)
            packages["packages"][""]["dependencies"].clear()
            write(lock, packages)
            with self.assertRaises(Failure):
                res.npm_plan(lock.parent, "win32", "x64")

    def test_forbidden_wheel_origins_yanks_and_missing_direct(self):
        for key, value in (("is_direct", True), ("is_yanked", True), ("requested", False),
                           ("download_info", {"url": "https://files.pythonhosted.org.invalid/packages/a.whl",
                                              "archive_info": {"hashes": {"sha256": "a" * 64}}})):
            report = pip_report(res.MINIMUM)
            report["install"][0][key] = value
            with self.assertRaises(Failure):
                res.wheels(report)

    def test_runtime_must_be_in_its_own_job_even_if_launcher_is_a_member(self):
        from unittest.mock import Mock
        win = Mock()
        win.member.side_effect = [False, True]
        item = {"pid": 123, "created_filetime": 987}
        with ExitStack() as stack, patch.dict(sys.modules, windows_job=win), self.assertRaises(Failure):
            python_process.verify_windows(item, Mock(), 10, stack)
        self.assertFalse(item["in_job"])
        self.assertTrue(item["in_launcher_job"])

    def test_no_parent_settings_or_credentials(self):
        tmp = Path.cwd().resolve()
        keys = ("PIP_INDEX_URL", "NPM_CONFIG_REGISTRY", "NODE_OPTIONS", "GITHUB_TOKEN", "USERPROFILE",
                "PYTHONPATH", "SHOGI_DB_PATH", "NEXT_MOVE_DB_PATH", "PLAYWRIGHT_BROWSERS_PATH",
                "E2E_BACKEND_PORT", "PLAYWRIGHT_CHROMIUM_EXECUTABLE", "PLAYWRIGHT_DOWNLOAD_HOST")
        with patch.dict(os.environ, {key: SECRET for key in keys}):
            env = deps.environment(tmp, Path(sys.executable), tmp / "browsers")
        self.assertNotIn(SECRET, str(env))
        self.assertEqual(env["PIP_CONFIG_FILE"], os.devnull)
        self.assertEqual(env["PLAYWRIGHT_BROWSERS_PATH"], str(tmp / "browsers"))


class ActualPython(unittest.TestCase):
    """Run the same controller, manager and fresh target venv used for installation."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="AT2b 子孫 ")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.env = deps.environment(self.folder, Path(sys.executable), self.folder / "browsers")
        venv = self.folder / ".venv"
        venv.mkdir()
        if os.name != "nt":
            (venv / "lib64").mkdir()
        self.python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        entry = {}
        with python_process.managed(sys.executable, "venv", [venv], self.folder, self.env, entry,
                                    lambda: None, self.folder / "create") as child:
            self.assertEqual(child.wait(timeout=60), 0)
        self.assertTrue(entry["stopped"], entry)
        storage.validate(self.python, directory=False)

    def exercise(self, mode):
        entry = {}
        with ExitStack() as stack:
            unrelated = stack.enter_context(listeners.independent(self.folder, "outside"))
            before = listeners.evidence(*unrelated)
            replacement = None

            def waiting(owner):
                nonlocal replacement
                replacement = stack.enter_context(listeners.independent(self.folder, "new", owner["port"]))

            def run():
                python_process.probe(self.python, self.folder, self.env, entry, lambda: None,
                                     self.folder / mode, mode=mode, ready=waiting)

            if mode == "normal":
                run()
                self.assertEqual(entry["exit_code"], 0)
            else:
                with self.assertRaises(KeyboardInterrupt if mode == "interrupt" else subprocess.TimeoutExpired):
                    run()
                self.assertNotEqual(entry["exit_code"], 0)
            self.assertTrue(entry["stopped"], entry)
            runtimes = entry["interpreters"]
            self.assertEqual(len({i["pid"] for i in runtimes}), 3)
            if os.name == "nt":
                for item in runtimes:
                    self.assertTrue(item["in_job"] and item["created_filetime"] and item["stopped"], entry)
                self.assertTrue(runtimes[-1]["released"], entry)
            else:
                self.assertTrue(all(i["group"] == entry["pid"] for i in runtimes))
            after = listeners.evidence(*replacement)
            self.assertNotIn(after["pid"], {i["pid"] for i in runtimes})
            self.assertEqual(after["port"], runtimes[-1]["port"])
            self.assertEqual(before, listeners.evidence(*unrelated))
            self.assertEqual(after, listeners.evidence(*replacement))

    def test_python_normal(self):
        self.exercise("normal")

    def test_python_interrupt(self):
        self.exercise("interrupt")

    def test_python_timeout(self):
        self.exercise("timeout")

    @unittest.skipUnless(os.name == "nt", "Windows Job Object が必要")
    def test_windows_reject_wrong_runtime_created_time(self):
        original = python_process.wait_ready
        entry = {}

        def wrong(*args):
            item = original(*args)
            item["created_filetime"] += 1
            return item

        with patch.object(python_process, "wait_ready", wrong), self.assertRaises(Failure):
            python_process.probe(self.python, self.folder, self.env, entry, lambda: None,
                                 self.folder / "wrong")
        self.assertFalse(entry["stopped"])
        self.assertFalse((self.folder / "wrong/0.go").exists())
