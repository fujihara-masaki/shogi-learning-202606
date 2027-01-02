"""Real reservation, review, clone, gates and ledger. No network or application code."""
import io
import json
import os
import sys
import unittest
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import test_dependencies
import children
import common
import evidence
import github_read as github
import inquiry
import locations
import python_process
import resolution
import reviews

STAGES = common.STAGES


def output(checks, name, mode):
    front = checks.front
    if mode == "unreadable":
        return b"?"
    if name == "pytest":
        case = '<testcase classname="test" name="one">' + ('<skipped/>' if mode == "skip" else '') + '</testcase>'
        xml = ('<testsuites><testsuite tests="%d" skipped="%d" failures="0" errors="0">%s</testsuite></testsuites>'
               % (mode != "zero", mode == "skip", "" if mode == "zero" else case))
        (checks.logs / "pytest.xml").write_text(xml, encoding="ascii")
        return b"pytest"
    if name == "Vitest":
        cases = [dict(status="pending" if mode == "skip" else "passed", fullName="one")]
        report = dict(numTotalTests=int(mode != "zero"), numPassedTests=int(mode not in ("skip", "zero")),
                      numFailedTests=0, numPendingTests=int(mode == "skip"), numTodoTests=0,
                      numFailedTestSuites=0, numPendingTestSuites=0, success=True,
                      testResults=[dict(name=str(front / "one.ts"), assertionResults=[] if mode == "zero" else cases)])
        return json.dumps(report).encode()
    if name == "lint":
        return b"> frontend lint\n> eslint . --format json\n" + json.dumps([
            dict(filePath=str(front / "package.json"), errorCount=0, fatalErrorCount=0)]).encode()
    for project in ("app", "node"):
        test_dependencies.write(front / f"node_modules/.tmp/tsconfig.{project}.tsbuildinfo", {"version": "6.0"})
    (front / "dist/assets").mkdir(parents=True)
    (front / "dist/index.html").write_bytes(b'<script src="/assets/a.js"></script>')
    (front / "dist/assets/a.js").write_bytes(b"1")
    return b"> tsc -b && vite build\ndist/index.html\nbuilt in 1s"


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.fixture = test_dependencies.Offline()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.case = self.fixture.case
        self.case.option = "-RunCommon4"
        self.run_case = self.case.run_prepare
        self.mode = {}
        self.called = []
        self.hook = lambda *_: None
        self.enterContext(patch.object(common, "local_bins", lambda _: None))
        self.enterContext(patch.object(common.Tests, "launch", autospec=True, side_effect=self.launch))
        github.get.reset_mock()

    @contextmanager
    def launch(self, checks, name, entry, env, out, err):
        self.called.append(name)
        mode = self.mode.get(name)
        for key in ("SHOGI_DB_PATH", "NEXT_MOVE_DB_PATH", "SHOGI_CORS_ORIGINS", "VITE_API_BASE",
                    "E2E_BACKEND_PORT", "PYTHON", "PYTHONPATH", "NODE_OPTIONS", "GITHUB_TOKEN",
                    "PLAYWRIGHT_CHROMIUM_EXECUTABLE"):
            self.assertNotIn(key, env)
        self.assertTrue(Path(env["TEMP"]).is_relative_to(checks.install.copy.work))
        self.assertEqual(checks.data["stages"][name]["state"], "進行中")
        saved = resolution.read(checks.run.directory / "ledger.json")
        self.assertEqual(saved["stage"], name)
        if mode == "launch":
            raise OSError
        entry.update(pid=123, stopped=False)
        child = Mock(returncode=21 if mode in ("fail", "both") else 0)
        child.poll.return_value = child.returncode
        if mode in ("interrupt", "interrupt_unconfirmed"):
            child.poll.side_effect = KeyboardInterrupt
        if mode == "timeout":
            child.poll.return_value = None
        try:
            out.write(output(checks, name, mode))
            err.write(b"test diagnostic")
            self.hook(checks, name)
            yield child
        finally:
            entry.update(exit_code=child.returncode, stopped=mode not in ("left", "both"))
            if mode == "interrupt_unconfirmed":
                trace = children.Shutdown(entry)
                trace.data.update(stop_ok=True, finish_ok=False)
                entry.update(job_active=0, stopped=trace.fail("finish.wait", "timeout", pid=456))

    def fault(self, name, mode, code):
        self.mode[name] = mode
        with patch.object(common, "LIMIT", 0):
            data = self.run_case(code)
        index = STAGES.index(name)
        self.assertEqual(self.called, list(STAGES[:index + 1]))
        self.assertEqual(data["first_failure"]["stage"], name)
        if mode == "fail":
            self.assertEqual(data["first_failure"]["exit_code"], 21)
        if mode == "left":
            self.assertEqual(data["stop"], "停止未完了")
            self.assertIn("前回", self.run_case(6)["reason"])
        for stage in STAGES[:index]:
            self.assertEqual(data["stages"][stage]["state"], "完了")
        for stage in STAGES[index + 1:]:
            self.assertEqual(data["stages"][stage]["state"], "未実施")
            self.assertTrue(data["stages"][stage]["reason"])

    def test_stop_before_next_stage_after_failed_checkpoint(self):
        original = locations.write
        def save(path, text):
            if path.name == "ledger.json":
                data = json.loads(text)
                if (data.get("stage") == "pytest" and data.get("recording") == "未確定"
                        and data["stages"]["pytest"]["state"] == "完了"):
                    raise OSError(28, "full")
            original(path, text)
        with patch.object(locations, "write", save):
            data = self.run_case(7)
        self.assertEqual(self.called, ["pytest"])
        self.assertEqual(data["stages"]["pytest"]["count"], 1)
        self.assertIn("未実施", data["stages"]["Vitest"]["state"])

    def test_update_during_final_confirmation(self):
        def update(checks, name):
            if name == "build":
                self.case.pr["base"]["ref"] = "updated"
        self.hook = update
        data = self.run_case(2)
        self.assertEqual(data["latest"], "旧版の結果")
        self.assertEqual(data["stages"]["build"]["state"], "完了")

    def test_four_stages_and_request_count(self):
        self.assertEqual(len(self.case.files), 11)
        data = self.run_case(0)
        urls = [c.args[0] for c in github.get.call_args_list]
        self.assertEqual(len(urls), 50)
        self.assertEqual(urls.count("/pulls/92/files?per_page=100&page=1"), 16)
        self.assertEqual(sum("/git/commits/" in url for url in urls), 1)
        self.assertEqual(self.called, list(STAGES))
        self.assertTrue(data["automatic_tests"])
        self.assertEqual(data["decision"], resolution.SUCCESS)
        for name in STAGES:
            row = data["stages"][name]
            self.assertTrue(row["count"])
            self.assertEqual(row["skipped"], 0)
            for key in ("stdout", "stderr"):
                self.assertTrue((self.case.root / "runs" / data["id"] / row[key]).is_file())

    def test_mixed_history_and_retry(self):
        with patch.object(self.case, "option", "-PrepareDependencies"):
            before = self.run_case(0)
        self.assertEqual(github.get.call_count, 49)
        self.mode["Vitest"] = "fail"
        fail = self.run_case(4)
        self.assertEqual(before["id"], fail["previous_run"])
        self.mode.clear()
        self.fixture.versions["indirect"] = "1.3"
        retry = self.run_case(0)
        self.assertEqual(retry["previous_run"], fail["id"])
        self.assertEqual(retry["dependencies"]["comparison"]["status"], "同一ソース・環境差あり")
        self.assertEqual(retry["stages"]["pytest"]["count"], 1)
        with patch.object(self.case, "option", "-PrepareDependencies"):
            last = self.run_case(0)
        self.assertEqual(last["dependencies"]["comparison"]["previous_id"], retry["id"])
        items = (before, fail, retry, last)
        self.assertEqual(len({v["id"] for v in items}), 4)
        self.assertEqual(len({v["review_id"] for v in items}), 1)
        (self.case.root / "runs" / retry["id"] / "result.json").write_bytes(b"{")
        self.run_case(2)

    def test_missing_scope_rejected_before_preparation(self):
        record = self.case.record
        for key, item in [("permissions", "common"), ("permissions", "prepare"),
                          *(("tests", n) for n in STAGES), ("mapping", None),
                          ("preparation", None), ("definitions", None)]:
            scope = dict(record["scope"])
            scope[key] = [v for v in scope[key] if v != item] if item else "other"
            test_dependencies.write(self.case.review, dict(record, scope=scope))
            data = self.run_case(2)
            self.assertFalse(data["automatic_tests"] or data["children"])

    def test_argument_combinations(self):
        for option in ("-PlanOnly", "-RunCommon4", "-PrepareDependencies", "-PrepareOnly",
                       "-ReviewAndRun", "-Manual", "-RevokeReview", "-SetupFolders"):
            with self.assertRaises(ValueError):
                inquiry.parse(["-RunCommon4", "-PR", "92", option])

    def test_rate_limit_before_vitest(self):
        def change(checks, name):
            if name == "pytest":
                github.get.side_effect = github.Unavailable("HTTP 429")
        self.hook = change
        data = self.run_case(2)
        self.assertIn("429", data["reason"])
        self.assertIn("判定不能", data["latest"])
        self.assertEqual(self.called, ["pytest"])

    def test_secondary_loss_during_finalization(self):
        self.mode["Vitest"] = "fail"
        def change(checks, name):
            if name == "Vitest":
                github.get.side_effect = github.Unavailable("HTTP 403")
        self.hook = change
        data = self.run_case(4)
        self.assertIn("判定不能", data["latest"])
        self.assertEqual(data["first_failure"]["exit_code"], 21)

    def test_normal_and_existing_acceptance_protected(self):
        env = {k: "invalid" for k in ("SHOGI_DB_PATH", "NEXT_MOVE_DB_PATH", "SHOGI_CORS_ORIGINS",
                "VITE_API_BASE", "E2E_BACKEND_PORT", "PYTHON", "PYTHONPATH", "NODE_OPTIONS",
                "GITHUB_TOKEN", "PLAYWRIGHT_CHROMIUM_EXECUTABLE")}
        with patch.dict(os.environ, env):
            _, proof = self.case.check_guards(inject_failures=True)
            self.assertTrue(proof["guards_unchanged"])

    def test_failure_plus_write_error(self):
        self.mode["Vitest"] = "fail"
        with test_dependencies.fail_result_write():
            data = self.run_case(7)
        self.assertEqual(data["first_failure"]["exit_code"], 21)
        self.assertIn("Vitest", data["reason"])

    def test_failure_plus_write_error_plus_stop(self):
        self.mode["Vitest"] = "both"
        with test_dependencies.fail_result_write():
            data = self.run_case(6)
        self.assertEqual(data["first_failure"]["exit_code"], 21)
        self.assertIn("未確定", data["recording"])

    def test_cli_missing_before_ready_preserves_pytest_failure_and_blocks_retry(self):
        self.mode["pytest"] = "both"

        def missing(checks, name):
            entry = checks.data["children"][-1]
            entry.update(expected_interpreters=30, observed_interpreters=1, stopped_interpreters=1,
                         runtime_problem="before_ready", diagnostic="role=18 AssignProcessToJobObject winerror=5")

        self.hook = missing
        data = self.run_case(6)
        first = data["first_failure"]
        self.assertEqual((first["code"], first["stage"], first["exit_code"]), (4, "pytest", 21))
        folder = self.case.root / "runs" / data["id"]
        diag = data["stages"]["pytest"]["controller"]
        self.assertIn("winerror=5", (folder / diag).read_text())
        self.assertIn("role=18", (folder / "result.md").read_text(encoding="utf-8"))
        for name in STAGES[1:]:
            self.assertEqual(data["stages"][name]["state"], "未実施")
        self.assertIn(data["id"], self.run_case(6)["reason"])
        self.assertEqual(self.called, ["pytest"])

    def late_reconcile(self, checks, name):
        entry = checks.data["children"][-1]
        entry.update(runtime_timeout=True, runtime_timeout_phase="reconcile",
                     runtime_stop_seconds=5.0, runtime_stop_limit=5, runtime_problem="stop_after_ready",
                     runtime_jobs_empty=True, launcher_jobs_empty=True)
        entry["diagnostic"] = python_process.diagnosis(entry, "pytest", None)

    def test_reconcile_timeout_keeps_failure_and_blocks_retry(self):
        self.mode["pytest"] = "both"
        self.hook = self.late_reconcile
        data = self.run_case(6)
        first = data["first_failure"]
        self.assertEqual((first["stage"], first["code"], first["exit_code"]), ("pytest", 4, 21))
        self.assertEqual(data["stop"], "停止未完了")
        self.assertIn("整理・再実行を保留", data["next"])
        folder = self.case.root / "runs" / data["id"]
        for file in ("result.md", "logs/pytest.controller.log"):
            self.assertIn("runtime_timeout_phase", (folder / file).read_text(encoding="utf-8"))
        self.assertTrue((self.case.root / data["work"] / "repo").is_dir())
        for name in STAGES[1:]:
            self.assertEqual(data["stages"][name]["state"], "未実施")
        self.assertIn(data["id"], self.run_case(6)["reason"])
        self.assertEqual(self.called, ["pytest"])

    def test_reconcile_timeout_overrides_recording_failure(self):
        self.mode["pytest"] = "both"
        self.hook = self.late_reconcile
        with test_dependencies.fail_result_write():
            data = self.run_case(6)
        self.assertIn("未確定", data["recording"])
        self.assertEqual(data["first_failure"]["exit_code"], 21)
        self.assertEqual(self.called, ["pytest"])

    def test_reconcile_timeout_even_after_pytest_exit_zero(self):
        self.mode["pytest"] = "left"
        self.hook = self.late_reconcile
        data = self.run_case(6)
        self.assertEqual(data["stages"]["pytest"]["process_exit"], 0)
        self.assertEqual(data["stop"], "停止未完了")
        self.assertEqual(self.called, ["pytest"])

    def test_controller_log_failure_preserves_pytest_exit(self):
        self.mode["pytest"] = "fail"

        def conflict(checks, name):
            checks.data["children"][-1]["diagnostic"] = "role=1"
            (checks.logs / "pytest.controller.log").write_bytes(b"existing")

        self.hook = conflict
        data = self.run_case(7)
        self.assertEqual(data["first_failure"]["exit_code"], 21)
        self.assertEqual(data["first_failure"]["code"], 4)
        self.assertEqual(self.called, ["pytest"])

    def test_interrupt_and_unconfirmed_worker_keep_cause_and_block_retry(self):
        self.mode["Vitest"] = "interrupt_unconfirmed"
        data = self.run_case(6)
        first = data["first_failure"]
        self.assertEqual((first["code"], first["stage"], first["exit_code"]), (5, "Vitest", None))
        self.assertIn("Ctrl+C", first["reason"])
        self.assertEqual(data["stop"], "停止未完了")
        worker = next(c for c in data["children"] if c.get("command") == "Vitest")
        self.assertEqual(worker["job_active"], 0)
        self.assertTrue(worker["shutdown"]["timed_out"])
        report = self.case.root / "runs" / data["id"] / "result.md"
        self.assertIn("finish.wait", report.read_text(encoding="utf-8"))
        self.assertEqual(data["stages"]["pytest"]["state"], "完了")
        for name in ("lint", "build"):
            self.assertEqual(data["stages"][name]["state"], "未実施")
        self.assertIn(data["id"], self.run_case(6)["reason"])
        self.assertEqual(self.called, ["pytest", "Vitest"])

    def test_permanent_write_error_reports_initial_cause_and_stop(self):
        self.mode["Vitest"] = "fail"
        with test_dependencies.fail_result_write(persist=True):
            text = self.run_case(7, save=False)
        for word in ("Vitest", "21", "終了確認済み", "記録先", "未確定"):
            self.assertIn(word, text)

    def test_result_corrupt_after_replace(self):
        original = locations.write
        def corrupt(path, content):
            original(path, content)
            if path.name == "result.json" and resolution.SUCCESS in content:
                path.write_bytes(b"bad")
        with patch.object(locations, "write", corrupt):
            data = self.run_case(7)
        self.assertIn("未確定", data["recording"])

    def test_final_ledger_full(self):
        original = locations.write
        def full(path, content):
            if path.name == "ledger.json" and resolution.SUCCESS in content:
                raise OSError(28, "no space")
            original(path, content)
        with patch.object(locations, "write", full):
            data = self.run_case(7)
        self.assertNotIn(resolution.SUCCESS, data["decision"])

    def test_log_open_failure(self):
        original = Path.open
        def full(path, *args, **kwargs):
            if path.name == "Vitest.stderr":
                raise OSError(28, "full")
            return original(path, *args, **kwargs)
        with patch.object(Path, "open", full):
            data = self.run_case(7)
        self.assertEqual(self.called, ["pytest"])
        self.assertEqual(data["first_failure"]["stage"], "Vitest")

    def test_log_write_error(self):
        original = evidence.pump
        def full(reader, sink, failed, digest):
            if str(sink.name).endswith("Vitest.stdout"):
                sink = Mock(write=Mock(side_effect=OSError(28, "full")))
            original(reader, sink, failed, digest)
        with patch.object(evidence, "pump", full):
            data = self.run_case(7)
        self.assertEqual(self.called, ["pytest", "Vitest"])
        self.assertTrue(data["record_error"])

    def change(self, kind):
        def change(checks, name):
            if name != "pytest":
                return
            if kind in ("head", "base"):
                self.case.pr[kind]["sha"] = "a" * 40
            elif kind == "files":
                self.case.files[-1]["filename"] += ".other"
            elif kind == "user":
                self.enterContext(patch.object(reviews, "current_user", return_value="other"))
            elif kind == "revoke":
                test_dependencies.write(self.case.review, dict(self.case.record, revoked_at=reviews.utc_now()))
            elif kind == "protected":
                self.case.normal.rename(self.case.local / "moved")
                self.case.normal.mkdir()
            elif kind == "copy":
                (checks.repo / "tracked").write_bytes(b"altered")
            elif kind == "cache":
                (checks.front / "node_modules/ignored").touch()
            elif kind == "link":
                external = self.case.local / "external"
                external.touch()
                os.link(external, checks.front / "node_modules/link")
            elif kind == "prior_dist":
                (checks.front / "dist").mkdir()
        self.hook = change
        data = self.run_case(2 if kind not in ("protected", "link") else 3)
        self.assertEqual(self.called, ["pytest"])
        if kind in ("head", "base"):
            self.assertEqual(data["latest"], "旧版の結果")


def add_cases():
    for name in STAGES:
        modes = dict(launch=3, fail=4, timeout=4, interrupt=5, left=6, unreadable=8)
        if name in ("pytest", "Vitest"):
            modes.update(zero=8, skip=8)
        for mode, code in modes.items():
            setattr(Pipeline, f"test_{name}_{mode}",
                    lambda self, n=name, m=mode, c=code: self.fault(n, m, c))
    for kind in ("head", "base", "files", "user", "revoke", "protected", "copy", "cache", "link", "prior_dist"):
        setattr(Pipeline, f"test_changed_{kind}", lambda self, k=kind: self.change(k))


add_cases()


class RealProcesses(unittest.TestCase):
    """Offline, known controller scripts only. No dependency download or app tests."""

    def test_node_worker_interruption(self):
        self.run_node("interrupt")

    def test_node_normal_exit(self):
        self.run_node("normal")

    def test_node_worker_exits_first(self):
        self.run_node("worker_first")

    def run_node(self, mode):
        import shutil
        import tempfile
        import time
        import dependencies

        node, _ = dependencies.node_tools()
        cwd = Path(tempfile.mkdtemp(prefix="AT2c-node-")).resolve()
        entry = {"test": True}
        interruption = KeyboardInterrupt()
        # Publish the whole PID atomically. Keep both processes alive until sampled.
        worker = ("const fs=require('fs');fs.writeFileSync('ready',String(process.pid));"
                  "fs.renameSync('ready','worker');"
                  "setInterval(()=>{if(fs.existsSync('release'))process.exit(0)},25)")
        script = ("const child=require('child_process').spawn(process.execPath,['-e'," +
                  json.dumps(worker) + "]);process.stdin.resume();"
                  "child.on('exit',code=>{const fs=require('fs');fs.writeFileSync('status',String(code));"
                  "fs.renameSync('status','done')})")
        if mode == "normal":
            script = "process.exit(0)"

        def await_file(child, name):
            deadline = time.monotonic() + 15
            while not (cwd / name).is_file():
                self.assertIsNone(child.poll())
                self.assertLess(time.monotonic(), deadline, name)
                time.sleep(0.05)
            return (cwd / name).read_text()

        def exercise():
            with children.managed([node, "-e", script], cwd, children.environment(cwd, node),
                                  entry, lambda: None) as child:
                if mode != "normal":
                    pid = int(await_file(child, "worker"))
                    entry["worker_pid"] = pid
                    self.assertNotEqual(child.pid, pid)
                    if os.name == "nt":
                        child.sample_members()
                        self.assertIn(pid, [item["pid"] for item in entry["members"]
                                            if item["in_job"] and item["running_at_sample"]])
                    else:
                        self.assertEqual(os.getpgid(pid), child.pid)
                    self.assertIsNone(child.poll())
                    if mode == "interrupt":
                        raise interruption
                    (cwd / "release").touch()
                    self.assertEqual(await_file(child, "done"), "0")
                    self.assertIsNone(child.poll())
                child.stdin.close()
                self.assertEqual(child.wait(timeout=15), 0)

        try:
            if mode == "interrupt":
                with self.assertRaises(KeyboardInterrupt) as caught:
                    exercise()
                self.assertIs(caught.exception, interruption)
            else:
                exercise()
            self.assertTrue(entry["stopped"])
            if os.name == "nt":
                self.assertTrue(entry["in_job"])
                self.assertEqual(entry["job_active"], 0)
                self.assertTrue(entry["shutdown"]["stop_ok"] and entry["shutdown"]["finish_ok"])
                self.assertFalse(entry["shutdown"]["timed_out"] or entry["shutdown"]["errors"])
                self.assertIn(entry["pid"], [m["pid"] for m in entry["members"]])
                self.assertTrue(all(m["in_job"] and m["stopped"] for m in entry["members"]))
                self.assertTrue(all(m["same_pid"] and m["same_creation"] and m["signaled"]
                                    for m in entry["members"]))
        finally:
            try:
                print(f"\nNode {mode}", children.stop_diagnostic(entry), file=sys.stderr, flush=True)
            except (OSError, ValueError):
                pass
        # Preserve the isolated folder on any failure, especially unconfirmed shutdown.
        shutil.rmtree(cwd)

    def test_cli_json_is_not_mixed_with_controller_diagnostics(self):
        import tempfile
        import python_child
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp).resolve()
            script = folder / "cli.py"
            script.write_bytes(b'print("{}")')
            (folder / "1.go").touch()
            args = ["guard", str(folder), "1", "script", str(folder), str(script)]
            with patch.object(sys, "argv", args), patch.object(sys, "path", sys.path.copy()), \
                    patch.object(python_child, "check_interpreter"), \
                    patch.object(python_child, "check_runtime", side_effect=lambda *_: print("base", file=sys.stderr)), \
                    patch.object(python_child, "check_site", side_effect=lambda *a, **kw: print("site", file=sys.stderr)), \
                    redirect_stdout(io.StringIO()) as text:
                if os.name == "nt":
                    import windows_job
                    with patch.object(windows_job, "join_runtime", return_value=123), \
                            patch.dict(os.environ, AT_JOB="fixture"):
                        python_child.main(1)
                else:
                    python_child.main(1)
            self.assertEqual(text.getvalue(), "{}\n")
