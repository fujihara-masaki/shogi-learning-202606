# PR番号から版・差分・試験予定を照会する

[受入試験自動化計画](pr-acceptance-automation-plan.md)の AT1a。**照会のみ・自動試験なし**。未承認でも全差分と予定を確認できます。承認の発行・変更、対象コードの展開・読込・実行、依存導入、DB 操作、アプリ起動は行いません。

## Windows 11 で初めて使うとき

一般権限の Windows PowerShell 5.1 とインストール済みの Python 3.12 を使います。標準ライブラリのみで、`py`、Git、Node、管理者権限は不要です。公開リポジトリ `fujihara-masaki/shogi-learning-202606`（ID `1267248811`）を GitHub REST API で読み取ります。ツールはトークンを要求しません。

1. 本人がレビューした管理ツールの配布元を開きます。照会対象の PR や普段の作業ツリーからは起動しません。次の例は配布元の直下から初回だけ実行します。既存の管理ツールがある場合は別の新しいフォルダー名を使ってください。
2. 両入口は `SHOGI_AT_PYTHON` を優先し、未設定なら下記の既定パスを使います。別の場所を使う場合は、信頼できる `python.exe` の絶対パスを指定します。

### Python の検索で WindowsApps が表示される場合

`Get-Command python.exe` で `WindowsApps` 配下の起動用別名が見つかっても、両入口では使えません。Windows 11 の受入時には、手元にある信頼済みの `backend\.venv\Scripts\python.exe` を指定しました。以下の例では、既存リポジトリのルートを実際の場所に置き換えてください。照会対象の PR が提供する実行ファイルは使いません。

```powershell
$repo = 'C:\開発\shogi-learning-202606'
$candidate = Join-Path $repo 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { throw 'Python が見つかりません' }
& $candidate -I -S -B --version
if ($LASTEXITCODE -ne 0) { throw 'Python を起動できません' }
$env:SHOGI_AT_PYTHON = $candidate
```

Python 3.12 系であることを確認し、同じ PowerShell で続けます。仮想環境の有効化や依存の追加は不要です。上の設定はこのセッションだけに有効です。継続して使う場合は Windows のユーザー環境変数 `SHOGI_AT_PYTHON` に絶対パスを引用符なしで登録し、新しい PowerShell を開きます。仮想環境を移動・再作成したときはパスとバージョンを再確認してください。

### 管理ツールを配置する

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
- [管理側の対応表](../scripts/acceptance/plan.py)で全差分の旧名と新名を照合します。半角空白と全角空白は区別します。依存・導入処理・起動設定・試験の表示はファイル名から判断した確認箇所です。内容の安全性は固定差分で確認してください。
- 想定許可範囲は準備と共通5工程です。UI1 該当時は共通 Chromium の結果から `UI1-A-1` と `UI1-A-2` も確認します。`UI1-W`（W 実通信）と `UI1-A-live`（追加の実画面試験）は承認対象外の参考予定です。手動票に起動許可は含みません。
- `result.json` の `query_ok` が照会の成否です。`execution_allowed` と `automatic_tests` は常に false です。未確定の全差分は `null`、確定した0件は `[]` です。記録はローカル限定で、PR 本文・パッチ・認証ヘッダーは保存しません。

| 終了コード | 意味・対処 |
| --- | --- |
| 0 | 照会完了。未承認・再承認待ちを含みます。閉鎖・マージ済みは承認記録の照合対象外で、記録を読まず、前回との比較や記録の異常検出も行いません。受入は未判定です |
| 2 | 入力・未実装操作、外部 fork、取得・比較不能、オープン PR の記録照合不能（形式不正等）。番号や読取権限、通信、利用制限、版・記録を確認して再照会します |
| 3 / 5 | 管理用 Python の不足／照会中断 |
| 7 | 管理領域・保存の不備。初因も端末で確認し、権限や空き容量を確認します。途中のファイルは未確定です |

## 表示例と Windows 確認手順

以下は要点を抜粋した例です。実際には完全な SHA、tree ID、全ファイル名と保存先が表示されます。

| 状況 | 表示例 |
| --- | --- |
| 固定応答 #92・初回 | 未承認（記録なし）／head a935d12／PR 全差分 確定 10件／共通5工程・UI1 A・手動票 |
| 固定応答 #92・更新 | 承認 不一致／a935d12 → a7bc211／前回からの追加差分 2件（一覧実装と E2E）／base 変更なし／PR 全差分 10件／再承認が必要 |
| 実際の GitHub #93 | マージ済み／head b5fe9c8／マージコミット（別版）0904924／PR 全差分 2件／実行不可 |

PR #94 の実装版 `56057a1f9bbec6c6c256be4df9b1e6a6119945d9` は、本人の Windows 11 環境（Windows PowerShell 5.1、RemoteSigned、Python 3.12.10、Git 2.49.0.windows.1）で受入済みです。専用テストは全27件成功し、両入口で #93 の実照会、結果保存、照会 ID の区別、環境変数と作業位置の保全を確認しました。Windows アカウント名の実取得は未確認です。

### PR #94 の修正版だけを別の場所に準備する

この取得例だけ Git for Windows を使います。一般権限の Windows PowerShell 5.1 で任意の場所から実行します。新規フォルダーで PR #94 の head を取得するため、作業中のブランチや未コミット変更に触れません。

```powershell
$python = $env:SHOGI_AT_PYTHON
if (-not $python) { $python = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" }
& $python -I -S -B --version
$tool = Join-Path $env:TEMP ("AT1a 確認 " + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tool -ErrorAction Stop | Out-Null
git -C $tool init -q
if ($LASTEXITCODE -ne 0) { throw '確認用リポジトリの作成失敗' }
git -C $tool fetch --depth=1 --no-tags https://github.com/fujihara-masaki/shogi-learning-202606.git refs/pull/94/head
if ($LASTEXITCODE -ne 0) { throw 'PR #94 の取得失敗' }
$revision = git -C $tool rev-parse --verify FETCH_HEAD
$revision
```

表示された完全な SHA を [PR #94](https://github.com/fujihara-masaki/shogi-learning-202606/pull/94) 本文の最終 head と照合します。受入版からの変更はこのガイドだけです。同じ PowerShell で管理ツール・専用テスト・ガイドだけを取り出し、内容をレビューします。

```powershell
git -C $tool checkout $revision -- scripts tests/acceptance docs/pr-acceptance.md
if ($LASTEXITCODE -ne 0) { throw '確認用ファイルの取得失敗' }
$tests = Join-Path $tool 'tests\acceptance'
$before = Get-ChildItem Env: | Sort-Object Name
```

### 入口ごとに確認する

まず `.cmd` を単独で確認します。先頭のオフラインテストは `.ps1` を含めない一時コピーを使います。続く #93 は実照会です。

```powershell
& $python -I -S -B -m unittest discover -s $tests -v -k test_windows_cmd
& "$tool\scripts\acceptance.cmd" -PR 93 -PlanOnly
$LASTEXITCODE
& "$tool\scripts\acceptance.cmd" -PR 0
$LASTEXITCODE
Compare-Object $before (Get-ChildItem Env: | Sort-Object Name) -Property Name,Value | Select-Object Name
```

実行ポリシーで `.ps1` を使えなければここで止め、`.ps1` は未実施と記録します。ポリシー変更や回避は不要です。許可された環境では次のオフライン全件テスト（両入口を含む）と `.ps1` の実照会も行います。

```powershell
& $python -I -S -B -m unittest discover -s $tests -v
& "$tool\scripts\acceptance.ps1" -PR 93 -PlanOnly
$LASTEXITCODE
& "$tool\scripts\acceptance.ps1" -PR 0
$LASTEXITCODE
Compare-Object $before (Get-ChildItem Env: | Sort-Object Name) -Property Name,Value | Select-Object Name
```

各入口で該当テストの `ok`、#93 が上表の結果で終了 0、0 番が終了 2 を確認します。照会 ID は毎回別です。環境変数の差分は空で、通常の作業位置、DB、既存の承認記録に変更がなく、新しい照会結果だけが残ることを確認します。スキップ・実行拒否・未実施の入口は合格に含めません。

## 初期設定の改善候補

後続では、WindowsApps の起動用別名を候補から除外し、利用可能な Python の絶対パスとバージョンを表示して、本人が選んだ実体を両入口で共有できるようにする案を検討します。設定先がなくなった場合の再選択も検討対象です。AT1a では上記の手動設定を使います。

## AT1b への引継ぎ

[承認記録の読取](../scripts/acceptance/reviews.py)では `%LOCALAPPDATA%\ShogiAT\reviews\1267248811\<PR>\<head>\<review_id>.json` を参照します。既存の正式な記録形式は確認できていません。AT1a では手作業での登録は不要です。

- UTF-8 の単一オブジェクトで `schema` は `local-review-v1`。`review_id`、Windows の `user_id`（ドメイン名または PC 名とユーザー名）、UTC 秒単位の `approved_at` と `revoked_at`（未撤回時は null）、固定比較 `url`、`target`、`scope` を必須とします。時刻は `YYYY-MM-DDTHH:MM:SSZ` です。
- `target` は `repo_id, pr, kind, head, tree, base_ref, base`。対象は `pr-head` に限定します。`scope` は準備条件・試験定義・対応表の版（`preparation, definitions, mapping`）と ID 集合（`permissions, tests, manual, criteria`）です。現在値は照会結果の `snapshot`、`tree`、`plan.scope` を参照します。W の準備状況や照会 ID は条件に含めません。
- 記録形式は `local-review-v1`、対応表は `UI1-1` のまま、試験定義を `AT1a-2` に更新しました。`scope.tests` は共通5件（`pytest`、`Vitest`、`lint`、`build`、`Playwright-Chromium`）と UI1 該当時の共通内2件です。参考予定は結果の `plan.reference_tests` にだけ置きます。旧定義 `AT1a-1`、余分な許可・試験、必須試験の不足は不一致です。既存記録の自動移行・上書きは行いません。
- 最新の記録を比較元とし、撤回・版や範囲の不一致は再承認とします。同一条件の有効記録の重複、作成者不明、形式不正、リンク先の記録などは採用しません。承認の発行・撤回、保存時の所有者・アクセス権の検証と再照合は AT1b に残ります。
