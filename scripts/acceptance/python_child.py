"""Trusted -I -S -B entry. Start no package code until the controller releases us."""
import json
import os
from pathlib import Path
import runpy
import socket
import subprocess
import sys
import time


def diagnostic(step, error=None):
    # Keep tracebacks in the private stderr log. Only emit fixed fields for
    # the controller, never exception messages, argv, paths or environment.
    print(f"AT2B role={int(sys.argv[2])} pid={os.getpid()} step={step} "
          f"api={getattr(error, 'api', '-')} winerror={getattr(error, 'winerror', None)} "
          f"errno={getattr(error, 'errno', None)} child_exit={getattr(error, 'returncode', None)}",
          file=sys.stderr, flush=True)


def wait_for(path):
    deadline = time.monotonic() + 60
    while not path.exists():
        if time.monotonic() > deadline:
            raise TimeoutError
        time.sleep(0.02)


def main():
    folder, role, operation, *args = sys.argv[1:]
    folder = Path(folder)
    if operation == "probe":
        diagnostic("start")
    if Path(sys.executable) != Path(os.environ["AT_INTERPRETER"]):
        diagnostic("interpreter_mismatch")
        raise RuntimeError("unexpected interpreter")
    identity = {"pid": os.getpid(), "role": int(role)}
    if os.name == "nt":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from windows_job import join_runtime
        sys.path.pop(0)
        identity["created_filetime"] = join_runtime(os.environ["AT_JOB"] + role)
        if operation == "probe":
            diagnostic("joined")
    else:
        identity["created_ticks"] = int(Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()[19])
    if operation == "probe" and role == "2":
        listener = socket.socket()
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        identity["port"] = listener.getsockname()[1]
    ready = folder / role
    ready.with_suffix(".tmp").write_text(json.dumps(identity), encoding="ascii")
    ready.with_suffix(".tmp").replace(ready)
    wait_for(folder / (role + ".go"))

    if operation == "venv":
        import venv
        venv.EnvBuilder(with_pip=False, symlinks=False).create(args[0])
        return
    if operation == "probe":
        if role == "2":
            wait_for(folder / "release")
            listener.close()
        else:
            # Explicitly pass only these streams through each venv launcher.
            # In particular the grandchild must have a usable stderr on Windows.
            subprocess.run([sys.executable, "-I", "-S", "-B", __file__, str(folder),
                            str(int(role) + 1), "probe"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=sys.stderr, check=True, timeout=90)
        return

    import site
    site.main()
    target = Path(args.pop(0))
    if (Path(sys.prefix) != target or sys.prefix == sys.base_prefix
            or Path(sys.executable).parent.parent != target):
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
    sys.argv = ["pip", "--isolated", "--disable-pip-version-check", "--no-input", "--no-cache-dir", *args]
    runpy.run_module("pip", run_name="__main__")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        diagnostic("error", exc)
        raise
