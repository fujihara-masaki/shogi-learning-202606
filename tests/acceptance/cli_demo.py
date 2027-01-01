"""Short opt-in Store Python drill. Only install hashed universal wheels in a new venv."""
import json
import os
import tempfile
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_dependencies
import common
import children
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
print(json.dumps({"code": code}))
print("cli-stderr", file=sys.stderr)
sys.exit(code)
"""

CHECK = r'''import subprocess, sys
def test_cli():
    for code in (0, 7, 0):
        child = subprocess.run([sys.executable, "cli.py", str(code)], capture_output=True,
                               text=True, timeout=45)
        assert child.stdout == '{"code": %d}\n' % code
        assert child.stderr == 'cli-stderr\n'
        assert child.returncode == code
'''


def cache_snapshot():
    # Read only directory metadata. Do not open user or system databases.
    result = {}
    for key in ("ProgramData", "LOCALAPPDATA"):
        folder = Path(os.environ[key]) / "Microsoft/Windows/Caches"
        try:
            result[key] = {p.name: (s.st_size, s.st_mtime_ns)
                           for p in folder.iterdir() for s in [p.lstat()]}
        except FileNotFoundError:
            result[key] = {}
        except PermissionError:
            result[key] = None
    return result


def check_cache(folder):
    for root in (Path.cwd(), folder):
        if os.path.lexists(root / "%SystemDrive%"):
            raise AssertionError("literal SystemDrive directory detected")
    for path in folder.rglob("*"):
        if path.name.casefold() == "%systemdrive%" or path.as_posix().lower().endswith("/microsoft/windows/caches"):
            raise AssertionError("unexpected Windows cache directory")


def check_cli(case, *, offline=False, interrupt=False):
    folder = case.folder
    entry = dict(test=True, command="pytest")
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
                                        output=out, errors=err) as child:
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
        (folder / "controller.json").write_text(json.dumps(entry, indent=2), encoding="ascii")
        print(entry.get("diagnostic", "no Python diagnostic"), file=sys.stderr, flush=True)
    case.assertTrue(entry["stopped"] and entry["launcher_stopped"])
    total = 2 if interrupt else 4
    for key in ("expected_interpreters", "observed_interpreters", "verified_interpreters",
                "released_interpreters", "stopped_interpreters"):
        case.assertEqual(entry[key], total, key)
    case.assertEqual(entry["pending_count"], total - 1)
    case.assertEqual([r["role"] for r in entry["interpreters"]], list(range(total)))
    if os.name == "nt":
        case.assertTrue(entry["runtime_jobs_empty"])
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


def cache_probe():
    """Optional attribution only. Never remove or reuse either evidence directory."""
    if os.name != "nt":
        sys.exit("Windows 専用")
    before = cache_snapshot()
    for supplied in (True, False):
        folder = Path(tempfile.mkdtemp(prefix="AT2c-cache-")).resolve()
        print("確認先（ローカル限定）", folder, flush=True)
        env = children.environment(folder, Path(sys.executable))
        if not supplied:
            del env["SystemDrive"]  # Only this isolated diagnostic process, never the parent.
        entry = {}
        target = folder / "venv"
        target.mkdir()
        with python_process.managed(sys.executable, "venv", [target], folder, env, entry, lambda: None,
                                    folder / "control", before_release=lambda: None) as child:
            child.communicate(timeout=60)
        (folder / "controller.json").write_text(json.dumps(entry, indent=2), encoding="ascii")
        print("SystemDrive", supplied, "launcher", entry["pid"], "runtime", entry["interpreters"][0]["pid"],
              "exit", entry["exit_code"], "stopped", entry["stopped"])
        literal = folder / "%SystemDrive%"
        print("literal", literal.exists(), "files", sum(p.is_file() for p in literal.rglob("*")))
        if entry["exit_code"] or not entry["stopped"] or before != cache_snapshot():
            sys.exit("起動・停止・外部キャッシュのメタデータを確認")
        if supplied:
            check_cache(folder)


class Drill(unittest.TestCase):
    def runTest(self):
        if os.name == "nt":
            parts = [p.lower() for p in Path(python_child.runtime()["image"]).parts]
            self.assertTrue("windowsapps" in parts and any(
                p.startswith("pythonsoftwarefoundation.python.3.12_") for p in parts), "Store Python 3.12 required")
            print("Store Python 3.12 実行イメージ確認済み")
            before = cache_snapshot()
        else:
            print("Linux 実測のみ。Store・Windows Job・Windows キャッシュ未確認")
        case = test_dependencies.ActualPython()
        case.setUp()
        print("CLI 確認先（ローカル限定）", case.folder, flush=True)
        case.venv_command("seed")
        req = case.folder / "wheels.txt"
        req.write_text(WHEELS, encoding="ascii")
        case.venv_command("pip", "install", "--index-url", "https://pypi.org/simple",
                          "--only-binary=:all:", "--no-deps", "--require-hashes", "-r", str(req))
        check_cli(case)
        if os.name == "nt":
            after = cache_snapshot()
            for key in before:
                print(key, "Caches", "未取得" if before[key] is None else
                      "メタデータ不変" if before[key] == after[key] else "変化あり")
            self.assertEqual(before, after, "cache metadata changed")
        print("pytest 1件・CLI 3回 stdout/stderr/exit 一致、予定・実体・許可・停止 各4、隔離先のキャッシュ生成なし")


if __name__ == "__main__":
    if sys.argv[1:] == ["--cache-probe"]:
        cache_probe()
        sys.exit(0)
    if len(sys.argv) != 1:
        sys.exit("引数不要")
    result = unittest.TextTestRunner(verbosity=2).run(Drill())
    if result.testsRun != 1 or not result.wasSuccessful() or result.skipped:
        sys.exit("CLI 確認未完了。B に進まず証拠を保全")
