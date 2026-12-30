"""Local dummy listeners. No connection, data request or termination by port/PID."""
import json
import os
import socket
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "acceptance"))
import children


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def dummy(filename, port):
    # The replacement starts separately and keeps trying while the original owns
    # the port. The parent releases each fixture only via its private stdin pipe.
    with socket.socket() as listener:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        deadline = time.monotonic() + 15
        while True:
            try:
                listener.bind(("127.0.0.1", port))
                break
            except OSError as exc:
                code = getattr(exc, "winerror", None) or exc.errno
                if code not in (98, 10013, 10048) or time.monotonic() >= deadline:
                    raise
                Path(filename + ".waiting").touch()
                time.sleep(0.005)
        listener.listen()
        path = Path(filename)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps([os.getpid(), listener.getsockname()[1]]), encoding="ascii")
        temp.replace(path)
        sys.stdin.buffer.read(1)


def wait_file(child, path):
    deadline = time.monotonic() + 10
    while not path.is_file():
        if child.poll() is not None or time.monotonic() >= deadline:
            raise AssertionError("待受の再現・証拠取得が判定不能")
        time.sleep(0.01)


def windows_owner(pid, port, job):
    import ctypes as c
    from ctypes.wintypes import BOOL, DWORD, HANDLE
    import windows_job as win

    # A venv launcher can own a separate Python child. Pin the actual listener
    # for observation only and verify its membership in the live job.
    win.kernel.OpenProcess.restype = HANDLE
    handle = HANDLE(win.check(win.kernel.OpenProcess(0x1000, False, pid)))
    try:
        times = (c.c_uint64 * 4)()
        win.check(win.kernel.GetProcessTimes(handle, *(c.byref(times, i * 8) for i in range(4))))
        member = BOOL()
        if job:
            win.check(win.kernel.IsProcessInJob(handle, HANDLE(job), c.byref(member)))
        table = c.WinDLL("iphlpapi").GetExtendedTcpTable
        size = DWORD()
        # AF_INET, TCP_TABLE_OWNER_PID_LISTENER, MIB_TCPROW_OWNER_PID (6 DWORDs)
        win.check(table(None, c.byref(size), False, socket.AF_INET, 3, 0) == 122)
        buf = c.create_string_buffer(size.value)
        win.check(table(buf, c.byref(size), False, socket.AF_INET, 3, 0) == 0)
        count = DWORD.from_buffer(buf).value
        win.check(4 + 24 * count <= size.value)
        owners = []
        for i in range(count):
            state, address, raw, _, _, owner = (DWORD * 6).from_buffer(buf, 4 + i * 24)
            if state == 2 and address == 0x0100007f and socket.ntohs(raw & 0xffff) == port:
                owners.append(owner)
        if owners != [pid]:
            raise AssertionError("待受所有者が判定不能")
        return {"created_filetime": times[0], "in_job": bool(member.value) if job else None}
    finally:
        win.kernel.CloseHandle(handle)


def evidence(process, path, job=None):
    wait_file(process, path)
    pid, port = json.loads(path.read_text(encoding="ascii"))
    if os.name == "nt":
        proof = windows_owner(pid, port, job)
    else:
        owned = {os.readlink(link) for link in Path(f"/proc/{pid}/fd").iterdir()}
        rows = [line.split() for line in Path("/proc/net/tcp").read_text().splitlines()[1:]]
        inodes = [r[9] for r in rows if r[1] == f"0100007F:{port:04X}" and r[3] == "0A"]
        if process.pid != pid or len(inodes) != 1 or f"socket:[{inodes[0]}]" not in owned:
            raise AssertionError("待受所有者が判定不能")
        proof = dict(children.stamp(process), group=os.getpgid(pid))
    if process.poll() is not None:
        raise AssertionError("待受が終了したため判定不能")
    return dict(proof, pid=pid, port=port, launcher=process.pid, **(
        {"launcher_handle": int(process._handle)} if os.name == "nt" else {}))


def command(path, port=0):
    return [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), str(path), str(port)]


def windows_listener():
    # A Store-backed venv may launch the actual interpreter outside the job.
    # Bind in the very process that children.managed attaches before resuming.
    import ctypes as c
    import windows_job as win

    system = c.create_unicode_buffer(32768)
    win.check(0 < win.kernel.GetSystemDirectoryW(system, len(system)) < len(system))
    exe = Path(system.value) / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    # TEMP is the private fixture directory. No path is parsed as PowerShell.
    return [str(exe), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", """
$ErrorActionPreference = 'Stop'
$socket = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
$socket.ExclusiveAddressUse = $true
try {
    $socket.Start()
    $path = [IO.Path]::Combine($env:TEMP, 'first')
    $data = '[{0},{1}]' -f $PID, $socket.LocalEndpoint.Port
    [IO.File]::WriteAllText($path + '.tmp', $data, [Text.Encoding]::ASCII)
    [IO.File]::Move($path + '.tmp', $path)
    [void][Console]::OpenStandardInput().ReadByte()
} finally {
    $socket.Stop()
}
"""]


def verify_job(owner, *, original=None):
    # Only the original must be the direct child. The independent replacement
    # may have a venv launcher, so check the actual TCP owner's membership.
    detail = f"listener_pid={owner['pid']} in_job={owner['in_job']}"
    if original is not None:
        if (owner["pid"] != original["pid"] or
                owner["created_filetime"] != original["created_filetime"]):
            raise AssertionError(f"元の待受所有者が登録した子と不一致  launcher_pid={original['pid']} {detail}")
        if owner["in_job"] is not True:
            raise AssertionError(f"元の待受所有者の専用 Job 所属を確認できません  {detail}")
    elif owner["in_job"] is not False:
        raise AssertionError(f"新所有者が専用 Job の外にいることを確認できません  {detail}")


@contextmanager
def original_listener(folder, entry):
    path = folder / "first"
    argv = windows_listener() if os.name == "nt" else command(path)
    env = children.environment(folder, Path(argv[0]))
    with children.managed(argv, folder, env, entry, lambda: None) as child:
        first = evidence(child, path, entry.get("job_handle"))
        if os.name == "nt":
            verify_job(first, original=entry)
        elif first["group"] != child.pid:
            raise AssertionError("元の子のプロセス群が判定不能")
        entry["listening"] = dict(first, at=now())
        yield child


@contextmanager
def independent(folder, name, port=0):
    path = folder / name
    proc = subprocess.Popen(command(path, port), cwd=folder, stdin=subprocess.PIPE,
                            env=children.environment(folder, Path(sys.executable)))
    try:
        wait_file(proc, path.with_name(name + ".waiting") if port else path)
        yield proc, path
    finally:
        proc.stdin.close()
        if proc.wait(timeout=10) != 0:
            raise AssertionError("ダミー終了を確認できず判定不能")


def takeover(folder, run_id):
    entry = {"run_id": run_id}

    with ExitStack() as outside:
        with original_listener(folder, entry) as child:
            first = entry["listening"]
            new, ready = outside.enter_context(independent(folder, "replacement", first["port"]))
            child.stdin.close()
            if child.wait(timeout=10) != 0:
                raise AssertionError("元の子の終了が判定不能")
            entry["original_exit"] = now()
            second = evidence(new, ready, entry.get("job_handle"))
            entry["reoccupied"] = dict(second, at=now())
            if first["pid"] == second["pid"] or first["port"] != second["port"]:
                raise AssertionError("再占有が判定不能")
            if os.name == "nt":
                verify_job(second)
            elif second["group"] == child.pid:
                raise AssertionError("プロセス群が判定不能")
        # The original job is closed. Its cleanup must leave the new owner intact.
        after = evidence(new, ready)
        entry["after_stop"] = dict(after, at=now())
        if not entry["stopped"] or any(second[k] != v for k, v in after.items() if k != "in_job"):
            raise AssertionError("新所有者の保護が判定不能")
    return entry


if __name__ == "__main__":
    dummy(sys.argv[1], int(sys.argv[2]))
