"""Local preparation layout. Only work/<new id> is ever a checkout parent."""
import hashlib
import json
import os
import socket
import stat
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import reviews
import storage

TOOL = Path(__file__).absolute().parents[2]
SETTING = "folders.json"


class Busy(Exception):
    pass


class UnknownUser(Exception):
    pass


class EvidenceConflict(Exception):
    """A registered directory would receive evidence writes."""


def owner_key():
    user = reviews.current_user() if os.name == "nt" else str(os.getuid())
    if not user:
        raise UnknownUser
    return hashlib.sha256(user.casefold().encode()).hexdigest()


@contextmanager
def exclusive():
    """An OS-owned lock survives changes to LOCALAPPDATA, but not process exit."""
    key = owner_key()
    if os.name == "nt":
        import ctypes as c
        from ctypes.wintypes import HANDLE

        kernel = c.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.restype = HANDLE
        handle = kernel.CreateMutexW(None, False, "Global\\ShogiAT-" + key)
        if not handle:
            raise PermissionError
        try:
            if c.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
                raise Busy
            yield key
        finally:
            kernel.CloseHandle(HANDLE(handle))
    else:
        # Linux offline tests. No filesystem entry or TCP listener.
        with socket.socket(socket.AF_UNIX) as lock:
            try:
                lock.bind(f"\0ShogiAT-{os.getuid()}")
            except OSError:
                raise Busy from None
            yield key


def identity(path):
    info = path.lstat()
    if not info.st_ino:
        raise ValueError("unknown file ID")
    return [info.st_dev, info.st_ino]


def local_directory(path):
    if not path.is_absolute() or ".." in path.parts or path == path.parent:
        raise ValueError("absolute folder required")
    if os.name == "nt":
        import ctypes as c
        kernel = c.WinDLL("kernel32", use_last_error=True)
        fs = c.create_unicode_buffer(64)
        if (len(path.drive) != 2 or kernel.GetDriveTypeW(path.anchor) != 3
                or not kernel.GetVolumeInformationW(path.anchor, None, 0, None, None, None, fs, len(fs))
                or fs.value != "NTFS"):
            raise ValueError("local NTFS required")
    for entry in (*reversed(path.parents), path):
        info = entry.lstat()
        if (not stat.S_ISDIR(info.st_mode) or entry.is_junction()
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("linked path")
    if path.resolve(strict=True) != path:
        raise ValueError("alias")
    return identity(path)


def overlap(a, b):
    # Compare file IDs too (different drive letters, casing or mount aliases).
    for folder, other in ((a, b), (b, a)):
        expected = identity(folder)
        if any(expected == identity(p) for p in (other, *other.parents)):
            return True
    return False


def layout(root, normal, previous, *, create=False):
    folders = {"normal": normal, "previous": previous, "root": root, "tool": TOOL}
    ids = {key: local_directory(path) for key, path in folders.items()}
    for a, b in ((normal, previous), (normal, root), (previous, root),
                 (normal, TOOL), (previous, TOOL)):
        if overlap(a, b):
            raise ValueError("overlap")
    # A separately installed tool may be a sibling of work inside ShogiAT.
    if overlap(root, TOOL) and (TOOL == root or root not in TOOL.parents):
        raise ValueError("tool contains management root")
    for name in ("work", "runs", "reviews"):
        if TOOL.is_relative_to(root / name):
            raise ValueError("tool in reserved location")
    work = storage.area(root, "work", create=create)
    if work is None:
        raise ValueError("work missing")
    ids["work"] = local_directory(work)
    for name in ("runs", "reviews"):
        other = storage.area(root, name)
        if other and overlap(work, other):
            raise ValueError("shared directory")
    if any(overlap(work, path) for path in (normal, previous, TOOL)):
        raise ValueError("work alias")
    # The tool can be upgraded independently. Validate its current location each time.
    del ids["tool"]
    return {"normal": str(normal), "previous": str(previous), "ids": ids}


def read_setting(root):
    path = root / SETTING
    try:
        storage.validate(path, directory=False)
    except FileNotFoundError:
        return None
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=reviews.unique_keys)
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in ("normal", "previous")):
        raise ValueError("invalid folders")
    ids = data.get("ids")
    if not isinstance(ids, dict):
        raise ValueError("missing folder IDs")
    for key in ("normal", "previous", "root", "work"):
        pair = ids.get(key)
        if not (isinstance(pair, list) and len(pair) == 2 and all(type(n) is int for n in pair)
                and pair[1]):
            raise ValueError("invalid folder ID")
    return data


def reserve_runs(root):
    """Check the evidence destination independently of the later work checks."""
    storage.area(root, create=True)
    data = read_setting(root)
    protected = []
    if data is not None:
        # The original directories can move and be replaced at their old paths.
        # Compare stored IDs, not just the current names. An unrelated work
        # error or missing setup must still be reportable in a safe runs folder.
        ids = data["ids"]
        protected = [ids["normal"], ids["previous"], ids["work"]]
        if local_directory(root) != ids["root"]:
            raise ValueError("management root changed")
        if any(identity(path) in protected for path in (root, *root.parents)):
            raise EvidenceConflict
    runs = storage.area(root, "runs")
    if runs is None:
        # A new directory can reuse a deleted folder's file ID. Require
        # exclusive creation so an intervening move cannot pass as new.
        runs = root / "runs"
        runs.mkdir(mode=0o700)
        storage.validate(runs)
        return local_directory(runs)
    runs_id = local_directory(runs)
    if runs_id in protected:
        raise EvidenceConflict
    return runs_id


def load(root):
    storage.area(root)
    data = read_setting(root)
    if data is None or data != layout(root, Path(data["normal"]), Path(data["previous"])):
        raise ValueError("folder changed")
    return data


def write(path, content):
    """Flush and verify a private file before publishing it by replacement."""
    try:
        storage.validate(path, directory=False)
    except FileNotFoundError:
        pass
    with tempfile.NamedTemporaryFile(dir=path.parent, delete_on_close=False) as stream:
        temporary = Path(stream.name)
        stream.write(content.encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
        stream.close()
        storage.validate(temporary, directory=False)
        if temporary.read_bytes() != content.encode("utf-8"):
            raise OSError
        temporary.replace(path)
    storage.validate(path, directory=False)
    if path.read_bytes() != content.encode("utf-8"):
        raise OSError


def setup(root):
    try:
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            print("対話端末で -SetupFolders を実行してください。")
            return 2
        with exclusive():
            storage.area(root, create=True)
            print(f"検証領域  {root / 'work'}  証拠  {root / 'runs'}")
            path = root / SETTING
            if path.exists():
                storage.validate(path, directory=False)
                print("現在の設定", path.read_text(encoding="utf-8"))
            normal = Path(input("通常用フォルダーの絶対パス（Enter 取消） "))
            if normal == Path():
                return 2
            previous = Path(input("既存受入用フォルダーの絶対パス（Enter 取消） "))
            if previous == Path():
                return 2
            print(f"保護対象  {normal}  /  {previous}")
            if input("検証領域を確認し、この組合せを保存 [y/Enter 取消] ") != "y":
                return 2
            data = layout(root, normal, previous, create=True)
            write(path, json.dumps(data, ensure_ascii=False, indent=2))
            if load(root) != data:
                raise OSError
            print("検証領域・保護対象を保存しました。")
            return 0
    except UnknownUser:
        print("本人を確認できません。Windows アカウントを確認してください。")
        return 2
    except Busy:
        print("別の準備・設定の終了を待ってください。")
        return 2
    except (KeyboardInterrupt, EOFError):
        print("中断。-SetupFolders で設定を確認してください。")
        return 5
    except (OSError, ValueError, RuntimeError):
        print("設定未確定。絶対パス・権限・重複・リンク・保存先を確認してください。")
        return 7
