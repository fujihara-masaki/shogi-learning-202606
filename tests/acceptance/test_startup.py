"""Startup failures must be diagnosable without trusting stderr or relaxing a gate."""
import ctypes
import io
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import Mock, patch

import dependencies_demo
import dependencies
import python_child
import python_process
import resolution
import storage
from copy_check import Failure


class MaterialTests(unittest.TestCase):
    def test_private_root_and_inherited_files(self):
        # Windows 3.12.10 gives mkdtemp a protected DACL. Leave the
        # subdirectories and files to inherit, as in a Git checkout.
        with tempfile.TemporaryDirectory(prefix="AT2b 確認 ") as temp:
            root = Path(temp).resolve()
            blobs = dependencies_demo.materials()
            for name, blob in blobs.items():
                (root / name).parent.mkdir(exist_ok=True)
                (root / name).write_bytes(blob)
            self.assertEqual(dependencies_demo.materials(root), blobs)
            (root / "backend/requirements.txt").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                dependencies_demo.materials(root)

    def test_preflight_cannot_ignore_acl_rejection(self):
        with patch.object(resolution, "digest", side_effect=PermissionError("unknown access")), \
                self.assertRaises(PermissionError) as caught:
            dependencies_demo.materials()
        self.assertIn("backend/requirements.txt", caught.exception.__notes__[0])


class StartupTests(unittest.TestCase):
    def test_notification_timeout_is_distinct_from_exit(self):
        with tempfile.TemporaryDirectory() as temp:
            child = Mock()
            child.poll.return_value = None
            with patch.object(python_process.time, "monotonic", side_effect=[0, 26]), \
                    self.assertRaisesRegex(Failure, "role=2.*時間切れ"):
                python_process.wait_ready(child, Path(temp), 2)
            child.poll.return_value = 101
            with self.assertRaisesRegex(Failure, "role=1.*exit=101"):
                python_process.wait_ready(child, Path(temp), 1)

    def test_missing_child_keeps_stderr_without_releasing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            entry = {}
            env = dependencies.environment(root, Path(sys.executable), root / "browsers")
            folder = root / "probe"
            release = Mock()
            with patch.object(python_process, "CHILD", root / "private-missing.py"), \
                    self.assertRaisesRegex(Failure, "role=0.*exit=") as caught:
                python_process.probe(sys.executable, root, env, entry, lambda: None, folder,
                                     before_release=release)
            release.assert_not_called()
            self.assertFalse((folder / "0.go").exists())
            self.assertGreater((folder / "stderr.log").stat().st_size, 0)
            note = entry["diagnostic"]
            self.assertIn(note, caught.exception.__notes__)
            self.assertIn("phase=wait_ready", note)
            self.assertIn(f"exit={entry['exit_code']}", note)
            self.assertNotIn("private-missing", note)
            self.assertTrue(entry["launcher_stopped"])
            if os.name == "nt":
                self.assertTrue(entry["runtime_jobs_empty"])
                self.assertFalse(entry["stopped"])  # No verified interpreter handle.

    def test_win32_error_and_child_exit_summaries_exclude_traceback(self):
        # Exercise the same Windows API wrapper on Linux too.
        api = Mock()
        api.OpenJobObjectW.return_value = 1
        api.AssignProcessToJobObject.return_value = 0
        failure = OSError("private message")
        failure.winerror = 5
        with patch.object(ctypes, "WinDLL", create=True, return_value=api), \
                patch.object(ctypes, "get_last_error", create=True, return_value=5), \
                patch.object(ctypes, "WinError", create=True, return_value=failure) as winerror:
            win = runpy.run_path(str(python_process.CHILD.with_name("windows_job.py")))
            with self.assertRaises(OSError) as caught:
                win["join_runtime"]("test")
            winerror.assert_called_once_with(5)
        raw = io.StringIO()
        with patch.object(sys, "argv", ["test", "private", "2"]), redirect_stderr(raw):
            python_child.diagnostic("error", caught.exception)
            sys.argv[2] = "1"
            python_child.diagnostic("error", subprocess.CalledProcessError(101, "private"))
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "stderr.log"
            log.write_text(raw.getvalue() + "private traceback\n", encoding="ascii")
            entry = {"role": 2, "interpreters": [{"role": 0, "in_job": True, "stopped": True}]}
            note = python_process.diagnosis(entry, "probe", log)
            self.assertIn("role=2", note)
            self.assertIn("api=AssignProcessToJobObject winerror=5", note)
            self.assertIn("child_exit=101", note)
            self.assertIn("in_job=True", note)
            self.assertNotIn("private", note)

    def test_empty_jobs_do_not_replace_unobserved_child(self):
        job = Mock()
        job.active.return_value = 0
        entry = {}
        with patch.dict(sys.modules, windows_job=Mock()):
            self.assertFalse(python_process.stopped_windows([job], [], [], 1, entry))
        self.assertTrue(entry["runtime_jobs_empty"])
