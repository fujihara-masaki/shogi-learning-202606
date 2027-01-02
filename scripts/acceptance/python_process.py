"""Bind each real interpreter to its own job even when a venv launcher breaks inheritance."""
import json
import os
import re
import secrets
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace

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


def trace(entry, role, step):
    entry.setdefault("timeline", []).append(dict(role=role, step=step, ns=time.perf_counter_ns()))


def close_job(job, entry, role, kind):
    try:
        job.close()
        trace(entry, role, kind + "_closed")
    except OSError as exc:
        entry.update(stopped=False, stop_error=api_error(exc))


def close_pin(win, handle, item, entry):
    try:
        win.check(win.kernel.CloseHandle(handle), "CloseHandle")
        item["handle_closed"] = True
    except OSError as exc:
        item["handle_closed"] = False
        if entry is not None:
            entry.update(stopped=False, stop_error=api_error(exc))


def verify_windows(item, job, launcher_job, stack, pins=None, *, parent=None, entry=None):
    import windows_job as win

    item.update(verified=False, stopped=False)
    with children.defer_interrupt():
        handle = win.observe(item["pid"])
        stack.callback(close_pin, win, handle, item, entry)
        if pins is not None:
            pins.append(handle)  # Even failed membership checks must reach the final wait.
    item.update(handle=handle.value, job_handle=job.handle.value)
    item["in_job"] = win.member(handle, job.handle)
    item["in_launcher_job"] = win.member(handle, win.HANDLE(launcher_job))
    if parent is not None:
        item["in_pytest_job"] = win.member(handle, parent.handle)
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


CHILD_TIMES = ("launcher_open_ns", "launcher_create_ns", "launcher_assigned_ns", "parent_open_ns",
               "parent_query_ns", "runtime_open_ns", "runtime_assign_ns", "runtime_assigned_ns",
               "ready_ns", "error_ns")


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
        elif key in ("pid", "created_filetime", "created_ticks", "port", "role", *CHILD_TIMES):
            require(type(value) is int and (key == "role" or value > 0), GUARD_ERROR)
        elif key in ("winerror", "errno"):
            require(value is None or type(value) is int, GUARD_ERROR)
        elif key == "api":
            require(value in (None, "OpenJobObjectW", "AssignProcessToJobObject",
                              "GetProcessTimes", "IsProcessInJob", "InitializeProcThreadAttributeList",
                              "UpdateProcThreadAttribute", "CreateProcessW", "CloseHandle"), GUARD_ERROR)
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
    """Reserve two independent jobs per Windows CLI, before any CreateProcessW."""
    def __init__(self, entry, folder, jobs, prefix, stack, handles, checkpoint, before_release, audit=None):
        self.audit = audit
        self.entry, self.folder, self.jobs, self.prefix = entry, folder, jobs, prefix
        self.stack, self.handles = stack, handles
        self.checkpoint, self.before_release = checkpoint, before_release
        self.launchers, self.launcher_jobs = [], []
        self.started = 0
        entry.update(cli_launchers=[], expected_interpreters=1, startup_errors=[])

    def error(self, role):
        path = self.folder / f"{role}.error"
        if not path.is_file():
            return False
        item = read_event(path, role)
        # Distinguish the three named opens even when they return the same error.
        if item.get("api") == "OpenJobObjectW":
            item["open_target"] = ("launcher" if item.get("phase") == "launch" else
                                   "runtime" if "runtime_open_ns" in item else
                                   "pytest" if "parent_open_ns" in item else "unknown")
        if item not in self.entry["startup_errors"]:
            self.entry["startup_errors"].append(item)
            self.entry.setdefault("startup_error", item)
            trace(self.entry, role, "error_collected")
        return True

    def request(self, role, pending):
        entry = self.entry
        entry.update(role=role, phase="request", expected_interpreters=role + 1)
        storage.validate(pending, directory=False)
        if self.audit:
            self.audit.cli(role, "request")
        if self.jobs:
            import windows_job as win
            with children.defer_interrupt():
                for group, key, kind in ((self.jobs, "", "runtime"), (self.launcher_jobs, "L", "launcher")):
                    job = win.Job(self.prefix + key + str(role))
                    self.stack.callback(close_job, job, entry, role, kind)
                    group.append(job)
                    trace(entry, role, kind + "_created")
        self.checkpoint()
        self.before_release()
        self.started = role
        self.deadline = time.monotonic() + 25
        trace(entry, role, "start")
        (self.folder / f"{role}.start").touch(exist_ok=False)

    def pin_launcher(self, role):
        launcher = read_event(self.folder / f"{role}.launcher", role)
        self.entry["cli_launchers"].append(launcher)
        verify_windows(launcher, self.launcher_jobs[role - 1], self.entry["job_handle"],
                       self.stack, self.launchers, parent=self.jobs[0], entry=self.entry)
        trace(self.entry, role, "launcher_verified")
        return launcher

    def poll(self, child):
        entry = self.entry
        role = len(entry["interpreters"])
        pending = self.folder / f"{role}.pending"
        if self.started < role and not pending.is_file():
            return
        try:
            if self.started < role:
                self.request(role, pending)
            entry["phase"] = "wait_ready"
            require(not self.error(role), f"Python CLI role={role} 実体通知前に起動失敗")
            require(time.monotonic() < self.deadline, f"Python CLI role={role} 通知待ち時間切れ")
            if self.jobs:
                import windows_job as win
                if len(self.launchers) < role:
                    if not (self.folder / f"{role}.launcher").is_file():
                        return
                    entry["phase"] = "verify_launcher"
                    launcher = self.pin_launcher(role)
                    self.checkpoint()
                    self.before_release()
                    entry["phase"] = "resume_launcher"
                    trace(entry, role, "resume")
                    win.resume(SimpleNamespace(pid=launcher["pid"]))
                    launcher["resumed"] = True
                entry["phase"] = "wait_ready"
                require(not win.exited(self.launchers[-1], 0),
                        f"Python CLI role={role} 実体通知前にランチャー終了")
            if not (self.folder / str(role)).is_file():
                return
            item = wait_ready(child, self.folder, role)
            entry["interpreters"].append(item)
            entry["phase"] = "verify"
            if self.jobs:
                verify_windows(item, self.jobs[role], entry["job_handle"], self.stack, self.handles, entry=self.entry)
                item["in_cli_launcher_job"] = win.member(self.handles[-1], self.launcher_jobs[-1].handle)
            else:
                verify_group(item, child)
            trace(entry, role, "runtime_verified")
            if self.audit:
                self.audit.cli(role, "verified")
            entry["phase"] = "before_release"
            self.checkpoint()
            self.before_release()
            if self.jobs:
                require(not win.exited(self.launchers[-1], 0) and not win.exited(self.handles[-1], 0),
                        f"Python CLI role={role} 実行許可前に終了")
            with children.defer_interrupt():
                trace(entry, role, "authorize")
                (self.folder / f"{role}.go").touch(exist_ok=False)
                item["authorized"] = True
            entry["phase"] = "running"
        except (OSError, ValueError, KeyError, TypeError) as exc:
            if isinstance(exc, OSError):
                entry["api_error"] = api_error(exc)
            raise Failure(f"Python CLI role={role} {GUARD_ERROR}") from None

    def closing(self):
        # Last chance to pin already published identities with the original
        # launcher Job still open. Never resume or authorize during cleanup.
        role = self.started
        if not role or not self.jobs:
            return
        try:
            if len(self.entry["cli_launchers"]) < role and (self.folder / f"{role}.launcher").is_file():
                self.pin_launcher(role)
            path = self.folder / str(role)
            if len(self.entry["interpreters"]) == role and path.is_file():
                item = read_event(path, role)
                self.entry["interpreters"].append(item)
                verify_windows(item, self.jobs[role], self.entry["job_handle"], self.stack, self.handles, entry=self.entry)
        except (OSError, KeyError, TypeError, ValueError, Failure) as exc:
            self.entry["late_observation_error"] = api_error(exc)

    def reconcile(self, deadline=None):
        entry = self.entry
        pending = {p.name for p in self.folder.glob("*.pending")}
        expected = max(entry["expected_interpreters"], 1 + len(pending))
        entry.update(pending_count=len(pending), expected_interpreters=expected)
        for role in range(1, expected):
            if self.error(role) or role < len(entry["interpreters"]):
                continue
            # A detached runtime may publish its failure after the launcher
            # signaled. Use only the remaining shutdown budget, never retry a launch.
            while deadline is not None and time.monotonic() < deadline:
                if self.error(role) or (self.folder / str(role)).is_file():
                    break
                time.sleep(min(0.02, max(0, deadline - time.monotonic())))
            if not self.error(role):
                entry["missing_notification"] = dict(role=role, reason=(
                    "late_ready_unverified" if (self.folder / str(role)).is_file() else
                    "no_error_at_deadline" if deadline is not None else "no_error_at_shutdown"))
        return (not entry["startup_errors"] and not entry.get("late_observation_error")
                and pending == {f"{role}.pending" for role in range(1, expected)}
                and self.started == expected - 1
                and all((self.folder / f"{i}.start").is_file() for i in range(1, expected))
                and all((self.folder / f"{i}.go").is_file() == bool(item.get("authorized"))
                        for i, item in enumerate(entry["interpreters"])))


def runtime_timeout(entry, phase):
    entry["runtime_timeout"] = True
    entry.setdefault("runtime_timeout_phase", phase)


def stopped_windows(jobs, handles, records, expected, entry, launchers=(), launcher_jobs=(), *, deadline=None):
    import windows_job as win

    if deadline is None:
        deadline = time.monotonic() + children.STOP_SECONDS
    entry["runtime_jobs"] = [dict(role=i, active=None) for i in range(len(jobs))]
    entry["launcher_jobs"] = [dict(role=i + 1, active=None) for i in range(len(launcher_jobs))]
    states = entry["runtime_jobs"] + entry["launcher_jobs"]
    jobs = list(jobs) + list(launcher_jobs)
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
                item["same_creation"] = win.created(handle) == item.get("created_filetime")
                ms = max(0, int((deadline - time.monotonic()) * 1000))
                item["signaled"] = win.exited(handle, ms)
                on_time = time.monotonic() <= deadline
                if not item["signaled"] or not on_time:
                    runtime_timeout(entry, "handles")
                item["stopped"] = (item.get("verified", False) and item["same_pid"] and item["same_creation"]
                                   and item["signaled"] and on_time)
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
                if left < 0 or (left == 0 and state["active"]):
                    runtime_timeout(entry, "jobs")
                    stopped = False
                    break
                if not state["active"]:
                    break
                time.sleep(min(0.02, left))
        except OSError as exc:
            state["active"] = None
            state["error"] = entry["stop_error"] = api_error(exc)
            stopped = False
    entry["runtime_jobs_empty"] = all(s["active"] == 0 for s in entry["runtime_jobs"])
    entry["launcher_jobs_empty"] = all(s["active"] == 0 for s in entry["launcher_jobs"])
    trace(entry, None, "jobs_checked")
    return (stopped and entry["runtime_jobs_empty"] and entry["launcher_jobs_empty"] and len(handles) == len(records) == expected
            and len(launchers) == len(entry.get("cli_launchers", [])))


def finish_python(entry, jobs, handles, expected, gate):
    records = entry["interpreters"]
    entry["launcher_stopped"] = entry.get("stopped")
    entry["stopped"] = False
    entry["expected_interpreters"] = max(expected, entry.get("expected_interpreters", 0))
    deadline = None
    if jobs:
        started = time.monotonic()
        deadline = started + children.STOP_SECONDS
        entry.update(runtime_stop_limit=children.STOP_SECONDS, runtime_timeout=False)
        trace(entry, None, "stop_jobs")
        confirmed = stopped_windows(jobs, handles, records, entry["expected_interpreters"], entry,
                                    gate.launchers if gate else (), gate.launcher_jobs if gate else (),
                                    deadline=deadline)
    else:
        confirmed = entry["launcher_stopped"] is True
        for item in records:
            item["stopped"] = confirmed and item.get("verified", False)
    entry.update(observed_interpreters=len(records),
                 verified_interpreters=sum(bool(i.get("verified")) for i in records),
                 released_interpreters=sum(bool(i.get("authorized")) for i in records),
                 stopped_interpreters=sum(bool(i.get("stopped")) for i in records))
    if gate and jobs:
        items = entry["cli_launchers"]
        entry.update(observed_launchers=len(items),
                     verified_launchers=sum(bool(i.get("verified")) for i in items),
                     resumed_launchers=sum(bool(i.get("resumed")) for i in items),
                     stopped_launchers=sum(bool(i.get("stopped")) for i in items))
    if jobs and time.monotonic() > deadline:
        runtime_timeout(entry, "jobs")
    try:
        consistent = not gate or gate.reconcile(deadline)
    finally:
        if jobs:
            # Include the last directory scan and marker checks, even on error.
            # The rounded display value cannot decide a deadline.
            finished = time.monotonic()
            if finished > deadline:
                runtime_timeout(entry, "reconcile" if gate else "jobs")
            entry["runtime_stop_seconds"] = round(finished - started, 3)
    expected = entry["expected_interpreters"]
    if not consistent or len(records) < expected:
        entry["runtime_problem"] = "before_ready" if len(records) < expected else "request_mismatch"
    elif entry["verified_interpreters"] != expected:
        entry["runtime_problem"] = "identity"
    elif not confirmed or entry.get("runtime_timeout") or entry["stopped_interpreters"] != expected:
        entry["runtime_problem"] = "stop_after_ready"
    elif gate and jobs and (len(jobs) != expected or len(gate.launchers) != expected - 1
                            or len(gate.launcher_jobs) != expected - 1
                            or entry["resumed_launchers"] != expected - 1):
        entry["runtime_problem"] = "launcher_mismatch"
    elif gate and entry["released_interpreters"] != expected:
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
        lines.extend("cache " + json.dumps(row) for row in entry.get("cache_checks", []))
        lines.append(" ".join(f"{k}={entry.get(k)}" for k in (
            "pending_count", "expected_interpreters", "observed_interpreters", "verified_interpreters",
            "released_interpreters", "stopped_interpreters", "in_job", "job_processes", "job_active",
            "runtime_problem", "observed_launchers", "verified_launchers", "resumed_launchers",
            "stopped_launchers", "launcher_jobs_empty", "primary_control_failure", "missing_notification",
            "late_observation_error", "runtime_timeout", "runtime_timeout_phase",
            "runtime_stop_limit", "runtime_stop_seconds", "startup_error")))
        lines.extend("event " + json.dumps(event) for event in entry.get("timeline", []))
        lines.extend("startup " + json.dumps(event) for event in entry.get("startup_errors", []))
    for kind in ("interpreters", "cli_launchers", "runtime_jobs", "launcher_jobs"):
        for item in entry.get(kind, []):
            keys = ("role", "before", "active", "error") if kind.endswith("_jobs") else (
                "role", "pid", "created_filetime", "observed_filetime", "had_job", "in_pytest_job",
                "in_job", "in_launcher_job", "authorized", "same_pid", "same_creation", "signaled",
                "in_cli_launcher_job", "resumed", "stopped", "released", "stop_error", "handle_closed", *CHILD_TIMES)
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
def managed(python, operation, args, cwd, env, entry, checkpoint, folder, *, before_release, audit=None, **streams):
    """Gate even the venv/seed commands. Job handles stay with the controller."""
    folder.mkdir(mode=0o700)
    storage.validate(folder)
    with ExitStack() as stack:
        local_log = "errors" not in streams
        if local_log:
            streams["errors"] = stack.enter_context((folder / "stderr.log").open("xb"))
        try:
            with audit.step(operation, entry) if audit else nullcontext():
                with _launch(python, operation, args, cwd, env, entry, checkpoint, folder,
                             before_release=before_release, audit=audit, **streams) as child:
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
def _launch(python, operation, args, cwd, env, entry, checkpoint, folder, *, before_release, audit=None, **streams):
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
                    stack.callback(close_job, job, entry, role, "runtime")
                    jobs.append(job)
                    trace(entry, role, "runtime_created")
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
                            verify_windows(item, jobs[role], entry["job_handle"], stack, handles, entry=entry)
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
                    gate = ScriptGate(entry, folder, jobs, prefix, stack, handles, checkpoint, before_release, audit)
                    child.release_scripts = lambda: gate.poll(child)
                entry["phase"] = "running"
                try:
                    yield child
                except BaseException as exc:
                    if gate:
                        entry["primary_control_failure"] = dict(role=entry["role"], phase=entry["phase"],
                                                               kind=type(exc).__name__)
                        trace(entry, entry["role"], "failure")
                    raise
                finally:
                    if gate:
                        with children.defer_interrupt():
                            gate.closing()
                            trace(entry, None, "stop_root")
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
                        if gate:
                            entry["missing_notification"] = dict(role=entry["role"], reason="unreadable")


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
