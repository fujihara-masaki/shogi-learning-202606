"""Run the real Windows supervision code with a deterministic clock and Win32 boundary."""
import ctypes
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts/acceptance"
sys.path.insert(0, str(SCRIPTS))
import children


class LauncherHandle(int):
    pass


class JobStop(unittest.TestCase):
    def setUp(self):
        self.now = 10.0
        self.requested = False
        self.resumed = False
        self.active = 0
        self.pending_ms = {22: 25}
        self.waits = []
        self.pids = [11, 22]
        self.closed = []
        self.entry = {"test": True}
        self.api = Mock()
        self.api.CreateJobObjectW.return_value = 99
        self.api.OpenProcess.side_effect = lambda access, inherit, pid: pid
        self.api.GetProcessId.side_effect = lambda handle: handle.value
        self.api.IsProcessInJob.side_effect = self.membership
        self.api.GetProcessTimes.side_effect = self.times
        self.api.QueryInformationJobObject.side_effect = self.query
        self.api.TerminateJobObject.side_effect = self.terminate
        self.api.WaitForSingleObject.side_effect = self.wait
        self.api.CloseHandle.side_effect = lambda handle: self.closed.append(handle.value) or 1
        error = OSError("private path / secret")
        error.winerror = 5
        self.enterContext(patch.object(ctypes, "WinDLL", create=True, return_value=self.api))
        self.enterContext(patch.object(ctypes, "get_last_error", create=True, return_value=5))
        self.enterContext(patch.object(ctypes, "WinError", create=True, return_value=error))
        spec = importlib.util.spec_from_file_location("windows_job", SCRIPTS / "windows_job.py")
        win = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(win)
        self.enterContext(patch.dict(sys.modules, windows_job=win))
        self.enterContext(patch.object(win, "resume", side_effect=self.resume))
        self.enterContext(patch.object(children, "os", SimpleNamespace(name="nt", getpid=lambda: 7)))
        self.enterContext(patch.object(children.time, "monotonic", lambda: self.now))
        self.enterContext(patch.object(children.time, "sleep", self.advance))
        self.child = Mock(pid=11, returncode=1)
        self.child._handle = LauncherHandle(111)
        self.child._handle.Close = Mock()
        self.enterContext(patch.object(subprocess, "Popen", return_value=self.child))

    def resume(self, child):
        self.resumed = True

    def advance(self, seconds):
        self.now += seconds

    def membership(self, handle, job, result):
        result._obj.value = 1
        return 1

    def times(self, handle, output, *_):
        ctypes.cast(output, ctypes.POINTER(ctypes.c_uint64))[0] = 1000 + handle.value % 100
        return 1

    def query(self, job, kind, output, *_):
        if kind == 3:
            listing = output._obj
            visible = self.pids if self.resumed else self.pids[:1]
            listing.assigned = listing.count = len(visible)
            listing.pids[:len(visible)] = visible
        else:
            output[9] = len(self.pids)
            output[10] = self.active if self.requested else len(self.pids)
        return 1

    def terminate(self, job, code):
        self.requested = True
        return 1

    def wait(self, handle, ms):
        if not self.requested:
            return 258
        pid = handle.value
        self.waits.append((pid, ms))
        pending = self.pending_ms.get(pid, 0)
        self.advance(min(ms, pending) / 1000)
        return 0 if pending <= ms else 258

    def interrupt(self):
        with self.assertRaises(KeyboardInterrupt):
            with children.managed(["private"], None, {}, self.entry, lambda: None) as child:
                child.sample_members()
                raise KeyboardInterrupt
        self.assertCountEqual(self.closed, [*self.pids, 99])
        self.child.stdin.close.assert_called_once()
        self.child.stdout.close.assert_called_once()
        return self.entry

    def test_job_empty_before_worker_signals(self):
        entry = self.interrupt()
        self.assertEqual(entry["job_active"], 0)
        self.assertTrue(entry["stopped"], self.waits)
        self.child._handle.Close.assert_called_once()
        self.assertTrue(all(m["stopped"] for m in entry["members"]))
        worker = entry["members"][1]
        self.assertFalse(worker["signaled_at_check"])
        self.assertTrue(worker["signaled"])
        self.assertEqual(worker["wait_seconds"], 0.025)
        self.assertTrue(entry["shutdown"]["finish_ok"])

    def test_request_parent_and_workers_share_one_deadline(self):
        self.pids.append(33)
        self.pids.append(44)
        self.pending_ms = {22: 2000, 33: 9000, 44: 9000}

        def terminate(job, code):
            self.advance(1)
            return self.terminate(job, code)

        self.api.TerminateJobObject.side_effect = terminate
        self.child.wait.side_effect = lambda timeout: self.advance(1)
        entry = self.interrupt()
        self.child.wait.assert_called_once_with(timeout=4)
        self.assertFalse(entry["stopped"])
        self.assertEqual(entry["stop_seconds"], 5)
        self.assertEqual([(pid, ms) for pid, ms in self.waits if ms], [(22, 3000), (33, 1000)])
        self.assertTrue(entry["shutdown"]["timed_out"])
        self.assertEqual([m["stopped"] for m in entry["members"]], [True, True, False, False])

    def test_active_job_times_out_even_if_pins_signaled(self):
        self.active = 1
        self.pending_ms.clear()
        entry = self.interrupt()
        self.assertFalse(entry["stopped"])
        self.assertEqual(entry["job_active"], 1)
        self.assertTrue(all(m["signaled"] for m in entry["members"]))
        self.assertEqual(entry["stop_seconds"], 5)
        self.assertFalse(entry["shutdown"]["stop_ok"])
        self.assertTrue(entry["shutdown"]["timed_out"])

    def test_late_signal_does_not_confirm_stop(self):
        def late(handle, ms):
            if ms:
                self.advance(6)
                return 0
            return self.wait(handle, ms)
        self.api.WaitForSingleObject.side_effect = late
        entry = self.interrupt()
        self.assertTrue(entry["members"][1]["signaled"])
        self.assertFalse(entry["stopped"])
        self.assertTrue(entry["shutdown"]["timed_out"])

    def test_changed_creation_time(self):
        def changed(handle, output, *args):
            if self.requested and handle.value == 22:
                return self.times(SimpleNamespace(value=23), output, *args)
            return self.times(handle, output, *args)
        self.api.GetProcessTimes.side_effect = changed
        entry = self.interrupt()
        self.assertFalse(entry["stopped"])
        self.assertFalse(entry["members"][1]["same_creation"])
        self.assertNotIn(22, [pid for pid, ms in self.waits])
        self.assertFalse(entry["shutdown"]["timed_out"])

    def test_unowned_worker_never_waited_or_terminated_by_pid(self):
        def foreign(handle, job, result):
            result._obj.value = int(handle.value != 22)
            return 1
        self.api.IsProcessInJob.side_effect = foreign
        with self.assertRaises(OSError):
            with children.managed([], None, {}, self.entry, lambda: None) as child:
                child.sample_members()
        self.assertFalse(self.entry["stopped"])
        self.assertFalse(self.entry["members"][1]["in_job"])
        self.assertNotIn(22, [pid for pid, ms in self.waits])
        self.api.TerminateProcess.assert_not_called()
        self.assertCountEqual(self.closed, [11, 22, 99])

    def test_sample_failure_preserves_error_and_releases_pins(self):
        self.api.OpenProcess.side_effect = lambda access, inherit, pid: pid if pid == 11 else 0
        with self.assertRaises(OSError):
            with children.managed([], None, {}, self.entry, lambda: None) as child:
                child.sample_members()
        self.assertFalse(self.entry["stopped"])
        self.assertEqual(self.entry["shutdown"]["errors"][0]["api"], "OpenProcess")
        self.assertCountEqual(self.closed, [11, 99])

    def test_parent_timeout_is_sticky_even_after_job_drains(self):
        self.child.wait.side_effect = subprocess.TimeoutExpired("private", 5)
        entry = self.interrupt()
        info = entry["shutdown"]
        self.assertEqual(entry["job_active"], 0)
        self.assertTrue(info["finish_ok"])
        self.assertTrue(info["timed_out"])
        self.assertFalse(info["stop_ok"])
        self.assertFalse(entry["stopped"])

    def test_terminate_error_and_later_zero_do_not_hide_each_other(self):
        def denied(job, code):
            self.requested = True
            return 0
        self.api.TerminateJobObject.side_effect = denied
        entry = self.interrupt()
        self.assertFalse(entry["stopped"])
        self.assertEqual(entry["job_active"], 0)
        self.assertTrue(entry["shutdown"]["finish_ok"])
        error = entry["shutdown"]["errors"][0]
        self.assertEqual((error["phase"], error["api"], error["winerror"]),
                         ("stop.request", "TerminateJobObject", 5))

    def test_wait_error_on_one_handle_continues_other_observations(self):
        def failed(handle, ms):
            return -1 if self.requested and handle.value == 11 else self.wait(handle, ms)
        self.api.WaitForSingleObject.side_effect = failed
        entry = self.interrupt()
        self.assertFalse(entry["stopped"])
        self.assertTrue(entry["members"][1]["stopped"])
        entry.update(cwd="private", command="secret")
        text = children.stop_diagnostic(entry)
        self.assertNotIn("private", text)
        self.assertNotIn("secret", text)
        data = json.loads(text.removeprefix("AT2c stop "))
        self.assertEqual(data["shutdown"]["errors"][0]["api"], "WaitForSingleObject")
        self.assertIsNone(data["members"][0]["signaled"])
        self.assertFalse(data["shutdown"]["timed_out"])

    def test_accounting_failure_is_unknown_not_zero(self):
        def unavailable(job, kind, output, *args):
            return 0 if kind == 1 else self.query(job, kind, output, *args)
        self.api.QueryInformationJobObject.side_effect = unavailable
        entry = self.interrupt()
        self.assertFalse(entry["stopped"])
        self.assertTrue(self.requested)
        self.assertFalse(entry["shutdown"]["stop_ok"])
        self.assertFalse(entry["shutdown"]["finish_ok"])
        self.assertIn('"job_active": null', children.stop_diagnostic(entry))
        self.assertTrue(all(m["stopped"] for m in entry["members"]))

    def test_close_error_does_not_mask_interrupt_or_leak_other_pins(self):
        def close(handle):
            self.closed.append(handle.value)
            return handle.value != 11
        self.api.CloseHandle.side_effect = close
        entry = self.interrupt()
        self.assertFalse(entry["stopped"])
        self.assertEqual(entry["shutdown"]["errors"][0]["api"], "CloseHandle")

    def test_normal_job_needs_no_termination_and_closes_all_handles(self):
        self.pending_ms.clear()
        self.child.returncode = 0
        with children.managed([], None, {}, self.entry, lambda: None) as child:
            child.sample_members()
            self.requested = True  # model natural exit before stop()
        self.api.TerminateJobObject.assert_not_called()
        self.assertTrue(self.entry["stopped"])
        self.child._handle.Close.assert_called_once()
        self.assertCountEqual(self.closed, [11, 22, 99])

    def test_wrong_handle_pid_fails_even_if_creation_time_matches(self):
        self.api.GetProcessId.side_effect = lambda handle: 33 if handle.value == 22 else handle.value
        entry = self.interrupt()
        self.assertFalse(entry["stopped"])
        self.assertFalse(entry["members"][1]["same_pid"])
        self.assertTrue(entry["members"][1]["same_creation"])

    def test_original_error_survives_close_and_diagnostic_failure(self):
        self.child._handle.Close.side_effect = OSError("private")
        with self.assertRaisesRegex(ValueError, "original"):
            with children.managed([], None, {}, self.entry, lambda: None) as child:
                child.sample_members()
                raise ValueError("original")
        self.assertFalse(self.entry["stopped"])
        self.assertCountEqual(self.closed, [11, 22, 99])
        with patch.object(json, "dumps", side_effect=OSError("private")):
            self.assertIn("unavailable", children.stop_diagnostic(self.entry))
