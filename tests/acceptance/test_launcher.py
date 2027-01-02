"""Exercise the reported non-inheriting launcher against the actual controller."""
import ctypes
import runpy
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

import cli_demo
import python_child
import python_process


class Launcher(unittest.TestCase):
    def test_store_evidence_no_inheritance(self):
        # The same launcher PID and FILETIME as the incident, never used on the host.
        times = {53604: 134433210573530266, 51068: 134433210573530277}
        api = Mock()
        api.observe.side_effect = lambda pid: ctypes.c_void_p(pid)
        api.kernel.GetProcessId.side_effect = lambda h: h.value
        api.check.side_effect = lambda v, _: v
        api.created.side_effect = lambda h: times[h.value]
        api.exited.return_value = False
        api.HANDLE = ctypes.c_void_p
        root = Mock()
        root.handle = ctypes.c_void_p(10)
        def job(name):
            obj = Mock()
            obj.handle = ctypes.c_void_p(20 if name.endswith("L1") else 30)
            return obj
        api.Job.side_effect = job
        api.member.side_effect = lambda h, j: (h.value, j.value) in ((53604, 20), (51068, 30))
        with tempfile.TemporaryDirectory() as temp, ExitStack() as stack, patch.dict(sys.modules, windows_job=api):
            folder = Path(temp).resolve()
            entry = dict(interpreters=[{"pid": 55172, "role": 0}], job_handle=11)
            gate = python_process.ScriptGate(entry, folder, [root], "test-", stack, [], Mock(), Mock())
            (folder / "1.pending").touch()
            gate.poll(Mock())
            python_child.publish(folder / "1.launcher", dict(role=1, pid=53604, created_filetime=times[53604]))
            gate.poll(Mock())
            launch, = entry["cli_launchers"]
            self.assertFalse(launch["in_pytest_job"] or launch["in_launcher_job"])
            self.assertTrue(launch["verified"] and launch["in_job"])
            self.assertFalse((folder / "1.go").exists())
            python_child.publish(folder / "1", dict(role=1, pid=51068, created_filetime=times[51068]))
            gate.poll(Mock())
            self.assertTrue((folder / "1.go").exists())

    def setUp(self):
        self.api = Mock()
        self.failure = OSError(2, "private")
        self.failure.winerror = 2
        with patch.object(ctypes, "WinDLL", create=True, return_value=self.api):
            self.win = runpy.run_path(str(python_process.CHILD.with_name("windows_job.py")))
        # Keep real ctypes available to the NTFS ownership checks.
        class Boundary:
            def __getattr__(self, name):
                return getattr(ctypes, name)
        boundary = Boundary()
        boundary.WinError = Mock(return_value=self.failure)
        boundary.get_last_error = Mock(return_value=2)
        self.win["check"].__globals__["c"] = boundary

    def failed(self, opens, number, step):
        api = self.api
        api.OpenJobObjectW.side_effect = opens
        api.AssignProcessToJobObject.return_value = 0
        self.failure.winerror = number
        status = {"role": 1, "pid": 51068}
        join = self.win["join_runtime"]
        with patch.dict(join.__globals__, member=Mock(side_effect=[True, False])), self.assertRaises(OSError) as err:
            join("role-1", parent="role-0", status=status)
        self.assertTrue(status["had_job"])
        self.assertIn(step, status)
        self.assertNotIn("runtime_assigned_ns", status)
        self.assertEqual(err.exception.winerror, number)
        with tempfile.TemporaryDirectory() as d, ExitStack() as stack:
            folder = Path(d).resolve()
            entry = {}
            gate = python_process.ScriptGate(entry, folder, [], None, stack, [], Mock(), Mock())
            python_child.startup_error(folder, 1, "before_ready", err.exception, status)
            self.assertTrue(gate.error(1))
            return entry["startup_error"]

    def test_parent_query_open_missing(self):
        error = self.failed([0], 2, "parent_open_ns")
        self.assertEqual(error["open_target"], "pytest")
        self.assertNotIn("in_pytest_job", error)
        self.api.AssignProcessToJobObject.assert_not_called()

    def test_private_runtime_open_missing(self):
        error = self.failed([50, 0], 2, "runtime_open_ns")
        self.assertEqual(error["open_target"], "runtime")
        self.assertFalse(error["in_pytest_job"])
        self.api.AssignProcessToJobObject.assert_not_called()
        self.api.CloseHandle.assert_called_once()

    def test_assign_access_denied(self):
        error = self.failed([50, 51], 5, "runtime_assign_ns")
        self.assertEqual(error["api"], "AssignProcessToJobObject")
        self.assertEqual(self.api.CloseHandle.call_count, 2)

    def test_atomic_job_and_standard_handles(self):
        api = self.api
        seen = {}

        def create(exe, command, sa, ta, inherit, flags, env, cwd, startup, pi):
            seen.update(cwd=cwd, flags=flags, handles=[startup._obj.stdin, startup._obj.stdout, startup._obj.stderr])
            pi._obj.process, pi._obj.pid = 420, 53604
            self.assertTrue(inherit)
            self.assertIsNone(env)
            return 1

        api.CreateProcessW.side_effect = create
        api.InitializeProcThreadAttributeList.side_effect = lambda *a: setattr(a[-1]._obj, "value", 128) or 1
        pi = self.win["create_suspended"](ctypes.c_void_p(90), "python.exe", "python.exe cli.py", "作業 先",
                                           [31, 32, 33], [31, 32, 33])
        self.assertEqual(pi.pid, 53604)
        self.assertEqual(seen, dict(cwd="作業 先", flags=0x80004, handles=[31, 32, 33]))
        self.assertEqual([(c.args[2].value, list(c.args[3])) for c in api.UpdateProcThreadAttribute.call_args_list],
                         [(0x20002, [31, 32, 33]), (0x2000D, [90])])
        api.DeleteProcThreadAttributeList.assert_called_once()

    def test_job_list_failure_never_falls_back(self):
        api = self.api
        api.InitializeProcThreadAttributeList.side_effect = lambda *a: setattr(a[-1]._obj, "value", 128) or 1
        api.UpdateProcThreadAttribute.side_effect = [1, 0]
        with self.assertRaises(OSError):
            self.win["create_suspended"](ctypes.c_void_p(90), "python.exe", "cmd", None, [1, 2, 3], [1, 2, 3])
        api.CreateProcessW.assert_not_called()
        api.DeleteProcThreadAttributeList.assert_called_once()
