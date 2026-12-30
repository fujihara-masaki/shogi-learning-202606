# PR の照会・一括承認・撤回と独立コピーの準備

[受入試験自動化計画](pr-acceptance-automation-plan.md)の AT2a です。**承認版を展開するのは `-PrepareOnly` を指定したときだけです。** 番号だけなら照会、`-ReviewAndRun` は承認の保存・再利用までです。いずれも対象アプリの試験は未実施、受入は未判定です。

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

# 開発確認用。初回に領域を設定し、有効な承認のある版を準備
.\scripts\acceptance.cmd -SetupFolders
.\scripts\acceptance.cmd -PR 123 -PrepareOnly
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

### 照会・承認操作の結果と履歴

端末と `%LOCALAPPDATA%\ShogiAT\runs\<照会ID>\result.md`、`result.json` に、照会の成否、操作・承認状態、レビュー ID、理由、次の操作を記録します。`query_ok` は照会の成否、`decision` は今回の操作です。追加比較だけが不能なら照会は保留のままでも、全差分確認による発行は成功し得ます。未確定の全差分は `null`、確定した0件は `[]` です。全モードで `execution_allowed=false`、`automatic_tests=false`、受入未判定です。

| 終了 | 意味と次の操作 |
| --- | --- |
| 0 | 照会完了（未承認を含む）、発行・再利用・撤回成功、設定・実体確認成功、または独立コピー・初期検査完了。閉鎖・マージ済みの照会では履歴を読みません |
| 2 | 入力不正・未実装、取得・比較・承認の保留、非対話、無回答・取消。表示された原因を確認します。閉鎖・マージ済みへの承認操作も 2 です |
| 3 | 準備失敗（領域・容量・Git・初期状態を確認）、または Python の不足・不正・起動失敗。Python に問題があるときだけ明示指定と `-SetupPython` を確認します |
| 5 | Ctrl+C などの中断。再操作前に `-PlanOnly` で状態を確認します |
| 6 | 停止未完了。整理や再実行を止め、台帳と現在の状態を照合します |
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

## 承認版の準備と初期検査

### 初回の領域設定

普段使いに移すときだけ `.\scripts\acceptance.cmd -SetupFolders` を実行します。検証先は `%LOCALAPPDATA%\ShogiAT\work`、証拠は `runs` に固定しています。表示された場所を確認し、通常用と既存受入用の**既存フォルダー**を、ドライブ名からの絶対パスで順に入力します。両方とも引用符は不要です。`y` で保存、Enter だけで取消。再設定も同じ操作で、現在の設定を表示します。

- 本人のローカル NTFS を使います。2か所は互いに独立し、管理ツールや `ShogiAT` とも重ならない場所にします。指定はフォルダーまでです。保護対象の DB を開きません。
- `folders.json` に場所と実体の識別情報を保存します。移動・作り直し後は登録し直します。別名、包含、ジャンクション、外部リンク、所有者・権限不明では止まります。実行中にフォルダーを差し替えないでください。同じアカウントで動く任意のプログラムを隔離する機能はありません。
- Git for Windows の信頼済み `git.exe` を PATH 上に置きます。管理ツールと管理用 Python は検証コピーの外に置きます。PR 側の同名ツール・設定を起動しません。

### 準備するとき

`.\scripts\acceptance.cmd -PR 123 -PrepareOnly` は承認の発行・撤回をしません。本人、履歴、最新の有効なレビュー ID、版、全変更、提示範囲と `prepare` 許可を照合します。準備前に未承認なら終了2で、コピーは作りません。番号と差分を `-PlanOnly` で確認し、実際に許可する場合だけ `-ReviewAndRun` を使います。個別要件の確認待ちや W 未判定だけでは準備を止めません。

1. 同じユーザーが同時に準備できるのは1件です。UTC 時刻と乱数から実行 ID を発行し、`runs\<実行ID>\ledger.json` を先に保存します。
2. `work\<実行ID>\repo` に固定 HTTPS からチェックアウトなしで独立 clone します。実際の base ブランチと `refs/pull/<番号>/head` を取得し、両先端、tree、共通祖先からの差分（改名元・削除を含む）を照合します。GitHub の既定ブランチは別に記録します。
3. 取得後にも API と履歴を再確認し、承認コミットを detached HEAD で展開します。HEAD・tree・index、追跡差分、未追跡・無視ファイル、既存環境、設定、DB、リンクを検査します。追跡済みの `.env.example` と `backend/tests/fixtures/yaneuraou_book_sample.db` は見本です。版の更新・撤回・比較不能・通信断では停止し、別版へ切り替えません。
4. 成功確定前に再照合します。依存の導入、アプリ起動、共通試験、W との接続は行いません。同じ条件なら追加承認0回で、新しい ID に再準備できます。

**暫定の上限と容量**　#95 マージ時の追跡ファイルは約4.35 MB です。履歴・作業用ファイルと証拠に余裕を持たせて取得前に128 MiB、展開前には取得したファイル合計の2倍と予備16 MiB、展開後に16 MiB の空きを求めます。Git は小さい履歴の転送・再試行を見込んで clone と fetch が各180秒、ローカル処理は各30秒、停止確認は5秒です。GitHub API は既存の1要求20秒の設定を使います。台帳の `local`、`stages`、`children` で容量・所要・停止を確認し、Windows 実測を基に [Git の定数](../scripts/acceptance/copy_check.py)と[停止期限](../scripts/acceptance/children.py)を調整します。依存用の容量は含みません。

### 結果と手動整理

`runs\<実行ID>` の `result.md` と端末で、理由・次の操作・停止状態を確認します。`result.json` と最終 `ledger.json` が一致し、**記録 確定、終了0、独立コピー・初期検査完了**のときだけ準備完了です。対象アプリの試験は未実施・受入未判定です。実行 ID、`review_id`、承認版 `expected`、実測版 `local`、API の再照合 `observations`、実体・所有確認 `objects` を照合できます。ファイルの欠落や不一致、未確定は成功に数えません。

- 失敗時は最初の理由を確認します。終了6、7、最初の原因の順で優先します。Ctrl+C や時間切れでは今回の子だけを停止します。`.preparing` が残った場合は前回の停止を確認できるまで再実行しません。ログの PID やポート番号だけで停止せず、別の待受には触れません。
- **コピー・証拠の自動削除はありません。** 作業を戻すには準備を止め、照会と従来の手動準備に戻ります。失敗・中断時もまず証拠を保全し、他の作業やプロセスが使っていないことを確認します。停止が不明なら保留します。異常終了後の `.preparing` は前回の終了を確認してから別名で保管します。
- 整理する場合は本人が台帳の実行 ID、`work` 直下の該当1件、所有者、実体、リンクや予期しない変更がないことを再確認し、不要になったそのコピーだけを手で整理します。`runs`、`reviews`、設定、管理用 venv、通常用・既存受入用、他の実行は残します。生の証拠はローカル限定です。共有内容は SHA、終了コード、件数、判定、個人情報を除いた理由に絞ります。

## Windows 11 受入手順

一般権限の **Windows PowerShell 5.1** と Git for Windows を使います。必須確認は次の3段階です。実 PR への承認、普段の保護先の登録、異常系の手動再現、ポリシー変更は不要です。エラーや期待値の不一致があればそこで止めます。

### 1. Draft PR の head を新しい場所で照合する

次のブロックをまとめて実行し、AT2a の PR 番号を入力します。表示された40桁が PR 本文の最終 head と一致し、管理側の差分を確認できたら進みます。

```powershell
. {
    $number = Read-Host 'AT2a の PR 番号（数字のみ）'
    if ($number -notmatch '^[1-9][0-9]*$') { throw 'PR 番号を確認してください' }
    $repo = 'https://github.com/fujihara-masaki/shogi-learning-202606.git'
    $ref = "refs/pull/$number/head"
    $tool = Join-Path $env:LOCALAPPDATA ("AT2a 確認 " + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tool -ErrorAction Stop | Out-Null
    git -C $tool init -q --template=
    if ($LASTEXITCODE) { throw '確認用 Git の作成失敗' }
    git -C $tool fetch --depth=1 --no-tags --no-recurse-submodules $repo $ref
    if ($LASTEXITCODE) { throw '取得失敗' }
    $revision = git -C $tool rev-parse --verify FETCH_HEAD
    if ($LASTEXITCODE -or $revision -notmatch '^[0-9a-f]{40}$') { throw 'SHA 不明' }
    $remote = git ls-remote --exit-code $repo $ref
    if ($LASTEXITCODE -or ($remote -split '\s+')[0] -ne $revision) { throw 'head 不一致' }
    git -C $tool checkout $revision -- scripts tests/acceptance docs/pr-acceptance.md
    if ($LASTEXITCODE) { throw '確認用ファイルの展開失敗' }
    Set-Location -LiteralPath $tool -ErrorAction Stop
    $revision
}
```

### 2. 普段の保存済み Python を確認する

**待受の再確認で、試験用領域の設定を確認済みの場合**は、同じ既存 venv を次のように指定して手順3へ進みます。通常の保存先への再設定や ACL の変更は不要です。

```powershell
$project = Read-Host '前回と同じ信頼済みプロジェクトのルート（絶対パス、引用符なし）'
$python = (Get-Item -LiteralPath (Join-Path $project 'backend\.venv\Scripts\python.exe') -ErrorAction Stop).FullName
$python
```

#95 の試験用設定は普段の保存先にない場合があります。次のブロックは保存値を優先して調べ、**ファイルがない場合だけ** `-SetupPython` を呼びます。求められたら信頼済みの既存プロジェクトのルートを入力し、`backend\.venv` などの候補番号を選び、実体を確認して `y`。`Launcher verified` を確認します。

```powershell
. {
    $setting = Join-Path $env:LOCALAPPDATA 'ShogiAT\python.txt'
    $override = $env:SHOGI_AT_PYTHON
    try {
        Remove-Item Env:SHOGI_AT_PYTHON -ErrorAction SilentlyContinue
        if (-not (Test-Path -LiteralPath $setting -PathType Leaf)) {
            .\scripts\acceptance.cmd -SetupPython
            if ($LASTEXITCODE) { throw 'Python 設定未完了' }
        }
        .\scripts\acceptance.cmd -ShowPython
        if ($LASTEXITCODE) { throw '保存済み Python を確認できません' }
        $python = (Get-Content -LiteralPath $setting -Raw -Encoding UTF8 -ErrorAction Stop).TrimEnd()
        $python
    } finally {
        $env:SHOGI_AT_PYTHON = $override
    }
}
```

`Source: python.txt`、選択した Python 3.12 以上と `$python` の一致を確認します。異なる実体・場所が出たら[保存先の照合](#python-の保存先を照合する)で確認します。

### 3. 専用テストと隔離練習を一巡する

```powershell
& {
    $before = Get-ChildItem Env: | Sort-Object Name
    $here = (Get-Location).Path
    & $python -I -S -B -m unittest discover -s tests/acceptance -v
    if ($LASTEXITCODE) { throw '専用テスト失敗' }
    & $python -I -S -B .\tests\acceptance\prepare_demo.py
    if ($LASTEXITCODE) { throw '練習未完了' }
    if (Compare-Object $before (Get-ChildItem Env: | Sort-Object Name) -Property Name,Value) { throw '環境変数に差分あり' }
    if ((Get-Location).Path -ne $here) { throw '現在位置が変化' }
    '環境・現在位置不変'
    $LASTEXITCODE
}
```

- 専用テストは `OK`、必須の失敗・スキップなし。許可済みの `.ps1` と `.cmd` の一致、本人・NTFS 権限、ジャンクション、時間切れと中断もここで確認します。実行ポリシーで制限があれば変更せず、未確認として止めます。
- 練習は固定応答、通常入口で使えない練習履歴、使い捨ての Git とダミー DB だけを使います。**異なる実行 ID が2件、同じレビュー ID、追加承認0回、両方で「独立コピー・初期検査完了」「対象アプリの試験未実施・受入未判定」**を確認します。
- `待受再占有を検出` で PID が変わり、`元の待受 in_job=True`、`新所有者 in_job=False`、`練習完了`、`新所有者保護・保護対象不変`、`環境・現在位置不変`、終了0なら一巡完了です。再現不能・証拠不足は判定不能です。

Windows では既存 venv で試験を管理し、元の待受役は専用 Job に登録した Windows PowerShell 自身が担当します。待受の PID と作成時刻を登録した子と照合します。新所有者は別に起動し、元の Job を閉じた後も同じプロセスが待ち受けていることを確認します。表示された練習先の `ShogiAT\runs` にある2回目の `listeners.json` に、所有者の推移と通常役・既存受入役の保護結果を記録します。

## AT2b への引継ぎ

#95 は Windows 11 実機で受入済みです。AT2b は新規コピーの実体、版、許可、初期状態を再照合し、専用 venv・依存・対応 Chromium の準備と解決差の記録を扱います。番号だけでの実行、承認後の試験開始、実アプリと Playwright の待受再占有時の誤送信防止は AT2d に残ります。
