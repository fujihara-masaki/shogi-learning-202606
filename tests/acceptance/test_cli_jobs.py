"""CLI startup protocol, Windows job boundary and offline real interpreters."""
import ctypes
import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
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
        self.win.Job.return_value.handle.value = 101
        self.win.Job.return_value.active.return_value = 0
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
        self.win.Job.assert_called_once_with("prefix-1")
        self.assertTrue((self.folder / "1.start").is_file())
        self.assertFalse((self.folder / "1.go").exists())

    def ready(self):
        self.request()
        python_child.publish(self.folder / "1.launcher", dict(role=1, pid=101, created_filetime=151))
        python_child.publish(self.folder / "1", dict(role=1, pid=102, created_filetime=152))
        self.gate.poll(self.child)

    def finish(self):
        self.win.exited.return_value = True
        controller.finish_python(self.entry, self.jobs, self.handles, 1, self.gate)

    def test_role_uses_fresh_job_and_stops_both_handles(self):
        self.ready()
        self.assertTrue((self.folder / "1.go").is_file())
        self.assertEqual(self.entry["cli_launchers"][0]["job_handle"], 100)
        self.assertEqual(self.entry["interpreters"][1]["job_handle"], 101)
        self.assertEqual(self.gate.before_release.call_count, 2)
        self.finish()
        self.assertTrue(self.entry["stopped"])
        self.assertTrue(self.entry["cli_launchers"][0]["stopped"])
        self.assertEqual(self.entry["stopped_interpreters"], 2)
        self.stack.close()
        self.win.Job.return_value.close.assert_called_once()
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
        self.win.member.side_effect = [True, False, False, True]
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
        self.win.Job.return_value.close.side_effect = OSError("sensitive")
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
        self.assertEqual(status, dict(had_job=True, in_pytest_job=False))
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
