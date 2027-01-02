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


def runtime():
    image = ""
    if os.name == "nt":
        import _winapi
        image = _winapi.GetModuleFileName(0)
        if not image or len(image) >= 259:
            raise RuntimeError("cannot identify loaded Python image")
    return {"prefix": sys.base_prefix, "version": sys.version, "image": image}


def check_runtime(role):
    base = json.loads(os.environ["AT_BASE"])
    source = Path(base.pop("executable"))
    isolated = Path(sys._base_executable or "")
    relation = ("base" if isolated == source else
                "launcher" if isolated == Path(sys.executable) else "other")
    matched = runtime() == base
    print(f"AT2B base role={role} source={location(source)} isolated={relation} runtime={int(matched)}",
          file=sys.stderr, flush=True)
    if not matched or not source.is_absolute():
        raise RuntimeError("unexpected base Python runtime")
    return source


def create_venv(target, source):
    import venv

    class Builder(venv.EnvBuilder):
        def ensure_directories(self, env_dir):
            context = super().ensure_directories(env_dir)
            # CPython uses python_dir for both home and the launcher copy
            # source. Bind them together before create_configuration/setup_python.
            if Path(context.python_exe) != Path(source.name):
                raise RuntimeError("unexpected Python executable name")
            context.executable = str(source)
            context.python_dir = str(source.parent)
            return context

    Builder(with_pip=False, symlinks=False).create(target)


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


def check_site(target, empty):
    import importlib.util
    import site

    site.main()
    import sysconfig
    root = target.resolve(strict=True)
    prefix = (target.samefile(sys.prefix) and target.samefile(sys.exec_prefix)
              and not target.samefile(sys.base_prefix)
              and target.samefile(Path(sys.executable).parent.parent)
              and file_id(target, True) == json.loads(os.environ["AT_VENV_IDS"])["root"])
    paths = sysconfig.get_paths()
    packages = {Path(paths[key]).resolve(strict=True) for key in ("purelib", "platlib")}
    visible = {Path(path).resolve(strict=True) for path in sys.path
               if Path(path).name.lower() in ("site-packages", "dist-packages")}
    private = (not site.ENABLE_USER_SITE and packages == visible
               and all(path.is_relative_to(root) for path in packages)
               and Path(paths["scripts"]).samefile(Path(sys.executable).parent))
    spec = importlib.util.find_spec("pip")
    pip = "absent" if spec is None else "outside"
    if spec and spec.origin and Path(spec.origin).resolve(strict=True).parent.parent in packages:
        pip = "local"
    print(f"AT2B site prefix={int(prefix)} packages={int(private)} pip={pip}", file=sys.stderr, flush=True)
    if not prefix or not private or pip != ("absent" if empty else "local"):
        raise RuntimeError("unexpected venv site or pip destination")
    return packages


def publish(path, fields):
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("x", encoding="ascii") as stream:
        json.dump(fields, stream)
    tmp.replace(path)


def startup_error(folder, role, phase, exc, identity):
    # The CLI owns both streams. Send a bounded error record over the control channel.
    try:
        publish(folder / f"{role}.error", dict(identity, role=role, phase=phase,
                error_ns=time.perf_counter_ns(),
                api=getattr(exc, "api", None), winerror=getattr(exc, "winerror", None),
                errno=getattr(exc, "errno", None)))
    except Exception:
        pass  # No ready notification still blocks release and a successful stop.


def guard_scripts(folder):
    """Request a fresh role job before starting each backend CLI launcher."""
    import itertools
    sequence = itertools.count(1)
    if os.name == "nt":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from windows_job import launch_cli
        sys.path.pop(0)

    class ScriptProcess(subprocess.Popen):
        def _execute_child(self, *args, **kwargs):
            if os.name == "nt" and hasattr(self, "_cli"):
                return launch_cli(self, self._job_name, self._cli, *args, **kwargs)
            return super()._execute_child(*args, **kwargs)

        def __init__(self, args, *positional, **kwargs):
            if not (isinstance(args, (list, tuple)) and args and Path(args[0]) == Path(sys.executable)):
                super().__init__(args, *positional, **kwargs)
                return
            if len(args) < 2 or not str(args[1]).endswith(".py"):
                raise RuntimeError("unsupported Python child")
            role = next(sequence)
            (folder / f"{role}.pending").touch(exist_ok=False)
            self._cli = dict(role=role)
            try:
                wait_for(folder / f"{role}.start")
                if os.name == "nt":
                    self._job_name = os.environ["AT_JOB"] + "L" + str(role)
                command = [sys.executable, "-I", "-S", "-B", __file__, str(folder), str(role),
                           "script", os.environ["AT_INTERPRETER_ROOT"], *args[1:]]
                super().__init__(command, *positional, **kwargs)
                if os.name == "nt":
                    publish(folder / f"{role}.launcher", self._cli)
            except BaseException as exc:
                startup_error(folder, role, "launch", exc, self._cli)
                raise

    subprocess.Popen = ScriptProcess


def main(role, identity=None):
    folder, _, operation, *args = sys.argv[1:]
    folder = Path(folder)
    if operation == "probe":
        diagnostic(role, "start")
    from contextlib import redirect_stderr
    from io import StringIO
    # Do not mix management diagnostics with the application's captured CLI output.
    with redirect_stderr(StringIO() if operation == "script" else sys.stderr):
        source = check_runtime(role)
        check_interpreter(role, operation, args)
    if identity is None:
        identity = {"pid": os.getpid(), "role": role}
    if os.name == "nt":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from windows_job import join_runtime
        sys.path.pop(0)
        if operation == "script":
            prefix = os.environ["AT_JOB"]
            identity["created_filetime"] = join_runtime(prefix + str(role), parent=prefix + "0",
                                                       status=identity)
        else:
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
    if operation == "script":
        identity["ready_ns"] = time.perf_counter_ns()
    publish(folder / str(role), identity)
    wait_for(folder / f"{role}.go")

    if operation == "venv":
        create_venv(args[0], source)
        return
    if operation == "probe":
        if role == 0:
            check_site(Path(os.environ["AT_INTERPRETER"]).parent.parent, empty=True)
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

    target = Path(args.pop(0))
    with redirect_stderr(StringIO() if operation == "script" else sys.stderr):
        packages = check_site(target, empty=operation == "seed")
    if operation == "pytest":
        os.environ["AT_INTERPRETER_ROOT"] = str(target)
        guard_scripts(folder)
        # pytest's optional *current shortcuts are links into tmp_path.
        # Keep the Windows no-link policy even on hosts with symlink rights.
        scratch = Path(os.environ["TEMP"])

        def avoid_shortcuts(event, args):
            if event == "os.symlink":
                dest = Path(os.fsdecode(args[1]))
                if dest.is_relative_to(scratch) and dest.name.endswith("current"):
                    raise PermissionError("temporary links disabled")

        sys.addaudithook(avoid_shortcuts)
        sys.path.insert(0, os.getcwd())
        sys.argv = ["pytest", *args]
        runpy.run_module("pytest", run_name="__main__", alter_sys=True)
        return
    if operation == "script":
        sys.path.insert(0, str(Path(args[0]).resolve().parent))
        sys.argv = args
        runpy.run_path(args[0], run_name="__main__")
        return
    if operation == "seed":
        # Use ensurepip's bundled wheel in this very process. No unguarded
        # ensurepip subprocess and no package installation in the manager.
        import ensurepip
        wheel, = (Path(ensurepip.__file__).parent / "_bundled").glob("pip-*.whl")
        sys.path.insert(0, str(wheel))
        args = ["install", "--no-index", "--no-deps", str(wheel)]
    elif operation == "versions":
        import importlib.metadata
        installed = []
        for dist in importlib.metadata.distributions():
            if Path(dist.locate_file("")).resolve(strict=True) not in packages:
                raise RuntimeError("package outside dedicated venv")
            installed.append([dist.metadata["Name"], dist.version])
        print(json.dumps([sys.version.split()[0], installed]))
        return
    elif operation != "pip":
        raise ValueError
    run_pip(args)


def run_pip(args):
    sys.argv = ["pip", "--isolated", "--disable-pip-version-check", "--no-input", "--no-cache-dir", *args]
    # Match ensurepip: pip must see its module path, not a Windows pip launcher.
    runpy.run_module("pip", run_name="__main__", alter_sys=True)


def run():
    role = int(sys.argv[2])  # pip replaces sys.argv and may then raise.
    if sys.argv[3:4] == ["script"]:
        folder = Path(sys.argv[1])
        identity = dict(pid=os.getpid(), role=role)
        try:
            main(role, identity)
        except BaseException as exc:
            if (folder / f"{role}.go").exists():
                raise  # Preserve the application exception or SystemExit unchanged.
            startup_error(folder, role, "before_ready", exc, identity)
            raise SystemExit(125) from None
        return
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
