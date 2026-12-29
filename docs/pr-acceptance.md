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
2. **信頼済みの既存プロジェクトのルート**をドライブ名から引用符なしで入力し、`backend\.venv\Scripts\python.exe` または `.venv\Scripts\python.exe` を番号で選ぶ方法を推奨します。検索結果が `WindowsApps` の起動用別名だけの場合も使えます。`python.exe` を直接指定するときは途中の `.\` や重複区切りを含まない絶対パスを使います。対象 PR の実行ファイルは選ばないでください。PATH や現在位置からの自動採用はありません。
3. 選んだ実体だけを `-I -S -B` で起動します。絶対パスとバージョンを確認して `y` と Enter で保存します。基盤の Python が WindowsApps にあっても、起動確認できた venv のパスをそのまま保存します。既存 venv に依存を追加しません。将来の対象 PR 用環境とは別です。
4. 新しい PowerShell で `.\scripts\acceptance.cmd -ShowPython` を実行します。`Source: python.txt` と選んだ実体が出れば設定完了です。新しいウィンドウでも管理ツールの更新後でも同じ設定を使えます。

**優先順位**は明示指定 `SHOGI_AT_PYTHON`、次に `%LOCALAPPDATA%\ShogiAT\python.txt`（UTF-8 の絶対パス1行）です。明示指定に誤りがあるときも別の Python へ切り替えません。保存後に読めない場合は[保存先を照合](#python-の保存先を照合する)します。未設定・消失・非対応版・起動失敗なら `-SetupPython` で選び直します。Enter だけで取り消すと保存値は変わりません。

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
| 7 | 管理領域・保存・読戻し・結果記録の不備。保存先、権限、空き容量を確認します。結果だけの保存失敗時は最終行の確定状態・レビュー ID を確認します |

[承認履歴](../scripts/acceptance/reviews.py)は `ShogiAT\reviews\1267248811\<PR>\<head>\<review-id>.json` です。AT1a の `local-review-v1` を維持します。本人の Windows アカウント、UTC 秒単位の `approved_at` と `revoked_at`（未撤回は null）、固定比較 URL、次の全項目を記録します。任意の実行コマンドや実行パスは受け付けません。

| 照合対象 | フィールド |
| --- | --- |
| `target` | `repo_id, pr, kind, head, tree, base_ref, base` |
| `scope` | `preparation, definitions, mapping, permissions, tests, manual, criteria` |

最新の記録だけを再利用します。対応表の版だけの変更や base だけの更新も再承認です。W の準備状況や照会 ID の変化は対象外です。旧記録の自動移行はありません。新しい ID の連番で同じ秒の順序を区別し、乱数で衝突を避けます。旧版への差戻しで同じ条件の古い未撤回記録がある場合、重複発行を保留します。`-RevokeReview` の対象を確かめてから撤回・再承認します。

#### 旧版を撤回したときの確認

`-PlanOnly` が示すのは**最後に発行した記録**です。A を承認し、次に B を承認した後、PR が A に戻ったところで A を撤回すると、通常照会には B が「不一致」と表示されます。A だけが失効し、B は未撤回のままです。**別の ID が出ても、撤回を繰り返さないでください。**

必要な場合だけ、撤回時に表示された A の head とレビュー ID を使い、`%LOCALAPPDATA%\ShogiAT\reviews\1267248811\<PR>\<head>\<review-id>.json` を読み取り専用で開きます。`review_id`、`target.head` が対象と一致し、`revoked_at` に撤回日時が入っていることを確認します。対象が確認できない、A が有効扱いになる、B も失効する場合は、履歴を保全して操作を止めます。

### 照会・保存の保留からの復旧

- **再照合が必要（終了2）**　番号だけの照会と `-PlanOnly` も、最後の GitHub 応答後に本人・履歴・保存状態を再確認します。照会中の撤回や保存直前の競合があれば、照会結果は `query_ok=false`、操作は「保留」です。確定した PR 全差分と予定は残し、古い承認や未確定のレビュー ID は結果に載せません。保存完了を待ち、`-PR 123 -PlanOnly` で再照会します。撤回した ID が最新のときは「失効」と撤回日時を確認します。
- **照会結果だけの保存失敗（終了7）**　「承認は発行済み」または「承認は撤回済み」と ID が表示されたら、承認履歴の保存・読戻しは完了しています。**発行や撤回を繰り返さないでください。** `runs` の権限と空き容量を確認し、`-PlanOnly` は最新の発行記録の照会に使います。以前の ID は[旧版を撤回したときの確認](#旧版を撤回したときの確認)を参照してください。
- **承認保存・読戻し失敗（終了7）、保存中・未確定の照会（終了2）**　PR ごとの `.pending` が残る間、履歴を採用しません。同時保存の終了を待ちます。異常終了・形式不正・重複が疑われる場合は履歴一式を保全し、確定済みの控えと撤回日時まで照合します。`.pending` だけの削除や JSON の手修正、履歴を外して初回扱いにする操作は避けます。状態が分からなければ保留を続けます。
- **本人・権限不明**　通常のアカウントと `Get-Acl` で確認します。本人所有で、本人・SYSTEM・ローカル管理者以外に書込みを許さない領域を使います。リンク・ジャンクション・ハードリンクや一括の権限緩和は避けます。同一ユーザーの任意コードを隔離する仕組みはありません。

### base 側が比較不能のとき

前回承認の base から今回の base への変更を確認します。**現在の PR 全差分が確定していても、base 側の完全性が分からない間は新規発行を保留します。** 撤回後も比較元は同じです。承認履歴は移動・削除しません。

| base 側の状況 | 次の操作 |
| --- | --- |
| 祖先関係があり、299件以下で応答の照合に成功 | base 側と現在の全差分を確認して `-ReviewAndRun` で再承認できます |
| 一時通信断、HTTP エラー、応答不備 | 通信・読取権限・利用制限を確認し、復旧後に `-PlanOnly` で再取得します。比較確定後に再承認します |
| 300件到達 | GitHub の比較 API が一覧を打ち切った可能性があります。固定 URL の新旧 base SHA を控え、両版を含む信頼済みの Git 履歴で全ファイルの差分を調べます |
| 祖先関係なし | 固定 URL と両方の base SHA から、マージ先の変更や履歴書換えを確認します。共通祖先からの差分だけでは旧版からの変化を確定できません |

後ろの2ケースは同条件での再試行・撤回では解消しません。手動の調査結果を入力して保留を解除する機能はありません。比較可能な版に変わったら `-PlanOnly` で確認します。変わらない間は AT1b での発行を保留し、手動レビューの結果を別途残します。PR 全差分自体の未確定（3000件超など）も発行不可です。

継続的な比較不能に対する将来案として、旧・新 base の SHA を固定し、別の検証方法で全差分の完全性を確認した証跡と、本人の再レビューを記録する方法が考えられます。AT1b では未実装です。

### Python の保存先を照合する

`-SetupPython` は Python から見た保存先を表示し、入口からも保存値を読み戻します。`Launcher verified` を確認後、別の端末で `-ShowPython` の `Launcher file` と「Python から見た保存先」を照合します。終了7なら「設定保存失敗」と「Python は保存したが入口で同じ値を読み戻せない」のどちらかを確認します。新しい端末で終了3になる場合も、再設定の前に次を確認します。

```powershell
$setting = Join-Path $env:LOCALAPPDATA 'ShogiAT\python.txt'
$setting
Test-Path Env:SHOGI_AT_PYTHON
if (Test-Path -LiteralPath $setting -PathType Leaf) {
    Get-Content -LiteralPath $setting -Encoding UTF8
}
```

入口から保存値を読めず Python が起動しない場合は、選んだ **venv の python.exe** を一時指定して、同じ端末で両方の場所だけを調べられます。確認後は元の明示指定に戻ります。

```powershell
$original = $env:SHOGI_AT_PYTHON
try {
    $env:SHOGI_AT_PYTHON = Read-Host '信頼済み venv の python.exe の絶対パス（引用符なし）'
    .\scripts\acceptance.cmd -ShowPython
} finally {
    $env:SHOGI_AT_PYTHON = $original
}
```

両端末の `LOCALAPPDATA`、入口と Python の保存先、ファイルの内容を照合します。明示指定が残っていれば優先されます。[Microsoft Store 版の書込み転送](https://docs.python.org/3.12/using/windows.html#redirection-of-local-data-registry-and-temporary-paths)で、Python 側だけがパッケージ固有の `LocalCache` を見ている可能性もあります。パスが違う場合は設定・履歴を手でコピーせず、両入口と同じ領域を読める信頼済みの Python で確認します。`Source: SHOGI_AT_PYTHON` での起動は、保存値を再利用できた証拠にはなりません。

## Windows 11 受入手順

一般権限の **Windows PowerShell 5.1** を使います。受入用の2つのウィンドウだけで `LOCALAPPDATA` を同じ試験用フォルダーに向け、普段の設定・履歴と分けます。永続設定の変更や実 PR への承認は不要です。個人パスやアカウント名を共有しないでください。

| #95 の実機確認 | 判定の目安 |
| --- | --- |
| 1つ目の端末で手順1・2を実行。既存プロジェクトのルートを入力し `backend\.venv` を選択 | 未設定で終了3、保存で終了0。`Launcher verified` を確認して閉じる |
| 新しい端末で手順3の最初のブロックを実行 | `.cmd` で `Source: python.txt`、選んだ venv、終了0。許可済みの `.ps1` も同じ結果 |
| 手順4で専用テストと練習を各1回実施 | 必須項目の失敗なし。本人・権限を確認。練習は `y → 入力不要 → r → 失効照会 → y`。対象アプリの試験開始なし |

[計画の完了条件](pr-acceptance-automation-plan.md#at1b-の完了条件と分割判断)に沿って判定します。設定の再利用だけが失敗した場合は、[保存先の診断](#python-の保存先を照合する)と手順3の代替確認へ進みます。起動した実体、本人、履歴の場所や権限を確認できない場合は保留します。手順5は通信の確認、手順6は普段使いへの反映で、いずれも任意です。

### 1. 新しいフォルダーで #95 を確認する

Git for Windows で [#95 の現在の head](https://github.com/fujihara-masaki/shogi-learning-202606/pull/95/commits) を別フォルダーに取得し、GitHub の参照と照合します。取得した SHA と `$tool` の場所を控えます。PR 本文に古い SHA が残っていても、取得版と GitHub の head が一致していれば、その版の内容を確認して進めます。

```powershell
. {
    $tool = Join-Path $env:LOCALAPPDATA ("AT1b 確認 " + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tool -ErrorAction Stop | Out-Null
    $repo = 'https://github.com/fujihara-masaki/shogi-learning-202606.git'
    $ref = 'refs/pull/95/head'
    git -C $tool init -q
    if ($LASTEXITCODE -ne 0) { throw '確認用リポジトリの作成失敗' }
    git -C $tool fetch --depth=1 --no-tags $repo $ref
    if ($LASTEXITCODE -ne 0) { throw '取得失敗' }
    $revision = git -C $tool rev-parse --verify FETCH_HEAD
    if ($LASTEXITCODE -ne 0) { throw '取得した SHA を確認できません' }
    $remote = git ls-remote --exit-code $repo $ref
    if ($LASTEXITCODE -ne 0 -or ($remote -split '\s+')[0] -ne $revision) { throw 'GitHub の head と照合できません' }
    git -C $tool checkout $revision -- scripts tests/acceptance docs/pr-acceptance.md
    if ($LASTEXITCODE -ne 0) { throw '確認用ファイルの取得失敗' }
    Set-Location -LiteralPath $tool -ErrorAction Stop
    $revision
    $tool
}
```

照合に失敗したら、取得中の更新や通信状態を確認するまで実行を保留します。確認後の変更が文書や PR 本文だけで、コード・テスト・利用条件が同じなら、確認済み SHA とその後の差分を残します。同じ実機確認を繰り返す必要はありません。

### 2. 普段の設定を使わずに初期設定する

取り出した内容を確認してから、次のブロックをまとめて実行します。試験用領域を新規作成し、保存値・明示指定なしで開始します。

```powershell
& {
    $data = New-Item -ItemType Directory -Path (Join-Path $tool '受入 データ') -ErrorAction Stop
    $env:LOCALAPPDATA = $data.FullName
    Remove-Item Env:SHOGI_AT_PYTHON -ErrorAction SilentlyContinue
    .\scripts\acceptance.cmd -ShowPython
    if ($LASTEXITCODE -ne 3) { throw '未設定の状態を確認してください' }
    .\scripts\acceptance.cmd -SetupPython
    $LASTEXITCODE
}
```

- 信頼済みの既存プロジェクトの**ルート**を引用符なしで入力します。日本語と空白を含むパスも使えます。`backend\.venv\Scripts\python.exe` の番号を選び、絶対パスとバージョン（#94 の実測は Python 3.12.10、必要条件は 3.12 以上）を確認して `y` で保存します。実際の venv に変更は加えません。
- Python 側の保存先と `Launcher verified` の場所が一致し、終了0であることを確認します。保存先を記録してウィンドウを閉じます。失敗したら[保存先の照合](#python-の保存先を照合する)で原因を確認し、手順3の代替確認が可能か判定します。

### 3. 新しい端末で両入口の再利用を確認する

スタートメニューから新しい Windows PowerShell 5.1 を開きます。次のブロックをまとめて実行し、手順1で表示した確認用フォルダーの絶対パスを入力します。`.ps1` が制限されている場合は該当行を省き、未実施と記録します。ポリシーの変更は不要です。

```powershell
. {
    Set-Location -LiteralPath (Read-Host 'AT1b 確認フォルダーの絶対パス') -ErrorAction Stop
    $here = (Get-Location).Path
    $env:LOCALAPPDATA = (Get-Item -LiteralPath '.\受入 データ' -ErrorAction Stop).FullName
    Remove-Item Env:SHOGI_AT_PYTHON -ErrorAction SilentlyContinue
    $before = Get-ChildItem Env: | Sort-Object Name
    .\scripts\acceptance.cmd -ShowPython
    $LASTEXITCODE
    .\scripts\acceptance.ps1 -ShowPython
    $LASTEXITCODE
}
```

確認した各入口で `Source: python.txt`、選んだ **venv の絶対パス**、手順2と同じバージョン、終了0を確認します。`Launcher file` と「Python から見た保存先」がともに手順2の試験用フォルダー内にあることも確認します。`WindowsApps` や別の実体が出た場合は先に[保存先を照合](#python-の保存先を照合する)します。#94 の明示指定での合格とは別に記録します。

**同じ venv を確認できたら[手順4](#4-専用テストと対話練習)へ進みます。** 設定の再利用だけが失敗した場合は[代替確認](#設定の再利用だけが失敗した場合)へ進みます。

**任意の追加確認**　不正な明示指定と再設定の取消は専用テストで確認します。以下は手動で再現するときだけ使います。

```powershell
& {
    if ($env:LOCALAPPDATA -ne (Join-Path $here '受入 データ')) { throw '試験用の保存先を確認してください' }
    $env:SHOGI_AT_PYTHON = Join-Path $here 'WindowsApps\python.exe'
    .\scripts\acceptance.cmd -ShowPython
    $LASTEXITCODE
    Remove-Item Env:SHOGI_AT_PYTHON
    .\scripts\acceptance.cmd -SetupPython
    $LASTEXITCODE
    .\scripts\acceptance.cmd -ShowPython
    $LASTEXITCODE
}
```

再設定の最初の質問は Enter で取り消します。期待する終了順は **3 / 2 / 0**。最後に同じ保存値が使われます。

#### 設定の再利用だけが失敗した場合

試験用の新しい端末で手順3の最初のブロックを実施し、`$here` と試験用の `LOCALAPPDATA` が設定された状態で使います。保存先の相違が Python 設定以外にも及ぶ、権限不足の原因が不明、別の Python が起動した場合はここで止めます。

```powershell
& {
    if ($env:LOCALAPPDATA -ne (Join-Path $here '受入 データ')) { throw '試験用の保存先を確認してください' }
    $env:SHOGI_AT_PYTHON = Read-Host '信頼済み venv の python.exe の絶対パス（引用符なし）'
    .\scripts\acceptance.cmd -ShowPython
    if ($LASTEXITCODE -ne 0) { throw '管理用 Python を確認できません' }
}
```

`Source: SHOGI_AT_PYTHON` と選んだ venv を確認します。許可済みなら `.ps1` も確認します。手順4では設定ファイルを読む最初のブロックを省き、`$python = $env:SHOGI_AT_PYTHON` を使います。実際に使った Python と手順4での本人・履歴の保護を確認できた場合だけ「明示指定で確認、設定の再利用は未達」と記録し、補足 PR で対応します。明示指定はこの端末に限ります。

### 4. 専用テストと対話練習

通常は下の最初のブロックで実行ファイルを取得します。代替確認では上記の明示指定を使います。表示済みの実体と `$python` が一致することを確認して全件を実行します。`.ps1` が実行ポリシーで使えない場合だけ、テストコマンドの末尾に `-k test_windows_cmd` を付けます。現行版では5件に絞る操作です。全件合格とせず、同じ版の OS 非依存の専用テスト結果と合わせて判定し、両入口の一致は未確認と記録します。

```powershell
$setting = Join-Path $env:LOCALAPPDATA 'ShogiAT\python.txt'
$python = (Get-Content -LiteralPath $setting -Encoding UTF8 -Raw -ErrorAction Stop).TrimEnd()
$python
```

```powershell
& $python -I -S -B -m unittest discover -s tests/acceptance -v
$LASTEXITCODE
& $python -I -S -B .\tests\acceptance\review_demo.py
$LASTEXITCODE
```

- 全件の成功を目指し、失敗・スキップは原因と影響を記録します。必須の未確認や失敗があれば保留します。テストの件数自体は合否条件にしません。#92 の旧版初回 → 同一版 → 修正版初回 → 同一版の新規発行は **1 → 0 → 1 → 0**、全差分は各10件、更新分は2件です。専用テストは照会中の別プロセスでの撤回、保存中の競合、base 側の299件・300件・祖先関係なし・一時通信断、結果だけの保存失敗を再現します。
- Windows 専用テストでは、子プロセスだけで標準の候補をなくし、PATH 上の Python は WindowsApps の模擬エイリアスだけにします。日本語と空白を含む一時プロジェクトのルートを入力し、`backend\.venv` を選びます。別プロセスで保存値を使い、固定応答で両入口の4モードの判定を照合します。基盤の WindowsApps と Store の転送は模擬です。実際の保存先は手順2・3で確認します。
- 練習はネット接続なしで #92 の固定応答、一時領域、通常版が拒否する `fixture-review-v1` を使います。全10件と範囲を確認して `y` → 同じ ID で再利用（入力不要）→ `r` で撤回 → 失効照会 → `y` で新 ID を発行します。「練習完了」、履歴2件、終了0、全段階で試験開始なし・受入未判定を確認します。
- `test_windows_cmd_real_identity_and_file_acl` と練習で本人・権限を確認します。下の ACL 一覧は、追加で所有者や書込み権限を確認する場合に使います。練習冒頭の一時フォルダーを入力し、2件とも本人・所有者・練習形式が `True` で、本人・SYSTEM・管理者以外に書込みを許していないことを確認します。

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

### 5. マージ済み #93 を照会する（任意）

```powershell
.\scripts\acceptance.cmd -PR 93 -PlanOnly
$LASTEXITCODE
.\scripts\acceptance.cmd -PR 93 -ReviewAndRun
$LASTEXITCODE
.\scripts\acceptance.cmd -PR 0
$LASTEXITCODE
Compare-Object $before (Get-ChildItem Env: | Sort-Object Name) -Property Name,Value | Select-Object Name
(Get-Location).Path -eq $here
```

入口間の差を調べるときだけ、許可された `.ps1` でも実施します。通常の手順では **0 / 2 / 2**、環境変数差分なし、作業位置 `True` が期待値です。#93 はマージ済み、head `b5fe9c8`、全差分2件、承認照合対象外です。有効な番号の照会では毎回別の照会 ID で試験用の `runs` に Markdown と JSON が残り、承認の入力や発行はありません。明示指定で代替確認した場合、環境変数差分には自分で設定した `SHOGI_AT_PYTHON` が含まれます。通信障害による未実施と、閉鎖済み PR を誤承認する不具合は区別します。

### 6. 試験を終える・普段使いに反映する

確認用のウィンドウを閉じると試験用の環境変数は消えます。試験用フォルダーは証拠の確認まで保持します。通常の設定・履歴の復元は不要です。

**普段使いへの反映は任意です。** 明示指定だけで確認した場合は、設定の再利用を確認できるまで反映を見送ります。採用する場合だけ、新しい端末で確認済みの管理ツールを配置し、通常の `LOCALAPPDATA` で `-SetupPython` と別端末の `-ShowPython` を行います。試験用の設定・履歴はコピーしません。

## AT2a への引継ぎ

#94 は Windows 11・PowerShell 5.1・RemoteSigned・Python 3.12.10 で本人が専用27件と #93 の照会を確認済みです。AT1b の実機受入は別に記録します。次は計画第4・5節に沿って取得直前の再照合、独立コピー、取得後の HEAD・tree・base と差分の照合、所有者・作業領域の保護を検証します。番号だけの自動実行と承認直後の試験開始は AT2d の予定です。
