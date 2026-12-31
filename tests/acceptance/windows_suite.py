"""Run the real interpreter handshake once, before the rest of Windows acceptance."""
import argparse
import sys
import unittest
from pathlib import Path

PROBE = "test_dependencies.ActualPython.test_python_normal"


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


def check(suite, expected, runner):
    tests = list(cases(suite))
    ids = [test.id() for test in tests]
    if (ids.count(PROBE) != 1 or len(ids) != len(set(ids))
            or (expected is not None and len(ids) != expected)):
        print(f"試験一覧不一致  先行 {ids.count(PROBE)} 件  全 {len(ids)} 件  期待 {expected}", flush=True)
        return False
    probe = tests.pop(ids.index(PROBE))
    print("実 Python 先行確認  起動元・子・孫の所属、待受、停止", flush=True)
    result = runner.run(unittest.TestSuite([probe]))
    if not result.wasSuccessful() or result.skipped or result.testsRun != 1:
        print("先行確認未完了。残りの試験と練習を中止します。", flush=True)
        return False
    if expected is None:
        return True
    print(f"先行確認成功  残り {len(tests)} 件", flush=True)
    rest = runner.run(unittest.TestSuite(tests))
    if not rest.wasSuccessful() or rest.skipped or rest.testsRun + 1 != expected:
        return False
    print(f"専用テスト {expected} 件成功（先行1件を含む）", flush=True)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--probe-only", action="store_true")
    mode.add_argument("--expected", type=int)
    options = parser.parse_args()
    suite = unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parent))
    sys.exit(0 if check(suite, options.expected, unittest.TextTestRunner(verbosity=2)) else 1)
