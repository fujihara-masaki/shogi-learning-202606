"""Metadata-only Windows cache checks. Never open a cache file or log a user path."""
import os
import stat
import time
from contextlib import contextmanager
from pathlib import Path

import storage
from copy_check import Failure

CACHE = Path("Microsoft/Windows/Caches")
PROFILE = ("ProgramData", "ALLUSERSPROFILE", "LOCALAPPDATA", "APPDATA", "USERPROFILE")
NORMAL = ("ProgramData", "LOCALAPPDATA")


def metadata(folder):
    try:
        if not stat.S_ISDIR(folder.lstat().st_mode) or folder.is_junction():
            return None
    except FileNotFoundError:
        return {}
    except OSError:
        return None
    try:
        return {p.name: (s.st_size, s.st_mtime_ns) for p in folder.iterdir() for s in [p.lstat()]}
    except OSError:
        return None


def cache_snapshot():
    result = {}
    for key in NORMAL:
        root = Path(os.environ.get(key, ""))
        result[key] = None
        if root.is_absolute():
            try:
                (root / CACHE).lstat()
            except FileNotFoundError:
                result[key] = "absent"
            except OSError:
                pass
            else:
                result[key] = metadata(root / CACHE)
    return result


def comparison(before, after):
    return {k: "unknown" if before.get(k) is None or after.get(k) is None else
            "unchanged" if before[k] == after[k] else "changed" for k in NORMAL}


def isolate(root, env, *, guard=True):
    """Fresh destinations only. Do not point at or modify real known folders."""
    storage.validate(root)
    marks = {}
    for key in PROFILE:
        directory = root / ("at-" + key)
        directory.mkdir(mode=0o700)
        env[key] = str(directory)
        if guard and key in (*NORMAL, "ALLUSERSPROFILE"):
            # A regular file at the ancestor prevents the OS creating Caches
            # underneath. No ACL changes, and nothing at Caches is pre-created.
            parent = directory / CACHE.parent
            parent.parent.mkdir(mode=0o700)
            parent.touch(exist_ok=False)
            marks[key] = parent.lstat().st_ino
    return marks


def inspect(root, mark=None):
    """Do not follow links or mistake an unobservable destination for an empty one."""
    try:
        if (root / "%SystemDrive%").exists():
            return {"kind": "literal", **summary(root / "%SystemDrive%/ProgramData" / CACHE)}
        if mark is not None:
            parent = root / CACHE.parent
            for path in (root, parent.parent):
                storage.validate(path)
            storage.validate(parent, directory=False)
            info = parent.lstat()
            if info.st_ino != mark or info.st_size:
                return {"kind": "guard_changed"}
        elif (root / CACHE).exists():
            return {"kind": "direct", **summary(root / CACHE)}
        return None
    except (ValueError, OSError):
        return {"kind": "unknown"}


def summary(folder):
    files = metadata(folder)
    if files is None:
        return {"files": None, "bytes": None}
    return {"files": len(files), "bytes": sum(size for size, _ in files.values())}


class Watch:
    def __init__(self, root, env, marks, *, copy, normal=False, diagnostic=None):
        self.diagnostic = diagnostic
        self.locations = {"scratch": root, "copy": copy}
        self.locations.update({k: Path(env[k]) for k in PROFILE if k in env})
        self.marks = marks
        self.before = cache_snapshot() if normal else None
        self.rows = []
        self.last_cli = 0

    def sample(self, stage, *, enforce=True):
        row = dict(stage=stage, ns=time.perf_counter_ns(), findings={})
        self.rows.append(row)
        for key, root in self.locations.items():
            issue = inspect(root, self.marks.get(key))
            if issue:
                row["findings"][key] = issue
        if self.before is not None:
            row["normal"] = comparison(self.before, cache_snapshot())
        else:
            row["normal_scope"] = "unmeasured"
        if self.diagnostic:
            row["condition"] = self.diagnostic
        if enforce and self.blocked(row):
            raise Failure("Windows キャッシュの生成・変更または隔離先の検査不備")
        return row

    def blocked(self, row):
        return ((row["findings"] and (not self.diagnostic or "copy" in row["findings"]))
                or "changed" in row.get("normal", {}).values())

    def private_only(self):
        return (any(row["findings"] for row in self.rows)
                and all("copy" not in row["findings"]
                        and all(x["kind"] in ("literal", "direct") for x in row["findings"].values())
                        and all(v == "unchanged" for v in row.get("normal", {}).values())
                        for row in self.rows))

    @contextmanager
    def step(self, operation, entry):
        if operation == "pytest":
            entry["cache_checks"] = self.rows
        self.sample(operation + ".start")
        try:
            yield
        finally:
            # This snapshot must not replace an exception that is already in flight.
            if operation == "pytest" and self.last_cli:
                self.sample(f"cli.{self.last_cli}.end", enforce=False)
            row = self.sample(operation + ".end", enforce=False)
            items = entry.get("interpreters", [])
            row.update(launcher=entry.get("pid"), launcher_created=entry.get("created_filetime"),
                       stopped=entry.get("stopped"), runtimes=[item.get("pid") for item in items],
                       created=[item.get("created_filetime") for item in items])
            if operation == "pytest":
                entry["cache_checks"] = list(self.rows)
        if self.blocked(self.rows[-1]):
            raise Failure("Windows キャッシュ検査失敗")

    def cli(self, role, event):
        if event == "request":
            if self.last_cli:
                self.sample(f"cli.{self.last_cli}.end")
            self.last_cli = role
        self.sample(f"cli.{role}.{event}")

    def complete(self):
        return bool(self.rows) and all(not row["findings"] and
            all(state == "unchanged" for state in row.get("normal", {}).values()) for row in self.rows)
