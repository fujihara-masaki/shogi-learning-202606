"""Startup failures must be diagnosable without trusting stderr or relaxing a gate."""
import ctypes
import io
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
import venv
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
            target = root / ".venv"
            venv.EnvBuilder(with_pip=False, symlinks=False).create(target)
            python = target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            with patch.object(python_process, "CHILD", root / "private-missing.py"), \
                    self.assertRaisesRegex(Failure, "role=0.*exit=") as caught:
                python_process.probe(python, root, env, entry, lambda: None, folder,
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
        with redirect_stderr(raw):
            python_child.diagnostic(2, "error", caught.exception)
            python_child.diagnostic(1, "error", subprocess.CalledProcessError(101, "private"))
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

    def test_pip_failure_after_argv_change_keeps_role_and_original_error(self):
        failure = RuntimeError("private failure")

        def fail(*args, **kwargs):
            self.assertEqual(sys.argv[2], "--disable-pip-version-check")
            raise failure

        raw = io.StringIO()
        with patch.object(sys, "argv", ["test", "private", "0", "pip"]), redirect_stderr(raw), \
                patch.object(python_child, "main", side_effect=lambda role: python_child.run_pip([])), \
                patch.object(runpy, "run_module", side_effect=fail), self.assertRaises(RuntimeError) as caught:
            python_child.run()
        self.assertIs(caught.exception, failure)
        self.assertRegex(raw.getvalue(), r"AT2B role=0 pid=\d+ step=error")
        self.assertNotIn("private", raw.getvalue())

    def test_failed_diagnostic_cannot_hide_exception(self):
        with patch.object(sys, "argv", ["test", "private", "1"]), \
                patch.object(python_child, "main", side_effect=RuntimeError("original")), \
                patch.object(python_child, "diagnostic", side_effect=OSError), \
                self.assertRaisesRegex(RuntimeError, "original"):
            python_child.run()


class InterpreterTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.exe = self.environment("private-name")
        self.cfg = self.exe.parent.parent / "pyvenv.cfg"
        self.enterContext(patch.dict(os.environ, AT_INTERPRETER=str(self.exe),
                                     AT_VENV_IDS=json.dumps(python_child.venv_ids(self.exe))))
        self.raw = self.enterContext(redirect_stderr(io.StringIO()))

    def environment(self, name):
        root = self.root / name
        exe = root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"same bytes")
        (root / "pyvenv.cfg").write_text("home = test\ninclude-system-site-packages = false\n")
        return exe

    def check(self, actual, operation="probe", args=()):
        with patch.object(sys, "executable", str(actual)):
            python_child.check_interpreter(0, operation, args)

    def test_same_venv_different_spelling_and_anonymous_diagnosis(self):
        (self.root / "LocalCache").mkdir()
        alias = self.root / "LocalCache" / ".." / self.exe.relative_to(self.root)
        self.assertNotEqual(alias, self.exe)
        self.assertTrue(alias.samefile(self.exe))
        self.check(alias)
        self.check(alias, "seed", [str(self.cfg.parent)])
        log = self.root / "stderr.log"
        log.write_text(self.raw.getvalue() + self.raw.getvalue().replace("localcache", "private-name"))
        note = python_process.diagnosis({"interpreters": []}, "probe", log)
        self.assertIn("actual=localcache lexical=0 resolved=1 layout=1 file=1 bin=1 root=1 cfg=1 private=1", note)
        self.assertNotIn("private-name", note)
        self.assertNotIn(str(self.root), note)

    def test_identical_copy_or_base_interpreter_denied(self):
        other = self.environment("WindowsApps")
        for exe in (other, Path(sys.executable), self.root / "missing" / "python.exe"):
            with self.subTest(exe=exe.name), self.assertRaisesRegex(RuntimeError, "unexpected interpreter"):
                self.check(exe)
        self.assertIn("actual=windowsapps", self.raw.getvalue())
        self.assertIn("file=0 bin=0 root=0 cfg=0", self.raw.getvalue())
        self.assertIn("file=x", self.raw.getvalue())
        self.assertIn("step=interpreter_mismatch", self.raw.getvalue())

    def test_same_spelling_replaced_executable_denied(self):
        self.exe.rename(self.exe.with_suffix(".old"))
        self.exe.write_bytes(b"same bytes")
        with self.assertRaises(RuntimeError):
            self.check(self.exe)
        self.assertIn("lexical=1 resolved=1 layout=1 file=0", self.raw.getvalue())

    def test_cfg_replacement_or_system_site_denied(self):
        original = self.cfg.read_bytes()
        self.cfg.write_text("include-system-site-packages = true\n")
        with self.assertRaises(RuntimeError):
            self.check(self.exe)
        self.assertIn("cfg=1 private=0", self.raw.getvalue())
        self.cfg.rename(self.cfg.with_suffix(".old"))
        self.cfg.write_bytes(original)
        with self.assertRaises(RuntimeError):
            self.check(self.exe)
        self.assertIn("cfg=0", self.raw.getvalue())

    def test_different_installation_target_denied(self):
        with self.assertRaises(RuntimeError):
            self.check(self.exe, "pip", [str(self.root / "other")])
        self.assertIn("layout=0", self.raw.getvalue())


class WindowsOrderTests(unittest.TestCase):
    def exercise(self, outcome="ok", expected=2):
        import windows_suite
        from contextlib import redirect_stdout

        seen = []

        def probe():
            seen.append("probe")
            if outcome == "skip":
                raise unittest.SkipTest("unconfirmed")
            if outcome == "fail":
                raise AssertionError("failed")

        first = unittest.FunctionTestCase(probe)
        first.id = lambda: windows_suite.PROBE
        other = unittest.FunctionTestCase(lambda: seen.append("other"))
        suite = unittest.TestSuite([other, unittest.TestSuite([first])])
        with redirect_stdout(io.StringIO()):
            result = windows_suite.check(suite, expected, unittest.TextTestRunner(stream=io.StringIO()))
        return result, seen

    def test_probe_first_once(self):
        self.assertEqual(self.exercise(), (True, ["probe", "other"]))
        self.assertEqual(self.exercise(expected=None), (True, ["probe"]))

    def test_failed_or_skipped_probe_blocks_rest(self):
        for outcome in ("fail", "skip"):
            self.assertEqual(self.exercise(outcome), (False, ["probe"]))

    def test_wrong_count_stops(self):
        self.assertEqual(self.exercise(expected=3), (False, []))
