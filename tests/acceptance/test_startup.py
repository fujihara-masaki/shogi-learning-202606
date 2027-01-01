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
    def exercise(self, *, expected=3, preflight=False, powershell=False, node=False,
                 problem="probe", outcome="ok", order=("other", "seed", "probe")):
        import windows_suite
        from contextlib import redirect_stdout

        seen = []

        def case(name):
            def run():
                seen.append(name)
                if name == problem:
                    if outcome == "skip":
                        raise unittest.SkipTest("unconfirmed")
                    if outcome == "fail":
                        raise AssertionError("failed")
                    if outcome == "error":
                        raise RuntimeError("error")

            test = unittest.FunctionTestCase(run)
            test.id = lambda: {"probe": windows_suite.PROBE, "seed": windows_suite.SEED}.get(name, name)
            return test

        suite = unittest.TestSuite([unittest.TestSuite(case(name) for name in order)])
        with redirect_stdout(io.StringIO()):
            result = windows_suite.check(suite, expected, unittest.TextTestRunner(stream=io.StringIO()),
                                         preflight_only=preflight, powershell_only=powershell, node_only=node)
        return result, seen

    def test_probe_first_once(self):
        self.assertEqual(self.exercise(), (True, ["probe", "seed", "other"]))
        self.assertEqual(self.exercise(expected=None), (True, ["probe"]))

    def test_preflight_only_stops_after_two(self):
        self.assertEqual(self.exercise(expected=None, preflight=True), (True, ["probe", "seed"]))

    def test_powershell_only_requires_both_entrances(self):
        first = "test_inquiry.InquiryTests.test_windows_ps1"
        second = "test_python_setup.ProjectVenvTests.test_windows_ps1_reuses_same_root_selection_as_cmd"

        def run(order=("other", second, first), **kwargs):
            return self.exercise(expected=None, powershell=True, order=order, **kwargs)

        self.assertEqual(run(), (True, [first, second]))
        for order in ((first,), (second,), (first, first, second)):
            self.assertEqual(run(order), (False, []))
        for outcome in ("fail", "skip", "error"):
            self.assertEqual(run(problem=first, outcome=outcome), (False, [first]))
            self.assertEqual(run(problem=second, outcome=outcome), (False, [first, second]))

    def test_node_only_requires_one_success_and_stops(self):
        name = "test_common4.RealProcesses.test_node_worker_interruption"

        def run(order=("other", name, "probe"), outcome="ok"):
            return self.exercise(expected=None, node=True, order=order, problem=name, outcome=outcome)

        self.assertEqual(run(), (True, [name]))
        self.assertEqual(run(("other",)), (False, []))
        self.assertEqual(run((name, name)), (False, []))
        for outcome in ("fail", "skip", "error"):
            self.assertEqual(run(outcome=outcome), (False, [name]))

    def test_failed_or_skipped_probe_blocks_rest(self):
        for outcome in ("fail", "skip", "error"):
            for expected in (None, 3):
                self.assertEqual(self.exercise(outcome=outcome, expected=expected, preflight=expected is None),
                                 (False, ["probe"]))

    def test_seed_failure_or_skip_stops_full_suite_and_preflight(self):
        for outcome in ("fail", "skip", "error"):
            for expected in (None, 3):
                self.assertEqual(self.exercise(problem="seed", outcome=outcome, expected=expected,
                                               preflight=expected is None), (False, ["probe", "seed"]))

    def test_failure_or_skip_in_remainder_fails_total(self):
        for outcome in ("fail", "skip", "error"):
            self.assertEqual(self.exercise(problem="other", outcome=outcome), (False, ["probe", "seed", "other"]))

    def test_wrong_count_stops(self):
        self.assertEqual(self.exercise(expected=4), (False, []))

    def test_missing_or_duplicate_tests_rejected_before_launch(self):
        for order in (("other", "probe", "more"), ("seed", "other", "more"),
                      ("probe", "seed", "seed"), ("probe", "seed", "other", "other")):
            self.assertEqual(self.exercise(order=order, expected=len(order)), (False, []))
            self.assertEqual(self.exercise(order=order, expected=None, preflight=True), (False, []))


class BaseTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.manager = self.root / "manager/Scripts/python.exe"
        self.base = self.root / "WindowsApps/package/python.exe"
        for exe in (self.manager, self.base):
            exe.parent.mkdir(parents=True)
            exe.touch()
        self.cfg = self.manager.parent.parent / "pyvenv.cfg"
        self.cfg.write_text(f"home = {self.base.parent}\n", encoding="utf-8")

    def test_windows_manager_home_corroborates_trusted_base(self):
        python_process.windows_base(self.manager, self.base)
        for home in (self.manager.parent, self.root / "unknown"):
            self.cfg.write_text(f"home = {home}\n", encoding="utf-8")
            with self.assertRaises(Failure):
                python_process.windows_base(self.manager, self.base)

    def test_nested_or_ambiguous_generator_denied(self):
        with self.assertRaises(Failure):
            python_process.windows_base(self.manager, self.manager)
        self.cfg.write_text(self.cfg.read_text(encoding="utf-8") * 2, encoding="utf-8")
        with self.assertRaises(Failure):
            python_process.windows_base(self.manager, self.base)
        self.cfg.write_text(f"home = {self.base.parent}\n", encoding="utf-8")
        (self.base.parent.parent / "pyvenv.cfg").touch()
        with self.assertRaises(Failure):
            python_process.windows_base(self.manager, self.base)

    def test_creator_does_not_use_isolated_launcher_as_home(self):
        base = Path(sys._base_executable)
        isolated = self.manager.with_name(base.name)
        target = self.root / "dedicated"
        with patch.object(sys, "_base_executable", str(isolated)):
            python_child.create_venv(target, base)
            self.assertEqual(sys._base_executable, str(isolated))
        self.assertEqual(python_process.cfg_home(target / "pyvenv.cfg"), base.parent)
        self.assertFalse(list(target.rglob("pip-*.dist-info")))

    def test_reject_redirect_to_manager_before_launch(self):
        target = self.root / "target"
        target.mkdir()
        exe = target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        exe.parent.mkdir()
        cfg = target / "pyvenv.cfg"
        shadow = exe.parent / "pyvenv.cfg"
        for redirect in (True, False):
            source = self.manager if redirect else Path(sys._base_executable)
            cfg.write_text(f"home = {source.parent}\n", encoding="utf-8")
            if not redirect:
                shadow.touch()
            entry = {}
            with patch.object(python_process.children, "managed") as launch, self.assertRaises(Failure):
                python_process.probe(exe, self.root, {}, entry, lambda: None,
                                     self.root / str(redirect), before_release=lambda: None)
            launch.assert_not_called()
            self.assertNotIn("pid", entry)

    def test_isolated_base_relation_and_loaded_image(self):
        base = dict(executable=str(self.base), **python_child.runtime())
        raw = io.StringIO()
        with patch.dict(os.environ, AT_BASE=json.dumps(base)), redirect_stderr(raw), \
                patch.object(sys, "executable", str(self.manager)), \
                patch.object(sys, "_base_executable", str(self.manager)):
            self.assertEqual(python_child.check_runtime(0), self.base)
            with patch.object(python_child, "runtime", return_value=dict(python_child.runtime(), image="other")), \
                    self.assertRaises(RuntimeError):
                python_child.check_runtime(0)
        self.assertIn("source=windowsapps isolated=launcher runtime=1", raw.getvalue())
        self.assertIn("runtime=0", raw.getvalue())
        self.assertNotIn(str(self.root), raw.getvalue())
