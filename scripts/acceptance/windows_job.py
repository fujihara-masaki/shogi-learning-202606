"""One private, non-inherited job per command. Never look up a process to kill by PID."""
import ctypes as c
from ctypes.wintypes import DWORD, HANDLE, LONG

kernel = c.WinDLL("kernel32", use_last_error=True)
for name in ("CreateJobObjectW", "CreateToolhelp32Snapshot", "OpenThread"):
    getattr(kernel, name).restype = HANDLE
kernel.ResumeThread.restype = DWORD


def check(value):
    if not value:
        raise c.WinError(c.get_last_error())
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
    times = (c.c_uint64 * 4)()
    check(kernel.GetProcessTimes(HANDLE(int(process._handle)), *(
        c.byref(times, i * 8) for i in range(4))))
    return times[0]  # FILETIME, 100 ns since 1601 UTC


def resume(process):
    # Popen closes the primary thread handle. The suspended process is still
    # pinned by its open handle. Check thread ownership again after opening.
    snapshot = HANDLE(kernel.CreateToolhelp32Snapshot(4, 0))  # TH32CS_SNAPTHREAD
    check(snapshot.value != HANDLE(-1).value)
    try:
        entry = ThreadEntry()
        entry.size = c.sizeof(entry)
        more = kernel.Thread32First(snapshot, c.byref(entry))
        while more:
            if entry.pid == process.pid:
                thread = HANDLE(check(kernel.OpenThread(0x0802, False, entry.id)))
                try:
                    check(kernel.GetProcessIdOfThread(thread) == process.pid)
                    check(kernel.ResumeThread(thread) == 1)
                    return
                finally:
                    kernel.CloseHandle(thread)
            more = kernel.Thread32Next(snapshot, c.byref(entry))
        raise OSError("no primary thread")
    finally:
        kernel.CloseHandle(snapshot)


class Job:
    def __init__(self):
        self.handle = HANDLE(check(kernel.CreateJobObjectW(None, None)))
        self.assigned = False
        try:
            limits = Limits(flags=0x2000)  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            check(kernel.SetInformationJobObject(self.handle, 9, c.byref(limits), c.sizeof(limits)))
        except BaseException:
            self.close()
            raise

    def attach(self, process):
        check(kernel.AssignProcessToJobObject(self.handle, HANDLE(int(process._handle))))
        self.assigned = True

    def active(self):
        # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION.ActiveProcesses
        stats = (DWORD * 12)()
        check(kernel.QueryInformationJobObject(self.handle, 1, stats, c.sizeof(stats), None))
        return stats[10]

    def terminate(self):
        check(kernel.TerminateJobObject(self.handle, 1))

    def close(self):
        check(kernel.CloseHandle(self.handle))
