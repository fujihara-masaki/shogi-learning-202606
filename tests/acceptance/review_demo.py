"""Interactive offline drill. No switch or test provider in the real launcher."""
import json
import os
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_inquiry import FILES, FINAL, TREES, github, inquiry, pull, reviews


def demo():
    responses = {
        "/pulls/92": pull(),
        f"/git/commits/{FINAL}": {"sha": FINAL, "tree": {"sha": TREES[FINAL]}},
        "/pulls/92/files?per_page=100&page=1": FILES,
    }
    with ExitStack() as stack:
        local = tempfile.mkdtemp(prefix="AT1b 模擬確認 ")
        stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=local))
        stack.enter_context(patch.object(github, "get", lambda path: (responses[path], "")))
        stack.enter_context(patch.object(reviews, "SCHEMA", "fixture-review-v1"))
        if os.name != "nt":
            print("Windows 以外ではアカウントは模擬値です。")
            stack.enter_context(patch.object(reviews, "current_user", lambda: "TEST\\fixture"))
        print(f"固定応答 #92・練習専用（実際の許可には使えません）\n{local}")
        root = Path(local) / "ShogiAT"
        ids = []
        for mode, expected in (("-ReviewAndRun", "発行"), ("-ReviewAndRun", "再利用"),
                               ("-RevokeReview", "撤回"), ("-PlanOnly", "照会"),
                               ("-ReviewAndRun", "発行")):
            print(f"\n【練習】{mode}  期待結果 {expected}")
            before = set(root.glob("runs/*"))
            rc = inquiry.main(["-PR", "92", mode])
            if rc:
                return rc
            directory, = set(root.glob("runs/*")) - before
            result = json.loads((directory / "result.json").read_text(encoding="utf-8"))
            ids.append(result["review_id"])
            if (result["decision"] != expected or result["automatic_tests"]
                    or result["execution_allowed"] or result["acceptance"] != "未判定"
                    or (mode == "-PlanOnly" and result["approval"] != "失効")):
                return 7
        status, records = reviews.previous(root, 92)
        if (status or ids[:4] != [ids[0]] * 4 or ids[0] == ids[4]
                or [r["review_id"] for r in records] != [ids[4], ids[0]]
                or records[0]["revoked_at"] or not records[1]["revoked_at"]):
            return 7
        print("練習完了。履歴2件（失効1件・新規ID 1件）、自動試験なし。")
        return 0


if __name__ == "__main__":
    sys.exit(demo())
