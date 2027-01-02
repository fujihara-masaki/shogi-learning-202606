"""Private-only, metadata-only Windows cache fixtures and failure path tests."""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cli_demo
import cache_audit as audit
import drill_cache
from copy_check import Failure


class CacheAudit(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.copy = self.root / "copy"
        self.copy.mkdir()
        self.env = {}
        self.enterContext(redirect_stderr(io.StringIO()))
        self.enterContext(redirect_stdout(io.StringIO()))

    def watch(self, **kwargs):
        return audit.Watch(self.root, self.env, {}, copy=self.copy, **kwargs)

    def fake(self, parent):
        dest = parent / audit.CACHE
        dest.mkdir(parents=True)
        for n in range(5):
            with (dest / f"private-{n}.db").open("xb") as f:
                f.truncate(199806 if n else 199808)
        return dest

    def test_direct_at_seed_and_controller_failure_preserved(self):
        watch = self.watch()
        watch.sample("initial")
        entry = {"interpreters": [{"pid": 10}], "stopped": False}
        case = SimpleNamespace(folder=self.root, audit=watch, last_command=entry)
        failure = Failure("original")
        with self.assertRaises(Failure) as caught:
            try:
                with watch.step("seed", entry):
                    self.fake(self.root)
                    raise failure
            finally:
                cli_demo.record(case, failure)
        self.assertIs(caught.exception, failure)
        saved = json.loads((self.root / "controller.json").read_text())
        rows = saved["cache_checks"]
        self.assertEqual([r["stage"] for r in rows], ["initial", "seed.start", "seed.end", "final"])
        self.assertEqual(rows[2]["findings"]["scratch"], dict(kind="direct", files=5, bytes=999032))
        self.assertFalse(rows[2]["stopped"])
        self.assertNotIn("private-", str(saved))
        self.assertFalse(watch.complete())

    def test_literal_in_copy_blocks_but_does_not_delete_or_read(self):
        watch = self.watch()
        target = self.fake(self.copy / "%SystemDrive%" / "ProgramData")
        with patch.object(Path, "open", side_effect=AssertionError("DB read")), self.assertRaises(Failure):
            watch.sample("final")
        self.assertEqual(len(list(target.iterdir())), 5)
        self.assertEqual(watch.rows[-1]["findings"]["copy"]["kind"], "literal")

    def test_private_profiles_block_cache_creation(self):
        marks = audit.isolate(self.root, self.env)
        self.assertEqual(len(set(self.env.values())), len(audit.PROFILE))
        watch = audit.Watch(self.root, self.env, marks, copy=self.copy)
        for name in ("ProgramData", "LOCALAPPDATA", "ALLUSERSPROFILE"):
            target = Path(self.env[name]) / audit.CACHE
            with self.assertRaises(OSError):
                target.mkdir()
            self.assertFalse(target.exists())
        watch.sample("final")
        self.assertTrue(watch.complete())

    def test_guard_replacement_rejected(self):
        marks = audit.isolate(self.root, self.env)
        marker = Path(self.env["ProgramData"]) / audit.CACHE.parent
        marker.rename(marker.with_name("reserved"))
        self.fake(Path(self.env["ProgramData"]))
        watch = audit.Watch(self.root, self.env, marks, copy=self.copy)
        with self.assertRaises(Failure):
            watch.sample("final")

    def test_private_checks_never_claim_normal_comparison(self):
        with patch.object(audit, "cache_snapshot") as snapshot:
            watch = self.watch()
            row = watch.sample("initial")
            self.assertTrue(watch.complete())
        snapshot.assert_not_called()
        self.assertNotIn("normal", row)
        self.assertEqual(row["normal_scope"], "unmeasured")

    def drill(self, change=None, *, fail=False):
        # Only synthetic directories. The inner case redirects LOCALAPPDATA
        # exactly as Preparation does during a real drill.
        profile, program = self.root / "user", self.root / "machine"
        target = self.fake(profile)
        program.mkdir()

        def execute():
            case.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.copy)))
            self.fake(self.copy)
            if change:
                change(target)
            if fail:
                raise AssertionError("original")

        case = unittest.FunctionTestCase(execute)
        case.local = self.root
        with patch.dict(os.environ, ProgramData=str(program), LOCALAPPDATA=str(profile)):
            passed = drill_cache.monitored(case, "C", unittest.TextTestRunner(stream=io.StringIO()))
        raw = (self.root / "cache-comparison.json").read_text()
        self.assertNotIn("private-", raw)
        self.assertNotIn(str(self.root), raw)
        return passed, json.loads(raw)["normal"]

    def test_drill_compares_original_profile_after_cleanup(self):
        passed, normal = self.drill()
        self.assertTrue(passed)
        self.assertEqual(normal, dict(ProgramData="unchanged", LOCALAPPDATA="unchanged"))

    def test_drill_records_change_without_reading_cache(self):
        def change(target):
            (target / "private-new.db").touch()

        passed, normal = self.drill(change)
        self.assertFalse(passed)
        self.assertEqual(normal["LOCALAPPDATA"], "changed")

    def test_drill_unavailable_never_passes(self):
        with patch.object(audit, "cache_snapshot", return_value=dict(ProgramData=None, LOCALAPPDATA={})):
            passed, normal = self.drill()
        self.assertFalse(passed)
        self.assertEqual(normal["ProgramData"], "unknown")

    def test_failed_drill_still_records_comparison(self):
        passed, normal = self.drill(fail=True)
        self.assertFalse(passed)
        self.assertEqual(normal["LOCALAPPDATA"], "unchanged")

    def test_drill_preserves_interrupt_on_comparison_save_failure(self):
        case = SimpleNamespace(local=self.root)
        runner = Mock()
        runner.run.side_effect = KeyboardInterrupt
        with patch.object(audit, "cache_snapshot", return_value=dict(ProgramData={}, LOCALAPPDATA={})), \
                patch.object(Path, "open", side_effect=OSError), self.assertRaises(KeyboardInterrupt):
            drill_cache.monitored(case, "B AT2b", runner)

    def test_unavailable_both_times_is_not_unchanged(self):
        with patch.object(audit, "cache_snapshot", return_value=dict(ProgramData=None, LOCALAPPDATA={})):
            watch = self.watch(normal=True)
            row = watch.sample("final")
        self.assertEqual(row["normal"], {"ProgramData": "unknown", "LOCALAPPDATA": "unchanged"})
        self.assertFalse(watch.complete())

    def test_external_change_reports_location_only(self):
        dest = self.fake(self.root / "external")
        with patch.dict(os.environ, ProgramData=str(self.root / "external"), LOCALAPPDATA=str(self.copy)):
            watch = self.watch(normal=True)
            (dest / "private-new.db").touch()
            with self.assertRaises(Failure):
                watch.sample("final")
        self.assertEqual(watch.rows[-1]["normal"]["ProgramData"], "changed")
        self.assertNotIn("private-", str(watch.rows))

    def test_private_diagnostic_can_compare_after_first_detection(self):
        watch = self.watch(diagnostic="split")
        self.fake(self.root)
        watch.sample("seed.end")
        self.assertFalse(watch.complete())
        self.assertTrue(watch.private_only())
        self.fake(self.copy)
        with self.assertRaises(Failure):
            watch.sample("final")
        self.assertFalse(watch.private_only())

    def test_probe_cannot_continue_after_uncertain_stop(self):
        case = Mock(last_command={"stopped": False, "exit_code": 0})
        with patch.object(cli_demo, "os", SimpleNamespace(name="nt")), \
                patch.object(cli_demo.test_dependencies, "ActualPython", return_value=case), \
                patch.object(cli_demo, "run_case", side_effect=AssertionError) as run, self.assertRaises(AssertionError):
            cli_demo.cache_probe()
        run.assert_called_once()

    def test_probe_collects_all_private_conditions(self):
        case = Mock(last_command={"stopped": True, "exit_code": 0}, creator={"stopped": True})
        with patch.object(cli_demo, "os", SimpleNamespace(name="nt")), \
                patch.object(cli_demo.test_dependencies, "ActualPython", return_value=case), \
                patch.object(cli_demo, "run_case", side_effect=[AssertionError(), None, None]) as run, \
                self.assertRaises(SystemExit):
            cli_demo.cache_probe()
        self.assertEqual([call.kwargs["diagnostic"] for call in run.call_args_list],
                         ["guarded", "split", "missing_drive"])

    def test_first_cli_generation_recorded_even_on_interrupt(self):
        watch = self.watch()
        with self.assertRaises(KeyboardInterrupt):
            with watch.step("pytest", {}):
                watch.cli(1, "request")
                watch.cli(1, "verified")
                self.fake(self.root)
                raise KeyboardInterrupt
        self.assertEqual(next(row["stage"] for row in watch.rows if row["findings"]), "cli.1.end")
        self.assertEqual(watch.rows[-1]["stage"], "pytest.end")

    def test_failed_save_keeps_original_exception(self):
        watch = self.watch()
        case = SimpleNamespace(folder=self.root, audit=watch)
        error = KeyboardInterrupt()
        with patch.object(cli_demo.python_child, "publish", side_effect=OSError):
            cli_demo.record(case, error)
        self.assertIn("unavailable", error.__notes__[0])
        self.assertEqual(watch.rows[-1]["stage"], "final")


class ReadOnly(unittest.TestCase):
    def setUp(self):
        import inspect_cli
        self.inspect = inspect_cli.inspect
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="診断 test "))).resolve()
        self.log = self.enterContext(redirect_stdout(io.StringIO()))

    def test_j_late_error_is_identified(self):
        (self.root / "controller.json").write_text('{"expected_interpreters":2,"secret":"private"}')
        folder = self.root / "control"
        folder.mkdir()
        (folder / "1.error").write_text('{"role":1,"pid":51068,"api":"OpenJobObjectW","winerror":2}')
        self.assertEqual(self.inspect("J", self.root), 7)
        output = self.log.getvalue()
        self.assertIn("controller_match False", output)
        self.assertIn("OpenJobObjectW", output)
        self.assertNotIn("private", output)

    def test_c_conflicting_case_keys_and_hashes(self):
        path = self.root / "runs/abc"
        path.mkdir(parents=True)
        (self.root / "work/abc/dependencies/pytest").mkdir(parents=True)
        raw = '{"head":"private","HEAD":"different","exit_code":6,"first_failure":{"code":4}}'
        for name in ("result.json", "ledger.json"):
            (path / name).write_text(raw)
        self.assertEqual(self.inspect("C", path), 0)
        self.assertIn("SHA-256 match True", self.log.getvalue())
        self.assertNotIn("private", self.log.getvalue())
        (path / "ledger.json").write_text("{}")
        self.assertEqual(self.inspect("C", path), 7)

    def test_j_missing_controller_still_inspects_notifications(self):
        folder = self.root / "control"
        folder.mkdir()
        (folder / "1.pending").touch()
        self.assertEqual(self.inspect("J", self.root), 7)
        self.assertIn("1 pending present", self.log.getvalue())
