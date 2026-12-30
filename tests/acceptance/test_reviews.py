"""Exercise the same inquiry and publication path with an isolated HTTP boundary."""
import io
import json
import os
import unittest
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import redirect_stdout
from copy import deepcopy
from multiprocessing import get_context
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from test_inquiry import (BASE, FILES, FINAL, MERGE, OLD, TREES, USER, FixedResponses,
                          comparison, github, inquiry, pr92_responses, pull, review, reviews)
import locations
import plan
import storage

ISSUE = "-ReviewAndRun"
REVOKE = "-RevokeReview"
SECOND = "2026-01-01T01:02:03Z"


def revoke_fixture(local):
    """Run the other terminal with its own interpreter and fixed HTTP responses."""
    responses = pr92_responses(pull(), FILES)
    with patch.dict(os.environ, LOCALAPPDATA=str(local)), \
            patch.object(github, "get", lambda path: (responses[path], "")), \
            patch.object(reviews, "SCHEMA", "fixture-review-v1"), \
            patch.object(reviews, "current_user", return_value=USER), \
            patch.object(inquiry, "interactive", return_value=True), \
            patch("builtins.input", return_value="r"), redirect_stdout(io.StringIO()) as output:
        return inquiry.main(["-PR", "92", REVOKE]), output.getvalue()


class ReviewTests(FixedResponses):
    def perform(self, decision, code=0, option=ISSUE, answer="y", interactive=True):
        runs = self.root / "runs"
        before = set(runs.glob("*"))
        with patch.object(inquiry, "interactive", return_value=interactive), \
                patch("builtins.input", side_effect=answer if callable(answer) else None,
                      return_value=answer) as prompt:
            rc, text = self.run_cli("-PR", "92", option)
        self.assertEqual(rc, code, text)
        directory, = set(runs.glob("*")) - before
        data = json.loads((directory / "result.json").read_text(encoding="utf-8"))
        md = (directory / "result.md").read_text(encoding="utf-8")
        self.assertEqual(data["decision"], decision)
        self.assertEqual(data["exit_code"], code)
        self.assertFalse(data["execution_allowed"])
        self.assertFalse(data["automatic_tests"])
        self.assertEqual(data["acceptance"], "未判定")
        self.assertEqual(data["stop"], "起動なし")
        for output in (text, md):
            self.assertIn("操作 " + decision, output)
            self.assertIn(data["reason"], output)
            self.assertIn(data["next"], output)
            self.assertIn(data["review_id"] or "なし", output)
            self.assertIn("受入未判定", output)
            if option == ISSUE:
                self.assertIn("今回は承認保存のみ・自動試験なし", output)
        if decision in ("発行", "撤回", "取消"):
            prompt.assert_called_once()
            self.assertIn("表示した", prompt.call_args.args[0])
            self.assertIn("自動試験なし", prompt.call_args.args[0])
        if decision == "再利用" or not interactive or data["reason"].startswith("base 側の比較不能"):
            prompt.assert_not_called()
        return data

    def records(self):
        return [json.loads(p.read_text(encoding="utf-8"))
                for p in self.root.glob("reviews/1267248811/92/*/*.json")]

    def during_last_pull(self, action, *options):
        """Finish another operation after the first history read, before the last PR reply."""
        pull_pr = github.pull
        requests = 0

        def respond(pr):
            nonlocal requests
            requests += 1
            if requests == 2:
                history_read.assert_called_once_with(self.root, pr)
                action()
            return pull_pr(pr)

        with patch.object(reviews, "previous", wraps=reviews.previous) as history_read, \
                patch.object(github, "pull", side_effect=respond):
            rc, text = self.run_cli("-PR", "92", *options)
        self.assertGreaterEqual(requests, 2)
        self.check_history_hold(rc, text, "再照合が必要")

    def check_history_hold(self, rc, text, approval):
        self.assertEqual(rc, 2, text)
        query_id = text.splitlines()[0].split()[-1]
        directory = self.root / "runs" / query_id
        data = json.loads((directory / "result.json").read_text(encoding="utf-8"))
        self.assertFalse(data["query_ok"])
        self.assertEqual(data["approval"], approval)
        self.assertEqual(data["decision"], "保留")
        self.assertIsNone(data["review_id"])
        self.assertNotIn("previous", data)
        self.assertEqual(len(data["files"]), 10)
        self.assertFalse(data["automatic_tests"] or data["execution_allowed"])
        for output in (text, (directory / "result.md").read_text(encoding="utf-8"),
                       json.dumps(data, ensure_ascii=False)):
            self.assertNotIn("有効", output)
            self.assertNotIn("再利用可能", output)
            self.assertIn(approval, output)
            self.assertIn("-PR 92 -PlanOnly", output)

    def test_revoke_before_final_pull_in_both_inquiry_modes(self):
        for options in ([], ["-PlanOnly"]):
            with self.subTest(options=options):
                issued = self.perform("発行")

                def revoke():
                    revoked = self.perform("撤回", option=REVOKE, answer="r")
                    self.assertEqual(revoked["review_id"], issued["review_id"])

                self.during_last_pull(revoke, *options)
                data, _, _ = self.saved_query()
                self.assertEqual(data["approval"], "失効")
                self.assertTrue(data["previous"]["revoked_at"])

    @patch.object(reviews, "SCHEMA", "fixture-review-v1")
    def test_revoke_in_another_process_before_final_pull(self):
        with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as worker:
            for options in ((), ("-PlanOnly",)):
                with self.subTest(options=options):
                    issued = self.perform("発行")

                    def revoke():
                        code, text = worker.submit(revoke_fixture, self.local).result(timeout=30)
                        self.assertEqual(code, 0, text)
                        self.assertIn("操作 撤回  レビューID " + issued["review_id"], text)

                    self.during_last_pull(revoke, *options)
                    data, _, _ = self.saved_query()
                    self.assertEqual(data["review_id"], issued["review_id"])
                    self.assertEqual(data["approval"], "失効")

    def test_older_record_changed_before_final_pull(self):
        self.put(review(OLD))
        self.put(dict(review(), review_id="R2", approved_at=SECOND))
        self.during_last_pull(lambda: self.put(dict(review(OLD), revoked_at=SECOND)), "-PlanOnly")
        self.assertEqual(self.query()["review_id"], "R2")

    def test_pending_before_final_pull(self):
        path = self.put(review())
        self.during_last_pull((path.parent.parent / ".pending").mkdir, "-PlanOnly")
        self.assertEqual(self.query()["approval"], "保存中・未確定")

    def test_pending_at_both_reads_or_cleared_before_reply(self):
        path = self.put(review())
        marker = path.parent.parent / ".pending"
        for options in ((), ("-PlanOnly",)):
            with self.subTest(options=options):
                marker.mkdir(exist_ok=True)
                code, text = self.run_cli("-PR", "92", *options)
                self.check_history_hold(code, text, "保存中・未確定")
                self.during_last_pull(marker.rmdir, *options)
                self.assertEqual(self.query()["approval"], "有効")

    def test_account_change_before_final_pull(self):
        self.put(review())
        with patch.object(reviews, "current_user", return_value=USER) as owner:
            self.during_last_pull(lambda: setattr(owner, "return_value", "other"))

    def test_first_record_added_before_final_pull(self):
        self.during_last_pull(lambda: self.put(review()))
        self.assertEqual(self.query()["approval"], "有効")

    def test_pr92_issues_once_per_version(self):
        counts, ids = [], []
        with patch.object(reviews, "utc_now", return_value=SECOND), \
                patch("subprocess.Popen") as execute:
            for head, decision in ((OLD, "発行"), (OLD, "再利用"), (FINAL, "発行"), (FINAL, "再利用")):
                self.pr = pull(head)
                count = len(self.records())
                result = self.perform(decision, interactive=decision == "発行")
                self.assertEqual(len(result["files"]), 10)
                if count == 1 and head == FINAL:
                    self.assertEqual([f["path"] for f in result["additional_diff"]["files"]],
                                     [FILES[0]["filename"], FILES[2]["filename"]])
                counts.append(len(self.records()) - count)
                ids.append(result["review_id"])
            execute.assert_not_called()
        self.assertEqual(counts, [1, 0, 1, 0])
        self.assertEqual(ids, [ids[0], ids[0], ids[2], ids[2]])
        self.assertNotEqual(ids[0], ids[2])
        for record in self.records():
            expected = review(record["target"]["head"])
            for value in expected["scope"].values():
                if isinstance(value, list):
                    value.sort()
            expected.update(approved_at=SECOND, review_id=record["review_id"])
            self.assertEqual(record, expected)
        self.assertEqual(self.query()["approval"], "有効")

    def test_revoke_does_not_revive_previous_and_reissue_same_second(self):
        self.put(review(OLD))
        with patch.object(reviews, "utc_now", return_value=SECOND):
            first = self.perform("発行")
            self.perform("取消", 2, REVOKE, "y")
            self.assertEqual(self.query()["approval"], "有効")
            revoked = self.perform("撤回", 0, REVOKE, "r")
            self.assertEqual(first["review_id"], revoked["review_id"])
            self.assertEqual(revoked["revoked_at"], SECOND)
            self.assertEqual(self.query()["approval"], "失効")
            self.assertEqual(self.query()["previous"]["id"], first["review_id"])
            again = self.perform("発行")
            self.assertNotEqual(again["review_id"], first["review_id"])
            self.assertEqual(len(self.records()), 3)
            self.assertEqual(self.perform("再利用")["review_id"], again["review_id"])

    def test_w_and_query_id_do_not_invalidate(self):
        issued = self.perform("発行")
        def changed(files):
            return dict(plan.make_plan(files), w="準備済み")
        with patch.object(inquiry, "make_plan", side_effect=changed):
            reuse = self.perform("再利用")
        self.assertNotEqual(issued["id"], reuse["id"])
        self.assertEqual(issued["review_id"], reuse["review_id"])

    def test_changed_conditions_always_require_new_choice(self):
        for key in ("mapping", "definitions", "permissions", "manual", "criteria", "preparation"):
            with self.subTest(field=key):
                original = review()
                original["scope"][key] = ["old"] if type(original["scope"][key]) is list else "old"
                self.put(original)
                data = self.perform("取消", 2, answer="")
                self.assertEqual(data["approval"], "不一致")
                self.assertIn(reviews.SCOPE[key], str(data["differences"]))
        self.put(review())
        new_base = "1" * 40
        self.pr = pull(base=new_base)
        self.deltas[BASE, new_base] = comparison(BASE, new_base, [FILES[0]])
        self.assertIn("base ", str(self.perform("発行")["differences"]))
        self.assertEqual(self.perform("再利用")["approval"], "有効")

    def test_closed_merged_fork_incomplete_no_approval(self):
        fork = pull()
        fork["head"]["repo"].update(id=1, full_name="other/fork")
        for bad in (pull(state="closed"), pull(state="closed", merged=True, merge_commit_sha=MERGE),
                    fork, pull(changed_files=11), pull(merged=None), pull(number=93)):
            self.pr = bad
            self.perform("保留", 2)
        self.assertEqual(self.records(), [])

    def test_rewritten_incremental_only_allows_full_review(self):
        self.put(review(OLD))
        self.deltas[OLD, FINAL]["status"] = "diverged"
        data = self.perform("発行")
        self.assertEqual(data["additional_diff"]["status"], "比較不能")
        self.assertEqual(len(data["files"]), 10)
        self.assertEqual(self.query()["approval"], "有効")

    def base_change(self, count):
        self.put(review())
        new_base = "2" * 40
        self.pr = pull(base=new_base)
        data = comparison(BASE, new_base, self.many(count))
        self.deltas[BASE, new_base] = data
        return data

    def test_base_299_allows_approval_and_reissue(self):
        self.base_change(299)
        self.assertEqual(len(self.saved_query()[0]["base_diff"]["files"]), 299)
        self.perform("撤回", option=REVOKE, answer="r")
        data = self.perform("発行")
        self.assertEqual(len(data["base_diff"]["files"]), 299)
        self.assertEqual(len(data["files"]), 10)
        self.assertNotEqual(data["review_id"], "R1")

    def test_base_299_allows_new_version_without_revocation(self):
        self.base_change(299)
        issued = self.perform("発行")
        self.assertEqual(len(issued["base_diff"]["files"]), 299)
        self.assertIn(review(), self.records())
        self.assertEqual(self.perform("再利用", interactive=False)["review_id"], issued["review_id"])

    def check_persistent_base_hold(self, cause, reason, instruction):
        initial, text, md = self.saved_query(expected_code=2)
        self.assertEqual(initial["base_diff"]["cause"], cause)
        self.assertEqual(len(initial["files"]), 10)
        for report in (text, md, initial["base_diff"]["reason"]):
            self.assertIn(reason, report)
        for report in (text, md, initial["next"]):
            self.assertIn(instruction, report)
            self.assertIn("履歴を保全", report)
            self.assertIn("同条件の再試行では解消しません", report)
            self.assertNotIn("再承認が必要", report)
        for action in ("保留", "撤回", "保留"):
            if action == "撤回":
                data = self.perform(action, option=REVOKE, answer="r")
            else:
                data = self.perform(action, 2)
            self.assertEqual(data["next"], initial["next"])
            self.assertIn("発行不可", data["next"])
        original, = self.records()
        self.assertEqual(original["review_id"], "R1")
        self.assertTrue(original["revoked_at"])
        self.assertEqual(self.saved_query(expected_code=2)[0]["approval"], "失効")

    def test_base_300_still_held_after_revocation(self):
        self.base_change(300)
        self.check_persistent_base_hold("file_limit", "300件", "全ファイル")

    def test_base_without_ancestry_still_held_after_revocation(self):
        self.base_change(2)["status"] = "diverged"
        self.check_persistent_base_hold("ancestry", "祖先関係なし", "共通祖先")

    def test_new_comparable_base_recovers_using_revoked_history(self):
        self.base_change(300)
        self.perform("撤回", option=REVOKE, answer="r")
        self.perform("保留", 2)
        revoked, = self.records()
        next_base = "3" * 40
        self.pr = pull(base=next_base)
        self.deltas[BASE, next_base] = comparison(BASE, next_base, self.many(2))
        data, _, _ = self.saved_query()
        self.assertEqual(data["approval"], "失効")
        self.assertEqual(data["base_diff"]["url"], github.reference(BASE, next_base))
        self.assertEqual(data["base_diff"]["status"], "確定")
        issued = self.perform("発行")
        self.assertNotEqual(issued["review_id"], revoked["review_id"])
        self.assertIn(revoked, self.records())

    def test_temporary_base_outage_recovers_without_resetting_history(self):
        self.base_change(1)

        def offline(path):
            if path.startswith("/compare/"):
                raise github.Unavailable("通信障害")
            return self.get(path)

        self.api.side_effect = offline
        held = self.perform("保留", 2)
        self.assertEqual(held["base_diff"]["cause"], "fetch")
        self.assertIn("通信障害", held["reason"])
        self.assertIn("復旧後に -PR 92 -PlanOnly", held["next"])
        self.assertEqual(self.records(), [review()])
        self.api.side_effect = self.get
        self.assertEqual(self.saved_query()[0]["base_diff"]["status"], "確定")
        self.perform("発行")
        self.assertIn(review(), self.records())

    def test_unconfirmed_base_and_changed_comparison_hold(self):
        self.put(review())
        new_base = "1" * 40
        self.pr = pull(base=new_base)
        self.deltas[BASE, new_base] = dict(comparison(BASE, new_base, []), status="diverged")
        self.assertIn("base", self.perform("保留", 2)["reason"])
        self.deltas[BASE, new_base]["status"] = "ahead"
        def fail_compare(_):
            self.deltas[BASE, new_base]["files"] = None
            return "y"
        held = self.perform("保留", 2, answer=fail_compare)
        self.assertIn("比較結果", held["reason"])
        self.assertEqual(held["base_diff"]["status"], "比較不能")
        self.assertIn("復旧後に", held["next"])
        self.assertEqual(self.records(), [review()])

    def test_no_reuse_of_copied_practice_records(self):
        with patch.object(reviews, "SCHEMA", "fixture-review-v1"):
            self.perform("発行")
            self.perform("再利用")
        self.assertEqual(self.perform("保留", 2)["approval"], "形式不正")

    def test_no_automatic_fallback_after_revocation(self):
        self.put(review(OLD))
        self.perform("発行")
        self.perform("撤回", option=REVOKE, answer="r")
        self.assertIn("対象なし", self.perform("保留", 2, REVOKE, "r")["reason"])
        self.assertIn(review(OLD), self.records())

    def test_update_same_count_files_tree_and_catalog_during_prompt(self):
        for change in ("head", "base", "files", "tree", "mapping", "closed"):
            with self.subTest(change=change), patch.dict(TREES), patch.object(plan, "MAPPING", "UI1-1"):
                self.files = deepcopy(FILES)
                self.pr = pull()
                def update(_):
                    if change == "head":
                        self.pr = pull(OLD)
                    elif change == "base":
                        self.pr = pull(base="2" * 40)
                    elif change == "files":
                        self.files[0]["status"] = "removed"
                    elif change == "tree":
                        TREES[FINAL] = "3" * 40
                    elif change == "mapping":
                        plan.MAPPING = "UI1-2"
                    else:
                        self.pr = pull(state="closed")
                    return "y"
                data = self.perform("保留", 2, answer=update)
                self.assertIn("確認中", data["reason"])
                self.assertEqual(self.records(), [])

    def test_revoked_while_confirming_new_version(self):
        self.put(review(OLD))
        def revoke(_):
            self.put(dict(review(OLD), revoked_at=SECOND))
            return "y"
        data = self.perform("保留", 2, answer=revoke)
        self.assertIn("履歴", data["reason"])
        self.assertFalse(data["query_ok"])
        self.assertNotIn("previous", data)
        self.assertNotIn("additional_diff", data)
        self.assertIsNone(data["review_id"])
        self.assertEqual(data["approval"], "再照合が必要")
        self.assertEqual(self.records(), [dict(review(OLD), revoked_at=SECOND)])

    def test_writer_appears_immediately_before_publication(self):
        path = self.put(review(OLD))
        publish = reviews.publish

        def writer(*args):
            (path.parent.parent / ".pending").mkdir()
            publish(*args)

        with patch.object(reviews, "publish", side_effect=writer):
            data = self.perform("保留", 2)
        self.assertFalse(data["query_ok"])
        self.assertEqual(data["approval"], "再照合が必要")
        self.assertIn("-PR 92 -PlanOnly", data["next"])
        self.assertIsNone(data["review_id"])
        self.assertNotIn("previous", data)
        self.assertEqual(self.records(), [review(OLD)])

    def test_communication_failure_during_approval(self):
        def fail(_):
            self.api.side_effect = github.Unavailable("通信障害")
            return "y"
        data = self.perform("保留", 2, answer=fail)
        self.assertIn("通信障害", str(data["holds"]))
        self.assertFalse(data["query_ok"])
        self.assertEqual(self.records(), [])

    def test_pipe_cancel_interrupt_and_missing_identity(self):
        self.perform("保留", 2, interactive=False)
        for answer in ("", "Y", "n", "yes", " y"):
            data = self.perform("取消", 2, answer=answer)
            self.assertIn("取消" if answer else "無回答", data["reason"])
        def interrupt(_):
            raise KeyboardInterrupt
        self.perform("中断", 5, answer=interrupt)
        with patch.object(reviews, "current_user", return_value=None):
            self.assertIn("本人不明", self.perform("保留", 2)["reason"])
        self.assertEqual(self.records(), [])

    def test_concurrent_publish_is_exclusive(self):
        data = self.query()
        barrier = Barrier(2)
        def write(_):
            record = reviews.make_record(data, USER, [])
            barrier.wait(timeout=10)
            try:
                reviews.publish(self.root, 92, [], record)
                return 1
            except reviews.Stale:
                return 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(write, range(2))), 1)
        self.assertEqual(len(self.records()), 1)
        self.assertEqual(self.query()["approval"], "有効")

    def test_mismatched_final_readback_blocks_subsequent_reuse(self):
        read = reviews.read_record
        def wrong(path, pr):
            data = read(path, pr)
            if ".pending" not in path.parts:
                data["scope"]["mapping"] = "corrupt"
            return data
        with patch.object(reviews, "read_record", side_effect=wrong):
            self.perform("保留", 7)
        self.assertEqual(self.query()["approval"], "保存中・未確定")
        self.perform("保留", 2)

    def fail_result_only(self, option, answer, filename):
        runs = self.root / "runs"
        before = set(runs.glob("*"))
        write = Path.write_text

        def fail(path, *args, **kwargs):
            if path.name == filename and path.parent.parent == runs:
                raise PermissionError
            return write(path, *args, **kwargs)

        with patch.object(inquiry, "interactive", return_value=True), \
                patch("builtins.input", return_value=answer), patch.object(Path, "write_text", fail):
            code, text = self.run_cli("-PR", "92", option)
        self.assertEqual(set(runs.glob("*")), before)
        last, review_id = self.confirmed_failure(code, text)
        result, _, _ = self.saved_query()
        self.assertEqual(result["review_id"], review_id)
        return last, result

    def confirmed_failure(self, code, text):
        self.assertEqual(code, 7, text)
        self.assertNotIn("記録未確定", text)
        last = text.splitlines()[-1]
        self.assertIn("照会結果の保存に失敗", last)
        self.assertIn(r".\scripts\acceptance.cmd -PR 92 -PlanOnly", last)
        record, = self.records()
        self.assertIn(record["review_id"], last)
        return last, record["review_id"]

    def check_protected_inquiry_destination(self, name):
        normal, previous = self.local / "通常用", self.local / "既存受入用"
        normal.mkdir()
        previous.mkdir()
        storage.area(self.root, create=True)
        setting = locations.layout(self.root, normal, previous, create=True)
        locations.write(self.root / locations.SETTING, json.dumps(setting))
        protected = Path(setting[name])
        (protected / "sub").mkdir()
        (protected / "sub" / "marker").write_bytes(b"keep")
        runs = self.root / "runs"
        protected.rename(runs)
        protected.mkdir()

        # First issue a fixture review, reuse it without prompting, then revoke it.
        self.enterContext(patch.object(reviews, "SCHEMA", "fixture-review-v1"))
        for options, answer, decision in (
                ((ISSUE,), "y", "発行"), ((), None, "照会"), (("-PlanOnly",), None, "照会"),
                ((ISSUE,), None, "再利用"), ((REVOKE,), None, "保留"), ((REVOKE,), "r", "撤回")):
            with self.subTest(options=options, decision=decision), \
                    patch.object(inquiry, "interactive", return_value=bool(answer)), \
                    patch("builtins.input", return_value=answer), \
                    patch.object(inquiry.tempfile, "mkdtemp", wraps=inquiry.tempfile.mkdtemp) as stage:
                before = self.records()
                code, text = self.run_cli("-PR", "92", *options)
                self.assertEqual(code, 7, text)
                stage.assert_not_called()
                self.assertEqual(set(runs.rglob("*")), {runs / "sub", runs / "sub" / "marker"})
                self.assertEqual((runs / "sub" / "marker").read_bytes(), b"keep")
                for message in ("操作 " + decision, "照会結果の保存失敗", "保護対象", "重複",
                                "runs", "folders.json"):
                    self.assertIn(message, text)
                if answer:
                    last, review_id = self.confirmed_failure(code, text)
                    self.assertIn(f"承認は{decision}済み", last)
                    result = self.query()
                    self.assertEqual(result["review_id"], review_id)
                    self.assertEqual(result["approval"], "有効" if decision == "発行" else "失効")
                else:
                    self.assertEqual(self.records(), before)

    def test_inquiry_protects_normal_moved_to_runs(self):
        self.check_protected_inquiry_destination("normal")

    def test_inquiry_protects_previous_moved_to_runs(self):
        self.check_protected_inquiry_destination("previous")

    def test_runs_unavailable_does_not_roll_back_either_operation(self):
        # A real filesystem error before either report file can be created.
        self.root.mkdir()
        blocked = self.root / "runs"
        blocked.write_bytes(b"keep")
        for option, answer, decision, approval in ((ISSUE, "y", "発行", "有効"),
                                                   (REVOKE, "r", "撤回", "失効")):
            with patch.object(inquiry, "interactive", return_value=True), \
                    patch("builtins.input", return_value=answer):
                code, text = self.run_cli("-PR", "92", option)
            last, review_id = self.confirmed_failure(code, text)
            self.assertIn(f"承認は{decision}済み", last)
            self.assertEqual(blocked.read_bytes(), b"keep")
            data = self.query()
            self.assertEqual(data["review_id"], review_id)
            self.assertEqual(data["approval"], approval)
        blocked.rename(self.root / "obstruction")
        data, _, _ = self.saved_query()
        self.assertEqual(data["review_id"], review_id)
        self.assertEqual(data["approval"], "失効")

    def test_report_failure_after_issue_keeps_the_same_review(self):
        last, result = self.fail_result_only(ISSUE, "y", "result.md")
        self.assertIn("承認は発行済み", last)
        self.assertEqual(result["approval"], "有効")
        reuse = self.perform("再利用", interactive=False)
        self.assertEqual(reuse["review_id"], result["review_id"])
        self.assertEqual(len(self.records()), 1)

    def test_report_failure_after_revoke_keeps_revocation(self):
        issued = self.perform("発行")
        last, result = self.fail_result_only(REVOKE, "r", "result.json")
        self.assertIn("承認は撤回済み", last)
        self.assertEqual(result["review_id"], issued["review_id"])
        self.assertEqual(result["approval"], "失効")
        self.assertTrue(result["previous"]["revoked_at"])

    def test_failed_write_leaves_no_usable_approval(self):
        with patch.object(os, "fsync", side_effect=PermissionError):
            self.perform("保留", 7)
        self.assertEqual(self.records(), [])
        self.perform("保留", 2)

    def test_interrupted_save_leaves_no_usable_approval(self):
        with patch.object(os, "fsync", side_effect=KeyboardInterrupt):
            self.perform("中断", 5)
        self.assertEqual(self.records(), [])
        self.perform("保留", 2)

    def test_ambiguous_revoke_and_invalid_records(self):
        self.put(review(OLD))
        self.put(dict(review(OLD), review_id="R2", approved_at=SECOND))
        self.assertEqual(self.perform("保留", 2)["approval"], "重複")
        other = dict(review(OLD), review_id="R2", approved_at=SECOND)
        other["scope"]["mapping"] = "v0"
        self.put(other)
        self.assertIn("複数", self.perform("保留", 2, REVOKE, "r")["reason"])
        self.put(dict(other, user_id="another"))
        self.assertIn("不一致", self.perform("保留", 2)["approval"])
        self.put(dict(other, command="forbidden"))
        self.assertEqual(self.perform("保留", 2)["approval"], "形式不正")
        self.assertEqual(len(self.records()), 2)

    def test_links_and_unknown_permissions(self):
        path = self.put(review())
        os.link(path, self.local / "hard-link")
        self.assertEqual(self.perform("保留", 2)["approval"], "形式不正")
        (self.local / "hard-link").unlink()
        real = storage.validate
        def deny(p, **kwargs):
            if p == path:
                raise PermissionError
            real(p, **kwargs)
        with patch.object(storage, "validate", side_effect=deny):
            self.assertEqual(self.perform("保留", 2)["approval"], "読取不能")
        if os.name != "nt":
            path.chmod(0o666)
            self.assertEqual(self.perform("保留", 2)["approval"], "読取不能")
            path.rename(self.local / "linked")
            path.symlink_to(self.local / "linked")
            self.assertEqual(self.perform("保留", 2)["approval"], "形式不正")

    @unittest.skipUnless(os.name == "nt", "Windows アカウント・NTFS が必要")
    def test_windows_cmd_real_identity_and_file_acl(self):
        with patch.object(reviews, "current_user", REAL_USER), \
                patch.object(reviews, "SCHEMA", "fixture-review-v1"):
            self.assertRegex(REAL_USER(), r"^[^\\]+\\[^\\]+$")
            self.perform("発行")
            self.assertEqual(self.records()[0]["user_id"], REAL_USER())
            self.perform("再利用")
            self.perform("撤回", option=REVOKE, answer="r")


REAL_USER = reviews.current_user
