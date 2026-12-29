"""Local, single-user storage. Never follow a junction, symlink or hard-linked file."""
import os
import stat


def validate(path, *, directory=True):
    info = path.lstat()
    if (path.is_junction() or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else
                    stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise ValueError("unsafe location")
    if os.name == "nt":
        check_acl(path)
    elif info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise PermissionError("unsafe owner or permissions")


def area(root, *parts, create=False):
    """Validate each existing component, including when there is no history yet."""
    if not root.is_absolute() or ".." in root.parts:
        raise ValueError("invalid root")
    for parent in reversed(root.parents):
        if (parent.is_symlink() or parent.is_junction() or
                getattr(parent.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("invalid ancestor")
    validate(root.parent)
    path = root.parent
    for part in (root.name, *parts):
        path /= part
        if create:
            path.mkdir(mode=0o700, exist_ok=True)
        try:
            validate(path)
        except FileNotFoundError:
            if not create:
                return None
            raise
    return path


def check_acl(path):
    """Verify the process user SID, owner and effective allow entries on local NTFS."""
    import ctypes as c
    from ctypes.wintypes import DWORD, HANDLE, LPVOID

    adv = c.WinDLL("advapi32", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)

    def require(ok):
        if not ok:
            raise PermissionError("unknown access")

    def sid_string(sid):
        value = c.c_wchar_p()
        require(adv.ConvertSidToStringSidW(sid, c.byref(value)))
        try:
            return value.value
        finally:
            kernel.LocalFree(value)

    token = HANDLE()
    require(adv.OpenProcessToken(HANDLE(-1), 8, c.byref(token)))  # TOKEN_QUERY
    try:
        length = DWORD()
        adv.GetTokenInformation(token, 1, None, 0, c.byref(length))  # TokenUser
        require(0 < length.value <= 4096)
        user = c.create_string_buffer(length.value)
        require(adv.GetTokenInformation(token, 1, user, length, c.byref(length)))
        me = sid_string(LPVOID.from_buffer(user))
    finally:
        kernel.CloseHandle(token)

    owner, acl, descriptor = LPVOID(), LPVOID(), LPVOID()
    # SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION
    require(adv.GetNamedSecurityInfoW(str(path), 1, 5, c.byref(owner), None,
                                      c.byref(acl), None, c.byref(descriptor)) == 0)
    try:
        require(owner and acl and sid_string(owner) == me and adv.IsValidAcl(acl))
        permitted = {me, "S-1-5-18", "S-1-5-32-544"}  # SYSTEM, local Administrators
        granted = 0
        # ACL.AceCount is a WORD at offset 4. Only simple allow/deny ACEs are supported.
        for i in range(c.c_ushort.from_address(acl.value + 4).value):
            ace = LPVOID()
            require(adv.GetAce(acl, i, c.byref(ace)))
            kind, flags = c.string_at(ace, 2)
            if flags & 8:  # INHERIT_ONLY_ACE
                continue
            require(kind in (0, 1))
            mask = DWORD.from_address(ace.value + 4).value
            sid = sid_string(LPVOID(ace.value + 8))
            if kind == 1:
                require(not (mask & 0x500F01FF))  # cannot prove access through deny entries
            elif sid in (me, "S-1-3-4"):  # OWNER RIGHTS applies to the verified owner above.
                granted |= mask
            elif sid not in permitted:
                # Generic write/all, DELETE, WRITE_DAC/OWNER and file mutation bits.
                require(not (mask & 0x500D0156))
        require(granted & 0x10000000 or granted & 0x10003 == 0x10003)
    finally:
        kernel.LocalFree(descriptor)
