"""Allowlisted child environment and bounded lifetime for each managed command."""
import os
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import reviews

STOP_SECONDS = 5


def environment(scratch, executable):
    folders = [str(executable.parent)]
    env = {name: str(scratch) for name in ("HOME", "TMPDIR", "TEMP", "TMP", "XDG_CONFIG_HOME")}
    if os.name == "nt":
        system = Path(os.environ["SystemRoot"])
        folders.extend(map(str, (system / "System32", system)))
        env.update(SystemRoot=str(system), WINDIR=str(system), USERPROFILE=str(scratch),
                   LOCALAPPDATA=str(scratch), APPDATA=str(scratch))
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


def stop(child, job):
    if job and job.assigned:
        if job.active():
            job.terminate()
    elif child.poll() is None:
        if job:  # assignment failed, still suspended
            child.kill()
        else:
            # Private session, unreaped leader. No targeting by a saved PID.
            os.killpg(child.pid, signal.SIGKILL)
    deadline = time.monotonic() + STOP_SECONDS
    child.wait(timeout=STOP_SECONDS)
    if job:
        while job.active():
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.02)
        return True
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
    return False


@contextmanager
def managed(argv, cwd, env, entry, checkpoint, *, output=subprocess.PIPE, errors=subprocess.DEVNULL,
            before_resume=None):
    """Record the child before resuming it on Windows. Always verify shutdown."""
    job = child = members = None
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
            entry.update(stamp(child))
            if job:
                job.attach(child)
                entry["job_handle"] = job.handle.value
                entry["in_job"] = windows_job.member(windows_job.HANDLE(int(child._handle)), job.handle)
                if not entry["in_job"] or windows_job.creation_time(child) != entry["created_filetime"]:
                    raise OSError
                if entry.get("test"):
                    members = windows_job.Members(job.handle, entry)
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
            stopping = time.monotonic()
            try:
                if child:
                    entry["stopped"] = stop(child, job)
            except (OSError, subprocess.TimeoutExpired):
                entry["stopped"] = False
            finally:
                if members:
                    try:
                        entry["stopped"] = members.finish() and entry["stopped"]
                    except OSError:
                        entry["stopped"] = False
                if child:
                    entry["stop_seconds"] = round(time.monotonic() - stopping, 3)
                    entry.update(finished=reviews.utc_now(), exit_code=child.returncode,
                                 seconds=round(time.monotonic() - started, 3))
                    if child.stdout:
                        child.stdout.close()
                    child.stdin.close()
                if job:
                    job.close()
