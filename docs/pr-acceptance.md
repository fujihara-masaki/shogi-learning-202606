# PR番号から版・差分・試験予定を照会する

[受入試験自動化計画](pr-acceptance-automation-plan.md)の AT1a。**照会のみ・自動試験なし**。未承認でも全差分と予定を確認できます。承認の発行・変更、対象コードの展開・読込・実行、依存導入、DB 操作、アプリ起動は行いません。

## Windows 11 で初めて使うとき

一般権限の Windows PowerShell 5.1 とインストール済みの Python 3.12 を使います。標準ライブラリのみで、`py`、Git、Node、管理者権限は不要です。公開リポジトリ `fujihara-masaki/shogi-learning-202606`（ID `1267248811`）を GitHub REST API で読み取ります。ツールはトークンを要求しません。

1. 本人がレビューした管理ツールの配布元を開きます。照会対象の PR や普段の作業ツリーからは起動しません。次の例は配布元の直下から初回だけ実行します。既存の管理ツールがある場合は別の新しいフォルダー名を使ってください。
2. Python は既定で下記の場所を使います。別の場所なら、Windows のユーザー環境変数 `SHOGI_AT_PYTHON` に信頼できる `python.exe` の絶対パスを引用符なしで一度登録し、新しい PowerShell を開きます。Store の起動用別名は使えません。

```powershell
$python = $env:SHOGI_AT_PYTHON
if (-not $python) { $python = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" }
& $python -I -S -B --version
$tool = "$env:LOCALAPPDATA\ShogiAT\管理 ツール"
New-Item -ItemType Directory -Path $tool -ErrorAction Stop
Copy-Item -LiteralPath .\scripts -Destination $tool -Recurse
```

管理フォルダーのショートカットを作ると、次回からそこで PR 番号だけを指定できます。更新時も差し替えるのは管理ツールだけです。隣の `reviews` と `runs` は保持してください。

## 照会と結果の読み方

管理フォルダーで次のどちらかを実行します。123 は例です。将来も照会専用の **`-PlanOnly` を推奨**します。スクリプト制限があれば、PowerShell スクリプトを経由しない `.cmd` を使います。実行ポリシーの変更は不要です。

```powershell
.\scripts\acceptance.cmd -PR 123 -PlanOnly
.\scripts\acceptance.ps1 -PR 123 -PlanOnly
```

- AT1a では `-PR 123` だけでも照会します。番号は半角の正の十進整数です。`-ReviewAndRun` と `-Manual` は未実装で、併用・重複も拒否します。
- 端末と `%LOCALAPPDATA%\ShogiAT\runs\<照会ID>\result.md` で保留理由、次の操作、版、前回承認からの追加差分、base 側、PR 全差分、予定を確認します。固定 URL は完全な SHA 同士の比較です。履歴書換えや比較上限（300件）では「比較不能」とし、全差分に戻ります。全体の取得失敗、3000件超、再照会での更新は「暫定」です。
- [管理側の対応表](../scripts/acceptance/plan.py)で全差分の旧名と新名を照合します。共通5工程は文書のみでも予定し、UI1 は A-1・A-2、後続の実通信、手動票を区別します。依存・導入処理・起動設定・試験の表示はファイル名から判断した確認箇所です。内容の安全性は固定差分で確認してください。
- `result.json` の `query_ok` が照会の成否です。`execution_allowed` と `automatic_tests` は常に false です。未確定の全差分は `null`、確定した0件は `[]` です。記録はローカル限定で、PR 本文・パッチ・認証ヘッダーは保存しません。

| 終了コード | 意味・対処 |
| --- | --- |
| 0 | 照会完了。未承認、再承認待ち、閉鎖・マージ済みを含みます。受入は未判定です |
| 2 | 入力・未実装操作、外部 fork、取得・比較・記録照合不能。番号や読取権限、通信、利用制限、版・記録を確認して再照会します |
| 3 / 5 | 管理用 Python の不足／照会中断 |
| 7 | 管理領域・保存の不備。初因も端末で確認し、権限や空き容量を確認します。途中のファイルは未確定です |

## 表示例と Windows 確認手順

以下は要点を抜粋した例です。実際には完全な SHA、tree ID、全ファイル名と保存先が表示されます。

| 状況 | 表示例 |
| --- | --- |
| 固定応答 #92・初回 | 未承認（記録なし）／head a935d12／PR 全差分 確定 10件／共通5工程・UI1 A・手動票 |
| 固定応答 #92・更新 | 承認 不一致／a935d12 → a7bc211／前回からの追加差分 2件（一覧実装と E2E）／base 変更なし／PR 全差分 10件／再承認が必要 |
| 実際の GitHub #93 | マージ済み／head b5fe9c8／マージコミット（別版）0904924／PR 全差分 2件／実行不可 |

開発時は Linux・Python 3.12 で固定応答のテストと #93 の読取を確認しました。Windows 11・PowerShell 5.1 の両入口、実行ポリシー、Windows アカウント照合は実機未確認です。初期設定後、配布元で次を実行できます。

```powershell
& $python -I -S -B -m unittest discover -s .\tests\acceptance -v
$before = Get-ChildItem Env: | Sort-Object Name
& "$tool\scripts\acceptance.cmd" -PR 93 -PlanOnly
$LASTEXITCODE
& "$tool\scripts\acceptance.ps1" -PR 93 -PlanOnly
$LASTEXITCODE
& "$tool\scripts\acceptance.cmd" -PR 0
$LASTEXITCODE
Compare-Object $before (Get-ChildItem Env: | Sort-Object Name) -Property Name,Value | Select-Object Name
```

固定応答テストはオフラインで動きます。Windows では一時コピーで両入口も試すため、既に `.ps1` が許可された環境で実施します。実照会は #93 が両方とも上表の結果で終了 0、照会 ID は別、0 番は終了 2 が期待値です。環境変数の差分は空で、通常の作業位置、DB、既存の承認記録に変更がなく、新しい照会結果だけが残ることを確認します。

## AT1b への引継ぎ

[承認記録の読取](../scripts/acceptance/reviews.py)では `%LOCALAPPDATA%\ShogiAT\reviews\1267248811\<PR>\<head>\<review_id>.json` を参照します。既存の正式な記録形式は確認できていません。AT1a では手作業での登録は不要です。

- UTF-8 の単一オブジェクトで `schema` は `local-review-v1`。`review_id`、Windows の `user_id`（ドメイン名または PC 名とユーザー名）、UTC 秒単位の `approved_at` と `revoked_at`（未撤回時は null）、固定比較 `url`、`target`、`scope` を必須とします。時刻は `YYYY-MM-DDTHH:MM:SSZ` です。
- `target` は `repo_id, pr, kind, head, tree, base_ref, base`。対象は `pr-head` に限定します。`scope` は準備条件・試験定義・対応表の版（`preparation, definitions, mapping`）と ID 集合（`permissions, tests, manual, criteria`）です。現在値は照会結果の `snapshot`、`tree`、`plan.scope` を参照します。W の準備状況や照会 ID は条件に含めません。
- 最新の記録を比較元とし、撤回・版や範囲の不一致は再承認とします。同一条件の有効記録の重複、作成者不明、形式不正、リンク先の記録などは採用しません。承認の発行・撤回、保存時の所有者・アクセス権の検証と再照合は AT1b に残ります。
