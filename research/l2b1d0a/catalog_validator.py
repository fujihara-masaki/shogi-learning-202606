"""Offline Linux fixture only. Trust anchors are F's Git blobs and its locked case."""
import hashlib
import json
import os
from pathlib import Path
import stat

MODEL = "gpt-5.6-luna"
SOURCE = "1384625c0b6b3e67d3c60da29becea2b017f2c283fc1e2d05b8edafb4698eb10"
LOCKED = "80b487350ffebe8521132b721e5110f189e84d7716822ac1d784d072d6ebfaec"
CONFIG = "8d7b29947ce29190ec17f97aaedd8529613ac2c1e7f66bf04cbd22ba8e7ad8b8"
EXECUTION = (MODEL, "openai", "low", "default")
MAX_BYTES = 2 ** 22


class Reject(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise Reject(reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False,
                      sort_keys=True, separators=(",", ":")).encode("utf-8")


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "duplicate key")
        obj[key] = value
    return obj


def parse(raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, "missing or oversized")
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        canonical(obj)  # Reject unpaired surrogates, NaN, Infinity and overflowing floats.
        return obj
    except Reject:
        raise
    except (ValueError, RecursionError) as exc:
        raise Reject("invalid JSON or UTF-8") from exc


def reference(source):
    require(type(source) is bytes and digest(source) == SOURCE, "source evidence")
    rows = [m for m in parse(source)["models"] if m["slug"] == MODEL]
    require(len(rows) == 1, "source slug")
    locked = dict(rows[0], tool_mode="direct", multi_agent_version="disabled",
                  apply_patch_tool_type=None, shell_type="disabled",
                  experimental_supported_tools=[], supports_search_tool=False)
    result = {"models": [locked]}
    require(digest(canonical(result) + b"\n") == LOCKED, "reference drift")
    return result


def validate(raw, source, execution):
    require(type(execution) is tuple and execution == EXECUTION, "execution binding")
    obj = parse(raw)
    require(type(obj) is dict and set(obj) == {"models"}, "root keys")
    rows = obj["models"]
    require(type(rows) is list and len(rows) == 1, "single model")
    row = rows[0]
    require(type(row) is dict and row.get("slug") == MODEL, "exact slug")
    # Compare typed JSON at every depth (including false vs 0 and absent vs null).
    require(canonical(obj) == canonical(reference(source)), "model schema or attributes")
    require(digest(raw) == LOCKED, "catalog bytes")


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _read(path):
    require(path.is_absolute() and path.anchor == "/" and ".." not in path.parts, "path")
    directory = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    parent = os.open("/", directory)
    try:
        for name in path.parts[1:-1]:
            child = os.open(name, directory, dir_fd=parent)
            os.close(parent)
            parent = child
        folder = os.fstat(parent)
        require(folder.st_uid == os.getuid() and not folder.st_mode & 0o077, "private folder")
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                    and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o400,
                    "file protection")
            data = stream.read(MAX_BYTES + 1)
            identity = _identity(info)
            require(identity == _identity(os.fstat(fd)) ==
                    _identity(os.stat(path.name, dir_fd=parent, follow_symlinks=False)), "changed")
            return data, (folder.st_dev, folder.st_ino, identity)
    finally:
        os.close(parent)


class Snapshot:
    """Track path and file identities across checks. Mount enforcement belongs to the harness."""

    def __init__(self, catalog: Path, config: Path, source: bytes):
        self.paths = (catalog, config)
        self.source = source
        self.binding = self._check()

    def _check(self):
        try:
            raw, catalog_id = _read(self.paths[0])
            settings, config_id = _read(self.paths[1])
        except OSError as exc:
            raise Reject("unavailable path or link") from exc
        validate(raw, self.source, EXECUTION)
        require(digest(settings) == CONFIG, "config bytes")
        return self.paths, catalog_id, config_id

    def recheck(self):
        require(self._check() == self.binding, "snapshot replaced")
