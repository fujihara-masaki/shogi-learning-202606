"""One private, non-inherited job per command. Never look up a process to kill by PID."""
import ctypes as c
import socket
from ctypes.wintypes import BOOL, DWORD, HANDLE, LONG

kernel = c.WinDLL("kernel32", use_last_error=True)
for name in ("CreateJobObjectW", "CreateToolhelp32Snapshot", "OpenThread", "OpenJobObjectW", "OpenProcess"):
    getattr(kernel, name).restype = HANDLE
kernel.ResumeThread.restype = DWORD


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

    def active(self):
        # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION.ActiveProcesses
        stats = (DWORD * 12)()
        check(kernel.QueryInformationJobObject(self.handle, 1, stats, c.sizeof(stats), None),
              "QueryInformationJobObject")
        return stats[10]

    def terminate(self):
        check(kernel.TerminateJobObject(self.handle, 1), "TerminateJobObject")

    def close(self):
        check(kernel.CloseHandle(self.handle), "CloseHandle")


def join_runtime(name, *, inherited=False):
    """Called by the real interpreter, before site initialization or pip."""
    job = HANDLE(check(kernel.OpenJobObjectW(5 if inherited else 1, False, name), "OpenJobObjectW"))  # ASSIGN_PROCESS
    try:
        if not inherited or not member(HANDLE(-1), job):
            check(kernel.AssignProcessToJobObject(job, HANDLE(-1)), "AssignProcessToJobObject")
        return created(HANDLE(-1))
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
    def __init__(self, job, entry):
        self.job = job
        self.entry = entry
        self.handles = {}
        entry["members"] = []

    def sample(self):
        # JobObjectBasicProcessIdList, followed by pointer-sized process IDs.
        class Pids(c.Structure):
            _fields_ = [("assigned", DWORD), ("count", DWORD), ("pids", c.c_size_t * 1024)]
        listing = Pids()
        check(kernel.QueryInformationJobObject(self.job, 3, c.byref(listing), c.sizeof(listing), None),
              "QueryInformationJobObject")
        for pid in listing.pids[:listing.count]:
            if pid in self.handles:
                continue
            try:
                handle = observe(pid)
            except OSError as exc:
                if exc.winerror == 87:  # already exited
                    continue
                raise
            try:
                if not member(handle, self.job) or exited(handle, 0):
                    continue
                image = c.create_unicode_buffer(32768)
                size = DWORD(len(image))
                if not kernel.QueryFullProcessImageNameW(handle, 0, image, c.byref(size)):
                    if exited(handle, 0):
                        continue
                    check(False, "QueryFullProcessImageNameW")
                item = dict(pid=pid, handle=handle.value, created_filetime=created(handle),
                            executable=image.value.rsplit("\\", 1)[-1], in_job=True, stopped=False)
                self.handles[pid] = handle
                self.entry["members"].append(item)
            finally:
                if pid not in self.handles:
                    kernel.CloseHandle(handle)

    def finish(self):
        try:
            stats = (DWORD * 12)()
            check(kernel.QueryInformationJobObject(self.job, 1, stats, c.sizeof(stats), None),
                  "QueryInformationJobObject")
            self.entry.update(job_processes=stats[9], job_active=stats[10])
            for item in self.entry["members"]:
                handle = self.handles[item["pid"]]
                item["stopped"] = created(handle) == item["created_filetime"] and exited(handle, 0)
            return not stats[10] and all(item["stopped"] for item in self.entry["members"])
        finally:
            for handle in self.handles.values():
                kernel.CloseHandle(handle)
