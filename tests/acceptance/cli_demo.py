"""Short opt-in Store Python drill. Only install hashed universal wheels in a new venv."""
import json
import os
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_dependencies
import common
import evidence
import python_child
import python_process

WHEELS = """pytest==8.4.2 --hash=sha256:872f880de3fc3a5bdc88a11b39c9710c3497a547cfa9320bc3c5e62fbf272e79
iniconfig==2.1.0 --hash=sha256:9deba5723312380e77435581c6bf4935c94cbfab9b1ed33ef8d238ea168eb760
packaging==25.0 --hash=sha256:29572ef2b1f17581046b3a2227d5c611fb25ec70ca1ba8554b24b0e69331a484
pluggy==1.6.0 --hash=sha256:e920276dd6813095e9377c0bc5566d94c932c33b27a3e3945d8389c374dd4746
pygments==2.19.2 --hash=sha256:86540386c03d588bb81d44bc3928634ff26449851e99741617ecb9037ee5ec0b
colorama==0.4.6 --hash=sha256:4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6
"""

CLI = """import json, sys
code = int(sys.argv[1])
if code == 7:
    assert sys.stdin.read() == "stdin check"
print(json.dumps({"code": code}))
print("cli-stderr", file=sys.stderr)
sys.exit(code)
"""

CHECK = r'''import subprocess, sys
def test_cli():
    for code in (0, 7, 0):
        child = subprocess.run([sys.executable, "cli.py", str(code)], capture_output=True,
                               text=True, timeout=45, input="stdin check" if code == 7 else None)
        assert child.stdout == '{"code": %d}\n' % code
        assert child.stderr == 'cli-stderr\n'
        assert child.returncode == code
'''


def check_cache(folder):
    for root in (Path.cwd(), folder):
        if os.path.lexists(root / "%SystemDrive%"):
            raise AssertionError("literal SystemDrive directory detected")
    for path in folder.rglob("*"):
        if path.name.casefold() == "%systemdrive%" or path.as_posix().lower().endswith("/microsoft/windows/caches"):
            raise AssertionError("unexpected Windows cache directory")


def check_cli(case, *, offline=False, interrupt=False):
    folder = case.folder
    entry = case.pytest_entry = dict(test=True, command="pytest")
    (folder / "cli.py").write_text(CLI, encoding="ascii")
    (folder / "test_cli.py").write_text(CHECK, encoding="ascii")
    if offline:
        # Unit-test only. No external distribution and no claim of testing pytest.
        (folder / "pytest.py").write_text(CHECK + "\ntest_cli()\n", encoding="ascii")
    xml = folder / "proof.xml"
    args = [case.python.parent.parent, "-p", "no:cacheprovider", "--junitxml=" + str(xml), "test_cli.py"]
    try:
        with (folder / "stdout").open("xb") as out, (folder / "stderr").open("xb") as err:
            with python_process.managed(case.python, "pytest", args, folder, case.env, entry,
                                        lambda: None, folder / "control", before_release=lambda: None,
                                        output=out, errors=err, audit=case.audit) as child:
                if interrupt:
                    release = child.release_scripts

                    def cancel():
                        release()
                        if len(entry["interpreters"]) == 2:
                            raise KeyboardInterrupt
                    child.release_scripts = cancel
                common.Tests.wait(None, child, threading.Event())
    except KeyboardInterrupt:
        if not interrupt:
            raise
    finally:
        if offline:
            record(case, sys.exception())
    case.assertTrue(entry["stopped"] and entry["launcher_stopped"])
    total = 2 if interrupt else 4
    for key in ("expected_interpreters", "observed_interpreters", "verified_interpreters",
                "released_interpreters", "stopped_interpreters"):
        case.assertEqual(entry[key], total, key)
    case.assertEqual(entry["pending_count"], total - 1)
    case.assertEqual([r["role"] for r in entry["interpreters"]], list(range(total)))
    if os.name == "nt":
        case.assertTrue(entry["runtime_jobs_empty"] and entry["launcher_jobs_empty"])
        for key in ("observed_launchers", "verified_launchers", "resumed_launchers", "stopped_launchers"):
            case.assertEqual(entry[key], total - 1, key)
        case.assertEqual(entry["job_active"], 0)
        case.assertEqual(len(entry["cli_launchers"]), total - 1)
        case.assertEqual(len({i["job_handle"] for i in entry["interpreters"]}), total)
        for item in entry["interpreters"] + entry["cli_launchers"]:
            case.assertTrue(all(item[k] for k in ("in_job", "same_pid", "same_creation", "signaled", "stopped")))
    if not interrupt:
        case.assertEqual(entry["exit_code"], 0)
        if not offline:
            case.assertEqual(evidence.pytest_report(xml)[:3], (1, 0, 0))
    check_cache(folder)


def record(case, error):
    """Preserve the original failure even when a secondary inspection or write fails."""
    if not hasattr(case, "folder"):
        return
    entry = getattr(case, "pytest_entry", None)
    if entry is None:
        entry = getattr(case, "last_command", getattr(case, "creator", {}))
    if error is not None:
        entry["drill_failure"] = type(error).__name__
    audit = getattr(case, "audit", None)
    try:
        if audit:
            audit.sample("final", enforce=False)
            entry["cache_checks"] = audit.rows
        check_cache(case.folder)
    except Exception as exc:
        entry["cache_error"] = type(exc).__name__
    try:
        python_child.publish(case.folder / "controller.json", entry)
        print(entry.get("diagnostic", "no Python diagnostic"), file=sys.stderr, flush=True)
        if audit:
            for row in audit.rows:
                print("cache", json.dumps(row), file=sys.stderr)
    except Exception as exc:
        if error is None:
            raise
        error.add_note("controller.json or cache diagnostic unavailable: " + type(exc).__name__)
    if error is None and (entry.get("cache_error") or (audit and not audit.complete())):
        raise AssertionError("Windows cache detected, changed or unverified")


def run_case(case, *, diagnostic=None):
    error = None
    try:
        case.setUp(monitor=True, diagnostic=diagnostic)
        case.venv_command("seed")
        if diagnostic is None:
            req = case.folder / "wheels.txt"
            req.write_text(WHEELS, encoding="ascii")
            case.venv_command("pip", "install", "--index-url", "https://pypi.org/simple",
                              "--only-binary=:all:", "--no-deps", "--require-hashes", "-r", str(req))
            check_cli(case)
    except BaseException as exc:
        error = exc
        raise
    finally:
        record(case, error)


def cache_probe():
    """Compare only private venv/seed runs, never count a diagnostic as acceptance."""
    if os.name != "nt":
        sys.exit("Windows 専用")
    detected = False
    for mode in ("guarded", "split", "missing_drive"):
        print("cache probe", mode, flush=True)
        case = test_dependencies.ActualPython()
        try:
            run_case(case, diagnostic=mode)
        except AssertionError:
            # Only a private cache finding is a valid comparison observation.
            # Never continue after a failed launch, unknown stop or changed normal location.
            if (not getattr(case, "audit", None) or not case.audit.private_only()
                    or not getattr(case, "last_command", {}).get("stopped")
                    or not case.creator.get("stopped") or case.last_command.get("exit_code") != 0):
                raise
            detected = True
    if detected:
        sys.exit("隔離先にキャッシュを検出。各条件の証拠を保全")


class Drill(unittest.TestCase):
    def runTest(self):
        if os.name == "nt":
            parts = [p.lower() for p in Path(python_child.runtime()["image"]).parts]
            self.assertTrue("windowsapps" in parts and any(
                p.startswith("pythonsoftwarefoundation.python.3.12_") for p in parts), "Store Python 3.12 required")
            print("Store Python 3.12 実行イメージ確認済み")
        else:
            print("Linux 実測のみ。Store・Windows Job・Windows キャッシュ未確認")
        run_case(test_dependencies.ActualPython())
        if os.name == "nt":
            print("CLI ランチャー3件・実 Python 4件の所属・同一性・停止確認、全 Job 残存0、通常キャッシュのメタデータ不変")
        print("pytest 1件・CLI 3回 stdout/stderr/exit 0/7/0 一致、予定・観測・照合・許可・停止 各4、隔離先のキャッシュ生成なし")


if __name__ == "__main__":
    if sys.argv[1:] == ["--cache-probe"]:
        cache_probe()
        sys.exit(0)
    if len(sys.argv) != 1:
        sys.exit("引数不要")
    result = unittest.TextTestRunner(verbosity=2).run(Drill())
    if result.testsRun != 1 or not result.wasSuccessful() or result.skipped:
        sys.exit("CLI 確認未完了。B に進まず証拠を保全")
