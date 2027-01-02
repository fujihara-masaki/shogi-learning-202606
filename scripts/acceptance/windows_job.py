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


class StartupInfoEx(c.Structure):
    # STARTUPINFOW followed by lpAttributeList. All pointers are native width.
    _fields_ = [("cb", DWORD), ("reserved", c.c_void_p), ("desktop", c.c_void_p),
                ("title", c.c_void_p), ("geometry", DWORD * 7), ("flags", DWORD),
                ("show", c.c_ushort), ("padding", c.c_ushort), ("reserved2", c.c_void_p),
                ("stdin", HANDLE), ("stdout", HANDLE), ("stderr", HANDLE),
                ("attributes", c.c_void_p)]


class ProcessInfo(c.Structure):
    _fields_ = [("process", HANDLE), ("thread", HANDLE), ("pid", DWORD), ("tid", DWORD)]


def create_suspended(job, exe, command, cwd, streams, inherit):
    """Assign at creation, including when pytest itself dies during CreateProcessW."""
    size = c.c_size_t()
    kernel.InitializeProcThreadAttributeList(None, 2, 0, c.byref(size))
    check(size.value, "InitializeProcThreadAttributeList")
    attributes = c.create_string_buffer(size.value)
    check(kernel.InitializeProcThreadAttributeList(attributes, 2, 0, c.byref(size)),
          "InitializeProcThreadAttributeList")
    try:
        # Both arrays must live until DeleteProcThreadAttributeList.
        handles = (HANDLE * len(inherit))(*inherit)
        jobs = (HANDLE * 1)(job.value)
        for key, values in ((0x20002, handles), (0x2000D, jobs)):  # HANDLE_LIST, JOB_LIST
            check(kernel.UpdateProcThreadAttribute(attributes, 0, c.c_size_t(key), values,
                                                   c.c_size_t(c.sizeof(values)), None, None),
                  "UpdateProcThreadAttribute")
        info = StartupInfoEx(cb=c.sizeof(StartupInfoEx), flags=0x100,  # STARTF_USESTDHANDLES
                             stdin=streams[0], stdout=streams[1], stderr=streams[2],
                             attributes=c.cast(attributes, c.c_void_p))
        pi = ProcessInfo()
        # Only the already isolated pytest environment. No inherited Job handles.
        check(kernel.CreateProcessW(exe, c.create_unicode_buffer(command), None, None, True,
                                    0x80000 | 4, None, cwd, c.byref(info), c.byref(pi)),
              "CreateProcessW")  # EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED
        return pi
    finally:
        kernel.DeleteProcThreadAttributeList(attributes)


def launch_cli(proc, job_name, status, args, executable, preexec_fn, close_fds, pass_fds,
               cwd, env, startupinfo, creationflags, shell,
               p2cread, p2cwrite, c2pread, c2pwrite, errread, errwrite, *unused):
    """CPython 3.12 Popen hook for the reviewed CLI calls only.

    _winapi.CreateProcess supports handle_list but not job_list. Keep Popen's
    pipe setup, communicate, timeout, text decoding and return code handling.
    """
    import os
    import subprocess
    import sys

    try:
        if (executable is not None or preexec_fn or not close_fds or pass_fds or env is not None
                or startupinfo or creationflags or shell or args[0] != sys.executable):
            raise ValueError("unsupported CLI launch options")
        streams = [int(x) for x in (p2cread, c2pwrite, errwrite)]
        inherit = proc._filter_handle_list(streams)
        if not inherit:
            raise ValueError("missing CLI handles")
        command = subprocess.list2cmdline(args)
        directory = os.fsdecode(cwd) if cwd is not None else None
        sys.audit("subprocess.Popen", args[0], command, directory, None)
        status["launcher_open_ns"] = time.perf_counter_ns()
        job = HANDLE(check(kernel.OpenJobObjectW(5, False, job_name), "OpenJobObjectW"))
        try:
            status["launcher_create_ns"] = time.perf_counter_ns()
            pi = create_suspended(job, args[0], command, directory, streams, inherit)
            proc._handle = subprocess.Handle(pi.process)
            proc.pid = pi.pid
            proc._child_created = True
            check(kernel.CloseHandle(HANDLE(pi.thread)), "CloseHandle")
            status.update(pid=pi.pid, created_filetime=creation_time(proc))
            check(member(HANDLE(pi.process), job), "IsProcessInJob")
            status["launcher_assigned_ns"] = time.perf_counter_ns()
        finally:
            kernel.CloseHandle(job)
    finally:
        proc._close_pipe_fds(p2cread, p2cwrite, c2pread, c2pwrite, errread, errwrite)


def join_runtime(name, *, parent=None, status=None):
    """Join an empty role job. The launcher may have placed us in a different hierarchy."""
    current = HANDLE(-1)
    if parent is not None:
        status["had_job"] = member(current, None)
        status["parent_open_ns"] = time.perf_counter_ns()
        pytest_job = HANDLE(check(kernel.OpenJobObjectW(4, False, parent), "OpenJobObjectW"))  # QUERY
        try:
            status["parent_query_ns"] = time.perf_counter_ns()
            status["in_pytest_job"] = member(current, pytest_job)
        finally:
            kernel.CloseHandle(pytest_job)
    if status is not None:
        status["runtime_open_ns"] = time.perf_counter_ns()
    job = HANDLE(check(kernel.OpenJobObjectW(1, False, name), "OpenJobObjectW"))  # ASSIGN_PROCESS
    try:
        if status is not None:
            status["runtime_assign_ns"] = time.perf_counter_ns()
        check(kernel.AssignProcessToJobObject(job, current), "AssignProcessToJobObject")
        if status is not None:
            status["runtime_assigned_ns"] = time.perf_counter_ns()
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
