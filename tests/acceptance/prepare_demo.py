"""Keep just the offline drill under a new temporary root for local inspection."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_prepare import Preparation
from prepare import report


class Drill(Preparation):
    def create_local(self):
        local = Path(tempfile.mkdtemp(prefix="AT2a 確認 ")).resolve()
        print(f"練習専用・固定応答と使い捨て Git  {local}", flush=True)
        if os.name != "nt":
            print("本人は模擬値です。Windows の Job Object・NTFS・待受 API は未確認です。")
        return local

    def runTest(self):
        first = self.run_prepare(0)
        second, proof = self.check_guards(inject_failures=False)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["review_id"], second["review_id"])
        for data in (first, second):
            self.assertTrue((self.root / data["work"] / "repo/tracked").is_file())
            print(report(data))
        print(f"待受再占有を検出  ポート {proof['listening']['port']}  "
              f"PID {proof['listening']['pid']} → {proof['reoccupied']['pid']}")
        if os.name == "nt":
            print(f"専用 Job  元の待受 in_job={proof['listening']['in_job']}  "
                  f"新所有者 in_job={proof['reoccupied']['in_job']}")
        print(f"証拠  {self.root / 'runs' / second['id'] / 'listeners.json'}")


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(Drill())
    if not result.wasSuccessful() or result.skipped:
        print("練習未完了・判定不能。証拠を保全してください。")
        sys.exit(3)
    print("練習完了  独立コピー2件・追加承認0回・新所有者保護・保護対象不変")
