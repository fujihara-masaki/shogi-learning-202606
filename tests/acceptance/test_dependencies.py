"""Real AT2a pipeline with fixed responses. No package registry or browser download here."""
import ensurepip
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, contextmanager, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import dependencies_demo
import cache_audit
import test_prepare
import dependencies as deps
import listeners
import locations
import prepare
import python_process
import resolution as res
import reviews
import storage
from copy_check import Failure
from test_inquiry import SECRET, comparison


def write(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(obj), encoding="utf-8")


@contextmanager
def fail_result_write(*, persist=False):
    original = locations.write
    failed = False

    def fail(path, content):
        nonlocal failed
        if path.name == "result.json" and (persist or not failed):
            failed = True
            raise OSError
        original(path, content)

    with patch.object(locations, "write", fail):
        yield


def pip_report(versions, installed=False):
    return {"version": "1", "install": [
        {"metadata": {"name": name, "version": version}, "requested": installed or name in res.MINIMUM,
         "is_direct": installed, "is_yanked": False, "download_info": {
             "url": f"https://files.pythonhosted.org/packages/{name}-{version}.whl",
             "archive_info": {"hashes": {"sha256": "a" * 64}}}}
        for name, version in versions.items()]}


class Offline(unittest.TestCase):
    shell_version = b"Chromium 149.0.7827.55"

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
                binary = dest / (name + (".exe" if win else ""))
                binary.write_bytes(b"MZfixture" if win else b"\x7fELFfixture")
                binary.chmod(0o700)
                (root / "INSTALLATION_COMPLETE").touch()
        if command in ("Chromium version", "Headless Shell version"):
            self.assertEqual(args, ("--version",))
            if command == "Headless Shell version":
                self.assertEqual(kwargs["browser"].stem, "chrome-headless-shell")
                return self.shell_version
            self.assertEqual(kwargs["browser"].stem, "chrome")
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
        reason = self.run_prepare(2)["reason"]
        self.assertIn("記録", reason)
        self.assertIn(first["id"], reason)
        self.assertIn("控え", reason)
        self.assertFalse(self.calls)

    def test_failed_copy_only_save_does_not_mask_previous_dependencies(self):
        first = self.run_prepare(0)
        with patch.object(self.case, "option", "-PrepareOnly"), fail_result_write():
            prior = self.run_prepare(7)
        ledger = self.case.root / "runs" / prior["id"] / "ledger.json"
        before = ledger.read_bytes()
        for _ in range(2):
            current = self.run_prepare(0)
            self.assertEqual(current["dependencies"]["comparison"]["previous_id"], first["id"])
            first = current
        self.assertEqual(ledger.read_bytes(), before)

    def test_missing_copy_only_result_uses_stopped_ledger(self):
        with patch.object(self.case, "option", "-PrepareOnly"), fail_result_write(persist=True):
            self.run_prepare(7, save=False)
        path, = self.case.root.glob("runs/*/ledger.json")
        self.assertFalse((path.parent / "result.json").exists())
        self.assertEqual(res.read(path)["recording"], "未確定・保存失敗")
        self.run_prepare(0)

    def test_failed_other_pr_save_does_not_block(self):
        def get(path):
            if path == "/pulls/93":
                return dict(self.case.pr, number=93), ""
            return self.case.get(path.replace("/pulls/93/", "/pulls/92/"))

        with patch.object(prepare.github, "get", get), fail_result_write(), redirect_stdout(io.StringIO()):
            self.assertEqual(prepare.prepare(self.case.root, 93, dependencies=True), 7)
        prior, = self.case.root.glob("runs/*/ledger.json")
        self.assertEqual(res.read(prior)["pr"], 93)
        self.run_prepare(0)

    def test_unconfirmed_stop_in_copy_only_history_still_blocks(self):
        with patch.object(self.case, "option", "-PrepareOnly"), fail_result_write():
            prior = self.run_prepare(7)
        prior["children"][0]["stopped"] = False
        write(self.case.root / "runs" / prior["id"] / "ledger.json", prior)
        reason = self.run_prepare(2)["reason"]
        self.assertIn(prior["id"], reason)
        self.assertIn("停止", reason)
        self.assertFalse(self.calls)

    def test_another_version_requires_matching_snapshot(self):
        with fail_result_write():
            prior = self.run_prepare(7)
        path = self.case.root / "runs" / prior["id"]
        prior["expected"]["base"] = "a" * 40
        for filename in ("ledger.json", "result.json"):
            write(path / filename, prior)
        self.assertIn(prior["id"], self.run_prepare(2)["reason"])
        prior["observations"][0]["snapshot"]["base"] = prior["expected"]["base"]
        for filename in ("ledger.json", "result.json"):
            write(path / filename, prior)
        self.run_prepare(0)

    def test_unconfirmed_same_target_blocks_and_clears_comparison(self):
        self.run_prepare(0)
        with fail_result_write():
            prior = self.run_prepare(7)
        self.assertNotIn("同一環境", prepare.report(prior))
        self.calls.clear()
        self.assertIn(prior["id"], self.run_prepare(2)["reason"])
        self.assertFalse(self.calls)

    def test_failed_download_after_success_never_confirms_plan(self):
        first = self.run_prepare(0)

        def fail(install, command, args):
            if command == "Chromium":
                raise Failure("取得失敗")

        self.hook = fail
        data = self.run_prepare(3)
        diff = data["dependencies"]["comparison"]
        self.assertEqual(diff["previous_id"], first["id"])
        self.assertEqual(diff["planned_status"], "導入予定一致")
        self.assertEqual(diff["status"], "実体比較未確定")
        report = (self.case.root / "runs" / data["id"] / "result.md").read_text(encoding="utf-8")
        for text in (report, prepare.report(data)):
            self.assertNotIn("同一環境", text)
            self.assertIn("実体比較未確定", text)

    def test_incomplete_headless_shell_despite_install_marker(self):
        def truncate(install, command, *args, **kwargs):
            result = self.respond(install, command, *args, **kwargs)
            if command == "Chromium":
                _, shell = res.browser_files(install.browsers, "1228")
                shell.write_bytes(b"x")
            return result

        deps.Install.command.side_effect = truncate
        self.assertIn("headless-shell", self.run_prepare(2)["reason"])

    def test_unrecognized_shell_version_response(self):
        self.shell_version = b"unknown 149.0.7827.55"
        data = self.run_prepare(2)
        self.assertIn("Headless Shell", data["reason"])
        self.assertEqual(data["stage"], "Chromium 導入")

    def test_legacy_success_cannot_prove_same_shell(self):
        first = self.run_prepare(0)
        info = first["dependencies"]
        for key in ("actual", "planned"):
            del info[key]["tools"]["Headless Shell"]
        for key in ("planned_status", "planned_changes"):
            del info["comparison"][key]
        for filename in ("ledger.json", "result.json"):
            write(self.case.root / "runs" / first["id"] / filename, first)
        diff = self.run_prepare(0)["dependencies"]["comparison"]
        self.assertEqual(diff["previous_id"], first["id"])
        self.assertEqual(diff["changes"], ["Headless Shell 前回未確認 → 149.0.7827.55"])
        self.assertNotEqual(diff["status"], "同一環境")

    def test_headless_shell_is_versioned_separately_and_rechecked(self):
        first = self.run_prepare(0)
        self.assertEqual(first["dependencies"]["actual"]["tools"]["Headless Shell"], "149.0.7827.55")

        def change(install, command, args):
            if command == "versions" and install.browsers.exists():
                self.shell_version = b"Chromium 149.0.7827.54"

        self.hook = change
        data = self.run_prepare(2)
        self.assertEqual(data["stage"], "最終照合")
        self.assertIn("Headless Shell", data["reason"])
        self.assertNotIn("同一環境", prepare.report(data))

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
        retry = self.run_prepare(6)
        self.assertEqual(retry["stop"], "停止未完了")
        self.assertIn(data["id"], retry["reason"])

    def test_full_diff_changed_during_probe_blocks_seed(self):
        def change(install, command, args):
            if command == "probe":
                self.case.files[-1]["filename"] = "different.txt"

        self.hook = change
        data = self.run_prepare(2)
        self.assertEqual(data["stage"], "同梱 pip")
        self.assertNotIn("seed", self.calls)

    def test_tracked_copy_changed_during_probe_blocks_seed(self):
        def change(install, command, args):
            if command == "probe":
                (install.repo / "tracked").write_bytes(b"changed during probe")

        self.hook = change
        data = self.run_prepare(3)
        self.assertEqual(data["stage"], "同梱 pip")
        self.assertIn("追跡差分", data["reason"])
        self.assertNotIn("seed", self.calls)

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
        with fail_result_write():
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


class ReleaseChecks(unittest.TestCase):
    """Change the PR or local approval state while real interpreters are running."""

    def setUp(self):
        self.case = test_prepare.Preparation()
        self.case.option = "-PrepareDependencies"
        self.case.materials = dependencies_demo.materials()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.enterContext(patch.object(deps, "node_tools", return_value=(Path(sys.executable),) * 2))
        self.enterContext(patch.object(deps.Install, "tools", return_value=("24.15.0", "11.4.2", "win32", "x64")))

    def denied(self, operation, role, change, code):
        original = prepare.Run.checkpoint

        def checkpoint(run):
            original(run)
            if run.data["children"]:
                entry = run.data["children"][-1]
                if (entry["command"] == operation and "exit_code" not in entry
                        and len(entry.get("interpreters", [])) == role + 1):
                    change()

        with patch.object(prepare.Run, "checkpoint", checkpoint):
            data = self.case.run_prepare(code)
        entry = data["children"][-1]
        self.assertEqual(entry["command"], operation)
        self.assertEqual(len(entry["interpreters"]), role + 1)
        self.assertTrue(entry["stopped"])
        self.assertEqual(data["stop"], "終了確認済み")
        if os.name == "nt":
            self.assertTrue(all(i["in_job"] and i["stopped"] for i in entry["interpreters"]))
        work = self.case.root / data["work"]
        folder = work / "dependencies" / str(len(data["children"]) - 1)
        self.assertFalse((folder / f"{role}.go").exists())
        self.assertFalse(list((work / "repo" / deps.VENV).rglob("pip-*.dist-info")))

    def changed_during_probe(self, ref):
        original = python_process.probe
        old = self.case.pr[ref]["sha"]
        new = "1" * 40

        def get(path):
            if path == f"/compare/{old}...{new}":
                return comparison(old, new, []), ""
            return self.case.get(path)

        def ready(grandchild):
            # The real grandchild is listening. Only the PR response changes.
            self.assertEqual(grandchild["role"], 2)
            self.case.pr[ref]["sha"] = new

        def probe(*args, **kwargs):
            original(*args, ready=ready, **kwargs)

        before = self.case.review.read_bytes()
        with patch.object(prepare.github, "get", side_effect=get), patch.object(python_process, "probe", probe):
            data = self.case.run_prepare(2)
        self.assertEqual(self.case.review.read_bytes(), before)
        self.assertEqual(data["stop"], "終了確認済み")
        self.assertEqual(data["decision"], "保留")
        self.assertEqual(data["stages"]["実 Python 子孫"]["state"], "完了")
        self.assertNotIn("seed", [c["command"] for c in data["children"]])
        venv = self.case.root / data["work"] / "repo" / deps.VENV
        self.assertTrue((venv / "pyvenv.cfg").is_file())
        self.assertFalse(list(venv.rglob("pip-*.dist-info")))
        self.assertFalse(list(venv.rglob("site-packages/pip")))
        self.assertEqual(data["stage"], "同梱 pip")
        self.assertEqual(data["stages"]["同梱 pip"]["exit_code"], 2)
        for stage in (*deps.STAGES[4:], "最終照合"):
            self.assertEqual(data["stages"][stage]["state"], "未実施")
        check, = [o for o in data["observations"] if o["stage"] == "同梱 pip"]
        self.assertTrue(check["query_ok"])
        self.assertEqual(check["snapshot"][ref], new)
        self.assertTrue(all(c["stopped"] for c in data["children"] if "pid" in c))
        entry, = [c for c in data["children"] if c["command"] == "probe"]
        self.assertEqual(len(entry["interpreters"]), 3)
        if os.name == "nt":
            self.assertTrue(entry["launcher_stopped"] and entry["runtime_jobs_empty"])
            self.assertTrue(all(i["in_job"] and i["stopped"] for i in entry["interpreters"]))
            self.assertTrue(entry["interpreters"][-1]["released"])

    def test_head_changed_during_probe_blocks_seed(self):
        self.changed_during_probe("head")

    def test_base_changed_during_probe_blocks_seed(self):
        self.changed_during_probe("base")

    def test_revoked_as_seed_becomes_ready(self):
        def revoke():
            write(self.case.review, dict(self.case.record, revoked_at=reviews.utc_now()))

        self.denied("seed", 0, revoke, 2)

    def test_user_changed_as_probe_child_becomes_ready(self):
        def switch():
            self.enterContext(patch.object(reviews, "current_user", return_value="different-user"))

        self.denied("probe", 1, switch, 2)

    def test_protected_path_changed_as_probe_grandchild_becomes_ready(self):
        def replace():
            self.case.previous.rename(self.case.local / "old")
            self.case.previous.mkdir()

        self.denied("probe", 2, replace, 3)


class ActualPython(unittest.TestCase):
    """Run the same controller, manager and fresh target venv used for installation."""
    def setUp(self, *, monitor=False, diagnostic=None):
        # Preserve stderr and ready evidence if the handshake fails.
        tmp = self.tmp = tempfile.TemporaryDirectory(prefix="AT2b 子孫 ", delete=False)
        self.folder = Path(tmp.name).resolve()
        self.env = deps.environment(self.folder, Path(sys.executable), self.folder / "browsers")
        self.audit = None
        if monitor:
            print("CLI 確認先（ローカル限定）", self.folder, flush=True)
        if os.name == "nt" or monitor:
            if diagnostic == "missing_drive":
                del self.env["SystemDrive"]
            guard = diagnostic in (None, "guarded")
            marks = cache_audit.isolate(self.folder, self.env, guard=guard) if os.name == "nt" else {}
            self.audit = cache_audit.Watch(self.folder, self.env, marks, copy=Path.cwd(),
                                           normal=monitor and os.name == "nt", diagnostic=diagnostic)
            self.audit.sample("initial")
        venv = self.folder / ".venv"
        venv.mkdir()
        if os.name != "nt":
            (venv / "lib64").mkdir()
        self.python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        entry = self.creator = {}
        with python_process.managed(sys.executable, "venv", [venv], self.folder, self.env, entry,
                                    lambda: None, self.folder / "create", before_release=lambda: None, audit=self.audit) as child:
            self.assertEqual(child.wait(timeout=60), 0)
        self.assertTrue(entry["stopped"], entry)
        storage.validate(self.python, directory=False)
        self.assertEqual(python_process.cfg_home(venv / "pyvenv.cfg"), Path(sys._base_executable).parent)
        if os.name == "nt":
            self.assertTrue(entry["runtime_jobs_empty"] and entry["launcher_stopped"])
            creator, = entry["interpreters"]
            self.assertTrue(creator["in_job"] and creator["stopped"])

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
                                     self.folder / mode, before_release=lambda: None, mode=mode, ready=waiting)

            if mode == "normal":
                print("\n" + python_process.diagnosis(self.creator, "venv", self.folder / "create/stderr.log"),
                      flush=True)
                print("専用 venv  home=基盤 Python 一致", flush=True)
                run()
                print("\n" + python_process.diagnosis(entry, "probe", self.folder / mode / "stderr.log"),
                      flush=True)
                self.assertEqual(entry["exit_code"], 0)
            else:
                with self.assertRaises(KeyboardInterrupt if mode == "interrupt" else subprocess.TimeoutExpired):
                    run()
                self.assertNotEqual(entry["exit_code"], 0)
            self.assertTrue(entry["stopped"], entry)
            runtimes = entry["interpreters"]
            stderr = (self.folder / mode / "stderr.log").read_bytes()
            self.assertIn(b"AT2B site prefix=1 packages=1 pip=absent", stderr)
            for role in range(3):
                self.assertIn(f"AT2B base role={role} ".encode("ascii"), stderr)
                self.assertIn(f"AT2B role={role} ".encode("ascii"), stderr)
                self.assertIn(f"AT2B path role={role} ".encode("ascii"), stderr)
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
        self.tmp.cleanup()

    def test_python_normal(self):
        self.exercise("normal")

    def venv_command(self, command, *args, expected=0):
        entry = self.last_command = {}
        folder = self.folder / (command if not expected else command + "-failure")
        with python_process.managed(self.python, command, [self.python.parent.parent, *args],
                                    self.folder, self.env, entry, lambda: None, folder,
                                    before_release=lambda: None, audit=self.audit) as child:
            output, _ = child.communicate(timeout=90)
            self.assertEqual(child.returncode, expected)
        self.assertTrue(entry["stopped"] and entry["launcher_stopped"], entry)
        item, = entry["interpreters"]
        if os.name == "nt":
            self.assertTrue(item["in_job"] and item["stopped"] and entry["runtime_jobs_empty"])
            self.assertEqual(item["observed_filetime"], item["created_filetime"])
        log = folder / "stderr.log"
        print("\n" + python_process.diagnosis(entry, command, log), flush=True)
        return output, log.read_bytes(), item["pid"]

    def manager_files(self):
        root = Path(sys.executable).parent.parent
        files = {}
        if (root / "pyvenv.cfg").is_file():
            for path in root.rglob("*"):
                if path.is_file() and not path.is_symlink():
                    with path.open("rb") as stream:
                        files[path] = hashlib.file_digest(stream, "sha256").digest()
        return files

    def test_bundled_pip_only_in_new_venv(self):
        # No registry. Use the same guarded seed and inventory as installation.
        before = self.manager_files()
        target = self.python.parent.parent
        python_process.probe(self.python, self.folder, self.env, {}, lambda: None,
                             self.folder / "probe", before_release=lambda: None)
        _, seed, _ = self.venv_command("seed")
        self.assertIn(b"AT2B site prefix=1 packages=1 pip=absent", seed)
        output, inventory, _ = self.venv_command("versions")
        self.assertIn(b"AT2B site prefix=1 packages=1 pip=local", inventory)
        version, installed = json.loads(output)
        self.assertEqual(version, sys.version.split()[0])
        wheel, = (Path(ensurepip.__file__).parent / "_bundled").glob("pip-*.whl")
        bundled = wheel.name.split("-")[1]
        self.assertEqual(installed, [["pip", bundled]])
        module, = target.rglob("site-packages/pip/__init__.py")
        self.assertTrue(module.resolve(strict=True).is_relative_to(target))
        self.assertTrue(before == self.manager_files(), "管理用 venv のファイルが変化")
        if before:
            print(f"管理用 venv {len(before)} ファイルの SHA-256 不変", flush=True)
        print(f"同梱 pip {bundled} 一致・専用 venv 内1か所・初期配布物は pip のみ", flush=True)
        self.tmp.cleanup()

    def test_real_wheel_windows_guard_and_normal_pip(self):
        with patch.object(python_process, "CHILD", Path(__file__).with_name("pip_guard_probe.py").resolve()):
            _, log, pid = self.venv_command("seed")
        self.assertIn(f"guard pid={pid} modifying=True argv0=__main__.py wheel=True "
                      "module=pip.__main__ temporary=True".encode(), log)
        self.assertIn(b"exit=0 restored=True argv0=pip", log)
        self.assertNotIn(b"unexpected network access", log)
        # The installed pip uses the ordinary, unmodified managed entry.
        self.venv_command("pip", "check")
        _, errors, _ = self.venv_command("pip", "check", "--at2b-invalid-option", expected=2)
        self.assertIn(b"no such option: --at2b-invalid-option", errors)
        self.assertNotIn(b"ValueError", errors)
        self.tmp.cleanup()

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

        with patch.object(python_process, "wait_ready", wrong), self.assertRaises(Failure) as failure:
            python_process.probe(self.python, self.folder, self.env, entry, lambda: None,
                                 self.folder / "wrong", before_release=lambda: None)
        # A failure before readiness cannot prove that a forged time was rejected.
        if entry.get("phase") != "verify":
            raise failure.exception
        item, = entry["interpreters"]
        self.assertTrue(item["in_job"])
        self.assertEqual(item["created_filetime"], item["observed_filetime"] + 1)
        self.assertFalse(entry["stopped"])
        self.assertFalse((self.folder / "wrong/0.go").exists())
        self.assertTrue(entry["runtime_jobs_empty"] and entry["launcher_stopped"])
        self.tmp.cleanup()
