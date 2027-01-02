"""Allowlisted child environment and bounded lifetime for each managed command."""
import json
import os
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import reviews

STOP_SECONDS = 5


def windows_environment(system, scratch):
    # An unexpanded %SystemDrive% is a relative directory name on Windows.
    # Derive the drive from Windows, never forward a caller's SystemDrive.
    if not system.is_absolute() or len(system.drive) != 2 or system.drive[1] != ":":
        raise ValueError("Windows システムドライブを確認できません")
    private = str(scratch)
    return dict(SystemRoot=str(system), WINDIR=str(system), SystemDrive=system.drive,
                USERPROFILE=private, LOCALAPPDATA=private, APPDATA=private,
                ProgramData=private, ALLUSERSPROFILE=private)


def environment(scratch, executable):
    folders = [str(executable.parent)]
    env = {name: str(scratch) for name in ("HOME", "TMPDIR", "TEMP", "TMP", "XDG_CONFIG_HOME")}
    if os.name == "nt":
        system = Path(os.environ["SystemRoot"])
        folders.extend(map(str, (system / "System32", system)))
        env.update(windows_environment(system, scratch))
    else:
        folders.append(os.defpath)
    return dict(env, PATH=os.pathsep.join(folders), LC_ALL="C")


def stamp(child):
    if os.name == "nt":
        import windows_job
        return {"handle": int(child._handle), "created_filetime": windows_job.creation_time(child)}
    # Linux only, for the offline drill. Field 22 follows the parenthesized comm.
    ticks = Path(f"/proc/{child.pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    return {"created_ticks": int(ticks)}


@contextmanager
def defer_interrupt():
    # Do not lose a process handle between CreateProcess and registration.
    interrupted = False

    def mark(*_):
        nonlocal interrupted
        interrupted = True

    previous = signal.signal(signal.SIGINT, mark)
    try:
        yield
        if interrupted:
            raise KeyboardInterrupt
    finally:
        signal.signal(signal.SIGINT, previous)


class Shutdown:
    """One clock for requesting termination and proving every observed exit."""
    def __init__(self, entry):
        self.entry = entry
        self.data = entry["shutdown"] = dict(limit_seconds=STOP_SECONDS, errors=[],
                                            timed_out=False, stop_ok=None, finish_ok=None)
        self.phase = "stop"

    def fail(self, phase, reason, exc=None, pid=None):
        # Never include exception text, paths, argv or raw output.
        error = dict(phase=phase, reason=reason, pid=pid, api=getattr(exc, "api", None),
                     winerror=getattr(exc, "winerror", None), errno=getattr(exc, "errno", None))
        self.data["errors"].append(error)
        if reason == "timeout":
            self.data["timed_out"] = True
        return False

    def remaining(self):
        return max(0, self.deadline - time.monotonic())

    @contextmanager
    def measure(self, key):
        self.phase = key
        start = time.monotonic()
        try:
            yield
        finally:
            self.data[key + "_seconds"] = round(time.monotonic() - start, 6)


def stop_diagnostic(entry):
    """Safe for the controller's report and the standalone test's stderr."""
    keys = ("pid", "worker_pid", "created_filetime", "in_job", "stopped", "job_processes", "job_active",
            "stop_seconds", "exit_code", "shutdown")
    fields = ("pid", "created_filetime", "observed_filetime", "same_creation", "same_pid",
              "in_job", "running_at_sample", "signaled_at_check", "signaled", "wait_seconds", "stopped")
    try:
        result = {k: entry.get(k) for k in keys}
        for key in ("runtime_stop_limit", "runtime_stop_seconds", "runtime_timeout",
                    "runtime_timeout_phase", "runtime_problem"):
            if key in entry:
                result[key] = entry[key]
        result["members"] = None
        if "members" in entry:
            result["members"] = [{k: item.get(k) for k in fields} for item in entry["members"]]
        return "AT2c stop " + json.dumps(result, ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError, AttributeError, OSError, RuntimeError):
        return "AT2c stop diagnostic unavailable"


def stop(child, job, shutdown):
    info = shutdown.data
    with shutdown.measure("request"):
        if job and job.assigned:
            try:
                info["active_before"] = job.active()
            except OSError as exc:
                # The private job is ours. Still request termination, but fail closed.
                shutdown.fail("stop.active", "api", exc)
            if info.get("active_before") != 0:
                info["request"] = "TerminateJobObject"
                job.terminate()
            else:
                info["request"] = "empty"
        elif child.poll() is None:
            if job:  # assignment failed, still suspended
                info["request"] = "TerminateProcess"
                child.kill()
            else:
                # Private session, unreaped leader. No targeting by a saved PID.
                info["request"] = "killpg"
                os.killpg(child.pid, signal.SIGKILL)
        else:
            info["request"] = "exited"
    with shutdown.measure("parent_wait"):
        try:
            child.wait(timeout=shutdown.remaining())
        except OSError as exc:
            exc.api = "Popen.wait"
            raise
        info["parent_exited"] = True
    deadline = shutdown.deadline
    if job:
        with shutdown.measure("job_wait"):
            while True:
                info["active_after"] = job.active()
                if time.monotonic() > deadline:
                    return shutdown.fail("stop.job", "timeout")
                if not info["active_after"]:
                    return "active_before" in info
                left = shutdown.remaining()
                if not left:
                    return shutdown.fail("stop.job", "timeout")
                time.sleep(min(0.02, left))
    # In a Linux test container PID 1 may not reap a failed transport's
    # exited helper. Signal 0 also sees zombies. Check state without signalling.
    while time.monotonic() < deadline:
        try:
            os.killpg(child.pid, 0)
        except ProcessLookupError:
            return True
        live = False
        for path in Path("/proc").glob("[0-9]*/stat"):
            try:
                fields = path.read_bytes().rsplit(b")", 1)[1].split()
            except FileNotFoundError:
                continue
            if int(fields[2]) == child.pid and fields[0] != b"Z":
                live = True
                break
        if not live:
            return True
        time.sleep(0.02)
    return shutdown.fail("stop.group", "timeout")


def shutdown_child(child, job, members, shutdown):
    entry = shutdown.entry
    info = shutdown.data
    start = time.monotonic()
    shutdown.deadline = start + STOP_SECONDS
    try:
        info["stop_ok"] = stop(child, job, shutdown)
    except subprocess.TimeoutExpired as exc:
        info["stop_ok"] = shutdown.fail("stop.parent", "timeout", exc, child.pid)
    except OSError as exc:
        info["stop_ok"] = shutdown.fail("stop." + shutdown.phase, "api", exc, child.pid)
    finally:
        # A failed stop must never suppress member evidence or handle release.
        if members:
            with shutdown.measure("finish"):
                try:
                    info["finish_ok"] = members.finish()
                except OSError as exc:
                    info["finish_ok"] = shutdown.fail("finish", "api", exc)
        if time.monotonic() > shutdown.deadline and not info["timed_out"]:
            shutdown.fail("finish" if members else "stop", "timeout")
        entry["stop_seconds"] = round(time.monotonic() - start, 6)
        verified = members is None or info["finish_ok"] is True
        entry["stopped"] = bool(info["stop_ok"] and verified and not info["errors"])


@contextmanager
def managed(argv, cwd, env, entry, checkpoint, *, output=subprocess.PIPE, errors=subprocess.DEVNULL,
            before_resume=None):
    """Record the child before resuming it on Windows. Always verify shutdown."""
    job = child = members = None
    shutdown = Shutdown(entry)
    started = time.monotonic()
    try:
        with defer_interrupt():
            if os.name == "nt":
                import windows_job
                job = windows_job.Job()
            child = subprocess.Popen(
                argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=output,
                stderr=errors, start_new_session=not job,
                creationflags=0x00000204 if job else 0)  # CREATE_SUSPENDED | CREATE_NEW_PROCESS_GROUP
            entry.update(pid=child.pid, parent=os.getpid(), started=reviews.utc_now(),
                         stopped=False)
            try:
                entry.update(stamp(child))
                if job:
                    job.attach(child)
                    entry["job_handle"] = job.handle.value
                    entry["in_job"] = windows_job.member(windows_job.HANDLE(int(child._handle)), job.handle)
                    if not entry["in_job"] or windows_job.creation_time(child) != entry["created_filetime"]:
                        shutdown.fail("attach", "identity", pid=child.pid)
                        raise OSError
            except OSError as exc:
                if not shutdown.data["errors"]:
                    shutdown.fail("attach", "api", exc, child.pid)
                raise
            if job and entry.get("test"):
                members = windows_job.Members(job, shutdown)
                members.sample()
                child.sample_members = members.sample
            checkpoint()
            if before_resume:
                before_resume()
            if job:
                windows_job.resume(child)
        yield child
    finally:
        with defer_interrupt():
            try:
                if child:
                    shutdown_child(child, job, members, shutdown)
            finally:
                if child:
                    entry.update(finished=reviews.utc_now(), exit_code=child.returncode,
                                 seconds=round(time.monotonic() - started, 3))
                # Release all owned resources even on interruption or a close error.
                # A timed-out Popen still owns its handle for the final poll.
                resources = []
                if child:
                    resources.extend(("stream.close", stream.close)
                                     for stream in (child.stdout, child.stderr, child.stdin) if stream is not None)
                    if job and child.returncode is not None:
                        resources.append(("CloseHandle", child._handle.Close))
                if job:
                    resources.append(("CloseHandle", job.close))
                for api, close in resources:
                    try:
                        close()
                    except OSError as exc:
                        exc.api = api
                        entry["stopped"] = shutdown.fail("close", "api", exc)
