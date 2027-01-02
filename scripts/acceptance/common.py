"""AT2c: fixed commands within a single approved preparation and its lifetime."""
import hashlib
import os
import subprocess
import threading
import time

import children
import dependencies as deps
import evidence
import plan
import python_process
import resolution
import storage
from copy_check import Failure, require
from evidence import RecordingError

STAGES = ("pytest", "Vitest", "lint", "build")
LIMIT = 600


def authorize(scope):
    require({"prepare", "common"} <= set(scope["permissions"]) and set(STAGES) <= set(scope["tests"])
            and (scope["preparation"], scope["definitions"], scope["mapping"]) ==
            (plan.PREPARATION, plan.DEFINITIONS, plan.MAPPING), "共通4工程の許可・条件不一致", 2)


def cause(data, code, reason):
    if "first_failure" not in data or data["first_failure"]:
        return
    name = data["stage"]
    detail = data["stages"].get(name, {})
    original = detail.get("process_exit")
    if name not in STAGES:
        last = next((c for c in reversed(data["children"]) if c.get("stage") == name), {})
        original = last.get("exit_code")
    data["first_failure"] = dict(stage=name, code=code, reason=reason, exit_code=original)
    if code == 7:
        data["record_error"] = True


def issue(data, message):
    if "issues" in data and message not in data["issues"]:
        data["issues"].append(message)


def freshness(data):
    expected = data["expected"]
    if data.get("final_snapshot", data["observations"][0]["snapshot"]) != data["observations"][0]["snapshot"]:
        data["latest"] = "旧版の結果"
        return
    for obs in data["observations"]:
        for key in ("snapshot", "observed_update"):
            snap = obs.get(key)
            if snap and (snap["state"] != "open" or any(snap[k] != expected[k] for k in
                                                       ("head", "base", "base_ref"))):
                data["latest"] = "旧版の結果"
                return
        if obs.get("files_changed"):
            data["latest"] = "旧版の結果・全差分が変化"
            return
        if obs.get("tree", expected["tree"]) != expected["tree"]:
            data["latest"] = "旧版の結果"
            return
    if data.get("final_unavailable") or any(not item["query_ok"] for item in data["observations"]):
        data["latest"] = "最新性判定不能"


STATUS = "／Playwright E2E 未実施／共通5工程未完了／受入未判定"


def summary(data):
    yield ("自動試験あり" if data["automatic_tests"] else "自動試験なし") + "  追加・W・手動 未実施"
    yield f"最新性 {data['latest']}  前回実行 {data['previous_run'] or 'なし・未確認'}"
    first = data["first_failure"]
    if first:
        yield f"初因 {first['stage']}  {first['reason']}  元の終了コード {first['exit_code']}  判定 {first['code']}"
    else:
        yield "初因なし"
    yield from data["issues"]
    for child in data["children"]:
        if child.get("test") and "pid" in child and not child.get("stopped"):
            yield children.stop_diagnostic(child)
    for name in STAGES:
        row = data["stages"][name]
        yield (f"{name} {row['state']}  件数 {row.get('count', '―')}  スキップ {row.get('skipped', '―')}  "
               f"終了 {row.get('process_exit', '―')}  {row.get('seconds', '―')} 秒  {row.get('reason', '')}  "
               f"{row.get('stdout', '')} {row.get('stderr', '')}")


def fingerprint(root):
    """Bind files to identity AND bytes. Never traverse a reparse point."""
    found = {}

    def visit(path):
        directory = path.is_dir()
        storage.validate(path, directory=directory)
        st = path.lstat()
        key = path.relative_to(root).as_posix()
        if directory:
            require(not path.is_mount(), "生成先に別のマウントを検出", 2)
            found[key] = (st.st_dev, st.st_ino)
            for child in path.iterdir():
                if path != root or child.name != ".git":
                    visit(child)
        else:
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            found[key] = (st.st_dev, st.st_ino, st.st_mtime_ns, digest)

    visit(root)
    return found


def generated(front, name):
    """Exact additions only, including directories. TS info and dist must be new."""
    modules = front / "node_modules"
    if name == "Vitest":
        return {modules / suffix for suffix in (
            ".vite-temp", ".vite/vitest/da39a3ee5e6b4b0d3255bfef95601890afd80709/results.json")}
    if name == "build":
        dist = front / "dist"
        paths = {modules / ".tmp" / f"tsconfig.{k}.tsbuildinfo" for k in ("app", "node")}
        paths.add(dist / "index.html")
        public = front / "public"
        paths.update(dist / path.relative_to(public) for path in public.rglob("*"))
        if (dist / "index.html").is_file():
            import re
            html = (dist / "index.html").read_text(encoding="utf-8")
            paths.update(dist / asset for asset in re.findall(
                r'(?:src|href)="/(assets/[\w.-]+\.(?:js|css))"', html))
        return paths
    return set()


def local_bins(install):
    """Linux drill uses --no-bin-links. Make only the four local launchers."""
    modules = install.front / "node_modules"
    folder = modules / ".bin"
    if os.name != "nt":
        folder.mkdir(mode=0o700)
    storage.validate(folder)
    for name, source in (("vitest", "vitest/vitest.mjs"), ("eslint", "eslint/bin/eslint.js"),
                         ("tsc", "typescript/bin/tsc"), ("vite", "vite/bin/vite.js")):
        storage.validate(modules / source, directory=False)
        if os.name == "nt":
            cmd = folder / (name + ".cmd")
            storage.validate(cmd, directory=False)
            require(source in cmd.read_text(encoding="utf-8").replace(chr(92), "/")
                    and not any((folder / (name + ext)).exists() for ext in (".exe", ".com", ".bat")),
                    "ローカル CLI 不一致", 2)
        else:
            cmd = folder / name
            with cmd.open("x", encoding="ascii") as output:
                output.write('#!/bin/sh\nexec node "$(dirname "$0")/../' + source + '" "$@"\n')
            cmd.chmod(0o700)


class Tests:
    def __init__(self, install):
        self.install = install
        self.run = install.run
        self.data = self.run.data
        self.front = install.front
        self.repo = install.repo
        self.logs = install.logs
        self.baseline = None

    def verify(self, after=None):
        inst = self.install
        inst.guard()
        if self.baseline is None:
            return
        now = fingerprint(self.repo)
        allowed = set()
        for path in generated(self.front, after):
            while path != self.front:
                allowed.add(path.relative_to(self.repo).as_posix())
                path = path.parent
        require(all(now.get(k) == v for k, v in self.baseline.items())
                and now.keys() - self.baseline.keys() <= allowed
                and self.browser == fingerprint(inst.browsers), "コピー・依存・生成先の実体または内容が変化", 2)
        if after:
            self.data["stages"][after]["generated"] = sorted(now.keys() - self.baseline.keys())
            for path in (self.front / "dist", *(self.front / "node_modules" / sub
                                               for sub in (".vite", ".vite-temp", ".tmp"))):
                if path.exists() and path not in self.run.objects:
                    self.run.remember(path)
                    if path.name == "dist":
                        inst.generated.append("frontend/dist")
                    else:
                        inst.caches.add(path)
            self.baseline = now
        self.check_logs()
        inst.copy.verify(self.data["expected"], inst.generated)
        inst.guard()

    def check_logs(self):
        for name in STAGES:
            for file, digest in self.data["stages"][name].get("sha256", {}).items():
                try:
                    if resolution.digest(self.logs / file) != digest:
                        raise RecordingError
                except (ValueError, OSError):
                    raise RecordingError from None

    def execute(self):
        inst = self.install
        with self.run.stage("依存実体照合"):
            inst.verify()
            inst.caches = set()
            for path in ("dist", "node_modules/.tmp", "node_modules/.vite", "node_modules/.vite-temp"):
                require(not os.path.lexists(self.front / path), "既存の生成先を検出", 2)
            local_bins(inst)
            self.baseline = fingerprint(self.repo)
            self.browser = fingerprint(inst.browsers)
            inst.info["verified"] = True
        for name in STAGES:
            with self.run.stage(name):
                self.run.observe()
                self.verify()
                self.command(name)
                self.verify(after=name)

    def launch(self, name, entry, env, out, err):
        inst = self.install
        folder = inst.tmp / name
        if name == "pytest":
            xml = self.logs / "pytest.xml"
            if os.path.lexists(xml):
                raise RecordingError
            args = [inst.venv, "--junitxml=" + str(xml), "-o", "cache_dir=" + str(inst.tmp / "pytest-cache")]
            return python_process.managed(inst.python, name, args, self.repo / "backend", env, entry,
                                          self.run.checkpoint, folder, before_release=inst.guard, audit=inst.audit,
                                          output=out, errors=err)
        exe = inst.npm
        args = ["run", name]
        if name == "Vitest":
            exe = self.front / "node_modules/.bin" / ("vitest.cmd" if os.name == "nt" else "vitest")
            args = ["run", "--reporter=json"]
        elif name == "lint":
            args += ["--", "--format", "json"]
        return children.managed(deps.npm_command(env, exe, args), self.front, env, entry,
                                self.run.checkpoint, before_resume=inst.guard, output=out, errors=err)

    def wait(self, child, failed):
        deadline = time.monotonic() + LIMIT
        while child.poll() is None:
            if failed.is_set():
                raise RecordingError
            if hasattr(child, "sample_members"):
                child.sample_members()
            if hasattr(child, "release_scripts"):
                child.release_scripts()
            if time.monotonic() >= deadline:
                raise Failure("時間切れ", 4)
            try:
                child.wait(timeout=0.05)
            except subprocess.TimeoutExpired:
                pass

    def command(self, name):
        detail = self.data["stages"][name]
        detail.update(id=name, expected=plan.COMMON[name], limit=LIMIT)
        inst = self.install
        cwd = self.repo / "backend" if name == "pytest" else self.front
        entry = dict(stage=name, test=True, command=name, limit=LIMIT,
                     cwd=cwd.relative_to(self.run.root).as_posix(),
                     executable=inst.python.name if name == "pytest" else
                     "cmd.exe" if os.name == "nt" else "vitest" if name == "Vitest" else "npm")
        self.data["children"].append(entry)
        env = dict(inst.env, PYTHONDONTWRITEBYTECODE="1", npm_config_offline="true")
        failed = threading.Event()
        try:
            with evidence.streams(self.logs, name, detail, failed) as writers:
                self.run.checkpoint()
                inst.guard()
                with self.launch(name, entry, env, *writers) as child:
                    self.data["automatic_tests"] = True
                    child.stdin.close()
                    try:
                        self.wait(child, failed)
                    except Failure as exc:
                        cause(self.data, exc.code, str(exc))
                        raise
                    except KeyboardInterrupt:
                        cause(self.data, 5, "Ctrl+C による中断")
                        raise
                    detail["process_exit"] = child.returncode
                    if child.returncode:
                        cause(self.data, 8 if name == "pytest" and child.returncode == 5 else 4,
                              f"{name} 非ゼロ終了（終了{child.returncode}）")
        except OSError:
            if self.data["first_failure"]:
                first = self.data["first_failure"]
                raise Failure(first["reason"], first["code"]) from None
            raise Failure(f"{name} 起動・実体確認失敗") from None
        finally:
            if name == "pytest" and "diagnostic" in entry:
                try:
                    storage.validate(self.logs)
                    path = self.logs / "pytest.controller.log"
                    raw = (entry["diagnostic"] + "\n").encode("utf-8")
                    with path.open("xb") as stream:
                        if stream.write(raw) != len(raw):
                            raise OSError
                        stream.flush()
                        os.fsync(stream.fileno())
                    digest = hashlib.sha256(raw).hexdigest()
                    if resolution.digest(path) != digest:
                        raise OSError
                    detail.setdefault("sha256", {})[path.name] = digest
                    detail["controller"] = "logs/" + path.name
                except (OSError, ValueError):
                    failed.set()
            if failed.is_set():
                self.data["record_error"] = True
                issue(self.data, f"{name} ログ作成・書込み・読戻し失敗")
            if "process_exit" not in detail:
                detail["process_exit"] = None
                detail["stop_exit"] = entry.get("exit_code")
            detail["stopped"] = entry.get("stopped")
        if not failed.is_set() and entry.get("stopped"):
            try:
                if name == "build":
                    # Check the entire build tree for links before opening an artifact.
                    fingerprint(self.front)
                evidence.evaluate(detail, self.logs, self.front)
            except Failure:
                if not self.data["first_failure"]:
                    raise
        first = self.data["first_failure"]
        if first:
            raise Failure(first["reason"], first["code"])
        require(entry.get("stopped"), f"{name} 停止未完了", 6)
        if failed.is_set():
            raise RecordingError
