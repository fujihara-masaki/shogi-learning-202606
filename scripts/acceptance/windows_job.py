"""One private, non-inherited job per command. Never look up a process to kill by PID."""
import ctypes as c
import socket
import time
from ctypes.wintypes import BOOL, DWORD, HANDLE, LONG

kernel = c.WinDLL("kernel32", use_last_error=True)
for name in ("CreateJobObjectW", "CreateToolhelp32Snapshot", "OpenThread", "OpenJobObjectW", "OpenProcess"):
    getattr(kernel, name).restype = HANDLE
kernel.ResumeThread.restype = DWORD
kernel.GetProcessId.restype = DWORD


def check(value, api=None, *, status=None):
    if not value:
        error = c.WinError(c.get_last_error() if status is None else status)
        if api:
            error.api = api
            error.add_note(api)
        raise error
    return value


class Limits(c.Structure):
    _fields_ = [("times", c.c_int64 * 2), ("flags", DWORD),
                ("working_set", c.c_size_t * 2), ("processes", DWORD),
                ("affinity", c.c_size_t), ("priority", DWORD), ("scheduling", DWORD),
                ("io", c.c_uint64 * 6), ("memory", c.c_size_t * 4)]


class ThreadEntry(c.Structure):
    _fields_ = [("size", DWORD), ("usage", DWORD), ("id", DWORD), ("pid", DWORD),
                ("priority", LONG), ("delta", LONG), ("flags", DWORD)]


def creation_time(process):
    return created(HANDLE(int(process._handle)))


def created(handle):
    times = (c.c_uint64 * 4)()
    check(kernel.GetProcessTimes(handle, *(
        c.byref(times, i * 8) for i in range(4))), "GetProcessTimes")
    return times[0]  # FILETIME, 100 ns since 1601 UTC


def resume(process):
    # Popen closes the primary thread handle. The suspended process is still
    # pinned by its open handle. Check thread ownership again after opening.
    snapshot = HANDLE(kernel.CreateToolhelp32Snapshot(4, 0))  # TH32CS_SNAPTHREAD
    check(snapshot.value != HANDLE(-1).value, "CreateToolhelp32Snapshot")
    try:
        entry = ThreadEntry()
        entry.size = c.sizeof(entry)
        more = kernel.Thread32First(snapshot, c.byref(entry))
        while more:
            if entry.pid == process.pid:
                thread = HANDLE(check(kernel.OpenThread(0x0802, False, entry.id), "OpenThread"))
                try:
                    check(kernel.GetProcessIdOfThread(thread) == process.pid)
                    check(kernel.ResumeThread(thread) == 1, "ResumeThread")
                    return
                finally:
                    kernel.CloseHandle(thread)
            more = kernel.Thread32Next(snapshot, c.byref(entry))
        raise OSError("no primary thread")
    finally:
        kernel.CloseHandle(snapshot)


class Job:
    def __init__(self, name=None):
        self.handle = HANDLE(check(kernel.CreateJobObjectW(None, name), "CreateJobObjectW"))
        if name and c.get_last_error() == 183:
            self.close()
            raise OSError("job already exists")
        self.assigned = False
        try:
            limits = Limits(flags=0x2000)  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            check(kernel.SetInformationJobObject(self.handle, 9, c.byref(limits), c.sizeof(limits)),
                  "SetInformationJobObject")
        except BaseException:
            self.close()
            raise

    def attach(self, process):
        check(kernel.AssignProcessToJobObject(self.handle, HANDLE(int(process._handle))),
              "AssignProcessToJobObject")
        self.assigned = True

    def counts(self):
        # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION.TotalProcesses, ActiveProcesses
        stats = (DWORD * 12)()
        check(kernel.QueryInformationJobObject(self.handle, 1, stats, c.sizeof(stats), None),
              "QueryInformationJobObject")
        return stats[9], stats[10]

    def active(self):
        return self.counts()[1]

    def terminate(self):
        check(kernel.TerminateJobObject(self.handle, 1), "TerminateJobObject")

    def close(self):
        check(kernel.CloseHandle(self.handle), "CloseHandle")


def join_runtime(name, *, parent=None, status=None):
    """Join an empty role job. The launcher may have placed us in a different hierarchy."""
    current = HANDLE(-1)
    if parent is not None:
        status["had_job"] = member(current, None)
        pytest_job = HANDLE(check(kernel.OpenJobObjectW(4, False, parent), "OpenJobObjectW"))  # QUERY
        try:
            status["in_pytest_job"] = member(current, pytest_job)
        finally:
            kernel.CloseHandle(pytest_job)
    job = HANDLE(check(kernel.OpenJobObjectW(1, False, name), "OpenJobObjectW"))  # ASSIGN_PROCESS
    try:
        check(kernel.AssignProcessToJobObject(job, current), "AssignProcessToJobObject")
        return created(current)
    finally:
        kernel.CloseHandle(job)


def member(handle, job):
    result = BOOL()
    check(kernel.IsProcessInJob(handle, job, c.byref(result)), "IsProcessInJob")
    return bool(result.value)


def observe(pid):
    # Query and wait only. No permission to terminate a process looked up by PID.
    return HANDLE(check(kernel.OpenProcess(0x101000, False, pid), "OpenProcess"))


def exited(handle, milliseconds):
    result = kernel.WaitForSingleObject(handle, milliseconds)
    check(result in (0, 258), "WaitForSingleObject")
    return result == 0


def listener_pids(port):
    table = c.WinDLL("iphlpapi").GetExtendedTcpTable
    size = DWORD()
    # AF_INET, TCP_TABLE_OWNER_PID_LISTENER, MIB_TCPROW_OWNER_PID (6 DWORDs)
    for _ in range(3):
        status = table(None, c.byref(size), False, socket.AF_INET, 3, 0)
        check(status == 122, "GetExtendedTcpTable", status=status)
        buf = c.create_string_buffer(size.value)
        status = table(buf, c.byref(size), False, socket.AF_INET, 3, 0)
        if status == 0:
            count = DWORD.from_buffer(buf).value
            check(4 + 24 * count <= size.value)
            owners = []
            for i in range(count):
                state, address, raw, _, _, owner = (DWORD * 6).from_buffer(buf, 4 + i * 24)
                if state == 2 and address == 0x0100007f and socket.ntohs(raw & 0xffff) == port:
                    owners.append(owner)
            return owners
    check(False, "GetExtendedTcpTable", status=status)


class Members:
    """Pin observed descendants. Job accounting also covers short-lived workers."""
    def __init__(self, job, shutdown):
        self.job = job
        self.shutdown = shutdown
        self.entry = shutdown.entry
        self.handles = {}
        self.entry["members"] = []

    def sample(self):
        # JobObjectBasicProcessIdList, followed by pointer-sized process IDs.
        class Pids(c.Structure):
            _fields_ = [("assigned", DWORD), ("count", DWORD), ("pids", c.c_size_t * 1024)]
        listing = Pids()
        pid = None
        try:
            check(kernel.QueryInformationJobObject(self.job.handle, 3, c.byref(listing), c.sizeof(listing), None),
                  "QueryInformationJobObject")
            for pid in listing.pids[:listing.count]:
                if pid in self.handles:
                    continue
                item = dict(pid=pid, stopped=False)
                self.entry["members"].append(item)
                handle = observe(pid)
                # Retain ownership even if the next observation fails. The
                # controller's finally block releases all pins together.
                self.handles[pid] = handle
                item.update(handle=handle.value, created_filetime=created(handle))
                item["in_job"] = member(handle, self.job.handle)
                if not item["in_job"]:
                    self.shutdown.fail("sample", "membership", pid=pid)
                    raise OSError
                item["running_at_sample"] = not exited(handle, 0)
                image = c.create_unicode_buffer(32768)
                size = DWORD(len(image))
                check(kernel.QueryFullProcessImageNameW(handle, 0, image, c.byref(size)),
                      "QueryFullProcessImageNameW")
                item["executable"] = image.value.rsplit("\\", 1)[-1]
            if self.entry["pid"] not in self.handles:
                self.shutdown.fail("sample", "missing_parent", pid=self.entry["pid"])
                raise OSError
        except OSError as exc:
            if not self.shutdown.data["errors"]:
                self.shutdown.fail("sample", "api", exc, pid)
            raise

    def verify_exit(self, item):
        pid = item["pid"]
        handle = self.handles.get(pid)
        if handle is None:
            return self.shutdown.fail("finish", "unobserved", pid=pid)
        item["same_pid"] = check(kernel.GetProcessId(handle), "GetProcessId") == pid
        item["observed_filetime"] = created(handle)
        item["same_creation"] = item["observed_filetime"] == item.get("created_filetime")
        if pid == self.entry["pid"]:
            item["same_creation"] &= item["observed_filetime"] == self.entry["created_filetime"]
        if not (item.get("in_job") and item["same_pid"] and item["same_creation"]):
            return self.shutdown.fail("finish", "identity", pid=pid)

        # A job can already report zero while the process handle is not
        # signaled yet. Record that distinction and use only the common budget.
        start = time.monotonic()
        try:
            item["signaled_at_check"] = exited(handle, 0)
            signaled = item["signaled_at_check"]
            if not signaled:
                ms = int(self.shutdown.remaining() * 1000)
                if ms:
                    signaled = exited(handle, ms)
            item["signaled"] = signaled
            if not signaled or time.monotonic() > self.shutdown.deadline:
                return self.shutdown.fail("finish.wait", "timeout", pid=pid)
            return True
        finally:
            item["wait_seconds"] = round(time.monotonic() - start, 6)

    def finish(self):
        ok = True
        try:
            try:
                total, active = self.job.counts()
                self.entry.update(job_processes=total, job_active=active)
                if active or total < len(self.handles):
                    ok = self.shutdown.fail("finish.job", "active" if active else "count")
            except OSError as exc:
                ok = self.shutdown.fail("finish.job", "api", exc)
            if self.entry["pid"] not in self.handles:
                ok = self.shutdown.fail("finish", "missing_parent", pid=self.entry["pid"])
            for item in self.entry["members"]:
                try:
                    item["stopped"] = self.verify_exit(item)
                    ok &= item["stopped"]
                except OSError as exc:
                    ok = self.shutdown.fail("finish.member", "api", exc, item["pid"])
        finally:
            for pid, handle in self.handles.items():
                try:
                    check(kernel.CloseHandle(handle), "CloseHandle")
                except OSError as exc:
                    ok = self.shutdown.fail("finish.close", "api", exc, pid)
            self.handles.clear()
        return ok
