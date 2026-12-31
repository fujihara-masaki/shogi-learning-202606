"""Trusted -I -S -B entry. Start no package code until the controller releases us."""
import json
import os
from pathlib import Path
import runpy
import socket
import stat
import subprocess
import sys
import time


def diagnostic(role, step, error=None):
    # Keep tracebacks in the private stderr log. Only emit fixed fields for
    # the controller, never exception messages, argv, paths or environment.
    print(f"AT2B role={role} pid={os.getpid()} step={step} "
          f"api={getattr(error, 'api', '-')} winerror={getattr(error, 'winerror', None)} "
          f"errno={getattr(error, 'errno', None)} child_exit={getattr(error, 'returncode', None)}",
          file=sys.stderr, flush=True)


def wait_for(path):
    deadline = time.monotonic() + 60
    while not path.exists():
        if time.monotonic() > deadline:
            raise TimeoutError
        time.sleep(0.02)


def location(path):
    parts = {part.lower() for part in path.parts}
    return next((label for label in ("windowsapps", "localcache", "temp") if label in parts), "other")


def file_id(path, directory):
    # Compare the volume and file index (samefile), never just a name or content.
    info = path.lstat()
    if (not info.st_ino or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else
                    stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise ValueError("unsafe venv object")
    return [info.st_dev, info.st_ino]


def venv_objects(exe):
    root = exe.parent.parent
    return {"file": exe, "bin": exe.parent, "root": root, "cfg": root / "pyvenv.cfg"}


def venv_ids(exe):
    return {key: file_id(path, key in ("bin", "root")) for key, path in venv_objects(exe).items()}


def venv_checks(expected, actual, operation, args):
    target = expected.parent.parent if operation == "probe" else Path(args[0])
    bound = json.loads(os.environ["AT_VENV_IDS"])
    layout = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    checks = {"lexical": int(actual == expected), "resolved": "x",
              "layout": int(target.is_absolute() and expected == target / layout
                            and actual.is_absolute() and Path(actual.name) == Path(expected.name))}
    try:
        checks["resolved"] = int(actual.resolve(strict=True) == expected.resolve(strict=True))
    except (OSError, RuntimeError):
        pass
    for key, path in venv_objects(actual).items():
        try:
            checks[key] = int(file_id(path, key in ("bin", "root")) == bound[key])
        except (OSError, ValueError):
            checks[key] = "x"
    checks["private"] = "x"
    if checks["cfg"] == 1:
        try:
            lines = venv_objects(actual)["cfg"].read_text(encoding="utf-8").splitlines()
            site = [line for line in lines if line.lower().startswith("include-system-site-packages")]
            checks["private"] = int(site == ["include-system-site-packages = false"])
        except (OSError, ValueError):
            pass
    return checks


def check_interpreter(role, operation, args):
    expected = Path(os.environ["AT_INTERPRETER"])
    actual = Path(sys.executable)
    if operation == "venv":  # Existing trusted manager. Never substitute a base Python.
        if expected.is_absolute() and actual == expected:
            return
    else:
        checks = venv_checks(expected, actual, operation, args)
        if operation == "probe" or not all(value == 1 for value in checks.values()):
            fields = " ".join(f"{k}={v}" for k, v in checks.items())
            print(f"AT2B path role={role} expected={location(expected)} actual={location(actual)} {fields}",
                  file=sys.stderr, flush=True)
        # Even identical spellings need to denote the controller's objects.
        if all(checks[key] == 1 for key in ("layout", "file", "bin", "root", "cfg", "private")):
            return
    diagnostic(role, "interpreter_mismatch")
    raise RuntimeError("unexpected interpreter")


def main(role):
    folder, _, operation, *args = sys.argv[1:]
    folder = Path(folder)
    if operation == "probe":
        diagnostic(role, "start")
    check_interpreter(role, operation, args)
    identity = {"pid": os.getpid(), "role": role}
    if os.name == "nt":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from windows_job import join_runtime
        sys.path.pop(0)
        identity["created_filetime"] = join_runtime(os.environ["AT_JOB"] + str(role))
        if operation == "probe":
            diagnostic(role, "joined")
    else:
        identity["created_ticks"] = int(Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()[19])
    if operation == "probe" and role == 2:
        listener = socket.socket()
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        identity["port"] = listener.getsockname()[1]
    ready = folder / str(role)
    ready.with_suffix(".tmp").write_text(json.dumps(identity), encoding="ascii")
    ready.with_suffix(".tmp").replace(ready)
    wait_for(folder / f"{role}.go")

    if operation == "venv":
        import venv
        venv.EnvBuilder(with_pip=False, symlinks=False).create(args[0])
        return
    if operation == "probe":
        if role == 2:
            wait_for(folder / "release")
            listener.close()
        else:
            # Explicitly pass only these streams through each venv launcher.
            # In particular the grandchild must have a usable stderr on Windows.
            subprocess.run([sys.executable, "-I", "-S", "-B", __file__, str(folder),
                            str(role + 1), "probe"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=sys.stderr, check=True, timeout=90)
        return

    import site
    site.main()
    target = Path(args.pop(0))
    if (not target.samefile(sys.prefix) or target.samefile(sys.base_prefix)
            or not target.samefile(Path(sys.executable).parent.parent)
            or file_id(target, True) != json.loads(os.environ["AT_VENV_IDS"])["root"]):
        raise RuntimeError("unexpected venv")
    if operation == "seed":
        # Use ensurepip's bundled wheel in this very process. No unguarded
        # ensurepip subprocess and no package installation in the manager.
        import ensurepip
        wheel, = (Path(ensurepip.__file__).parent / "_bundled").glob("pip-*.whl")
        sys.path.insert(0, str(wheel))
        args = ["install", "--no-index", "--no-deps", str(wheel)]
    elif operation == "versions":
        import importlib.metadata
        print(json.dumps([sys.version.split()[0], [
            [p.metadata["Name"], p.version] for p in importlib.metadata.distributions()]]))
        return
    elif operation != "pip":
        raise ValueError
    run_pip(args)


def run_pip(args):
    sys.argv = ["pip", "--isolated", "--disable-pip-version-check", "--no-input", "--no-cache-dir", *args]
    runpy.run_module("pip", run_name="__main__")


def run():
    role = int(sys.argv[2])  # pip replaces sys.argv and may then raise.
    try:
        main(role)
    except Exception as exc:
        try:
            diagnostic(role, "error", exc)
        except Exception:
            pass  # A failed stderr write must not replace the original failure.
        raise


if __name__ == "__main__":
    run()
