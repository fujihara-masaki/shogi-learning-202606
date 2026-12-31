"""Opt-in real downloads from reviewed inputs. No real PR, app, settings or DB."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_prepare
import prepare
import resolution
import storage


def materials(root=None):
    root = root or Path(__file__).resolve().parents[2]
    storage.validate(root)
    blobs = {}
    for name, expected in resolution.INPUTS.items():
        path = root / name
        try:
            storage.validate(path.parent)
            if resolution.digest(path) != expected:
                raise ValueError(f"固定資材の SHA-256 が不一致 {name}")
        except PermissionError as exc:
            exc.add_note(f"確認用コピーの ACL を確認してください（{name} または親）")
            raise
        blobs[name] = path.read_bytes()
    return blobs


class Drill(test_prepare.Preparation):
    option = "-PrepareDependencies"

    def create_local(self):
        self.materials = materials()
        local = Path(tempfile.mkdtemp(prefix="AT2b ")).resolve()
        print(f"実取得・練習専用  {local}", flush=True)
        if os.name != "nt":
            print("本人・GitHub は模擬。Windows の Job と NTFS は未確認。")
        return local

    def runTest(self):
        before = self.review.read_bytes()
        data, proof = self.check_guards(inject_failures=False)
        self.assertEqual(self.review.read_bytes(), before)
        self.assertEqual(data["decision"], resolution.FINISHED)
        self.assertEqual(data["dependencies"]["planned"], data["dependencies"]["actual"])
        tools = data["dependencies"]["actual"]["tools"]
        self.assertEqual(tools["Headless Shell"], tools["Chromium"])
        shell = [c for c in data["children"] if c["executable"].startswith("chrome-headless-shell")]
        self.assertEqual(len(shell), 2)
        self.assertTrue(all(c["exit_code"] == 0 and c["stopped"] for c in shell))
        self.assertTrue(proof["guards_unchanged"])
        probe, = [c for c in data["children"] if c["command"] == "probe"]
        for item in probe["interpreters"]:
            if os.name == "nt":
                self.assertTrue(item["in_job"] and item["stopped"])
                print(f"実 Python PID {item['pid']} 作成 {item['created_filetime']} "
                      f"専用 Job 所属・停止確認済み  ランチャー Job 所属 {item['in_launcher_job']}")
        print(prepare.report(data))
        print(tools)


if __name__ == "__main__":
    if sys.argv[1:] == ["--check-materials"]:
        print(f"確認用フォルダーと固定資材 {len(materials())} 件の権限・SHA-256 照合完了")
        sys.exit(0)
    if sys.argv[1:]:
        sys.exit("不明なオプション")
    result = unittest.TextTestRunner().run(Drill())
    if not result.wasSuccessful() or result.skipped:
        print("依存練習未完了。練習先の ShogiAT/runs で結果・台帳・ログを保全してください。")
        sys.exit(3)
    print("依存練習完了  実取得・追加承認0回・保護対象不変")
