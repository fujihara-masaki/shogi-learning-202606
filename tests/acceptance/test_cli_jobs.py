"""CLI startup protocol, Windows job boundary and offline real interpreters."""
import ctypes
import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from contextlib import ExitStack, nullcontext, redirect_stderr, redirect_stdout
from pathlib import Path, PureWindowsPath
from unittest.mock import Mock, patch

import cli_demo
import children
import python_child
import python_process as controller
import test_dependencies
import windows_suite
from copy_check import Failure


class CliJobs(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.folder = Path(self.temp).resolve()
        self.entry = dict(interpreters=[dict(role=0, pid=100, verified=True, authorized=True)],
                          job_handle=99, launcher_stopped=True, stopped=True, exit_code=0)
        (self.folder / "0.go").touch()
        self.stack = self.enterContext(ExitStack())
        self.win = Mock()
        self.runtime, self.launcher = Mock(), Mock()
        for job, value in ((self.runtime, 101), (self.launcher, 102)):
            job.handle.value = value
            job.active.return_value = 0
        self.win.Job.side_effect = [self.runtime, self.launcher]
        self.win.observe.side_effect = lambda pid: ctypes.c_void_p(pid)
        self.win.member.return_value = True
        self.win.created.side_effect = lambda handle: handle.value + 50
        self.win.exited.return_value = False
        self.win.check.side_effect = lambda value, api: value
        self.win.kernel.GetProcessId.side_effect = lambda handle: handle.value
        self.enterContext(patch.dict(sys.modules, windows_job=self.win))
        self.root = Mock()
        self.root.handle.value = 100
        self.root.active.return_value = 0
        self.entry["interpreters"][0]["created_filetime"] = 150
        self.handles = [ctypes.c_void_p(100)]
        self.jobs = [self.root]
        self.gate = controller.ScriptGate(self.entry, self.folder, self.jobs, "prefix-", self.stack,
                                          self.handles, Mock(), Mock())
        self.child = Mock()
        self.child.poll.return_value = None

    def request(self):
        (self.folder / "1.pending").touch()
        self.gate.poll(self.child)
        self.assertEqual([c.args[0] for c in self.win.Job.call_args_list], ["prefix-1", "prefix-L1"])
        self.assertTrue((self.folder / "1.start").is_file())
        self.assertFalse((self.folder / "1.go").exists())

    def ready(self):
        self.request()
        python_child.publish(self.folder / "1.launcher", dict(role=1, pid=101, created_filetime=151))
        python_child.publish(self.folder / "1", dict(role=1, pid=102, created_filetime=152))
        self.gate.poll(self.child)

    def finish(self):
        self.win.exited.return_value = True
        if len(self.entry["interpreters"]) == 1:
            self.enterContext(patch.object(controller.children, "STOP_SECONDS", 0.01))
        controller.finish_python(self.entry, self.jobs, self.handles, 1, self.gate)

    def check_pending_deadline(self, seconds, expected, *, error=False):
        self.ready()
        clock = [1000.0]
        glob = Path.glob

        def delayed(path, pattern, *args, **kwargs):
            if path == self.folder and pattern == "*.pending":
                clock[0] += seconds
                if error:
                    raise OSError("scan failed")
            return glob(path, pattern, *args, **kwargs)

        with patch.object(controller.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(Path, "glob", delayed):
            if error:
                with self.assertRaisesRegex(OSError, "scan failed"):
                    self.finish()
            else:
                self.finish()
        self.assertTrue(self.entry["runtime_jobs_empty"])
        self.assertTrue(self.entry["launcher_jobs_empty"])
        self.assertEqual(self.entry["stopped"], expected)
        self.assertEqual(bool(self.entry.get("runtime_timeout")), seconds > 5)
        self.assertEqual(self.entry["runtime_stop_seconds"], round(seconds, 3))
        if seconds > 5:
            self.assertEqual(self.entry["runtime_timeout_phase"], "reconcile")
            self.assertIn("runtime_timeout_phase=reconcile", controller.diagnosis(self.entry, "pytest", None))

    def test_pending_scan_within_stop_budget(self):
        self.check_pending_deadline(4.9, True)

    def test_pending_scan_at_stop_budget(self):
        self.check_pending_deadline(5, True)

    def test_pending_scan_over_stop_budget(self):
        self.check_pending_deadline(5.1, False)

    def test_pending_scan_rounds_to_five_but_is_late(self):
        self.check_pending_deadline(5.0001, False)

    def test_pending_scan_exception_after_deadline_preserves_primary(self):
        self.entry["primary_control_failure"] = {"phase": "verify", "role": 1}
        self.check_pending_deadline(5.1, False, error=True)
        self.assertEqual(self.entry["primary_control_failure"], {"phase": "verify", "role": 1})

    def test_pending_scan_exception_within_budget_is_not_timeout(self):
        self.check_pending_deadline(4.9, False, error=True)
        self.assertNotIn("runtime_timeout_phase", self.entry)

    def test_missing_notification_and_deadline_are_both_recorded(self):
        self.request()
        clock = [1.0]

        def delay(seconds):
            clock[0] += seconds + 0.01

        with patch.object(controller.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(controller.time, "sleep", side_effect=delay):
            self.finish()
        self.assertEqual(self.entry["runtime_problem"], "before_ready")
        self.assertEqual(self.entry["missing_notification"]["reason"], "no_error_at_deadline")
        self.assertTrue(self.entry["runtime_timeout"])
        self.assertFalse(self.entry["stopped"])

    def test_late_reconcile_does_not_replace_handle_timeout(self):
        self.ready()
        self.win.exited.side_effect = lambda handle, ms: handle.value != 101
        clock = [1000.0]
        reconcile = self.gate.reconcile

        def late(deadline):
            clock[0] = deadline + 0.1
            return reconcile(deadline)

        with patch.object(controller.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(self.gate, "reconcile", late):
            self.finish()
        self.assertFalse(self.entry["stopped"])
        self.assertEqual(self.entry["runtime_timeout_phase"], "handles")

    def test_j_rejects_reconcile_timeout_and_keeps_controller(self):
        self.check_pending_deadline(5.0001, False)
        case = test_dependencies.ActualPython()
        case.folder, case.python, case.env, case.audit = self.folder, self.folder / "python", {}, None

        def launch(*args, **kwargs):
            case.pytest_entry.update(self.entry)
            return nullcontext()

        with patch.object(controller, "managed", side_effect=launch), \
                patch.object(cli_demo.common.Tests, "wait"), self.assertRaises(AssertionError):
            try:
                cli_demo.check_cli(case)
            finally:
                cli_demo.record(case, sys.exception())
        saved = json.loads((self.folder / "controller.json").read_bytes())
        self.assertFalse(saved["stopped"])
        self.assertEqual(saved["runtime_timeout_phase"], "reconcile")
        self.assertEqual(saved["runtime_stop_seconds"], 5.0)

    def test_role_uses_fresh_job_and_stops_both_handles(self):
        self.ready()
        self.assertTrue((self.folder / "1.go").is_file())
        self.assertEqual(self.entry["cli_launchers"][0]["job_handle"], 102)
        self.assertEqual(self.entry["interpreters"][1]["job_handle"], 101)
        self.assertEqual(self.gate.before_release.call_count, 3)
        self.finish()
        self.assertTrue(self.entry["stopped"])
        self.assertTrue(self.entry["cli_launchers"][0]["stopped"])
        self.assertEqual(self.entry["stopped_interpreters"], 2)
        self.stack.close()
        self.runtime.close.assert_called_once()
        self.assertEqual(self.win.kernel.CloseHandle.call_count, 2)

    def test_failed_assign_before_ready_has_private_api_evidence(self):
        self.request()
        error = OSError(13, "sensitive")
        error.winerror, error.api = 5, "AssignProcessToJobObject"
        argv = ["entry", str(self.folder), "1", "script"]
        with patch.object(sys, "argv", argv), patch.object(python_child, "main", side_effect=error), \
                redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO()) as out, \
                self.assertRaises(SystemExit) as caught:
            python_child.run()
        self.assertEqual(caught.exception.code, 125)
        self.assertEqual(err.getvalue() + out.getvalue(), "")
        with self.assertRaises(Failure):
            self.gate.poll(self.child)
        self.finish()
        self.assertTrue(self.entry["runtime_jobs_empty"])
        self.assertFalse(self.entry["stopped"])
        self.assertEqual(self.entry["runtime_problem"], "before_ready")
        self.assertEqual(self.entry["startup_error"]["winerror"], 5)
        self.assertEqual(self.entry["startup_error"]["role"], 1)
        self.assertFalse((self.folder / "1.go").exists())
        text = controller.diagnosis(self.entry, "pytest", None)
        self.assertIn("AssignProcessToJobObject", text)
        self.assertIn("expected_interpreters=2", text)
        self.assertIn("released_interpreters=1", text)
        self.assertNotIn("sensitive", text)

    def test_launch_failure_without_ready_blocks_next(self):
        self.request()
        python_child.startup_error(self.folder, 1, "launch", FileNotFoundError(), {})
        with self.assertRaises(Failure):
            self.gate.poll(self.child)
        self.finish()
        self.assertFalse(self.entry["stopped"])
        self.assertEqual(self.entry["startup_error"]["phase"], "launch")

    def test_unreported_pending_at_parent_exit(self):
        (self.folder / "1.pending").touch()
        self.finish()
        self.assertFalse(self.entry["stopped"])
        self.assertEqual(self.entry["expected_interpreters"], 2)
        self.assertEqual(self.entry["stopped_interpreters"], 1)

    def test_notification_timeout(self):
        self.request()
        self.gate.deadline = 0
        with self.assertRaisesRegex(Failure, "時間切れ"):
            self.gate.poll(self.child)
        self.finish()
        self.assertFalse(self.entry["stopped"])
        self.assertFalse((self.folder / "1.go").exists())

    def test_wrong_launcher_job_no_release(self):
        self.win.member.return_value = False
        with self.assertRaises(Failure):
            self.ready()
        self.finish()
        self.assertFalse(self.entry["stopped"])
        self.assertFalse((self.folder / "1.go").exists())

    def test_mismatched_runtime_job_no_release(self):
        self.win.member.side_effect = [True, False, False, False, True]
        with self.assertRaises(Failure):
            self.ready()
        self.finish()
        self.assertFalse(self.entry["stopped"])
        self.assertFalse((self.folder / "1.go").exists())

    def test_creation_time_changes_at_stop(self):
        self.ready()
        self.win.created.side_effect = lambda handle: 151 if handle.value == 102 else handle.value + 50
        self.finish()
        self.assertFalse(self.entry["stopped"])
        self.assertEqual(self.entry["runtime_problem"], "stop_after_ready")

    def test_job_empty_missing_launcher_signal(self):
        self.ready()
        self.win.exited.side_effect = lambda handle, ms: handle.value != 101
        self.finish()
        self.assertFalse(self.entry["stopped"])
        self.assertTrue(self.entry["runtime_jobs_empty"])
        self.assertFalse(self.entry["cli_launchers"][0]["stopped"])

    def test_query_failure_after_release(self):
        self.ready()
        error = OSError("secret")
        error.api = "QueryInformationJobObject"
        self.jobs[1].active.side_effect = error
        self.finish()
        self.assertFalse(self.entry["stopped"])
        self.assertIsNone(self.entry["runtime_jobs"][1]["active"])
        self.assertIn(error.api, self.entry["stop_error"])

    def test_job_close_failure_is_not_silent(self):
        self.ready()
        self.finish()
        self.runtime.close.side_effect = OSError("sensitive")
        self.stack.close()
        self.assertFalse(self.entry["stopped"])
        self.assertNotIn("sensitive", self.entry["stop_error"])

    def test_missing_pending_cannot_reduce_expected(self):
        self.ready()
        (self.folder / "1.pending").unlink()
        self.finish()
        self.assertFalse(self.entry["stopped"])
        self.assertEqual(self.entry["expected_interpreters"], 2)

    def test_untrusted_error_text_rejected(self):
        self.request()
        python_child.publish(self.folder / "1.error", {"role": 1, "api": "secret"})
        with self.assertRaises(Failure):
            self.gate.poll(self.child)
        self.assertNotIn("secret", json.dumps(self.entry))


    def test_failed_verification_still_waits_on_pinned_launcher(self):
        self.win.member.return_value = False
        with self.assertRaises(Failure):
            self.ready()
        self.finish()
        launcher, = self.entry["cli_launchers"]
        self.assertTrue(launcher["same_creation"] and launcher["same_pid"] and launcher["signaled"])
        self.assertFalse(launcher["stopped"] or self.entry["stopped"])
        self.win.resume.assert_not_called()
        self.assertFalse((self.folder / "1.go").exists())

    def test_pin_runtime_even_when_membership_query_raises(self):
        self.win.member.side_effect = [True, False, False, OSError()]
        with self.assertRaises(Failure):
            self.ready()
        self.finish()
        self.assertTrue(self.entry["interpreters"][1]["signaled"])
        self.assertFalse(self.entry["stopped"])
        self.assertFalse((self.folder / "1.go").exists())

    def test_interrupt_after_create_never_resumes(self):
        self.request()
        python_child.publish(self.folder / "1.launcher", dict(role=1, pid=101, created_filetime=151))
        self.gate.closing()
        self.launcher.active.side_effect = [1, 0]
        self.finish()
        self.launcher.terminate.assert_called_once()
        self.win.resume.assert_not_called()
        self.assertEqual(self.entry["stopped_launchers"], 1)
        self.assertFalse(self.entry["stopped"])

    def test_revoke_before_resume(self):
        self.gate.before_release.side_effect = [None, Failure("revoked", 2)]
        with self.assertRaisesRegex(Failure, "revoked"):
            self.ready()
        self.win.resume.assert_not_called()
        self.assertFalse((self.folder / "1.go").exists())

    def test_revoke_after_ready_no_go(self):
        self.gate.before_release.side_effect = [None, None, Failure("revoked", 2)]
        with self.assertRaisesRegex(Failure, "revoked"):
            self.ready()
        self.finish()
        self.assertEqual(self.entry["released_interpreters"], 1)
        self.assertFalse(self.entry["stopped"])
        self.assertFalse((self.folder / "1.go").exists())

    def test_pid_change_after_release(self):
        self.ready()
        self.win.kernel.GetProcessId.side_effect = lambda h: 999 if h.value == 101 else h.value
        self.finish()
        self.assertFalse(self.entry["cli_launchers"][0]["same_pid"])
        self.assertFalse(self.entry["stopped"])

    def test_late_open_failure_before_close_does_not_replace_first(self):
        self.request()
        self.entry["primary_control_failure"] = {"phase": "verify_launcher", "role": 1}
        error = dict(pid=51068, role=1, had_job=True, phase="before_ready", api="OpenJobObjectW",
                     winerror=2, errno=2, parent_open_ns=10, error_ns=11)
        clock = [0]

        def publish_late(seconds):
            self.launcher.close.assert_not_called()
            self.runtime.close.assert_not_called()
            clock[0] += seconds
            python_child.publish(self.folder / "1.error", error)

        with patch.object(controller.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(controller.time, "sleep", side_effect=publish_late):
            self.finish()
        self.stack.close()
        self.assertEqual(self.entry["startup_error"], dict(error, open_target="pytest"))
        self.assertEqual(self.entry["primary_control_failure"]["phase"], "verify_launcher")
        self.assertFalse(self.entry["stopped"])
        steps = [e["step"] for e in self.entry["timeline"]]
        self.assertLess(steps.index("error_collected"), steps.index("launcher_closed"))

    def test_error_after_deadline_is_not_a_success(self):
        self.request()
        self.finish()
        self.stack.close()
        python_child.publish(self.folder / "1.error", dict(role=1, api="OpenJobObjectW", winerror=2))
        self.assertFalse(self.entry["stopped"])
        self.assertEqual(self.entry["missing_notification"]["reason"], "no_error_at_deadline")
        self.assertNotIn("startup_error", self.entry)

    def test_launcher_job_residual_blocks_even_if_runtime_empty(self):
        self.ready()
        self.launcher.active.return_value = 1
        with patch.object(controller.children, "STOP_SECONDS", 0.01):
            self.finish()
        self.assertTrue(self.entry["runtime_jobs_empty"])
        self.assertFalse(self.entry["launcher_jobs_empty"] or self.entry["stopped"])
        self.assertTrue(self.entry["runtime_timeout"])
        self.assertEqual(self.entry["runtime_timeout_phase"], "jobs")

    def test_verified_launcher_before_resume_and_child_open(self):
        self.win.member.side_effect = [True, False, False, True, False, False]

        def resume(proc):
            self.assertTrue(self.entry["cli_launchers"][0]["verified"])
            self.assertEqual(proc.pid, 101)
            self.assertFalse((self.folder / "1.go").exists())
            self.runtime.close.assert_not_called()
            self.launcher.close.assert_not_called()

        self.win.resume.side_effect = resume
        self.ready()
        self.finish()
        self.assertTrue(self.entry["stopped"])
        self.assertFalse(self.entry["cli_launchers"][0]["in_pytest_job"])
        self.win.resume.assert_called_once()
        self.assertEqual(self.entry["resumed_launchers"], 1)


class WindowsBoundary(unittest.TestCase):
    def test_cli_does_not_reassign_nonempty_pytest_job(self):
        # Store-like runtime already in an unrelated job. The old assignment
        # to an occupied pytest job would receive ERROR_ACCESS_DENIED.
        def assign(name, **kwargs):
            if name == "fixture-0":
                raise PermissionError(13, "AssignProcessToJobObject WinError 5")
            self.assertEqual(name, "fixture-18")
            return 777

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp).resolve()
            (folder / "18.go").touch()
            script = folder / "cli.py"
            script.write_text("pass", encoding="ascii")
            argv = ["entry", str(folder), "18", "script", str(folder), str(script)]
            win = Mock()
            win.join_runtime.side_effect = assign
            with patch.object(sys, "argv", argv), patch.object(sys, "path", sys.path.copy()), \
                    patch.object(python_child, "check_interpreter"), patch.object(python_child, "check_site"), \
                    patch.object(python_child, "check_runtime"), patch.dict(sys.modules, windows_job=win), \
                    patch.object(python_child, "os", Mock(name="nt", environ={"AT_JOB": "fixture-"})) as system:
                system.name = "nt"
                system.getpid.return_value = 18
                python_child.main(18)
            self.assertEqual(json.loads((folder / "18").read_text())["created_filetime"], 777)

    def test_nested_job_query_then_assign_empty_role(self):
        api = Mock()
        api.OpenJobObjectW.side_effect = [100, 101]
        with patch.object(ctypes, "WinDLL", create=True, return_value=api):
            win = runpy.run_path(str(controller.CHILD.with_name("windows_job.py")))
        join = win["join_runtime"]
        status = {}
        with patch.dict(join.__globals__, member=Mock(side_effect=[True, False]), created=Mock(return_value=555)):
            self.assertEqual(join("p-1", parent="p-0", status=status), 555)
        self.assertTrue(status["had_job"])
        self.assertFalse(status["in_pytest_job"])
        self.assertLessEqual(status["parent_query_ns"], status["runtime_open_ns"])
        self.assertLessEqual(status["runtime_open_ns"], status["runtime_assigned_ns"])
        self.assertEqual([c.args for c in api.OpenJobObjectW.call_args_list], [(4, False, "p-0"), (1, False, "p-1")])
        self.assertEqual(api.AssignProcessToJobObject.call_args.args[0].value, 101)
        self.assertEqual(api.CloseHandle.call_count, 2)

    def test_no_systemdrive_expands_to_relative_path(self):
        import ntpath
        with patch.object(os, 'environ', {}):
            legacy = ntpath.expandvars(r"%SystemDrive%\ProgramData\Microsoft\Windows\Caches")
        self.assertFalse(ntpath.isabs(legacy))
        with patch.dict(os.environ, SystemDrive="malformed"):
            env = children.windows_environment(PureWindowsPath("D:/Windows"), "E:/private")
        self.assertEqual(env["SystemDrive"], "D:")
        for key in ("ProgramData", "ALLUSERSPROFILE", "LOCALAPPDATA", "APPDATA", "USERPROFILE"):
            self.assertEqual(env[key], "E:/private")
        with patch.dict(os.environ, env):
            self.assertTrue(ntpath.isabs(ntpath.expandvars(legacy)))

    def test_suite_stops_at_cache_creator(self):
        calls = []
        suite = unittest.TestSuite(unittest.FunctionTestCase(lambda: calls.append(1)) for _ in range(2))
        runner = unittest.TextTestRunner(stream=io.StringIO(), resultclass=windows_suite.CopyResult)
        with patch.object(os.path, "lexists", return_value=True):
            result = runner.run(suite)
        self.assertEqual(calls, [1])
        self.assertEqual(len(result.failures), 1)
        self.assertTrue(result.shouldStop)

    def test_relative_systemroot_rejected(self):
        with self.assertRaises(ValueError):
            children.windows_environment(PureWindowsPath("Windows"), "E:/private")

    def test_detect_cache_without_deleting_it(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            target = root / "%SystemDrive%/ProgramData/Microsoft/Windows/Caches"
            target.mkdir(parents=True)
            (target / "dummy.db").touch()
            with self.assertRaises(AssertionError):
                cli_demo.check_cache(root)
            self.assertTrue((target / "dummy.db").exists())


class OfflineCli(unittest.TestCase):
    def run_cli(self, interrupt):
        case = test_dependencies.ActualPython()
        case.setUp()
        case.venv_command("seed")
        cli_demo.check_cli(case, offline=True, interrupt=interrupt)
        case.tmp.cleanup()

    def test_multiple_real_cli_processes(self):
        self.run_cli(False)

    def test_real_cli_interrupted(self):
        self.run_cli(True)
