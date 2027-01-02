"""Explicit AT2b continuation of the current approved, locked, fresh copy."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import cache_audit
import children
import python_process
import resolution as res
import storage
from copy_check import Failure, free, inspect_folder, require

STAGES = ("依存条件", "専用 venv", "実 Python 子孫", "同梱 pip", "解決予定", "pip 導入",
          "npm ci", "Chromium 導入")
SPACE = 3 * 1024**3
NETWORK = 600
VENV = "backend/.venv"
MODULES = "frontend/node_modules"
BROWSER = {"Chromium": "149.0.7827.55", "revision": "1228"}  # Playwright 1.61.0


def node_tools():
    for item in os.get_exec_path():
        directory = Path(item.strip('"'))
        node = directory / ("node.exe" if os.name == "nt" else "node")
        npm = directory / ("npm.cmd" if os.name == "nt" else "npm")
        if directory.is_absolute() and node.is_file() and npm.is_file():
            return node.resolve(strict=True), npm
    raise Failure("信頼済みの同じ場所の Node・npm を確認できません")


def environment(tmp, node, browsers):
    env = children.environment(tmp, node)
    env.update(CI="1", XDG_CACHE_HOME=str(tmp / "cache"), PIP_CONFIG_FILE=os.devnull,
               PLAYWRIGHT_BROWSERS_PATH=str(browsers), PLAYWRIGHT_DOWNLOAD_HOST=res.POLICY["browser"],
               npm_config_cache=str(tmp / "npm-cache"), npm_config_prefix=str(tmp / "npm-prefix"),
               npm_config_registry=res.POLICY["registry"], npm_config_ignore_scripts="true",
               npm_config_userconfig=str(tmp / "user.npmrc"), npm_config_globalconfig=str(tmp / "global.npmrc"),
               npm_config_update_notifier="false", npm_config_audit="false", npm_config_fund="false")
    if os.name == "nt":
        env.update(ComSpec=str(Path(env["SystemRoot"]) / "System32/cmd.exe"),
                   PATHEXT=".COM;.EXE;.BAT;.CMD", NoDefaultCurrentDirectoryInExePath="1")
    return env


def npm_command(env, npm, args):
    if os.name != "nt":
        return [npm, *args]
    # Only our own fixed switches. cmd /d suppresses user AutoRun commands.
    require(not re.search(r'[%!"^&|<>\r\n]', str(npm)), "npm.cmd の場所を確認できません")
    return f'"{env["ComSpec"]}" /d /v:off /s /c ""{npm}" {" ".join(args)}"'


class Install:
    def __init__(self, copy):
        self.copy = copy
        self.run = copy.run
        self.data = self.run.data
        self.info = self.data["dependencies"]
        self.repo = copy.repo
        self.front = self.repo / "frontend"
        self.venv = self.repo / VENV
        self.python = self.venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        self.browsers = copy.work / "browsers"
        self.logs = self.run.directory / "logs"
        self.tmp = copy.work / "dependencies"
        self.audit = None
        self.generated = []
        self.planned = {}
        self.actual = {}

    def guard(self):
        self.run.check_folders()
        res.inputs(self.repo)
        if hasattr(self, "python_id"):
            storage.validate(self.python.parent)
            storage.validate(self.python, directory=False)
            require(self.python.stat().st_ino == self.python_id
                    and res.digest(self.venv / "pyvenv.cfg") == self.cfg, "専用 Python の実体・設定が変化", 2)
        for name in ("user.npmrc", "global.npmrc"):
            path = self.tmp / name
            storage.validate(path, directory=False)
            require(path.stat().st_size == 0, "npm 設定が変化", 2)
        self.run.check_history()

    def gate(self):
        self.run.observe()
        self.copy.verify(self.data["expected"], self.generated)
        self.guard()

    def command(self, name, *args, kind="python", limit=90, browser=None):
        stage = self.data["stage"]
        cwd = self.front if kind in ("npm", "node") else self.copy.work
        exe = browser if kind == "browser" else {
            "node": self.node, "npm": self.npm, "manager": Path(sys.executable), "python": self.python
        }[kind]
        require(exe.is_absolute() and exe.is_file(), f"{name} 実行ファイルがありません")
        number = str(len(self.data["children"]))
        entry = {"stage": stage, "command": name, "limit": limit, "executable": exe.name,
                 "cwd": cwd.relative_to(self.run.root).as_posix(), "log": f"logs/{number}.log"}
        self.data["children"].append(entry)
        self.run.checkpoint()
        self.guard()
        if name == "npm ci":
            require(not os.path.lexists(self.repo / MODULES), "既存 node_modules を検出")
        folder = self.tmp / number
        try:
            if name == "probe":
                with (self.logs / (number + ".log")).open("xb") as errors:
                    python_process.probe(exe, cwd, self.env, entry, self.run.checkpoint, folder,
                                         before_release=self.guard, audit=self.audit, errors=errors)
                return
            path = self.logs / (number + ".out")
            with path.open("xb") as output, (self.logs / (number + ".log")).open("xb") as errors:
                if kind in ("python", "manager"):
                    launch = python_process.managed(exe, name, [self.venv, *args], cwd, self.env,
                                                    entry, self.run.checkpoint, folder,
                                                    before_release=self.guard, audit=self.audit, output=output, errors=errors)
                else:
                    argv = npm_command(self.env, exe, args) if kind == "npm" else [exe, *args]
                    launch = children.managed(argv, cwd, self.env, entry, self.run.checkpoint,
                                              output=output, errors=errors)
                with launch as child:
                    child.stdin.close()
                    child.wait(timeout=limit)
            require(child.returncode == 0, f"{stage} {name} 失敗（終了{child.returncode}）")
            require(entry["stopped"], f"{name} 停止未完了", 6)
            storage.validate(path, directory=False)
            return path.read_bytes()
        except subprocess.TimeoutExpired:
            raise Failure(f"{stage} {name} 時間切れ") from None
        except OSError:
            raise Failure(f"{stage} {name} 起動・ログ・停止の確認失敗") from None

    def tools(self):
        node, platform, arch = json.loads(self.command(
            "Node", "-p", "JSON.stringify([process.versions.node,process.platform,process.arch])", kind="node"))
        npm = self.command("npm", "--version", kind="npm").decode("ascii").strip()
        return node, npm, platform, arch

    def prepare(self):
        self.run.check_folders()
        self.info.update(policy=res.POLICY, inputs=res.INPUTS)
        res.inputs(self.repo)
        self.prior = res.previous(self.run)
        if self.prior and self.data["mode"] == res.COMMON:
            self.data["previous_run"] = self.prior[1]
        self.info["free_before"] = free(self.copy.work, SPACE)
        self.node, self.npm = node_tools()
        for folder in (self.tmp, self.logs):
            folder.mkdir(mode=0o700)
            self.run.remember(folder)
        for name in ("user.npmrc", "global.npmrc"):
            (self.tmp / name).touch(exist_ok=False)
        self.env = environment(self.tmp, self.node, self.browsers)
        if os.name == "nt":
            marks = cache_audit.isolate(self.tmp, self.env)
            self.audit = cache_audit.Watch(self.tmp, self.env, marks, copy=self.repo)
            self.info["cache_checks"] = self.audit.rows
            self.audit.sample("initial")
        self.gate()
        node, npm, platform, arch = self.tools()
        major, minor, *_ = res.numeric(node)
        require((major == 20 and minor >= 19) or (major == 22 and minor >= 13) or major >= 24,
                "Node が許可範囲外", 2)
        require(res.numeric(npm)[0] >= 9, "npm lock v3 の対応を確認できません", 2)
        self.planned["npm"] = res.npm_plan(self.front, platform, arch)
        self.planned["tools"] = {"Node": node, "npm": npm, **BROWSER,
                                 "Headless Shell": BROWSER["Chromium"],
                                 "Playwright": self.planned["npm"]["node_modules/playwright"]}
        self.actual["tools"] = {}
        self.info.update(planned=self.planned, actual=self.actual, platform=platform, arch=arch,
                         direct_python=res.MINIMUM)

    def create(self):
        self.gate()
        require(not os.path.lexists(self.venv), "既存 venv を検出")
        self.venv.mkdir(mode=0o700)
        self.run.remember(self.venv)
        self.generated.append(VENV)
        if os.name != "nt":
            # EnvBuilder would otherwise create a lib64 symlink on Linux.
            (self.venv / "lib64").mkdir()
        self.command("venv", kind="manager")
        inspect_folder(self.venv)
        storage.validate(self.python, directory=False)
        self.cfg = res.digest(self.venv / "pyvenv.cfg")
        self.python_id = self.python.stat().st_ino

    def versions(self):
        version, packages = json.loads(self.command("versions"))
        installed = {res.package_name(name): value for name, value in packages}
        require(len(installed) == len(packages) and "pip" in installed, "Python 導入一覧不正", 2)
        return {"Python": version, "pip": installed.pop("pip")}, installed

    def seed(self):
        self.gate()
        self.command("seed")
        tools, packages = self.versions()
        require(tools["Python"] == sys.version.split()[0] and not packages,
                "専用 venv の初期状態不一致", 2)
        self.planned["tools"].update(tools)

    def resolve(self):
        self.gate()
        path = self.tmp / "plan.json"
        self.command("pip", "install", "--index-url", res.POLICY["index"], "--only-binary=:all:",
                     "--dry-run", "--report", path, "-r", self.repo / "backend/requirements.txt", limit=NETWORK)
        wheels = self.info["wheels"] = res.wheels(res.read(path))
        self.planned["python"] = {name: p["version"] for name, p in wheels.items()}
        self.info["comparison"] = res.compare(self.info, self.prior)
        self.frozen = "".join(f"{p['url']} --hash=sha256:{p['sha256']}\n" for p in wheels.values())
        with (self.tmp / "wheels.txt").open("x", encoding="ascii", newline="\n") as file:
            file.write(self.frozen)

    def pip(self):
        self.gate()
        lock = self.tmp / "wheels.txt"
        storage.validate(lock, directory=False)
        require(lock.read_bytes() == self.frozen.encode("ascii"), "wheel 一覧が変化", 2)
        path = self.tmp / "installed.json"
        self.command("pip", "install", "--no-index", "--no-deps", "--require-hashes",
                     "--only-binary=:all:", "--report", path, "-r", lock, limit=NETWORK)
        require(res.wheels(res.read(path), installed=True) == self.info["wheels"], "pip 予定と導入が不一致", 2)
        self.command("pip", "check")
        self.check_python()

    def check_python(self):
        tools, packages = self.versions()
        self.actual["tools"].update(tools)
        self.actual["python"] = packages
        require(packages == self.planned["python"] and all(
                self.planned["tools"][k] == v for k, v in tools.items()), "Python 実体が予定と不一致", 2)

    def ci(self):
        self.gate()
        modules = self.repo / MODULES
        require(not os.path.lexists(modules), "既存 node_modules を検出")
        extra = [] if os.name == "nt" else ["--no-bin-links"]
        self.command("npm ci", "ci", "--ignore-scripts", "--no-audit", "--no-fund", *extra,
                     kind="npm", limit=NETWORK)
        self.run.remember(modules)
        self.generated.append(MODULES)
        self.info["modules_bytes"] = inspect_folder(modules)
        node, npm, platform, arch = self.tools()
        self.actual["tools"].update(Node=node, npm=npm)
        require((node, npm, platform, arch) == (
                self.planned["tools"]["Node"], self.planned["tools"]["npm"],
                self.info["platform"], self.info["arch"]), "Node・npm 環境が変化", 2)
        self.check_npm()

    def check_npm(self):
        self.actual["npm"] = res.installed_npm(
            self.front, self.planned["npm"], getattr(self, "caches", ()))
        require(res.browser_info(self.front) == BROWSER, "ブラウザ版不一致", 2)
        self.cli = self.front / "node_modules/playwright/cli.js"
        storage.validate(self.cli, directory=False)
        version = self.command("Playwright", self.cli, "--version", kind="node").decode().strip()
        require(version == "Version " + self.planned["tools"]["Playwright"], "Playwright 版不一致", 2)
        self.actual["tools"]["Playwright"] = version.split()[1]

    def chromium(self):
        self.gate()
        self.check_npm()
        self.browsers.mkdir(mode=0o700)
        self.run.remember(self.browsers)
        self.command("Chromium", self.cli, "install", "chromium", kind="node", limit=NETWORK)
        self.info["browser_bytes"] = inspect_folder(self.browsers)
        self.check_browser()

    def check_browser(self):
        chrome, shell = res.browser_files(self.browsers, BROWSER["revision"])
        for name, path in (("Chromium", chrome), ("Headless Shell", shell)):
            if os.name == "nt" and name == "Chromium":
                version = res.windows_version(path)
            else:
                output = self.command(f"{name} version", "--version", kind="browser", browser=path)
                product, _, version = output.decode("ascii").strip().rpartition(" ")
                require(product in ("Chromium", "Google Chrome", "Google Chrome for Testing"),
                        f"{name} 版情報不正", 2)
            self.actual["tools"][name] = version
            require(version == self.planned["tools"][name], f"{name} 実体と予定版が不一致", 2)
        self.actual["tools"]["revision"] = BROWSER["revision"]

    def verify(self):
        self.guard()
        self.copy.verify(self.data["expected"], self.generated)
        require(set(self.copy.work.iterdir()) == {self.tmp, self.copy.scratch, self.browsers, self.repo},
                "予定外の生成物を検出")
        try:
            self.check_python()
            self.check_npm()
            self.check_browser()
            require(self.planned == self.actual, "依存の予定・実体が不一致", 2)
            prior = res.previous(self.run)
            if prior != self.prior:
                culprit = prior or self.prior
                raise Failure(f"比較元の記録が変化（実行ID {culprit[1]}）。{res.RECOVER}", 2)
        except (KeyError, TypeError, IndexError, ValueError, AttributeError):
            raise Failure("導入した依存の実体・版を再照合できません", 2) from None
        self.info["venv_bytes"] = inspect_folder(self.venv)
        self.copy.verify(self.data["expected"], self.generated)

    def execute(self):
        def probe():
            self.command("probe")

        for name, action in zip(STAGES, (self.prepare, self.create, probe, self.seed, self.resolve,
                                         self.pip, self.ci, self.chromium), strict=True):
            with self.run.stage(name):
                try:
                    action()
                except (KeyError, TypeError, IndexError, ValueError, AttributeError):
                    raise Failure(f"{name} の設定・実体・依存記録が不正", 2) from None
