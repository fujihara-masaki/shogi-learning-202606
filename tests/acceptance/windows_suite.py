"""Windows acceptance with independent preflight and PowerShell checks."""
import argparse
import os
import sys
import unittest
from pathlib import Path

PROBE = "test_dependencies.ActualPython.test_python_normal"
SEED = "test_dependencies.ActualPython.test_bundled_pip_only_in_new_venv"
NODE = "test_common4.RealProcesses.test_node_worker_interruption"
POWERSHELL = (
    "test_inquiry.InquiryTests.test_windows_ps1",
    "test_python_setup.ProjectVenvTests.test_windows_ps1_reuses_same_root_selection_as_cmd",
)


class CopyResult(unittest.TextTestResult):
    def stopTest(self, test):
        try:
            if os.path.lexists(Path.cwd() / "%SystemDrive%"):
                raise AssertionError(f"unexpected literal SystemDrive directory after {test.id()}")
        except (OSError, AssertionError):
            self.addFailure(test, sys.exc_info())
            self.stop()
        finally:
            super().stopTest(test)


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


def check(suite, expected, runner, *, preflight_only=False, powershell_only=False, node_only=False):
    tests = list(cases(suite))
    by_id = {test.id(): test for test in tests}
    if node_only:
        first = (NODE,)
    elif powershell_only:
        first = POWERSHELL
    else:
        first = (PROBE, SEED) if preflight_only or expected is not None else (PROBE,)
    if (not all(name in by_id for name in first) or len(by_id) != len(tests)
            or (expected is not None and len(tests) != expected)):
        print(f"試験一覧不一致  先行の欠落・重複または件数不一致  全 {len(tests)} 件  期待 {expected}", flush=True)
        return False
    for number, name in enumerate(first, 1):
        print(f"先行 {number}/{len(first)}  {name}", flush=True)
        result = runner.run(unittest.TestSuite([by_id.pop(name)]))
        if not result.wasSuccessful() or result.skipped or result.testsRun != 1:
            print("先行確認未完了。残りの試験と練習を中止します。", flush=True)
            return False
    print(f"先行試験 {len(first)} 件成功（失敗・エラー・スキップ0件）", flush=True)
    if node_only:
        status = "親子の Job 所属・終了を確認、Job 残存0" if os.name == "nt" else "Linux プロセス群を確認、Windows Job は未確認"
        print(f"Node.js 中断  {status}", flush=True)
    if expected is None:
        return True
    print(f"残り {len(by_id)} 件", flush=True)
    rest = runner.run(unittest.TestSuite(by_id.values()))
    if not rest.wasSuccessful() or rest.skipped or rest.testsRun + len(first) != expected:
        return False
    print(f"専用テスト {expected} 件成功（先行2件を含む）", flush=True)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--probe-only", action="store_true")
    mode.add_argument("--preflight-only", action="store_true")
    mode.add_argument("--powershell-only", action="store_true")
    mode.add_argument("--node-only", action="store_true")
    mode.add_argument("--expected", type=int)
    options = parser.parse_args()
    suite = unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parent))
    sys.exit(0 if check(suite, options.expected, unittest.TextTestRunner(verbosity=2, resultclass=CopyResult),
                        preflight_only=options.preflight_only,
                        powershell_only=options.powershell_only, node_only=options.node_only) else 1)
