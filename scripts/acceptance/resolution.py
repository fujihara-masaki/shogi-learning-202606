"""The approved subset of isolated-1. Never interpret arbitrary requirement or npm settings."""
import hashlib
import json
import os
import re

import reviews
import storage
from copy_check import Failure, require

# Reviewed LF blobs at f6f66fd. Changes require a management-side review.
INPUTS = {
    "backend/requirements.txt": "736b9d59c4f02bf21293b05dbdbbabdaaa236fb88365a12fe47aab5eae82bd34",
    "frontend/package.json": "4fc3d2f323d3d863f543c00ac9ecf4ee1c2c2fdb78888b8fa8b0949f80cb8084",
    "frontend/package-lock.json": "bd1d4a08a129fc4cc71f1868db1bba72db3e314db95eca7580de619fc3f73199",
}
MINIMUM = {"fastapi": "0.110", "uvicorn": "0.29", "pydantic": "2.9", "python-shogi": "1.1.1",
           "jsonschema": "4.23", "pytest": "8.0", "httpx2": "2.0"}
BROWSERS = "ee39bc924bc3d1bd895626c2910f1292d109bbfeeb5abd113acb45e1951cc942"
POLICY = {"index": "https://pypi.org/simple", "wheels": "https://files.pythonhosted.org/packages/",
          "registry": "https://registry.npmjs.org/", "browser": "https://cdn.playwright.dev",
          "method": "bundled pip / wheels with hashes / npm ci --ignore-scripts / local install chromium"}
FINISHED = "依存準備完了"
MODE = "依存準備"
COMMON = "共通4工程"
SUCCESS = "AT2c 4工程成功"


def read(path):
    storage.validate(path, directory=False)
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=reviews.unique_keys)


def digest(path):
    storage.validate(path, directory=False)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs(repo):
    # npm can promote a child package to its parent workspace. No second
    # project manifest/lock is part of this approval.
    require(not any(os.path.lexists(repo / name) for name in ("package.json", "package-lock.json")),
            "許可外の npm ワークスペース", 2)
    for parent in (repo, repo / "frontend", repo / "backend"):
        storage.validate(parent)
        for name in (".npmrc", "pip.ini", "pip.conf", "npm-shrinkwrap.json", "node.exe",
                     "cmd.exe", "npm.cmd", "node_modules/.npmrc"):
            require(not os.path.lexists(parent / name), "許可外の取得・導入設定", 2)
    for name in INPUTS:
        require((repo / name).is_file() and digest(repo / name) == INPUTS[name],
                f"依存ファイルが管理側の許可と不一致 {name}", 2)


def npm_plan(frontend, platform, arch):
    manifest = read(frontend / "package.json")
    lock = read(frontend / "package-lock.json")
    packages = lock["packages"]
    root = packages[""]
    require(lock["lockfileVersion"] == 3 and all(root[k] == manifest[k] for k in
            ("name", "version", "dependencies", "devDependencies")), "npm lock 不一致", 2)
    require(platform in ("win32", "linux") and arch in ("x64", "arm64"), "未確認の Node 環境", 2)
    planned = {}
    for path, item in packages.items():
        if not path:
            continue
        require(item["resolved"].startswith(POLICY["registry"]) and item["integrity"].startswith("sha512-")
                and not item.get("link"), "npm 取得元・完全性不明", 2)
        # In this lock all optional dependencies are platform bindings or
        # the unused wasm32/darwin subtrees. Windows installs the two native bindings.
        if item.get("optional") and (platform not in item.get("os", []) or arch not in item.get("cpu", [])):
            continue
        require(not item.get("hasInstallScript"), "許可外の npm 導入処理", 2)
        planned[path] = item["version"]
    return planned


def installed_npm(frontend, expected, generated=()):
    modules = frontend / "node_modules"
    lock = read(frontend / "package-lock.json")["packages"]
    actual = read(modules / ".package-lock.json")["packages"]
    require(set(actual) == set(expected), "npm 導入一覧が lock と不一致", 2)
    versions = {}
    for path, item in actual.items():
        info = read(frontend / path / "package.json")
        require(all(item[key] == lock[path][key] for key in ("version", "resolved", "integrity"))
                and info["name"] == path.rsplit("node_modules/", 1)[1]
                and info["version"] == expected[path], "npm パッケージ実体が lock と不一致", 2)
        versions[path] = info["version"]
    for folder in [modules, *modules.rglob("node_modules")]:
        for child in folder.iterdir():
            if child.name in (".bin", ".package-lock.json") or child in generated:
                continue
            for package in child.iterdir() if child.name.startswith("@") else [child]:
                require(package.relative_to(frontend).as_posix() in expected, "予定外の npm パッケージ", 2)
    return versions


def package_name(name):
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name), "Python パッケージ名不正", 2)
    return re.sub("[-_.]+", "-", name.lower())


def numeric(version):
    require(re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,4}", version), "依存の版を照合できません", 2)
    return (*map(int, version.split(".")), 0, 0, 0, 0)


def wheels(report, *, installed=False):
    require(report["version"] == "1", "pip の解決形式が不明", 2)
    result = {}
    requested = set()
    for item in report["install"]:
        meta, download = item["metadata"], item["download_info"]
        name, version = package_name(meta["name"]), meta["version"]
        url = download["url"]
        sha = download["archive_info"]["hashes"]["sha256"]
        require(name not in result and name != "pip" and not item["is_yanked"]
                and item["is_direct"] is installed
                and url.startswith(POLICY["wheels"])
                and re.fullmatch(r"[a-zA-Z0-9_./%+-]+\.whl", url[len(POLICY["wheels"]):])
                and re.fullmatch("[a-f0-9]{64}", sha), "許可外の wheel・取得元・ハッシュ", 2)
        require(numeric(version) >= numeric(MINIMUM.get(name, "0.0")), "許可外の Python 依存版", 2)
        if item["requested"]:
            requested.add(name)
        result[name] = {"version": version, "url": url, "sha256": sha}
    require(requested == (set(result) if installed else set(MINIMUM)), "Python 直接依存の不一致", 2)
    return result


def browser_info(frontend):
    path = frontend / "node_modules/playwright-core/browsers.json"
    require(digest(path) == BROWSERS, "Playwright のブラウザ定義が不一致", 2)
    chromium, shell = read(path)["browsers"][:2]
    require(chromium["name"] == "chromium" and shell["name"] == "chromium-headless-shell"
            and chromium["revision"] == shell["revision"]
            and chromium["browserVersion"] == shell["browserVersion"], "Chromium 定義不一致", 2)
    return {"Chromium": chromium["browserVersion"], "revision": chromium["revision"]}


def windows_version(path):
    import ctypes as c
    from ctypes.wintypes import DWORD

    library = c.WinDLL("version")
    size = library.GetFileVersionInfoSizeW(str(path), None)
    require(0 < size < 2**22, "Chromium 版情報なし", 2)
    buf = c.create_string_buffer(size)
    data = c.POINTER(DWORD)()
    length = DWORD()
    require(library.GetFileVersionInfoW(str(path), 0, size, buf)
            and library.VerQueryValueW(buf, "\\", c.byref(data), c.byref(length))
            and length.value >= 16 and data[0] == 0xFEEF04BD, "Chromium 版を照合できません", 2)
    return ".".join(str(n) for v in (data[2], data[3]) for n in (v >> 16, v & 65535))


def browser_files(root, revision):
    suffix = "win64" if os.name == "nt" else "linux64"
    for shell in (False, True):
        name = "chrome-headless-shell" if shell else "chrome"
        directory = root / (("chromium_headless_shell-" if shell else "chromium-") + revision)
        path = directory / f"{name}-{suffix}" / (name + (".exe" if os.name == "nt" else ""))
        for file in (directory / "INSTALLATION_COMPLETE", path):
            storage.validate(file, directory=False)
        magic = b"MZ" if os.name == "nt" else b"\x7fELF"
        with path.open("rb") as binary:
            require(binary.read(len(magic)) == magic and os.access(path, os.X_OK),
                    f"{name} の実行形式が不正", 2)
        yield path


RUN_ID = re.compile("[0-9]{8}T[0-9]{6}Z-[0-9a-f]{16}")
RECOVER = ("台帳・結果を保全し、停止確認後に同じ ID の確定済みの控えと照合して復旧。"
           "停止不明・控えなしなら再実行せず管理側に相談")


def history_key(data, directory, run):
    """Only a known, stopped preparation can be ruled out by mode or PR."""
    if (data["id"] != directory.name or data["repo_id"] != run.data["repo_id"]
            or data["repository"] != run.data["repository"]
            or type(data["pr"]) is not int or data["pr"] <= 0
            or data["mode"] not in ("準備のみ", MODE, COMMON)
            or ("dependencies" in data) != (data["mode"] in (MODE, COMMON))
            or not isinstance(data["children"], list)
            or any(not isinstance(child, dict) for child in data["children"])):
        raise ValueError
    if "expected" in data:
        target = data["expected"]
        if target["pr"] != data["pr"] or target["repo_id"] != data["repo_id"]:
            raise ValueError
    launched = [child for child in data["children"] if "pid" in child]
    if (data.get("exit_code") == 6 or data["stop"] != ("終了確認済み" if launched else "起動なし")
            or any(child.get("stopped") is not True for child in launched)):
        raise Failure(f"実行ID {directory.name} の停止記録が未確認。{RECOVER}", 2)
    return data["mode"], data["pr"]


def comparable(directory, run):
    storage.validate(directory)
    data = read(directory / "ledger.json")
    key = history_key(data, directory, run)
    result = directory / "result.json"
    if key[0] == "準備のみ" or key[1] != run.data["pr"]:
        # A failed publish may have left no result, or an earlier
        # attempt. Never accept conflicting identities or stop states.
        try:
            other = read(result)
        except FileNotFoundError:
            return None
        if history_key(other, directory, run) != key:
            raise ValueError
        return None
    if data != read(result) or type(data["exit_code"]) is not int:
        raise ValueError
    if key[0] == COMMON:
        if data["recording"] != "確定" or data["exit_code"] not in (0, 2, 3, 4, 5, 8):
            raise ValueError
        if not data["dependencies"].get("verified"):
            if data["exit_code"] not in (2, 3, 5):
                raise ValueError
            return None
        if not data["exit_code"] and (data["decision"] != SUCCESS or not data["automatic_tests"]
                                      or data["first_failure"] is not None):
            raise ValueError
        if data["exit_code"] and not data["first_failure"]:
            raise ValueError
        # Reuse dependency facts only. Never merge individual test results.
        for name in ("pytest", "Vitest", "lint", "build"):
            detail = data["stages"][name]
            if not data["exit_code"] and (detail["state"] != "完了" or detail["process_exit"] != 0
                                          or not detail["count"] or detail["skipped"] != 0):
                raise ValueError
    elif data["recording"] == "確定" and data["exit_code"] in (2, 3, 5):
        return None
    if data["expected"] != run.data["expected"]:
        # A different version of this PR needs independent agreement
        # with the approved snapshot before it can be excluded.
        first = data["observations"][0]
        observed = {k: first["snapshot"][k] for k in reviews.TARGET if k != "tree"}
        if first["approval"] == "有効" and data["expected"] == dict(observed, tree=first["tree"]):
            return None
        raise ValueError
    if data["recording"] != "確定" or (key[0] == MODE and data["exit_code"] != 0):
        raise ValueError
    return data


def previous(run):
    """Never turn ambiguous or damaged comparison evidence into a first run."""
    candidates = []
    source = "runs"
    try:
        for directory in run.directory.parent.iterdir():
            if directory == run.directory or not RUN_ID.fullmatch(directory.name):
                continue  # inquiry IDs use a 32-digit UUID
            source = f"実行ID {directory.name}"
            data = comparable(directory, run)
            if data is None:
                continue
            storage.validate(directory / "result.md", directory=False)
            label = FINISHED if data["mode"] == MODE else data["decision"]
            if (data["decision"] != label or data["stop"] != "終了確認済み"
                    or type(data["started_ns"]) is not int or data["started_ns"] >= run.data["started_ns"]
                    or label not in (directory / "result.md").read_text(encoding="utf-8")):
                raise ValueError
            info = data["dependencies"]
            if (data["scope"] != run.data["scope"] or info["policy"] != POLICY
                    or info["inputs"] != INPUTS or info["planned"] != info["actual"]):
                raise ValueError
            tools = {"Python", "pip", "Node", "npm", "Playwright", "Chromium", "revision"}
            # A pre-fix success had no independent Headless Shell observation.
            if "planned_status" in info["comparison"]:
                tools.add("Headless Shell")
                if info["actual"]["tools"]["Headless Shell"] != info["actual"]["tools"]["Chromium"]:
                    raise ValueError
            if (set(info["actual"]) != {"npm", "tools", "python"}
                    or not MINIMUM.keys() <= info["actual"]["python"].keys()
                    or info["wheels"].keys() != info["actual"]["python"].keys()
                    or set(info["actual"]["tools"]) != tools):
                raise ValueError
            candidates.append((data["started_ns"], directory.name, info))
        return max(candidates) if candidates else None
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise Failure(f"{source} の記録・承認条件を照合できません。{RECOVER}", 2) from None


def compare(info, prior):
    changes = []
    result = {"previous_id": None, "planned_status": "初回・比較元なし", "planned_changes": changes,
              "status": "実体比較未確定", "changes": []}
    if prior:
        _, result["previous_id"], old = prior
        for group, values in info["planned"].items():
            before = old["actual"][group]
            for key in sorted(before.keys() | values.keys()):
                if before.get(key) != values.get(key):
                    missing = "前回未確認" if key == "Headless Shell" else "なし"
                    changes.append(f"{key} {before.get(key, missing)} → {values.get(key, 'なし')}")
                elif group == "python":
                    require(old["wheels"][key] == info["wheels"][key],
                            f"実行ID {prior[1]} と同じ Python 依存版の配布物が変化。取得元・ハッシュを確認", 2)
        result["planned_status"] = "導入予定に差あり" if changes else "導入予定一致"
    return result


def finalize_comparison(info, success):
    # The success path has rechecked the installation against this exact plan
    # and the same prior record. Undo the verdict on a failed publish.
    diff = info.get("comparison")
    if diff:
        diff.update(status="実体比較未確定", changes=[])
        if success and info["actual"] == info["planned"]:
            diff.update(status="初回・比較元なし", changes=diff["planned_changes"])
            if diff["previous_id"]:
                diff["status"] = "同一ソース・環境差あり" if diff["changes"] else "同一環境"
