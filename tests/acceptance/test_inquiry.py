"""Offline, synthetic responses. Tests never contact GitHub or run application code."""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS / "acceptance"))
import github_read as github
import inquiry
import reviews

REAL_GET = github.get
BASE = "144599d62cbea8676adef640c8fbc9b3d6a6a9aa"
OLD = "a935d123a7b5ee5a1b1352b37ae4c1a610c540d2"
FINAL = "a7bc211a56de2cc19e8e9352d3e2c21add7ccde4"
MERGE = "407cda47fe9157f20f0774e6ba77cdbe7fdb489c"
TREES = {
    OLD: "76de759d1545438983c9582e4a290eeec62f4e95",
    FINAL: "e6bcdfedbc81c8268f9a9bc8bea400573eab293c",
    MERGE: "e6bcdfedbc81c8268f9a9bc8bea400573eab293c",
}
BRANCH = "claude/clever-hopper-bphezm"
FILES = [
    {"filename": "frontend/" + name, "status": status} for name, status in (
        ("e2e/opening-list.spec.ts", "added"),
        ("e2e/shogi-learning.spec.ts", "modified"),
        ("src/components/OpeningLineStudySection.tsx", "modified"),
        ("src/components/openingListNavigation.ts", "added"),
        ("src/components/openingTypeLines.test.ts", "modified"),
        ("src/components/openingTypeLines.ts", "modified"),
        ("src/components/useOpeningCatalog.ts", "added"),
        ("src/index.css", "modified"),
        ("src/pages/OpeningStudyPage.tsx", "modified"),
        ("src/pages/OpeningsPage.tsx", "modified"),
    )
]
EXTRA = [dict(FILES[0], status="modified"), FILES[2]]
COMMON_IDS = ["pytest", "Vitest", "lint", "build", "Playwright-Chromium"]
UI1_IDS = ["UI1-A-1", "UI1-A-2"]
REFERENCE_IDS = ["UI1-W", "UI1-A-live"]
USER = "PC\\tester"
SECRET = "secret-value-must-never-appear"


def pull(head=FINAL, base=BASE, **changes):
    repo = {"id": 1267248811, "full_name": github.REPO, "default_branch": BRANCH}
    data = {
        "number": 92, "state": "open", "merged": False,
        "head": {"sha": head, "repo": repo.copy()},
        "base": {"sha": base, "ref": BRANCH, "repo": repo.copy()},
        "updated_at": "2026-12-24T01:23:45Z", "changed_files": 10, "body": SECRET,
    }
    data.update(changes)
    return data


def comparison(old, new, files):
    return {
        "status": "ahead", "base_commit": {"sha": old}, "merge_base_commit": {"sha": old},
        "total_commits": 1, "ahead_by": 1, "commits": [{"sha": new}], "files": files,
    }


def pr92_responses(pr, files):
    head = pr["head"]["sha"]
    return {
        "/pulls/92": pr,
        f"/git/commits/{head}": {"sha": head, "tree": {"sha": TREES[head]}},
        "/pulls/92/files?per_page=100&page=1": files,
    }


def install_pr92_responses(program, pr, files):
    """Replace only the HTTP boundary in a disposable copy of the CLI."""
    program.write_text(
        "import github_read\n"
        f"responses = {pr92_responses(pr, files)!r}\n"
        "github_read.get = lambda path: (responses[path], '')\n"
        + program.read_text(encoding="utf-8"), encoding="utf-8")


UNAPPROVED_MODES = (
    ([], 0), (["-PlanOnly"], 0), (["-ReviewAndRun"], 2), (["-RevokeReview"], 2),
    (["-PrepareOnly"], 2), (["-PrepareDependencies"], 2), (["-RunCommon4"], 2),
)


def check_common_hold(case, directory, result):
    """Exit 2 alone also matches a CLI usage error. Require a committed hold."""
    case.assertEqual(result["id"], directory.name)
    case.assertEqual(result["pr"], 92)
    case.assertEqual(result["mode"], "共通4工程")
    case.assertEqual(result["exit_code"], 2)
    case.assertEqual(result["approval"], "未登録")
    case.assertIsNone(result["review_id"])
    case.assertEqual(result["decision"], "保留")
    case.assertEqual(result["stop"], "起動なし")
    case.assertIs(result["automatic_tests"], False)
    case.assertIs(result["execution_allowed"], False)
    case.assertEqual(result["children"], [])
    case.assertEqual(result["dependencies"], {})
    for name in ("独立 clone", "pip 導入", "pytest", "Vitest", "lint", "build"):
        case.assertEqual(result["stages"][name]["state"], "未実施")
    case.assertEqual(result["recording"], "確定")
    case.assertEqual((directory / "result.json").read_bytes(), (directory / "ledger.json").read_bytes())


def review(head=FINAL):
    return {
        "schema": "local-review-v1", "review_id": "R1", "user_id": USER,
        "approved_at": "2025-01-01T00:00:00Z", "revoked_at": None,
        "target": {"repo_id": 1267248811, "pr": 92, "kind": "pr-head", "head": head,
                   "tree": TREES[head], "base_ref": BRANCH, "base": BASE},
        "scope": {
            "preparation": "isolated-1", "definitions": "AT1a-2", "mapping": "UI1-1",
            "permissions": ["prepare", "common", "UI1-common-results"],
            "tests": COMMON_IDS + UI1_IDS,
            "manual": ["review", "UI1-input", "UI1-device", "impact"],
            "criteria": ["common-all", "UI1-A"],
        },
        "url": github.reference(BASE, head),
    }


class FixedResponses(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="照会 テスト ")
        self.addCleanup(temp.cleanup)
        self.local = Path(temp.name)
        self.root = self.local / "ShogiAT"
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=temp.name, GITHUB_TOKEN=SECRET))
        self.enterContext(patch.object(reviews, "current_user", return_value=USER))
        self.api = self.enterContext(patch.object(github, "get", side_effect=self.get))
        self.pr = pull()
        self.final = None
        self.files = deepcopy(FILES)
        self.deltas = {(OLD, FINAL): comparison(OLD, FINAL, EXTRA)}
        self.link = None

    def get(self, path):
        if path == "/pulls/92":
            data = self.pr
            if self.final is not None:
                self.pr = self.final
            return data, ""
        if path.startswith("/git/commits/"):
            head = path.split("/")[-1]
            return {"sha": head, "tree": {"sha": TREES[head]}}, ""
        if path.startswith("/pulls/92/files?per_page=100&page="):
            offset = (int(path.split("=")[-1]) - 1) * 100
            link = '<unused>; rel="next"' if offset + 100 < len(self.files) else ""
            return self.files[offset:offset+100], link if self.link is None else self.link
        if path.startswith("/compare/"):
            return self.deltas[tuple(path.split("/")[-1].split("..."))], ""
        self.fail("Unexpected endpoint " + path)

    def put(self, record):
        directory = self.root / "reviews" / "1267248811" / "92" / record["target"]["head"]
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (record["review_id"] + ".json")
        path.write_text(json.dumps(record), encoding="utf-8")
        return path

    def query(self):
        result = inquiry.inquire(92, self.root)
        self.assertFalse(result["execution_allowed"])
        self.assertFalse(result["automatic_tests"])
        self.assertNotIn(SECRET, json.dumps(result))
        return result

    def run_cli(self, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            code = inquiry.main(list(args))
        self.assertNotIn(SECRET, output.getvalue())
        return code, output.getvalue()

    def saved_query(self, expected_code=0):
        runs = self.root / "runs"
        before = set(runs.glob("*"))
        code, text = self.run_cli("-PR", "92", "-PlanOnly")
        self.assertEqual(code, expected_code, text)
        directory, = set(runs.glob("*")) - before
        data = json.loads((directory / "result.json").read_text(encoding="utf-8"))
        md = (directory / "result.md").read_text(encoding="utf-8")
        self.assertEqual(data["exit_code"], expected_code)
        self.assertFalse(data["execution_allowed"])
        self.assertFalse(data["automatic_tests"])
        self.assertIn("照会のみ・自動試験なし", text)
        return data, text, md

    @staticmethod
    def many(n):
        return [{"filename": f"docs/{i}.md", "status": "added"} for i in range(n)]


class InquiryTests(FixedResponses):
    def test_ui1_review_separates_reference_tests(self):
        path = self.put(review())
        before = path.read_bytes()
        data, text, md = self.saved_query()
        self.assertEqual(data["approval"], "有効")
        self.assertEqual(data["differences"], [])
        plan = data["plan"]
        self.assertCountEqual(plan["scope"]["tests"], COMMON_IDS + UI1_IDS)
        self.assertCountEqual(plan["additional"], UI1_IDS)
        self.assertCountEqual(plan["reference_tests"], REFERENCE_IDS)
        self.assertEqual(before, path.read_bytes())
        for output in (text, md):
            approved, marker, reference = output.partition("参考予定（承認対象外）")
            self.assertTrue(marker)
            for key in COMMON_IDS + UI1_IDS:
                self.assertIn(key, approved)
            for key in REFERENCE_IDS:
                self.assertNotIn(key, approved)
                self.assertIn(key, reference)

    def test_non_ui1_only_common(self):
        self.pr = pull(changed_files=1)
        self.files = self.many(1)
        plan = self.query()["plan"]
        self.assertCountEqual(plan["scope"]["tests"], COMMON_IDS)
        self.assertFalse(plan["additional"])
        self.assertFalse(plan["reference_tests"])

    def test_review_extra_permission_or_missing_required_test(self):
        for field, extra, missing, difference in (
            ("permissions", ["W"], [], "許可範囲 除外 W"),
            ("tests", REFERENCE_IDS, [], "試験 除外 UI1-A-live, UI1-W"),
            ("tests", [], ["pytest"], "試験 追加 pytest"),
            ("tests", [], ["UI1-A-2"], "試験 追加 UI1-A-2"),
        ):
            with self.subTest(difference=difference):
                record = review()
                ids = record["scope"][field]
                record["scope"][field] = [key for key in ids if key not in missing] + extra
                path = self.put(record)
                before = path.read_bytes()
                data, text, md = self.saved_query()
                self.assertEqual(data["approval"], "不一致")
                self.assertEqual(data["differences"], [difference])
                self.assertIn(difference, text)
                self.assertIn(difference, md)
                self.assertEqual(before, path.read_bytes())

    def test_old_definition_requires_review_without_migration(self):
        record = review()
        record["scope"]["definitions"] = "AT1a-1"
        record["scope"]["tests"].extend(REFERENCE_IDS)
        path = self.put(record)
        before = path.read_bytes()
        data, text, _ = self.saved_query()
        self.assertEqual(data["approval"], "不一致")
        self.assertIn("試験定義 AT1a-1 → AT1a-2", text)
        self.assertIn("再承認", text)
        self.assertEqual(before, path.read_bytes())

    def test_filename_spaces_preserved(self):
        names = ["docs/手順説明.md", "docs/手順 説明.md", "docs/手順　説明.md"]
        for paths in ([names[0]], [names[1]], [names[2]], names):
            with self.subTest(paths=paths):
                self.pr = pull(changed_files=len(paths))
                self.files = [{"filename": name, "status": "added"} for name in paths]
                data, text, md = self.saved_query()
                self.assertEqual([row["path"] for row in data["files"]], paths)
                self.assertCountEqual(data["plan"]["unregistered"], paths)
                for name in paths:
                    self.assertIn("追加  " + name, text)
                    self.assertIn("追加  " + name, md)

    def test_renamed_paths_in_full_and_incremental_reports(self):
        self.put(review(OLD))
        old, new = "docs/旧　手順.md", "docs/新　手順.md　"
        self.pr = pull(changed_files=1)
        self.files = [{"filename": new, "status": "renamed", "previous_filename": old}]
        self.deltas[OLD, FINAL] = comparison(OLD, FINAL, self.files)
        data, text, md = self.saved_query()
        expected = [{"status": "renamed", "path": new, "previous": old}]
        self.assertEqual(data["files"], expected)
        self.assertEqual(data["additional_diff"]["files"], expected)
        for output in (text, md):
            self.assertEqual(output.count(f"改名  {old} → {new}\n"), 2)

    def test_invalid_paths_and_strict_metadata(self):
        self.pr = pull(changed_files=1)
        for key in ("filename", "previous_filename"):
            for invalid in ("", None, 123, "a\n", "a\x00b", "a\x1b", "a\u202eb", "a\u2028b"):
                with self.subTest(key=key, invalid=invalid):
                    self.files = [{"status": "renamed", "filename": "new",
                                   "previous_filename": "old", key: invalid}]
                    self.assertIsNone(self.query()["files"])
        self.pr["base"]["ref"] = "branch　name"
        self.files = self.many(1)
        self.assertFalse(self.query()["query_ok"])

    def test_invalid_record_only_checked_for_open_pr(self):
        path = self.put(review())
        path.write_text("{", encoding="utf-8")
        data, text, _ = self.saved_query(expected_code=2)
        self.assertEqual(data["approval"], "形式不正")
        self.assertIn("形式不正", text)
        for merged in (False, True):
            with self.subTest(merged=merged), patch.object(reviews, "previous") as read:
                self.pr = pull(state="closed", merged=merged, merge_commit_sha=MERGE)
                data, text, md = self.saved_query()
                read.assert_not_called()
                self.assertTrue(data["query_ok"])
                self.assertIn("照合対象外", data["approval"])
                self.assertNotIn("previous", data)
                for output in (text, md):
                    self.assertIn("照合対象外", output)
                    self.assertIn("マージ済み" if merged else "閉鎖済み", output)

    def test_first_and_new_run_id(self):
        self.files[0]["patch"] = SECRET
        for options in ([], ["-PlanOnly"]):
            code, text = self.run_cli("-PR", "92", *options)
            self.assertEqual(code, 0)
            for label in ("照会のみ・自動試験なし", "初回", "未承認", "10件", "UI1-A-1", "実 IME",
                          "準備未確認", "保存先", "実行不可", "試験定義", "対応表"):
                self.assertIn(label, text)
            self.assertNotIn("合格", text)
        self.assertFalse((self.root / "reviews").exists())
        runs = list((self.root / "runs").iterdir())
        self.assertEqual(len(runs), 2)
        for directory in runs:
            data = json.loads((directory / "result.json").read_text(encoding="utf-8"))
            self.assertNotIn(SECRET, json.dumps(data))
            self.assertIn("未承認", (directory / "result.md").read_text(encoding="utf-8"))
            self.assertEqual(data["id"], directory.name)
            self.assertTrue(data["query_ok"])
            self.assertFalse(data["execution_allowed"])
            self.assertEqual(len(data["plan"]["common"]), 5)
            self.assertEqual(data["tree"], TREES[FINAL])
            self.assertEqual(data["url"], github.reference(BASE, FINAL))

    def test_pr92_update_and_merge(self):
        self.pr = pull(OLD)
        first = self.query()
        self.assertEqual(len(first["files"]), 10)
        self.assertEqual(first["tree"], TREES[OLD])
        self.assertEqual(first["approval"], "未登録")
        path = self.put(review(OLD))
        before = path.read_bytes()
        self.pr = pull()
        result = self.query()
        self.assertEqual(result["approval"], "不一致")
        self.assertEqual(len(result["files"]), 10)
        self.assertEqual(len(result["additional_diff"]["files"]), 2)
        self.assertEqual(result["base_diff"]["files"], [])
        self.assertIn("frontend/src/index.css", result["plan"]["matched"])
        code, text = self.run_cli("-PR", "92")
        self.assertEqual(code, 0)
        self.assertLess(text.index("前回からの追加差分"), text.index("PR 全差分"))
        self.assertIn("再承認", text)
        self.assertEqual(before, path.read_bytes())
        self.put(dict(review(), review_id="R2", approved_at="2025-01-02T00:00:00Z"))
        self.assertEqual(self.query()["approval"], "有効")
        self.pr = pull(state="closed", merged=True, merge_commit_sha=MERGE)
        merged = self.query()
        self.assertIn("対象外", merged["approval"])
        self.assertEqual(merged["snapshot"]["merge_sha"], MERGE)
        self.assertEqual(merged["snapshot"]["head"], FINAL)
        self.assertEqual(merged["tree"], TREES[MERGE])
        self.assertIn("マージ済み", merged["holds"])
        self.assertEqual(reviews.match(review(), dict(review()["target"], head=MERGE),
                                       review()["scope"])[0], "不一致")

    def test_base_only_and_different_default(self):
        self.put(review())
        new = "1" * 40
        self.pr = pull(base=new)
        self.deltas[BASE, new] = comparison(BASE, new, [FILES[2]])
        result = self.query()
        self.assertEqual(result["approval"], "不一致")
        self.assertEqual(len(result["base_diff"]["files"]), 1)
        self.assertEqual(result["additional_diff"]["files"], [])
        self.pr["base"]["ref"] = "other"
        result = self.query()
        self.assertEqual(result["snapshot"]["default_branch"], BRANCH)
        self.assertIn("base_ref", str(result["differences"]))

    def test_scope_changes(self):
        for key, label in reviews.SCOPE.items():
            with self.subTest(key=key):
                old = review()
                old["scope"][key] = "v0" if isinstance(old["scope"][key], str) else ["obsolete"]
                self.put(old)
                result = self.query()
                self.assertEqual(result["approval"], "不一致")
                self.assertIn(label, str(result["differences"]))
                self.assertIn("再承認", result["next"])
                if key == "mapping":
                    self.assertIn("試験 ID の増減なし", self.run_cli("-PR", "92")[1])

    def test_rejected_and_revoked_records(self):
        for fields, status in (
            ({"user_id": "unknown"}, "作成者不明・不一致"),
            ({"schema": "test"}, "形式不正"), ({"command": SECRET}, "形式不正"),
            ({"approved_at": "invalid"}, "形式不正"), ({"url": "bad"}, "形式不正"),
            ({"revoked_at": "2025-01-02T00:00:00Z"}, "失効"),
        ):
            with self.subTest(fields=fields):
                self.put(dict(review(), **fields))
                result = self.query()
                self.assertEqual(result["approval"], status)
                self.assertEqual(result["query_ok"], status == "失効")
        path = self.put(review())
        path.write_text('{"schema": 1, "schema": 2}', encoding="utf-8")
        self.assertEqual(self.query()["approval"], "形式不正")
        self.put(review())
        self.put(dict(review(), review_id="R2", approved_at="2025-01-02T00:00:00Z"))
        self.assertEqual(self.query()["approval"], "重複")

    def test_history_rewrite_incomplete_and_compare_limit(self):
        self.put(review(OLD))
        for update in ({"status": "diverged"}, {"commits": [{"sha": OLD}]},
                       {"files": None}, {"files": self.many(300)}):
            with self.subTest(keys=update.keys()):
                self.deltas[OLD, FINAL] = dict(comparison(OLD, FINAL, EXTRA), **update)
                result = self.query()
                self.assertEqual(result["additional_diff"]["status"], "比較不能")
                self.assertIn("全差分の再確認", str(result["holds"]))
                self.assertFalse(result["plan"]["provisional"])
                self.assertEqual(len(result["files"]), 10)

    def test_rename_removed_and_unregistered(self):
        self.files = [
            {"filename": "new.txt", "previous_filename": FILES[2]["filename"], "status": "renamed"},
            {"filename": "frontend/package.json", "status": "removed"},
            {"filename": "tests/test_app.py", "status": "removed"},
            {"filename": "reviews/1267248811/92/approval.json", "status": "added"},
        ]
        self.pr["changed_files"] = len(self.files)
        code, text = self.run_cli("-PR", "92")
        self.assertEqual(code, 0)
        for label in ("改名", "削除", "依存", "導入処理", "起動設定", "試験", "UI1-A-2",
                      "個別要件の確認が必要", "未承認"):
            self.assertIn(label, text)
        self.assertIn("new.txt", self.query()["plan"]["unregistered"])

    def test_pages_and_zero(self):
        for n in (0, 100, 101, 203):
            self.pr["changed_files"] = n
            self.files = self.many(n)
            result = self.query()
            self.assertTrue(result["query_ok"])
            self.assertEqual(len(result["files"]), n)
            self.assertEqual(len(result["plan"]["common"]), 5)
        self.link = ""
        self.assertIsNone(self.query()["files"])
        self.link = None
        self.files[102] = self.files[0]
        self.assertIsNone(self.query()["files"])
        self.pr["changed_files"] = 3001
        self.assertIn("上限", str(self.query()["holds"]))

    def test_changed_during_query(self):
        self.put(review())
        for change in (pull(OLD), pull(base="b" * 40), pull(changed_files=9),
                       pull(state="closed"), pull(updated_at="2026-12-24T01:23:46Z")):
            self.pr = pull()
            self.final = change
            result = self.query()
            self.assertFalse(result["query_ok"])
            self.assertIsNone(result["files"])
            self.assertTrue(result["plan"]["provisional"])
            self.assertNotIn("additional_diff", result)
            self.assertIn("照会中に更新", str(result["holds"]))

    def test_bad_data(self):
        for broken in (pull(number=91), pull(merged=None), pull(changed_files=False),
                       pull(changed_files=11), pull("x" * 40), pull(state="other")):
            self.pr = broken
            self.assertIsNone(self.query()["files"])
        self.pr = pull()
        self.pr["base"]["repo"]["id"] = 999
        self.assertIn("所属不一致", str(self.query()["holds"]))
        self.pr = pull()
        self.files[0]["status"] = "renamed"
        self.assertIsNone(self.query()["files"])
        for bad in ({"sha": FINAL}, {"sha": OLD, "tree": {"sha": TREES[OLD]}}):
            self.api.side_effect = [(pull(), ""), (bad, "")]
            self.assertIsNone(self.query()["files"])

    def test_closed_and_fork(self):
        self.pr = pull(state="closed")
        self.assertIn("閉鎖済み", self.query()["holds"])
        self.api.reset_mock()
        self.pr = pull()
        self.pr["head"]["repo"].update(id=1, full_name="other/fork")
        self.assertIn("外部 fork", str(self.query()["holds"]))
        self.assertEqual(self.api.call_count, 1)

    def test_http_and_save_failure(self):
        with patch.object(github, "build_opener") as opener:
            for error, hint in ((HTTPError(SECRET, 404, SECRET, {}, None), "404"),
                                (TimeoutError(SECRET), "通信障害")):
                opener.return_value.open.side_effect = error
                with self.assertRaisesRegex(github.Unavailable, hint) as raised:
                    REAL_GET("/pulls/92")
                self.assertNotIn(SECRET, str(raised.exception))
        self.api.side_effect = github.Unavailable("通信障害")
        code, text = self.run_cli("-PR", "92")
        self.assertEqual(code, 2)
        self.assertIn("暫定", text)
        data = json.loads(next(self.root.glob("runs/*/result.json")).read_text(encoding="utf-8"))
        self.assertFalse(data["query_ok"])
        self.assertIsNone(data["files"])
        with patch.object(Path, "replace", side_effect=OSError(SECRET)):
            code, text = self.run_cli("-PR", "92")
            self.assertEqual(code, 7)
            self.assertIn("通信障害", text)
            self.assertIn("保存失敗", text)

    def test_input(self):
        for number in ("", "0", "-1", "+1", "1.1", "０１", "92 ", "1/2", "1&echo", "1e2"):
            self.assertEqual(self.run_cli("-PR", number)[0], 2)
        for options in ([], ["-PR"], ["92"], ["-PR", "92", "-other"],
                        ["-PR", "92", "-PlanOnly", "-Manual"], ["-PR", "92", "-PR", "92"]):
            self.assertEqual(self.run_cli(*options)[0], 2)
        for first in ("-PlanOnly", "-ReviewAndRun", "-RevokeReview"):
            for second in ("-PlanOnly", "-ReviewAndRun", "-RevokeReview", "-Manual"):
                self.assertEqual(self.run_cli(first, "-PR", "92", second)[0], 2)
        code, text = self.run_cli("-PR", "92", "-Manual")
        self.assertEqual(code, 2)
        self.assertIn("未実装", text)
        self.api.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_isolated_python_from_different_directory(self):
        tool = self.local / "管理 ツール" / "scripts" / "acceptance"
        shutil.copytree(SCRIPTS / "acceptance", tool)
        (self.local / "inquiry.py").write_text("raise AssertionError", encoding="utf-8")
        env = dict(os.environ, PYTHONPATH=str(self.local))
        proc = subprocess.run([sys.executable, "-I", "-S", "-B", str(tool), "-PR", "abc"],
                              cwd=self.local, env=env, capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertFalse(self.root.exists())

    def test_page_failure_and_interruption(self):
        self.api.side_effect = [
            (pull(changed_files=101), ""), ({"sha": FINAL, "tree": {"sha": TREES[FINAL]}}, ""),
            (self.many(100), 'rel="next"'), github.Unavailable("HTTP 403"),
        ]
        result = self.query()
        self.assertIn("2ページ目 HTTP 403", str(result["holds"]))
        self.assertIsNone(result["files"])
        self.api.side_effect = KeyboardInterrupt
        code, text = self.run_cli("-PR", "92")
        self.assertEqual(code, 5)
        self.assertIn("照会中断", text)
        data = json.loads(next(self.root.glob("runs/*/result.json")).read_text(encoding="utf-8"))
        self.assertEqual(data["exit_code"], 5)

    def test_review_location_and_owner(self):
        path = self.put(review())
        record = review()
        record["target"]["pr"] = 93
        path.write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(self.query()["approval"], "形式不正")
        self.put(review())
        with patch.object(reviews, "current_user", return_value=None):
            self.assertIn("作成者不明", self.query()["approval"])
        with patch.object(Path, "read_text", side_effect=PermissionError(SECRET)):
            self.assertEqual(self.query()["approval"], "読取不能")
        with patch.object(Path, "is_junction", return_value=True):
            self.assertEqual(self.query()["approval"], "形式不正")

    def test_isolated_entry_points(self):
        self.check_entry("python")

    def test_powershell_argument_filter(self):
        # Exercise the shipped case-sensitive rule even on hosts without PowerShell.
        source = (SCRIPTS / "acceptance.ps1").read_text(encoding="utf-8-sig")
        pattern, = re.findall(r"-cmatch '([^']+)'", source)
        rule = re.compile(pattern.replace(r"\z", r"\Z"))  # .NET / Python strict end
        for options, _ in UNAPPROVED_MODES:
            with self.subTest(options=options):
                args = ["-PR", "92", *options]
                forwarded = [value if rule.search(value) else "-Invalid" for value in args]
                self.assertEqual(forwarded, args)
                self.assertEqual(inquiry.parse(forwarded), (92, options[0] if options else "-PlanOnly"))
        for value in ("", "-RunCommon44", "-runcommon4", "-RunCommon4\n"):
            self.assertIsNone(rule.search(value), value)

    @unittest.skipUnless(os.name == "nt", "Windows cmd.exe が必要")
    def test_windows_cmd(self):
        self.check_entry("cmd")

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell 5.1 が必要")
    def test_windows_ps1(self):
        self.check_entry("ps1")

    def check_entry(self, launcher):
        scripts = self.local / "管理 用" / "scripts"
        ignore = shutil.ignore_patterns("*.ps1") if launcher == "cmd" else None
        shutil.copytree(SCRIPTS, scripts, ignore=ignore)
        program = scripts / "acceptance" / "__main__.py"
        install_pr92_responses(program, self.pr, self.files)
        env = dict(os.environ, SHOGI_AT_PYTHON=sys.executable)
        cwd = self.local / "通常 環境"
        cwd.mkdir()
        (cwd / "reviews").mkdir()
        (cwd / "reviews" / "R1.json").write_text(SECRET, encoding="utf-8")
        if launcher == "cmd":
            entry = [str(scripts / "acceptance.cmd")]
        elif launcher == "ps1":
            entry = ["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                     str(scripts / "acceptance.ps1")]
        else:
            entry = [sys.executable, "-I", "-S", "-B", str(program.parent)]
        runs = self.root / "runs"

        def invoke(args, expected):
            command = entry + args
            if launcher == "cmd":
                # cmd /s /c strips one outer pair. Preserve both the spaced path and "".
                prefix = subprocess.list2cmdline([os.environ["ComSpec"], "/d", "/s", "/c"])
                command = f'{prefix} "{subprocess.list2cmdline(command)}"'
            proc = subprocess.run(command, cwd=cwd, env=env,
                                  input=b"y\n", capture_output=True, timeout=20)
            self.assertEqual(proc.returncode, expected, proc.stderr)

        for args in (["-PR", "0"], ["-PR", "92", "-Manual"], ["-PR", "92", "-RunCommon"],
                     ["-PR", "92", "-RunCommon44"], ["-PR", "92", "-runcommon4"], ["-PR", "92", ""],
                     ["-PR", "92", "-RunCommon4", "-RunCommon4"], ["-PR", "92", "-RunCommon4", "-PlanOnly"]):
            with self.subTest(args=args):
                before = set(runs.glob("*"))
                invoke(args, 2)
                self.assertEqual(set(runs.glob("*")), before)
        for options, expected in UNAPPROVED_MODES:
            args = ["-PR", "92", *options]
            with self.subTest(args=args):
                before = set(runs.glob("*"))
                invoke(args, expected)
                added = set(runs.glob("*")) - before
                self.assertEqual(len(added), 1)
                if options == ["-RunCommon4"]:
                    directory, = added
                    check_common_hold(self, directory, json.loads((directory / "result.json").read_bytes()))
        reports = list(self.root.glob("runs/*/result.json"))
        self.assertEqual(len(reports), 7)
        self.assertFalse((self.root / "work").exists())
        for file in reports:
            result = json.loads(file.read_text(encoding="utf-8"))
            self.assertEqual(result["approval"], "未登録")
            self.assertEqual(len(result["files"]), 10)
            self.assertFalse(result["execution_allowed"])
            self.assertFalse(result["automatic_tests"])
        self.assertFalse((self.root / "reviews").exists())
        self.assertEqual((cwd / "reviews" / "R1.json").read_text(encoding="utf-8"), SECRET)
