"""Bind each real interpreter to its own job even when a venv launcher breaks inheritance."""
import json
import os
import secrets
import subprocess
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

import children
import storage
from copy_check import Failure, require

CHILD = Path(__file__).with_name("python_child.py").resolve()
GUARD_ERROR = "実 Python の PID・作成時刻・専用 Job 所属を確認できません"


def verify_windows(item, job, launcher_job, stack):
    import windows_job as win

    handle = win.observe(item["pid"])
    stack.callback(win.kernel.CloseHandle, handle)
    item.update(in_job=win.member(handle, job.handle), job_handle=job.handle.value,
                in_launcher_job=win.member(handle, win.HANDLE(launcher_job)))
    require(item["in_job"] and item["created_filetime"] == win.created(handle)
            and not win.exited(handle, 0), GUARD_ERROR)
    if "port" in item:
        require(win.listener_pids(item["port"]) == [item["pid"]], "Python 待受所有者が不一致")
    return handle


def wait_ready(child, folder, role):
    path = folder / str(role)
    deadline = time.monotonic() + 25
    while not path.is_file():
        require(child.poll() is None and time.monotonic() < deadline, GUARD_ERROR)
        time.sleep(0.02)
    storage.validate(path, directory=False)
    item = json.loads(path.read_text(encoding="ascii"))
    require(item["role"] == role and item["pid"] > 0, GUARD_ERROR)
    return item


def stopped_windows(jobs, handles, records, expected):
    import windows_job as win

    stopped = True
    for job in reversed(jobs):
        try:
            if job.active():
                job.terminate()
        except OSError:
            stopped = False
    for item, handle in zip(records, handles):
        try:
            item["stopped"] = win.exited(handle, children.STOP_SECONDS * 1000)
            if "port" in item:
                item["released"] = item["pid"] not in win.listener_pids(item["port"])
                stopped &= item["released"]
            stopped &= item["stopped"]
        except OSError:
            stopped = False
    deadline = time.monotonic() + children.STOP_SECONDS
    while any(job.active() for job in jobs):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.02)
    return stopped and len(handles) == expected


@contextmanager
def managed(python, operation, args, cwd, env, entry, checkpoint, folder, *, before_release, **streams):
    """Gate even the venv/seed commands. Job handles stay with the controller."""
    folder.mkdir(mode=0o700)
    storage.validate(folder)
    env = dict(env, AT_INTERPRETER=str(python))
    count = 3 if operation == "probe" else 1
    argv = [str(python), "-I", "-S", "-B", str(CHILD), str(folder), "0", operation, *args]
    expected = 1
    jobs, handles = [], []
    records = entry["interpreters"] = []
    with ExitStack() as stack:
        if os.name == "nt":
            import windows_job as win
            prefix = "Local\\ShogiAT-" + secrets.token_hex(24) + "-"
            env = dict(env, AT_JOB=prefix)
            for role in range(count):
                job = win.Job(prefix + str(role))
                stack.callback(job.close)
                jobs.append(job)
        try:
            with children.managed(argv, cwd, env, entry, checkpoint, **streams) as child:
                try:
                    for role in range(count):
                        item = wait_ready(child, folder, role)
                        records.append(item)
                        if jobs:
                            handles.append(verify_windows(item, jobs[role], entry["job_handle"], stack))
                        else:
                            item["group"] = os.getpgid(item["pid"])
                            require(item["group"] == child.pid, "Python プロセス群が不一致")
                        checkpoint()
                        before_release()
                        # Only a released probe can start its next interpreter.
                        # Count it before touching the file, even if interrupted.
                        expected = min(role + 2, count)
                        (folder / f"{role}.go").touch(exist_ok=False)
                except (OSError, ValueError, KeyError, TypeError):
                    raise Failure(GUARD_ERROR) from None
                yield child
        finally:
            if jobs and "pid" in entry:
                with children.defer_interrupt():
                    try:
                        confirmed = stopped_windows(jobs, handles, records, expected)
                    except OSError:
                        confirmed = False
                    entry["stopped"] = confirmed and entry.get("stopped", False)


def probe(python, cwd, env, entry, checkpoint, folder, *, before_release, mode="normal", ready=None):
    with managed(python, "probe", [], cwd, env, entry, checkpoint, folder,
                 before_release=before_release, output=subprocess.DEVNULL) as child:
        if ready:
            ready(entry["interpreters"][-1])
        if mode == "interrupt":
            raise KeyboardInterrupt
        if mode == "timeout":
            child.wait(timeout=0.1)
            raise Failure("時間切れを再現できません")
        (folder / "release").touch(exist_ok=False)
        child.wait(timeout=25)
    require(child.returncode == 0, "実 Python の子・孫の正常終了を確認できません")
    require(entry["stopped"], GUARD_ERROR, 6)
