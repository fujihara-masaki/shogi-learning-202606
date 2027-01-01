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


def close_job(job, entry):
    try:
        job.close()
    except OSError as exc:
        entry.update(stopped=False, stop_error=api_error(exc))


def verify_windows(item, job, launcher_job, stack):
    import windows_job as win

    handle = win.observe(item["pid"])
    stack.callback(win.kernel.CloseHandle, handle)
    item.update(handle=handle.value, in_job=win.member(handle, job.handle), job_handle=job.handle.value)
    item["in_launcher_job"] = win.member(handle, win.HANDLE(launcher_job))
    item["observed_filetime"] = win.created(handle)
    require(item["in_job"] and item["created_filetime"] == item["observed_filetime"]
            and win.check(win.kernel.GetProcessId(handle), "GetProcessId") == item["pid"]
            and not win.exited(handle, 0), GUARD_ERROR)
    item["verified"] = True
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
    item = read_event(path, role)
    require(item.get("pid", 0) > 0, GUARD_ERROR)
    return item


def read_event(path, role):
    storage.validate(path, directory=False)
    require(path.stat().st_size <= 1024, GUARD_ERROR)
    event = json.loads(path.read_text(encoding="ascii"))
    require(isinstance(event, dict) and type(event.get("role")) is int and event["role"] == role,
            GUARD_ERROR)
    # Never echo arbitrary text from a child into the controller log.
    for key, value in event.items():
        if key in ("had_job", "in_pytest_job"):
            require(type(value) is bool, GUARD_ERROR)
        elif key in ("pid", "created_filetime", "created_ticks", "port", "role"):
            require(type(value) is int and (key == "role" or value > 0), GUARD_ERROR)
        elif key in ("winerror", "errno"):
            require(value is None or type(value) is int, GUARD_ERROR)
        elif key == "api":
            require(value in (None, "OpenJobObjectW", "AssignProcessToJobObject",
                              "GetProcessTimes", "IsProcessInJob"), GUARD_ERROR)
        elif key == "phase":
            require(value in ("launch", "before_ready"), GUARD_ERROR)
        else:
            raise Failure(GUARD_ERROR)
    return event


def verify_group(item, child):
    pid = item["pid"]
    item["group"] = os.getpgid(pid)
    ticks = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    require(item["group"] == child.pid and item["created_ticks"] == int(ticks), GUARD_ERROR)
    item["verified"] = True


class ScriptGate:
    """One outstanding sequential CLI. Reserve and journal its job before Popen."""
    def __init__(self, entry, folder, jobs, prefix, stack, handles, checkpoint, before_release):
        self.entry, self.folder, self.jobs, self.prefix = entry, folder, jobs, prefix
        self.stack, self.handles = stack, handles
        self.checkpoint, self.before_release = checkpoint, before_release
        self.launchers = []
        self.started = 0
        entry.update(cli_launchers=[], expected_interpreters=1)

    def error(self, role):
        path = self.folder / f"{role}.error"
        if path.is_file():
            self.entry["startup_error"] = read_event(path, role)
            return True
        return False

    def poll(self, child):
        entry = self.entry
        role = len(entry["interpreters"])
        pending = self.folder / f"{role}.pending"
        if self.started < role and not pending.is_file():
            return
        try:
            if self.started < role:
                entry.update(role=role, phase="request", expected_interpreters=role + 1)
                storage.validate(pending, directory=False)
                if self.jobs:
                    import windows_job as win
                    with children.defer_interrupt():
                        job = win.Job(self.prefix + str(role))
                        self.stack.callback(close_job, job, entry)
                        self.jobs.append(job)
                self.checkpoint()
                self.before_release()
                self.started = role
                self.deadline = time.monotonic() + 25
                (self.folder / f"{role}.start").touch(exist_ok=False)
            entry["phase"] = "wait_ready"
            require(not self.error(role), f"Python CLI role={role} 実体通知前に起動失敗")
            require(time.monotonic() < self.deadline, f"Python CLI role={role} 通知待ち時間切れ")
            if self.jobs and len(self.launchers) < role:
                path = self.folder / f"{role}.launcher"
                if not path.is_file():
                    return
                launcher = read_event(path, role)
                entry["cli_launchers"].append(launcher)
                self.launchers.append(verify_windows(launcher, self.jobs[0], entry["job_handle"], self.stack))
            if not (self.folder / str(role)).is_file():
                if self.jobs:
                    import windows_job as win
                    require(not win.exited(self.launchers[-1], 0),
                            f"Python CLI role={role} 実体通知前にランチャー終了")
                return
            item = wait_ready(child, self.folder, role)
            entry["interpreters"].append(item)
            entry["phase"] = "verify"
            if self.jobs:
                self.handles.append(verify_windows(item, self.jobs[role], entry["job_handle"], self.stack))
            else:
                verify_group(item, child)
            entry["phase"] = "before_release"
            self.checkpoint()
            self.before_release()
            (self.folder / f"{role}.go").touch(exist_ok=False)
            item["authorized"] = True
            entry["phase"] = "running"
        except (OSError, ValueError, KeyError, TypeError) as exc:
            if isinstance(exc, OSError):
                entry["api_error"] = api_error(exc)
            raise Failure(f"Python CLI role={role} {GUARD_ERROR}") from None

    def reconcile(self):
        # Count even a request made just before interruption, and never lose a
        # previously observed role if its control file disappears.
        entry = self.entry
        pending = {p.name for p in self.folder.glob("*.pending")}
        expected = max(entry["expected_interpreters"], 1 + len(pending))
        entry.update(pending_count=len(pending), expected_interpreters=expected)
        for role in range(1, expected):
            if self.error(role):
                return False
        return (pending == {f"{role}.pending" for role in range(1, expected)}
                and self.started == expected - 1
                and all((self.folder / f"{i}.start").is_file() for i in range(1, expected))
                and all((self.folder / f"{i}.go").is_file() == bool(item.get("authorized"))
                        for i, item in enumerate(entry["interpreters"])))


def stopped_windows(jobs, handles, records, expected, entry, launchers=()):
    import windows_job as win

    deadline = time.monotonic() + children.STOP_SECONDS
    states = entry["runtime_jobs"] = [dict(role=i, active=None) for i in range(len(jobs))]
    entry["runtime_jobs_empty"] = False
    stopped = True
    for state, job in reversed(list(zip(states, jobs))):
        try:
            state["before"] = job.active()
            if state["before"]:
                job.terminate()
        except OSError as exc:
            state["error"] = entry["stop_error"] = api_error(exc)
            stopped = False
    for items, pins in ((records, handles), (entry.get("cli_launchers", []), launchers)):
        for item, handle in zip(items, pins):
            try:
                item["same_pid"] = win.check(win.kernel.GetProcessId(handle), "GetProcessId") == item["pid"]
                item["same_creation"] = win.created(handle) == item["created_filetime"]
                ms = max(0, int((deadline - time.monotonic()) * 1000))
                item["signaled"] = win.exited(handle, ms)
                if not item["signaled"]:
                    entry["runtime_timeout"] = True
                item["stopped"] = (item["verified"] and item["same_pid"] and item["same_creation"]
                                   and item["signaled"] and time.monotonic() <= deadline)
                if "port" in item:
                    item["released"] = item["pid"] not in win.listener_pids(item["port"])
                    stopped &= item["released"]
                stopped &= item["stopped"]
            except OSError as exc:
                item["stop_error"] = entry["stop_error"] = api_error(exc)
                stopped = False
    for state, job in zip(states, jobs):
        try:
            while True:
                state["active"] = job.active()
                left = deadline - time.monotonic()
                if left <= 0:
                    entry["runtime_timeout"] = True
                    stopped = False
                    break
                if not state["active"]:
                    break
                time.sleep(min(0.02, left))
        except OSError as exc:
            state["active"] = None
            state["error"] = entry["stop_error"] = api_error(exc)
            stopped = False
    entry["runtime_jobs_empty"] = all(s["active"] == 0 for s in states)
    return (stopped and entry["runtime_jobs_empty"] and len(handles) == len(records) == expected
            and len(launchers) == len(entry.get("cli_launchers", [])))


def finish_python(entry, jobs, handles, expected, gate):
    records = entry["interpreters"]
    entry["launcher_stopped"] = entry.get("stopped")
    entry["stopped"] = False
    entry["expected_interpreters"] = max(expected, entry.get("expected_interpreters", 0))
    if jobs:
        started = time.monotonic()
        confirmed = stopped_windows(jobs, handles, records, entry["expected_interpreters"], entry,
                                    gate.launchers if gate else ())
        entry["runtime_stop_seconds"] = round(time.monotonic() - started, 3)
    else:
        confirmed = entry["launcher_stopped"] is True
        for item in records:
            item["stopped"] = confirmed and item.get("verified", False)
    entry.update(observed_interpreters=len(records),
                 verified_interpreters=sum(bool(i.get("verified")) for i in records),
                 released_interpreters=sum(bool(i.get("authorized")) for i in records),
                 stopped_interpreters=sum(bool(i.get("stopped")) for i in records))
    consistent = not gate or gate.reconcile()
    expected = entry["expected_interpreters"]
    if not consistent or len(records) < expected:
        entry["runtime_problem"] = "before_ready" if len(records) < expected else "request_mismatch"
    elif entry["verified_interpreters"] != expected:
        entry["runtime_problem"] = "identity"
    elif not confirmed or entry["stopped_interpreters"] != expected:
        entry["runtime_problem"] = "stop_after_ready"
    elif gate and jobs and (len(jobs) != expected or len(gate.launchers) != expected - 1):
        entry["runtime_problem"] = "launcher_mismatch"
    elif gate and entry.get("exit_code") == 0 and entry["released_interpreters"] != expected:
        entry["runtime_problem"] = "release_mismatch"
    else:
        entry["stopped"] = entry["launcher_stopped"] is True
        if not entry["stopped"]:
            entry["runtime_problem"] = "launcher_stop"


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
    if operation == "pytest":
        lines.append(" ".join(f"{k}={entry.get(k)}" for k in (
            "pending_count", "expected_interpreters", "observed_interpreters", "verified_interpreters",
            "released_interpreters", "stopped_interpreters", "in_job", "job_processes", "job_active",
            "runtime_problem",
            "runtime_timeout", "runtime_stop_seconds", "startup_error")))
    for kind in ("interpreters", "cli_launchers", "runtime_jobs"):
        for item in entry.get(kind, []):
            keys = ("role", "before", "active", "error") if kind == "runtime_jobs" else (
                "role", "pid", "created_filetime", "observed_filetime", "had_job", "in_pytest_job",
                "in_job", "in_launcher_job", "authorized", "same_pid", "same_creation", "signaled",
                "stopped", "released", "stop_error")
            lines.append(kind + " " + " ".join(f"{k}={item.get(k)}" for k in keys if k in item))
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
        except BaseException as exc:
            if isinstance(exc, OSError):
                entry["api_error"] = api_error(exc)
            log_name = getattr(streams["errors"], "name", None)
            log = Path(log_name) if isinstance(log_name, (str, Path)) else None
            entry["diagnostic"] = diagnosis(entry, operation, None if operation == "pytest" else log)
            exc.add_note(entry["diagnostic"])
            if local_log:
                exc.add_note(f"標準エラー（ローカル限定） {folder / 'stderr.log'}")
            raise
        else:
            if operation == "pytest":
                entry["diagnostic"] = diagnosis(entry, operation, None)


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
    gate = prefix = None
    records = entry["interpreters"]
    with ExitStack() as stack:
        if os.name == "nt":
            import windows_job as win
            prefix = "Local\\ShogiAT-" + secrets.token_hex(24) + "-"
            env = dict(env, AT_JOB=prefix)
            for role in range(count):
                entry.update(role=role, phase="create_job")
                with children.defer_interrupt():
                    job = win.Job(prefix + str(role))
                    stack.callback(close_job, job, entry)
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
                            verify_group(item, child)
                        entry["phase"] = "before_release"
                        checkpoint()
                        before_release()
                        # Only a released probe can start its next interpreter.
                        # Count it before touching the file, even if interrupted.
                        expected = min(role + 2, count)
                        (folder / f"{role}.go").touch(exist_ok=False)
                        item["authorized"] = True
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    if isinstance(exc, OSError):
                        entry["api_error"] = api_error(exc)
                    raise Failure(GUARD_ERROR) from None
                if operation == "pytest":
                    gate = ScriptGate(entry, folder, jobs, prefix, stack, handles, checkpoint, before_release)
                    child.release_scripts = lambda: gate.poll(child)
                entry["phase"] = "running"
                yield child
                if operation == "venv" and child.returncode == 0:
                    entry["phase"] = "verify_home"
                    verify_home(Path(args[0]), base)
        finally:
            if "pid" in entry:
                with children.defer_interrupt():
                    try:
                        finish_python(entry, jobs, handles, expected, gate)
                    except (OSError, ValueError, KeyError, TypeError, Failure) as exc:
                        entry.update(stop_error=api_error(exc), stopped=False, runtime_problem="observation")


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
