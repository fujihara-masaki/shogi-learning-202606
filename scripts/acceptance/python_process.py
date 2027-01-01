"""Bind each real interpreter to its own job even when a venv launcher breaks inheritance."""
import json
import os
import re
import secrets
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

import children
import python_child
import storage
from copy_check import Failure, require

CHILD = Path(__file__).with_name("python_child.py").resolve()
GUARD_ERROR = "実 Python の PID・作成時刻・専用 Job 所属を確認できません"


def cfg_home(path):
    values = []
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if key.strip().lower() == "home" and sep:
            values.append(Path(value.strip()))
    require(len(values) == 1 and values[0].is_absolute() and ".." not in values[0].parts,
            "pyvenv.cfg の基盤 Python を確認できません")
    return values[0]


def windows_base(manager, base):
    # The Store's package-specific python.exe can be an App Execution Alias.
    # Keep the exact path known to the trusted launcher, never search PATH.
    require(base.name.lower() == "python.exe" and os.path.lexists(base),
            "管理用 Python の基盤が見つかりません")
    if manager.parent.name.lower() == "scripts":
        require(not os.path.lexists(manager.parent / "pyvenv.cfg")
                and cfg_home(manager.parent.parent / "pyvenv.cfg") == base.parent
                and not manager.parent.samefile(base.parent),
                "管理用 venv と基盤 Python の対応が不一致")
    require(not any(os.path.lexists(parent / "pyvenv.cfg")
                    for parent in (base.parent, base.parent.parent)),
            "別の venv を生成元には使用できません")


def trusted_base():
    # The controller still has the normal profile. The isolated creator may
    # report its launcher as _base_executable when known folders are hidden.
    base = Path(sys._base_executable or "")
    require(base.is_absolute() and ".." not in base.parts, "基盤 Python が不明です")
    if os.name == "nt":
        windows_base(Path(sys.executable), base)
    return dict(executable=str(base), **python_child.runtime())


def verify_home(target, base):
    cfg = target / "pyvenv.cfg"
    storage.validate(cfg, directory=False)
    require(not os.path.lexists(target / ("Scripts" if os.name == "nt" else "bin") / "pyvenv.cfg")
            and cfg_home(cfg) == Path(base["executable"]).parent,
            "専用 venv の home が管理側で確認した基盤と不一致")


def verify_windows(item, job, launcher_job, stack):
    import windows_job as win

    handle = win.observe(item["pid"])
    stack.callback(win.kernel.CloseHandle, handle)
    item.update(handle=handle.value, in_job=win.member(handle, job.handle), job_handle=job.handle.value)
    item["in_launcher_job"] = win.member(handle, win.HANDLE(launcher_job))
    item["observed_filetime"] = win.created(handle)
    require(item["in_job"] and item["created_filetime"] == item["observed_filetime"]
            and not win.exited(handle, 0), GUARD_ERROR)
    if "port" in item:
        require(win.listener_pids(item["port"]) == [item["pid"]], "Python 待受所有者が不一致")
    return handle


def wait_ready(child, folder, role):
    path = folder / str(role)
    deadline = time.monotonic() + 25
    while not path.is_file():
        code = child.poll()
        require(code is None, f"{GUARD_ERROR}。role={role} 通知前に起動元が終了 exit={code}")
        require(time.monotonic() < deadline, f"{GUARD_ERROR}。role={role} 通知待ち時間切れ（25秒）")
        time.sleep(0.02)
    storage.validate(path, directory=False)
    item = json.loads(path.read_text(encoding="ascii"))
    require(item["role"] == role and item["pid"] > 0, GUARD_ERROR)
    return item


def stopped_windows(jobs, handles, records, expected, entry):
    import windows_job as win

    entry["runtime_jobs_empty"] = False
    stopped = True
    for job in reversed(jobs):
        try:
            if job.active():
                job.terminate()
        except OSError as exc:
            entry["stop_error"] = api_error(exc)
            stopped = False
    deadline = time.monotonic() + children.STOP_SECONDS
    for item, handle in zip(records, handles):
        try:
            item["stopped"] = win.exited(handle, max(0, int((deadline - time.monotonic()) * 1000)))
            if "port" in item:
                item["released"] = item["pid"] not in win.listener_pids(item["port"])
                stopped &= item["released"]
            stopped &= item["stopped"]
        except OSError as exc:
            entry["stop_error"] = api_error(exc)
            stopped = False
    while any(job.active() for job in jobs):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.02)
    entry["runtime_jobs_empty"] = True
    return stopped and len(handles) == expected


# Child stderr may contain paths, arbitrary launcher output and tracebacks.
# Read bounded, strictly formatted status lines for diagnostics only.
EVENT = re.compile(rb"AT2B role=[012] pid=\d+ step=(?:start|joined|interpreter_mismatch|error) "
                   rb"api=(?:-|OpenJobObjectW|AssignProcessToJobObject|GetProcessTimes) "
                   rb"winerror=(?:None|-?\d+) errno=(?:None|-?\d+) child_exit=(?:None|-?\d+)")
PATH_EVENT = re.compile(rb"AT2B path role=[012] expected=(?:windowsapps|localcache|temp|other) "
                        rb"actual=(?:windowsapps|localcache|temp|other) lexical=[01] resolved=[01x] "
                        rb"layout=[01] file=[01x] bin=[01x] root=[01x] cfg=[01x] private=[01x]")
BASE_EVENT = re.compile(rb"AT2B base role=[012] source=(?:windowsapps|localcache|temp|other) "
                        rb"isolated=(?:base|launcher|other) runtime=[01]")
SITE_EVENT = re.compile(rb"AT2B site prefix=[01] packages=[01] pip=(?:absent|local|outside)")
EVENTS = (EVENT, PATH_EVENT, BASE_EVENT, SITE_EVENT)


def api_error(exc):
    return (f"api={getattr(exc, 'api', '-')} winerror={getattr(exc, 'winerror', None)} "
            f"errno={getattr(exc, 'errno', None)}")


def diagnosis(entry, operation, log):
    lines = [f"Python {operation} role={entry.get('role')} phase={entry.get('phase')} "
             f"launcher_pid={entry.get('pid')} exit={entry.get('exit_code')} "
             f"launcher_stopped={entry.get('launcher_stopped')} "
             f"runtime_jobs_empty={entry.get('runtime_jobs_empty')} stopped={entry.get('stopped')}"]
    for item in entry["interpreters"]:
        lines.append(" ".join(f"{k}={item.get(k)}" for k in (
            "role", "pid", "created_filetime", "observed_filetime", "in_job", "in_launcher_job",
            "stopped", "released")))
    for key in ("api_error", "stop_error"):
        if key in entry:
            lines.append(f"{key} {entry[key]}")
    if log is None:
        return "\n".join(lines)
    try:
        storage.validate(log, directory=False)
        with log.open("rb") as stream:
            lines.append(f"stderr_bytes={log.stat().st_size}")
            for line in stream.read(8192).splitlines():
                if len(line) <= 180 and any(event.fullmatch(line) for event in EVENTS):
                    lines.append(line.decode("ascii"))
    except (OSError, ValueError):
        lines.append("stderr unavailable")
    return "\n".join(lines)


@contextmanager
def managed(python, operation, args, cwd, env, entry, checkpoint, folder, *, before_release, **streams):
    """Gate even the venv/seed commands. Job handles stay with the controller."""
    folder.mkdir(mode=0o700)
    storage.validate(folder)
    with ExitStack() as stack:
        local_log = "errors" not in streams
        if local_log:
            streams["errors"] = stack.enter_context((folder / "stderr.log").open("xb"))
        try:
            with _launch(python, operation, args, cwd, env, entry, checkpoint, folder,
                         before_release=before_release, **streams) as child:
                yield child
            if operation == "probe":
                require(child.returncode == 0, "実 Python の子・孫の正常終了を確認できません")
                require(entry["stopped"], GUARD_ERROR, 6)
        except Exception as exc:
            if isinstance(exc, OSError):
                entry["api_error"] = api_error(exc)
            log_name = getattr(streams["errors"], "name", None)
            log = Path(log_name) if isinstance(log_name, (str, Path)) else None
            entry["diagnostic"] = diagnosis(entry, operation, log)
            exc.add_note(entry["diagnostic"])
            if local_log:
                exc.add_note(f"標準エラー（ローカル限定） {folder / 'stderr.log'}")
            raise


@contextmanager
def _launch(python, operation, args, cwd, env, entry, checkpoint, folder, *, before_release, **streams):
    entry.update(role=0, phase="interpreter", interpreters=[])
    base = trusted_base()
    env = dict(env, AT_INTERPRETER=str(python), AT_BASE=json.dumps(base))
    if operation == "venv":
        require(Path(python) == Path(sys.executable), "管理用 Python が不一致")
    else:
        python = Path(python)
        verify_home(python.parent.parent, base)
        # Like CPython's EnvBuilder (bpo-45337), launch the real path on
        # Windows. Bind both views to the same private venv before execution.
        ids = python_child.venv_ids(python)
        if os.name == "nt":
            python = python.resolve(strict=True)
            require(python_child.venv_ids(python) == ids, "専用 venv の転送先が不一致")
        env["AT_VENV_IDS"] = json.dumps(ids)
    count = 3 if operation == "probe" else 1
    argv = [str(python), "-I", "-S", "-B", str(CHILD), str(folder), "0", operation, *args]
    expected = 1
    jobs, handles = [], []
    records = entry["interpreters"]
    with ExitStack() as stack:
        if os.name == "nt":
            import windows_job as win
            prefix = "Local\\ShogiAT-" + secrets.token_hex(24) + "-"
            env = dict(env, AT_JOB=prefix)
            for role in range(count):
                entry.update(role=role, phase="create_job")
                job = win.Job(prefix + str(role))
                stack.callback(job.close)
                jobs.append(job)
        try:
            entry.update(role=0, phase="launch")
            with children.managed(argv, cwd, env, entry, checkpoint, **streams) as child:
                try:
                    for role in range(count):
                        entry.update(role=role, phase="wait_ready")
                        item = wait_ready(child, folder, role)
                        entry["phase"] = "verify"
                        records.append(item)
                        if jobs:
                            handles.append(verify_windows(item, jobs[role], entry["job_handle"], stack))
                        else:
                            item["group"] = os.getpgid(item["pid"])
                            require(item["group"] == child.pid, "Python プロセス群が不一致")
                        entry["phase"] = "before_release"
                        checkpoint()
                        before_release()
                        # Only a released probe can start its next interpreter.
                        # Count it before touching the file, even if interrupted.
                        expected = min(role + 2, count)
                        (folder / f"{role}.go").touch(exist_ok=False)
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    if isinstance(exc, OSError):
                        entry["api_error"] = api_error(exc)
                    raise Failure(GUARD_ERROR) from None
                if operation == "pytest":
                    def release_scripts():
                        role = len(records)
                        if not (folder / str(role)).is_file():
                            return
                        item = wait_ready(child, folder, role)
                        records.append(item)
                        if jobs:
                            handles.append(verify_windows(item, jobs[0], entry["job_handle"], stack))
                        else:
                            item["group"] = os.getpgid(item["pid"])
                            require(item["group"] == child.pid, GUARD_ERROR)
                        checkpoint()
                        before_release()
                        (folder / f"{role}.go").touch(exist_ok=False)
                    child.release_scripts = release_scripts
                entry["phase"] = "running"
                yield child
                if operation == "venv" and child.returncode == 0:
                    entry["phase"] = "verify_home"
                    verify_home(Path(args[0]), base)
        finally:
            entry["launcher_stopped"] = entry.get("stopped")
            if operation == "pytest" and jobs:
                # An interrupted launcher may not yet have reported its real interpreter.
                expected += len(list(folder.glob("*.pending")))
            if jobs and "pid" in entry:
                with children.defer_interrupt():
                    started = time.monotonic()
                    try:
                        confirmed = stopped_windows(jobs, handles, records, expected, entry)
                    except OSError as exc:
                        entry["stop_error"] = api_error(exc)
                        confirmed = False
                    entry["runtime_stop_seconds"] = round(time.monotonic() - started, 3)
                    entry["stopped"] = confirmed and entry.get("stopped", False)


def probe(python, cwd, env, entry, checkpoint, folder, *, before_release, mode="normal", ready=None,
          **streams):
    with managed(python, "probe", [], cwd, env, entry, checkpoint, folder,
                 before_release=before_release, output=subprocess.DEVNULL, **streams) as child:
        if ready:
            ready(entry["interpreters"][-1])
        if mode == "interrupt":
            raise KeyboardInterrupt
        if mode == "timeout":
            child.wait(timeout=0.1)
            raise Failure("時間切れを再現できません")
        (folder / "release").touch(exist_ok=False)
        child.wait(timeout=25)
