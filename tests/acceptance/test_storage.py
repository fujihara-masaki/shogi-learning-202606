"""Exercise the Windows ACL check with fixed Win32 responses on any host."""
import ctypes as c
import struct
import sys
import unittest
from ctypes import wintypes
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "acceptance"))
import storage


ME = "S-1-5-21-1-2-3-1001"
OTHER = "S-1-5-21-1-2-3-1002"
OWNER_RIGHTS = "S-1-3-4"
FULL = 0x1F01FF
# CPython 3.12.10 mkdir(0o700): (A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;OW)
PRIVATE = [(0, 3, FULL, sid) for sid in ("S-1-5-18", "S-1-5-32-544", OWNER_RIGHTS)]


def check(entries, owner=ME):
    # Keep the ACL header and ACE buffers alive while check_acl reads them.
    # SID pointers are opaque to the checker. Only the Win32 calls are mocked.
    acl = c.create_string_buffer(struct.pack("<BBHHH", 2, 0, 8, len(entries), 0))
    aces = []
    sids = {1: ME, 2: owner}
    for kind, flags, mask, sid in entries:
        ace = c.create_string_buffer(struct.pack("<BBHI", kind, flags, 12, mask), 12)
        aces.append(ace)
        sids[c.addressof(ace) + 8] = sid

    def token_info(token, kind, buffer, size, length):
        length._obj.value = c.sizeof(c.c_void_p)
        if buffer is not None:
            c.c_void_p.from_buffer(buffer).value = 1
            return True
        return False

    def security_info(path, kind, flags, out_owner, group, out_acl, sacl, descriptor):
        out_owner._obj.value = 2
        out_acl._obj.value = c.addressof(acl)
        return 0

    def get_ace(acl, index, out):
        out._obj.value = c.addressof(aces[index])
        return True

    def convert(sid, out):
        out._obj.value = sids[sid.value]
        return True

    api = Mock(OpenProcessToken=Mock(return_value=True), IsValidAcl=Mock(return_value=True),
               GetTokenInformation=token_info, GetNamedSecurityInfoW=security_info,
               GetAce=get_ace, ConvertSidToStringSidW=convert)
    # DWORD is always 32 bits on Windows, even when the test host's long is wider.
    with patch.object(wintypes, "DWORD", c.c_uint32), \
            patch.object(c, "WinDLL", create=True, return_value=api):
        storage.check_acl(Path("ShogiAT"))


class WindowsAclTests(unittest.TestCase):
    def test_cpython_private_directory(self):
        check(PRIVATE)

    def test_inherited_third_party_mutation_rights_are_still_rejected(self):
        inherited = 0x10
        check(PRIVATE + [(0, inherited | 8, FULL, OTHER)])
        for mask in (0x2, 0x10000, 0x40000, 0x40000000):
            with self.subTest(mask=mask), self.assertRaises(PermissionError):
                check(PRIVATE + [(0, inherited, mask, OTHER)])

    def test_owner_rights_combine_with_explicit_user_permissions(self):
        check([(0, 0, 0x10001, ME), (0, 0, 0x2, OWNER_RIGHTS)])
        with self.assertRaises(PermissionError):
            check([(0, 0, 0x2, OWNER_RIGHTS)])

    def test_owner_rights_require_current_user_as_owner(self):
        with self.assertRaises(PermissionError):
            check(PRIVATE, owner=OTHER)

    def test_owner_rights_do_not_allow_third_party_writes(self):
        with self.assertRaises(PermissionError):
            check(PRIVATE + [(0, 0, 0x2, OTHER)])

    def test_owner_rights_are_subject_to_deny_and_inherit_only(self):
        with self.assertRaises(PermissionError):
            check([(1, 0, 0x2, OWNER_RIGHTS)] + PRIVATE)
        with self.assertRaises(PermissionError):
            check([(0, 8, FULL, OWNER_RIGHTS)])
