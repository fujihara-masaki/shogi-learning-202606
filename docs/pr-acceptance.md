# PR の版と試験予定を確認し、一括承認・撤回する

[受入試験自動化計画](pr-acceptance-automation-plan.md)の AT1b です。**今回は承認保存のみ・自動試験なし**。対象 PR の展開・実行、依存導入、アプリ起動、DB 操作はありません。承認しても受入は未判定です。

## すぐ使う

本人がレビューした管理ツールのルートで、目的の行だけを実行します。123 はオープン PR の番号に置き換えます。**この PR の実機確認には下の[Windows 11 受入手順](#windows-11-受入手順)を使ってください。実際の承認は不要です。**

```powershell
# 初回だけ。候補番号、信頼済みプロジェクトのルート、または python.exe の絶対パス
.\scripts\acceptance.cmd -SetupPython

# 普段の照会。どちらも非対話。将来も照会に限定するには -PlanOnly
.\scripts\acceptance.cmd -PR 123
.\scripts\acceptance.cmd -PR 123 -PlanOnly

# 初回・更新時は差分と範囲を確認して y。同じ有効な承認なら選択不要
.\scripts\acceptance.cmd -PR 123 -ReviewAndRun

# 撤回するときだけ。対象版・範囲・レビュー ID を確認して r
.\scripts\acceptance.cmd -PR 123 -RevokeReview
```

`.cmd` は単独で動きます。Windows PowerShell 5.1 でスクリプトが許可されていれば `.cmd` を `.ps1` に置き換えられます。両方とも同じ起動処理と判定を使います。番号は半角の正の十進整数で、動作オプションの併用・重複はできません。`-Manual` は未実装です。

## 初回の配置と管理用 Python

一般ユーザーで、本人用のローカル NTFS 上に、照会対象と通常の作業ツリーから独立した管理フォルダーを作ります。以下は確認済みの配布元で実行する例です。更新時は別の新しい名前で配置し、`ShogiAT` の設定・履歴・結果を保持します。

```powershell
$tool = Join-Path $env:LOCALAPPDATA 'ShogiAT\管理 ツール'
New-Item -ItemType Directory -Path $tool -ErrorAction Stop | Out-Null
Copy-Item -LiteralPath .\scripts -Destination $tool -Recurse
Set-Location -LiteralPath $tool
.\scripts\acceptance.cmd -SetupPython
```

1. インストール済みの **Python 3.12 以上**を使います。標準ライブラリだけで動作し、`py`、仮想環境の有効化、管理者権限、ポリシー変更は不要です。候補は `SHOGI_AT_PYTHON`、保存値、ユーザーと Program Files の標準インストール先（3.12〜3.15）です。候補の列挙中は Python を実行しません。
2. `WindowsApps` の起動用別名しか検索に出ない場合も、信頼済みの既存プロジェクトのルートをドライブ名から**引用符なし**で入力できます。`backend\.venv\Scripts\python.exe` と `.venv\Scripts\python.exe` から番号で選びます。`python.exe` の絶対パスを直接入力する方法もあります。対象 PR の実行ファイルは選ばないでください。PATH や現在位置からの自動採用はありません。
3. 選んだ実体だけを `-I -S -B` で起動します。絶対パスとバージョンを確認して `y` と Enter で保存します。基盤の Python が WindowsApps にあっても、起動確認できた venv のパスをそのまま保存します。既存 venv に依存を追加しません。将来の対象 PR 用環境とは別です。
4. 新しい PowerShell で `.\scripts\acceptance.cmd -ShowPython` を実行します。`Source: python.txt` と選んだ実体が出れば設定完了です。新しいウィンドウでも管理ツールの更新後でも同じ設定を使えます。

**優先順位**は明示指定 `SHOGI_AT_PYTHON`、次に `%LOCALAPPDATA%\ShogiAT\python.txt`（UTF-8 の絶対パス1行）です。明示指定に誤りがあるときも別の Python へ切り替えません。未設定・消失・非対応版・起動失敗なら `-SetupPython` で選び直します。Enter だけで取り消すと保存値は変わりません。

```powershell
# このウィンドウだけ明示指定を外して、保存値を確認
Remove-Item Env:SHOGI_AT_PYTHON -ErrorAction SilentlyContinue
.\scripts\acceptance.cmd -ShowPython

# 保存値も解除したい場合のみ、ファイルを別名で保管
$setting = Join-Path $env:LOCALAPPDATA 'ShogiAT\python.txt'
Move-Item -LiteralPath $setting -Destination "$setting.$([guid]::NewGuid().ToString('N')).bak"
```

以前 Windows のユーザー環境変数に登録した場合は、新しいウィンドウで再び明示指定が優先されます。必要に応じて本人が Windows の環境変数画面で見直します。ツールは PATH と永続環境変数を変更しません。

## 何を承認するか

公開リポジトリ `fujihara-masaki/shogi-learning-202606`（ID `1267248811`）を GitHub REST API で読み取ります。トークンの入力は不要です。対象は同じリポジトリのオープン・未マージの `pr-head` だけです。外部 fork や所属不明の版には発行しません。マージ結果は tree が一致しても別版です。

- 初回は固定 URL で全差分を確認します。更新時は前回からの追加差分、base 側、現在の PR 全差分の順に読みます。旧名・新名や削除、依存・導入・起動・試験の表示はファイル名から選んだ確認箇所です。内容はリンク先で確認します。追加差分だけが比較不能なら全差分を再レビューします。全差分が暫定、または base 側の比較が不能なら発行を保留します。
- [管理側の対応表](../scripts/acceptance/plan.py)が全差分から準備条件・取得元・導入処理、共通5工程（pytest、Vitest、lint、build、Playwright Chromium）と該当範囲を提示します。UI1 は共通内の `UI1-A-1` と `UI1-A-2` も含みます。`UI1-W` と `UI1-A-live` は対象外の参考予定です。W の準備状況、手動確認票と受入条件も表示します。手動起動は許可しません。未登録の変更があっても共通範囲を承認でき、個別要件の確認は残ります。
- 未承認が既定です。端末で「表示した範囲を承認して保存」に `y` と Enter を入力すると、版と全差分を再取得し、範囲を再計算します。表示時と履歴・本人を含めて一致した場合だけ発行します。更新・撤回・取得失敗なら古い判断を破棄します。引数だけ、パイプ、GitHub の承認やコメント、過去の成功からの発行はありません。
- Enter だけ、または指定以外の入力は**取消**です。既存記録は変わりません。**撤回**は `-RevokeReview` で対象の ID・版・範囲を確認して `r` と Enter を入力します。現在の条件と一致する記録を優先し、一致しないときは最新が未撤回かつ候補が1件の場合だけ提示します。曖昧な場合は保留します。撤回日時を残し、過去の版に戻りません。同じ版の再承認にも新しい ID を使います。

### 結果と履歴

端末と `%LOCALAPPDATA%\ShogiAT\runs\<照会ID>\result.md`、`result.json` に、照会の成否、操作・承認状態、レビュー ID、理由、次の操作を記録します。`query_ok` は照会の成否、`decision` は今回の操作です。追加比較だけが不能なら照会は保留のままでも、全差分確認による発行は成功し得ます。未確定の全差分は `null`、確定した0件は `[]` です。全モードで `execution_allowed=false`、`automatic_tests=false`、受入未判定です。

| 終了 | 意味と次の操作 |
| --- | --- |
| 0 | 照会完了（未承認を含む）、発行・再利用・撤回成功、設定・実体確認成功。閉鎖・マージ済みの照会では履歴を読みません |
| 2 | 入力不正・未実装、取得・比較・承認の保留、非対話、無回答・取消。表示された原因を確認します。閉鎖・マージ済みへの承認操作も 2 です |
| 3 | Python の不足・不正・起動失敗。明示指定を確認し `-SetupPython` で再設定します |
| 5 | Ctrl+C などの中断。再操作前に `-PlanOnly` で状態を確認します |
| 7 | 管理領域・保存・読戻し・結果記録の不備。保存先、権限、空き容量を確認します。結果だけの保存失敗時は承認が既に確定している場合があります |

[承認履歴](../scripts/acceptance/reviews.py)は `ShogiAT\reviews\1267248811\<PR>\<head>\<review-id>.json` です。AT1a の `local-review-v1` を維持します。本人の Windows アカウント、UTC 秒単位の `approved_at` と `revoked_at`（未撤回は null）、固定比較 URL、次の全項目を記録します。任意の実行コマンドや実行パスは受け付けません。

| 照合対象 | フィールド |
| --- | --- |
| `target` | `repo_id, pr, kind, head, tree, base_ref, base` |
| `scope` | `preparation, definitions, mapping, permissions, tests, manual, criteria` |

最新の記録だけを再利用します。対応表の版だけの変更や base だけの更新も再承認です。W の準備状況や照会 ID の変化は対象外です。旧記録の自動移行はありません。新しい ID の連番で同じ秒の順序を区別し、乱数で衝突を避けます。旧版への差戻しで同じ条件の古い未撤回記録がある場合、重複発行を保留します。`-RevokeReview` の対象を確かめてから撤回・再承認します。

### 保留からの復旧

1. 同時起動中なら終了を待って再照会します。保存は PR ごとに `.pending` で排他し、仮ファイルと配置後の記録を読戻し、全履歴・所有者・権限を照合してから確定します。異常終了や不一致で `.pending` が残る間、その PR の記録は採用しません。
2. ほかの保存がないことを確認してから、該当 PR のフォルダー全体を本人だけがアクセスできる場所に退避します。`.pending` だけを消したり、途中の JSON を編集したりしないでください。重複・形式不正・他人の記録もそのまま保持します。信頼できる確定履歴を復元できる場合だけ、撤回済みの版が復活しないことを確認して復元します。判断できなければ退避した履歴は使わず、全差分から改めて承認します。
3. 本人不明・アクセス権不明の場合は通常の Windows アカウントと `Get-Acl` で所有者・アクセス権を確認します。本人所有で、本人・SYSTEM・ローカル管理者以外に書込みを許さない領域を使います。リンク・ジャンクション・ハードリンクや判定できない権限は避けます。管理者昇格や権限の一括緩和は不要です。同一ユーザーの任意コードを隔離する仕組みはありません。
4. 通信障害、HTTP 403・404、一覧の上限超過（3000件）、照会中の更新では番号・公開状態・通信・利用制限を確認し、`-PlanOnly` で再照会します。追加比較は300件以上で完全性を保証できません。

## Windows 11 受入手順

一般権限の Windows PowerShell 5.1 で行います。Git for Windows は取得時だけ必要です。実 PR への承認発行・撤回、別 PR の用意、アプリ起動、DB 操作は不要です。結果の共有時は個人パス・アカウント名・認証情報を除きます。

### 1. 通常の作業ツリーを切り替えずに準備する

`$number` に今回の Draft PR 番号を入力します。新しいフォルダーだけを使い、取得した SHA を PR 本文の最終 head と照合します。不一致なら実行せず、PR の更新を確認してください。

```powershell
$number = [int](Read-Host 'AT1b の Draft PR 番号')
$tool = Join-Path $env:TEMP ("AT1b 確認 " + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tool -ErrorAction Stop | Out-Null
git -C $tool init -q
if ($LASTEXITCODE -ne 0) { throw '確認用リポジトリの作成失敗' }
git -C $tool fetch --depth=1 --no-tags https://github.com/fujihara-masaki/shogi-learning-202606.git "refs/pull/$number/head"
if ($LASTEXITCODE -ne 0) { throw '取得失敗' }
$revision = git -C $tool rev-parse --verify FETCH_HEAD
$revision
$tool
```

同じウィンドウで管理ツール・専用テスト・ガイドだけを取り出し、内容を確認します。表示した `$tool` のフォルダーはエクスプローラーでも開いておきます。

```powershell
git -C $tool checkout $revision -- scripts tests/acceptance docs/pr-acceptance.md
if ($LASTEXITCODE -ne 0) { throw '確認用ファイルの取得失敗' }
Set-Location -LiteralPath $tool
$setting = Join-Path $env:LOCALAPPDATA 'ShogiAT\python.txt'
if (Test-Path -LiteralPath $setting) {
    Copy-Item -LiteralPath $setting -Destination .\python.before -ErrorAction Stop
}
Remove-Item Env:SHOGI_AT_PYTHON -ErrorAction SilentlyContinue
.\scripts\acceptance.cmd -SetupPython
$LASTEXITCODE
```

信頼済みの既存プロジェクトのルートを入力し、表示された `backend\.venv\Scripts\python.exe` などを番号で選択します。実体とバージョンを確認して `y` で保存し、終了 0 を確認します。初期設定に失敗した場合は先に原因を解消してください。元の設定を退避できなかった場合は保存前に止めます。

### 2. 新しいウィンドウで再利用と異常系を確認する

新しい Windows PowerShell で上の `AT1b 確認 …` フォルダーを開きます。環境変数が永続設定されている場合も、次の操作はこのウィンドウ内だけで解除します。

```powershell
Remove-Item Env:SHOGI_AT_PYTHON -ErrorAction SilentlyContinue
$setting = Join-Path $env:LOCALAPPDATA 'ShogiAT\python.txt'
$python = (Get-Content -LiteralPath $setting -Encoding UTF8 -Raw).TrimEnd()
$here = (Get-Location).Path
$before = Get-ChildItem Env: | Sort-Object Name
.\scripts\acceptance.cmd -ShowPython
$LASTEXITCODE
$env:SHOGI_AT_PYTHON = Join-Path $here 'WindowsApps\python.exe'
.\scripts\acceptance.cmd -ShowPython
$LASTEXITCODE
Remove-Item Env:SHOGI_AT_PYTHON
.\scripts\acceptance.cmd -SetupPython
$LASTEXITCODE
.\scripts\acceptance.cmd -ShowPython
$LASTEXITCODE
```

再設定の最初の質問は Enter で取り消します。期待する終了順は **0 / 3 / 2 / 0**。最初と最後が同じ保存済み venv で、無効な明示指定時は再設定案内が出ます。実際の venv を移動・削除しません。保存先消失の模擬は次の専用テスト内で行います。

### 3. 専用テストと固定応答の対話練習

```powershell
& $python -I -S -B -m unittest discover -s tests/acceptance -v -k test_windows_cmd
$LASTEXITCODE
& $python -I -S -B .\tests\acceptance\review_demo.py
$LASTEXITCODE
```

`.cmd` の検証は `.ps1` のないコピーで行います。アカウント実取得と NTFS の検証も成功し、終了 0 になることを確認します。練習は GitHub へ接続せず、#92 の固定応答と毎回新しい一時フォルダー、通常版が拒否する `fixture-review-v1` を使います。

| 練習の表示順 | 操作と期待値 |
| --- | --- |
| 発行 → 再利用 | 全10件、UI1、対象外、手動票を確認して `y`。次は入力なしで同じレビュー ID |
| 撤回 → 照会 | 同じ ID・版・範囲で `r`。次は失効日時があり、過去の承認が復活しない |
| 再承認 | `y`。新しい ID で「練習完了」、履歴2件、終了 0。全段階で受入未判定 |

実アカウントとの一致を確認する場合は、練習冒頭に出た一時フォルダーを次に入力します。2行とも `True` が並ぶことを確認し、アクセス権の詳細は本人の画面だけで確認します。

```powershell
$practice = Read-Host '練習の一時フォルダー'
$me = [Security.Principal.WindowsIdentity]::GetCurrent().Name
Get-ChildItem -LiteralPath (Join-Path $practice 'ShogiAT\reviews') -Recurse -Filter *.json | ForEach-Object {
    $record = Get-Content -LiteralPath $_.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
    $acl = Get-Acl -LiteralPath $_.FullName
    [pscustomobject]@{ Account = ($record.user_id -eq $me); Owner = ($acl.Owner -eq $me); Practice = ($record.schema -eq 'fixture-review-v1') }
    $acl.Access | Format-Table IdentityReference, FileSystemRights, AccessControlType
}
```

### 4. マージ済み #93 の実照会と両入口の確認

```powershell
.\scripts\acceptance.cmd -PR 93 -PlanOnly
$LASTEXITCODE
.\scripts\acceptance.cmd -PR 93 -ReviewAndRun
$LASTEXITCODE
.\scripts\acceptance.cmd -PR 0
$LASTEXITCODE
```

`.ps1` が許可されている場合だけ以下も行います。制限時はポリシーを変えず、`.ps1` 関連は未実施として残します。全件テストは `.ps1` も起動します。

```powershell
.\scripts\acceptance.ps1 -ShowPython
$LASTEXITCODE
& $python -I -S -B -m unittest discover -s tests/acceptance -v
$LASTEXITCODE
.\scripts\acceptance.ps1 -PR 93 -PlanOnly
$LASTEXITCODE
.\scripts\acceptance.ps1 -PR 93 -ReviewAndRun
$LASTEXITCODE
.\scripts\acceptance.ps1 -PR 0
$LASTEXITCODE
```

- 両入口とも同じ venv。専用テストは全件成功、失敗・スキップ0件が Windows での期待値です。固定応答の旧版→同一版→修正版→同一版は全差分各10件、更新分2件、発行数 `1 → 0 → 1 → 0`、試験開始0回です。
- 各入口で最後の3操作は **0 / 2 / 2**。#93 はマージ済み、head `b5fe9c8`、全差分2件、承認照合対象外です。照会 ID が毎回異なり、Markdown と JSON が保存され、承認入力も実運用の承認記録の変更もないことを確認します。
- 以下で環境変数差分が空、作業位置が `True` になることを確認します。試験用のフォルダーは証拠の確認まで本人用に保持します。

```powershell
Compare-Object $before (Get-ChildItem Env: | Sort-Object Name) -Property Name,Value | Select-Object Name
(Get-Location).Path -eq $here
```

### 5. 設定を元に戻す場合

今回の確認用フォルダーで、今回保存した設定を退避してから、元の保存値があれば戻します。元々設定がなく、新しい設定を普段も使う場合はこの操作を省きます。

```powershell
Move-Item -LiteralPath $setting -Destination .\python.after -ErrorAction Stop
if (Test-Path -LiteralPath .\python.before) {
    Copy-Item -LiteralPath .\python.before -Destination $setting -ErrorAction Stop
}
```

確認用のウィンドウを閉じます。通常の作業ツリー、既存の venv、ユーザー環境変数、承認履歴の復元操作は不要です。

## AT2a への引継ぎ

#94 は Windows 11・PowerShell 5.1・RemoteSigned・Python 3.12.10 で本人が専用27件と #93 の照会を確認済みです。AT1b の実機受入は別に記録します。次は計画第4・5節に沿って取得直前の再照合、独立コピー、取得後の HEAD・tree・base と差分の照合、所有者・作業領域の保護を検証します。番号だけの自動実行と承認直後の試験開始は AT2d の予定です。
