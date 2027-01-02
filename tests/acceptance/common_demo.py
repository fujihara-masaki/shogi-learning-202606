"""Explicit network drill. Only the verified application blobs enter the disposable origin."""
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dependencies_demo
import test_prepare
import common
import prepare
import resolution
import storage
from test_prepare import git, pull

ROOT = Path(__file__).resolve().parents[2]


def application(root, sha):
    dependencies_demo.materials(root)
    if not test_prepare.github.SHA.fullmatch(sha) or git(root, "rev-parse", "HEAD") != sha:
        raise ValueError("取得元の head 不一致")
    listing = git(root, "ls-tree", "-rz", sha, "--", ".gitignore", "backend", "frontend", "docs", "data")
    blobs = {}
    for row in listing.rstrip("\0").split("\0"):
        fields, name = row.split("\t", 1)
        mode, kind, digest = fields.split()
        test_prepare.copy_check.check_file(name)
        if (mode, kind) != ("100644", "blob"):
            raise ValueError("展開形式不一致")
        path = root / name
        for parent in path.relative_to(root).parents:
            storage.validate(root / parent)
        storage.validate(path, directory=False)
        content = path.read_bytes()
        if hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest() != digest:
            raise ValueError("取得したアプリ資材の内容不一致")
        blobs[name] = content
    if not {"backend/tests/conftest.py", "backend/tests/fixtures/yaneuraou_book_sample.db",
            "frontend/vitest.config.ts", "docs/opening-wikipedia-provenance-audit.json",
            *resolution.INPUTS} <= blobs.keys():
        raise ValueError("試験資材が不足")
    print(f"取得元 {sha} アプリ・設定・fixture 等 {len(blobs)} blob 照合済み", flush=True)
    return blobs


class Drill(test_prepare.Preparation):
    option = "-RunCommon4"

    def create_local(self):
        self.materials = application(ROOT, self.sha)
        local = Path(tempfile.mkdtemp(prefix="AT2c ")).resolve()
        print(f"AT2c 練習専用・固定応答・使い捨て Git  {local}", flush=True)
        return local

    def make_origin(self):
        origin = self.origin
        origin.mkdir()
        git(origin, "init", "-q", "--template=", "-b", "integration")
        for name, content in self.materials.items():
            path = origin / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        git(origin, "add", "-f", ".")
        git(origin, "commit", "-qm", "application from " + self.sha)
        base = git(origin, "rev-parse", "HEAD")
        git(origin, "switch", "-qc", "feature")
        (origin / "source.txt").write_bytes(self.sha.encode("ascii"))
        git(origin, "add", "source.txt")
        git(origin, "commit", "-qm", "fixture source")
        git(origin, "update-ref", "refs/pull/92/head", "HEAD")
        head = git(origin, "rev-parse", "HEAD")
        pr = pull(head, base, changed_files=1)
        pr["base"]["ref"] = "integration"
        return pr, git(origin, "rev-parse", "HEAD^{tree}"), [{"status": "added", "filename": "source.txt"}]

    def runTest(self):
        before = self.review.read_bytes()
        poison = dict(SHOGI_DB_PATH=str(self.normal / "dummy.db"), NEXT_MOVE_DB_PATH=str(self.previous / "dummy.db"),
                      VITE_API_BASE="invalid", SHOGI_CORS_ORIGINS="invalid", E2E_BACKEND_PORT="1",
                      PYTHON="invalid", PYTHONPATH="invalid", NODE_OPTIONS="--invalid",
                      PLAYWRIGHT_CHROMIUM_EXECUTABLE="invalid")
        with patch.dict(os.environ, poison):
            data, proof = self.check_guards(inject_failures=False)
        self.assertTrue(proof["guards_unchanged"])
        self.assertEqual(before, self.review.read_bytes())
        self.assertEqual(data["recording"], "確定")
        self.assertEqual(data["decision"], resolution.SUCCESS)
        self.assertTrue(data["automatic_tests"])
        self.assertEqual(data["stop"], "終了確認済み")
        repo = self.root / data["work"] / "repo"
        for name, blob in self.materials.items():
            self.assertEqual((repo / name).read_bytes(), blob)
        tasks = [c for c in data["children"] if c.get("test")]
        self.assertEqual([c["command"] for c in tasks], list(common.STAGES))
        self.assertTrue(all(c["stopped"] and c["exit_code"] == 0 for c in tasks))
        print(prepare.report(data))
        pytest = tasks[0]
        total = len(pytest["interpreters"])
        self.assertGreater(total, 1)
        self.assertEqual(total, pytest["pending_count"] + 1)
        for key in ("expected_interpreters", "observed_interpreters", "verified_interpreters",
                    "released_interpreters", "stopped_interpreters"):
            self.assertEqual(pytest[key], total, key)
        print("Python 予定・実体・照合・許可・停止", total, "CLI", total - 1)
        path = self.root / "runs" / data["id"] / data["stages"]["pytest"]["controller"]
        self.assertEqual(path.read_text(encoding="utf-8"), pytest["diagnostic"] + "\n")
        if os.name == "nt":
            self.assertTrue(pytest["runtime_jobs_empty"] and pytest["launcher_jobs_empty"])
            for key in ("observed_launchers", "verified_launchers", "resumed_launchers", "stopped_launchers"):
                self.assertEqual(pytest[key], total - 1)
            self.assertTrue(pytest["cache_checks"])
            self.assertFalse(any(r["findings"] for r in pytest["cache_checks"]))
            self.assertEqual(len(pytest["cli_launchers"]), total - 1)
            self.assertEqual(len({i["job_handle"] for i in pytest["interpreters"]}), total)
            for item in pytest["interpreters"] + pytest["cli_launchers"]:
                self.assertTrue(all(item[k] for k in ("in_job", "same_pid", "same_creation", "signaled", "stopped")))
            for task in tasks:
                self.assertTrue(task["in_job"] and task["job_active"] == 0)
                self.assertTrue(all(m["in_job"] and m["stopped"] for m in task["members"]))
                if task["command"] != "pytest":
                    self.assertIn("node.exe", [m["executable"].lower() for m in task["members"]])
                print(task["command"], "Job 総数", task["job_processes"], "残存", task["job_active"])
        print("取得元", self.sha, "専用コピーの全資材再照合済み")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("取得元の完全な SHA が必要です")
    case = Drill()
    case.sha = sys.argv[1]
    result = unittest.TextTestRunner().run(case)
    if not result.wasSuccessful() or result.skipped:
        sys.exit("AT2c 練習未完了。証拠と作業先を保全し、停止状況を確認")
    print("AT2c 練習完了  追加承認0回・保護対象不変・停止と記録確認済み")
