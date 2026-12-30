"""Fetch just the approved PR and its real base into a fresh independent clone."""
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path, PurePosixPath

import children
import github_read as github
import storage

REMOTE = github.WEB + ".git"
PROTOCOL = "https"
NETWORK_SECONDS = 180
LOCAL_SECONDS = 30
RESERVE = 16 * 1024**2
INITIAL_FREE = 128 * 1024**2


class Failure(Exception):
    def __init__(self, reason, code=3):
        super().__init__(reason)
        self.code = code


def require(ok, reason, code=3):
    if not ok:
        raise Failure(reason, code)


def free(path, needed):
    available = shutil.disk_usage(path).free
    require(available >= needed, "空き容量不足")
    return available


def executable():
    # Do not search the current directory, use shell aliases or run a .cmd wrapper.
    for folder in os.get_exec_path():
        base = Path(folder.strip('"'))
        program = base / ("git.exe" if os.name == "nt" else "git")
        if base.is_absolute() and program.is_file() and os.access(program, os.X_OK):
            return program.resolve(strict=True)
    raise Failure("Git 実行ファイルを確認できません")


def inspect_folder(path, *, metadata=False):
    """Count regular files without traversing links, junctions or mounts."""
    total = 0
    storage.validate(path)
    for entry in path.iterdir():
        info = entry.lstat()
        directory = stat.S_ISDIR(info.st_mode)
        storage.validate(entry, directory=directory)
        if directory:
            require(not entry.is_mount(), "別のマウントを検出")
            total += inspect_folder(entry)
        else:
            total += info.st_size
    if metadata:
        for name in ("commondir", "gitdir", "worktrees", "objects/info/alternates",
                     "objects/info/http-alternates", "info/grafts", "refs/replace", "shallow"):
            require(not (path / name).exists(), "共有・外部 Git 管理情報を検出")
    return total


def check_file(name):
    parts = name.casefold().split("/")
    leaf = parts[-1]
    require(all(part and part not in (".", "..", ".git") and not part.endswith((" ", "."))
                and ":" not in part and "\\" not in part for part in parts), "不正な展開先")
    require(not set(parts).intersection({".venv", "venv", "node_modules", ".e2e"})
            and leaf not in {"pyvenv.cfg", ".npmrc", "pip.ini", "pip.conf"}
            and not (leaf.startswith(".env") and leaf != ".env.example"),
            "既存の環境・設定を検出")
    if re.search(r"\.(?:db|sqlite3?)(?:-(?:wal|shm|journal))?$", leaf):
        require(name == "backend/tests/fixtures/yaneuraou_book_sample.db", "DB 混入を検出")


def changes(raw):
    statuses = {"A": "added", "M": "modified", "D": "removed", "T": "changed",
                "R": "renamed", "C": "copied"}
    result = []
    fields = raw.decode("utf-8").split("\0")
    require(fields.pop() == "", "Git 差分の末尾不正", 2)
    items = iter(fields)
    for status in items:
        require(re.fullmatch(r"[AMDT]|[RC][0-9]{1,3}", status), "未対応の Git 差分", 2)
        old = next(items, None) if status[0] in "RC" else ""
        name = next(items, None)
        require(name and old is not None, "Git 差分の欠落", 2)
        result.append((statuses[status[0]], name, old))
    return sorted(result)


class Copy:
    def __init__(self, run):
        self.run = run
        self.work = run.root / "work" / run.data["id"]
        self.repo = self.work / "repo"
        self.meta = self.repo / ".git"
        self.scratch = self.work / "tmp"
        self.git = executable()
        self.local = run.data["local"]
        self.config = None

    def create(self):
        self.run.check_folders()
        self.local["free_before"] = free(self.work.parent, INITIAL_FREE)
        for path in (self.work, self.scratch, self.repo):
            self.run.check_folders()
            path.mkdir(mode=0o700)
            self.run.remember(path)
        self.run.check_folders()
        self.env = children.environment(self.scratch, self.git)
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_ATTR_NOSYSTEM="1", GIT_ALLOW_PROTOCOL=PROTOCOL,
                        GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never",
                        GIT_NO_REPLACE_OBJECTS="1", GIT_CEILING_DIRECTORIES=str(self.work))
        self.local["git"] = self.command("--version").decode().strip()

    def command(self, operation, *args, network=False, outside=False):
        self.run.check_objects()
        if self.config is not None:
            self.check_metadata()
        options = ["core.hooksPath=" + str(self.work / "no-hooks"), "core.fsmonitor=false",
                   "core.autocrlf=false", "core.protectNTFS=true", "core.longpaths=true",
                   "credential.helper=", "http.followRedirects=false", "submodule.recurse=false",
                   "fetch.recurseSubmodules=false", "fetch.fsckObjects=true",
                   "maintenance.auto=false", "gc.auto=0"]
        argv = [str(self.git)] + [item for value in options for item in ("-c", value)]
        if not outside:
            argv.extend(["-C", str(self.repo)])
        argv.extend([operation, *args])
        timeout = NETWORK_SECONDS if network else LOCAL_SECONDS
        entry = {"command": operation, "executable": self.git.name, "limit": timeout,
                 "cwd": "work/" + self.work.name, "stage": self.run.data["stage"]}
        self.run.data["children"].append(entry)
        self.run.checkpoint()
        if network or operation == "checkout":
            self.run.check_folders()
            self.run.check_history()
        try:
            with children.managed(argv, self.work, self.env, entry, self.run.checkpoint) as child:
                output, _ = child.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            raise Failure(f"Git {operation} 時間切れ") from None
        require(child.returncode == 0, f"Git {operation} 失敗（終了{child.returncode}）",
                2 if network else 3)
        require(entry["stopped"], "Git の終了を確認できません", 6)
        return output

    def check_metadata(self):
        for path in (self.meta, self.meta / "objects", self.meta / "objects/info"):
            storage.validate(path)
        config = self.meta / "config"
        storage.validate(config, directory=False)
        require(config.read_bytes() == self.config, "Git 設定が変化")
        for name in ("commondir", "gitdir", "objects/info/alternates", "objects/info/http-alternates"):
            try:
                (self.meta / name).lstat()
            except FileNotFoundError:
                continue
            raise Failure("外部 Git 管理情報を検出")

    def clone(self, target):
        ref = "refs/heads/" + target["base_ref"]
        self.command("check-ref-format", ref, outside=True)
        require(not any(self.repo.iterdir()), "コピー先が空ではありません")
        self.command("clone", "--no-checkout", "--no-local", "--no-hardlinks", "--no-tags",
                     "--no-recurse-submodules", "--template=", "--single-branch",
                     "--branch=" + target["base_ref"], "--", REMOTE, str(self.repo),
                     network=True, outside=True)
        self.run.remember(self.meta)
        inspect_folder(self.meta, metadata=True)
        self.config = (self.meta / "config").read_bytes()
        settings = self.command("config", "--file", str(self.meta / "config"),
                                "--no-includes", "--name-only", "-z", "--list", outside=True)
        permitted = {"core.repositoryformatversion", "core.filemode", "core.bare",
                     "core.logallrefupdates", "core.symlinks", "core.ignorecase",
                     "remote.origin.url", "remote.origin.fetch", "remote.origin.tagopt",
                     f"branch.{target['base_ref']}.remote", f"branch.{target['base_ref']}.merge"}
        require(set(settings.decode().rstrip("\0").split("\0")) <= permitted, "外部 Git 設定を検出")
        self.local["clone_base"] = self.revision(ref)
        require(self.local["clone_base"] == target["base"], "clone 中に base が変化", 2)

    def revision(self, ref):
        value = self.command("rev-parse", "--verify", ref).decode().strip()
        require(github.SHA.fullmatch(value), "Git 参照不正", 2)
        return value

    def fetch(self, target):
        self.command("fetch", "--atomic", "--no-tags", "--no-recurse-submodules", "--",
                     REMOTE, f"refs/pull/{target['pr']}/head:refs/at/head",
                     f"refs/heads/{target['base_ref']}:refs/at/base", network=True)
        inspect_folder(self.meta, metadata=True)
        self.refs(target)
        head, base = target["head"], target["base"]
        merge = self.command("merge-base", "--all", base, head).decode().strip()
        require(github.SHA.fullmatch(merge), "共通祖先を一意に確定できません", 2)
        self.local["merge_base"] = merge
        files = self.run.data["files"]
        copies = ["--find-copies-harder"] if any(f["status"] == "copied" for f in files) else []
        raw = self.command("diff", "--no-ext-diff", "--no-textconv", "--name-status", "-z",
                           "--find-renames", *copies, merge, head, "--")
        self.local["changes"] = changes(raw)
        require(self.local["changes"] == sorted((f["status"], f["path"], f.get("previous", ""))
                                                for f in files), "Git と PR 全差分が不一致", 2)

    def refs(self, target):
        for key, ref in (("head", "refs/at/head"), ("base", "refs/at/base"),
                         ("tree", "refs/at/head^{tree}")):
            self.local[key] = self.revision(ref)
        require(all(self.local[k] == target[k] for k in ("head", "base", "tree")),
                "取得した head・base・tree が承認版と不一致", 2)

    def checkout(self, target):
        tree = self.command("ls-tree", "-rlz", target["head"])
        paths = set()
        size = 0
        for line in tree.rstrip(b"\0").split(b"\0"):
            attrs, _, name = line.partition(b"\t")
            fields = attrs.split()
            require(len(fields) == 4 and fields[0] in (b"100644", b"100755")
                    and fields[1] == b"blob", "リンク・サブモジュール等を検出")
            name = name.decode()
            check_file(name)
            require(name.casefold() not in paths, "同名の展開先を検出")
            paths.add(name.casefold())
            size += int(fields[3])
        self.local["tree_bytes"] = size
        self.local["free_checkout"] = free(self.work, 2 * size + RESERVE)
        require(list(self.repo.iterdir()) == [self.meta] and not (self.meta / "index").exists(),
                "展開前の作業先・index が空ではありません")
        self.command("checkout", "--no-overwrite-ignore", "--no-recurse-submodules",
                     "--detach", target["head"], "--")
        self.paths = paths

    def verify(self, target, generated=()):
        self.run.check_folders()
        self.local["clean"] = False
        self.local["bytes"] = inspect_folder(self.work)
        inspect_folder(self.meta, metadata=True)
        self.refs(target)
        self.local["HEAD"] = self.revision("HEAD")
        self.local["HEAD_tree"] = self.revision("HEAD^{tree}")
        flags = self.command("ls-files", "-v", "-z").rstrip(b"\0").split(b"\0")
        require(all(row.startswith(b"H ") for row in flags), "index に未検査の項目を検出")
        self.local["index_tree"] = self.command("write-tree").decode().strip()
        require((self.meta / "HEAD").read_text(encoding="ascii").strip() == target["head"]
                and self.local["HEAD"] == target["head"]
                and self.local["HEAD_tree"] == self.local["index_tree"] == target["tree"],
                "detached HEAD・tree・index 不一致")
        # matching emits ignored directory names even for excluded pathspecs.
        # traditional with -uall respects the exclusions. The filesystem walk
        # below still checks every non-generated directory, including empty ones.
        ignored = "--ignored=traditional" if generated else "--ignored=matching"
        exclusions = [":(exclude,literal)" + name for name in generated]
        for name in generated:
            require(self.repo / name in self.run.objects, "未登録の生成物")
        require(not self.command("diff", "--no-ext-diff", "--no-textconv", "--raw", "HEAD", "--")
                and not self.command("status", "--porcelain=v1", "-z",
                                     ignored, "--untracked-files=all", "--", *exclusions),
                "追跡差分・未追跡・無視ファイルを検出")
        # Git status can omit empty directories, including empty ignored environments.
        actual = set()
        directories = {str(parent) for name in self.paths for parent in PurePosixPath(name).parents}
        for parent, dirs, names in self.repo.walk(on_error=raise_error):
            if parent == self.repo:
                dirs.remove(".git")
            dirs[:] = [d for d in dirs if (parent / d).relative_to(self.repo).as_posix() not in generated]
            require(parent.relative_to(self.repo).as_posix().casefold() in directories,
                    "予定外のディレクトリを検出")
            for name in names:
                rel = (parent / name).relative_to(self.repo).as_posix()
                check_file(rel)
                actual.add(rel.casefold())
        require(actual == self.paths, "展開ファイル不一致")
        self.local["free_after"] = free(self.work, RESERVE)
        self.local["clean"] = True


def raise_error(error):
    raise error
