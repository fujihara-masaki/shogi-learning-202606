# PR の照会・一括承認・撤回と独立コピー・依存の準備・共通4工程

[受入試験自動化計画](pr-acceptance-automation-plan.md)の AT2c です。開発確認用の **`-RunCommon4` でのみ、承認版を新規準備して pytest → Vitest → lint → build を実行**します。**`-PrepareOnly` は独立コピーと初期検査まで、`-PrepareDependencies` は新規コピーを作って依存の準備まで**進みます。 番号だけなら照会、`-ReviewAndRun` は承認の保存・再利用までです。4工程の成功後も共通5工程は未完了、受入は未判定です。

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
.\scripts\acceptance.cmd -PR 123 -PrepareDependencies
.\scripts\acceptance.cmd -PR 123 -RunCommon4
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

端末と `%LOCALAPPDATA%\ShogiAT\runs\<照会ID>\result.md`、`result.json` に、照会の成否、操作・承認状態、レビュー ID、理由、次の操作を記録します。`query_ok` は照会の成否、`decision` は今回の操作です。追加比較だけが不能なら照会は保留のままでも、全差分確認による発行は成功し得ます。未確定の全差分は `null`、確定した0件は `[]` です。照会・承認・撤回と準備だけの操作では `execution_allowed=false`、`automatic_tests=false`、受入未判定です。

| 終了 | 意味と次の操作 |
| --- | --- |
| 0 | 照会完了（未承認を含む）、発行・再利用・撤回成功、設定・実体確認成功、または指定した範囲の準備・試験完了。閉鎖・マージ済みの照会では履歴を読みません |
| 2 | 入力不正・未実装、取得・比較・承認の保留、非対話、無回答・取消。表示された原因を確認します。閉鎖・マージ済みへの承認操作も 2 です |
| 3 | 準備失敗（領域・容量・Git・初期状態を確認）、または Python の不足・不正・起動失敗。Python に問題があるときだけ明示指定と `-SetupPython` を確認します |
| 4 | 共通4工程の試験失敗または試験の時間切れ。初因とログを確認します |
| 5 | Ctrl+C などの中断。再操作前に `-PlanOnly` で状態を確認します |
| 6 | 停止未完了。整理や再実行を止め、台帳と現在の状態を照合します |
| 7 | 管理領域・保存・読戻し・結果記録の不備。保存先、権限、空き容量を確認します。結果だけの保存失敗時は最終行の確定状態・レビュー ID を確認します |
| 8 | 必須自動項目未完了。0件・スキップ・集計・証拠を確認します |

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

### 依存を準備するとき

`-PR 123 -PrepareDependencies` は毎回、新しい実行 ID で上記の初期検査から始めます。`-PrepareOnly` のコピーは流用しません。管理用 Python は従来の信頼済み venv を直接指定できます。Node と npm は PATH 上の同じ信頼済みの場所に置きます。Node は 20.19 以上の20系、22.13 以上の22系、24以上、npm は9以上です。初回の実機確認には Node 24 系を推奨します。

**許可の境界**　`isolated-1` は独立 clone、PyPI、npm registry、Playwright 配布元と導入処理を含みます。AT2b と AT2c ではそのうち [管理側で照合する3ファイル](../scripts/acceptance/resolution.py) が #96 マージ時の SHA-256 と一致する場合だけ続行します。要件や lock が変わる PR は一度保留します。変更内容を管理側でもレビューし、取得元・処理・許可範囲を広げる場合は準備条件を改版して再承認します。信頼できない PR は承認しないでください。Job は同じアカウントで実行する任意コードの隔離機能を持ちません。

1. 準備中も本人、レビュー ID、`prepare`、版、PR 全差分、保護先、コピーの実体・内容を再照合します。TEMP、ホーム、npm キャッシュ、ブラウザ保存先を実行別に分けます。親の DB 設定、認証情報、Python・Node・Playwright の上書き値を渡しません。pip 設定とキャッシュは無効、npm の利用者・全体設定は専用の空ファイルです。コピー内の `.npmrc`、`pip.ini`、`npm-shrinkwrap.json` などは拒否します。
2. 既存 venv を管理用に使い、隔離前に確定した基盤 Python からコピー内の `backend\.venv` を新規作成します。専用 venv の起動時には、[実行ファイルと設定の同一性](#実-python-の起動診断)を確認します。Windows では起動時の Job に加え、**実際の Python ごとに管理側が別の専用 Job を作ります**。管理側の小さなプログラムが site 初期化前に自分自身を登録し、管理側は PID、作成時刻と `IsProcessInJob` を照合します。各実体の起動を台帳に記録し、実行許可（`.go`）を渡す直前にも保護対象・本人・承認履歴を確認します。撤回や変更を検出した場合は許可せず、今回起動したプロセスを停止します。ランチャーの Job を継承しなかった場合も実体用の Job 所属が必須です。対象 venv の絶対パスで実 Python → 子 → 孫の順に動かし、孫のループバック待受の所有者と全実体の終了も確認します。失敗時は対象依存を入れません。
3. 実 Python の子孫試験が終わったら、同梱 pip の導入前に head・tree・base、PR 全差分、承認、保護先とコピーを再照合します。試験中の head または base の更新を検知すると、停止確認後に「同梱 pip」で保留（終了2）となり、pip は未導入、後続工程は未実施です。停止未確認時は終了6が優先されます。照合に成功した場合だけ同梱 wheel から専用 venv に pip を導入します。PyPI で `backend/requirements.txt` の下限以上、推移依存を含む通常の数値版の wheel に絞って事前解決します。取得元と SHA-256 を確認した一覧を使い、再解決をせずに導入します。導入報告・実体・`pip check` を照合します。
4. コピーの `frontend` で `npm.cmd ci --ignore-scripts --no-audit --no-fund` を実行します。lock、対象 OS・CPU、導入一覧と各パッケージを照合します。ローカルの Playwright 1.61.0 の CLI で `install chromium` を実行します。暗黙の CLI 取得・既設ブラウザへの切替はありません。ブラウザ定義、revision 1228 の Chromium 本体と Headless Shell の完了印・実行形式・版（両方 149.0.7827.55）を導入直後と最終照合で確認します。Windows の本体はファイルの版情報、Headless Shell は専用 Job での `--version` の出力・終了コード・停止を確認します。版表示は起動経路の検査です。配布物全体の完全性や描画動作は保証しません。アプリも E2E も起動しません。
5. 最後に承認・版・追跡差分と生成先を再検査します。準備開始時の空きは依存用に暫定 **3 GiB 以上**、依存の通信は各600秒、その他の依存コマンドは原則90秒、停止確認は5秒単位です。通常操作では複数回の GitHub API 再照会もあるため、利用制限時には時間を置きます。

**記録の読み方**　`dependencies` 内の `inputs`、`policy`、`wheels`、`planned`、`actual` と `comparison` を確認します。同じ対象版・条件で停止と記録を確定した直前の成功が比較元です。

- `planned_status` と `planned_changes` は導入予定と前回実体との差です。「導入予定一致」でも、取得失敗・中断・最終照合失敗・保存失敗では「実体比較未確定」です。
- `status` と `changes` は実体を再照合した準備成功時に確定します。初回は「比較元なし」、同じ解決結果は「同一環境」。許可内の版の変化は「同一ソース・環境差あり」と旧版 → 新版を表示し、追加承認0回、過去の結果と合算しません。Headless Shell の版が未記録の旧形式は「前回未確認」と表示します。
- 停止状態と記録の所属が確認できた AT2a・別 PR は、結果保存に失敗していても比較から外します。同じ PR の別版は台帳と結果、最初の有効な承認時の版を照合します。停止不明、対象を特定できない履歴、比較対象の破損・未確定、同じ版の配布物の入替えは保留します。
- 保留時は表示された実行 ID の `runs` 配下の台帳・結果を保全します。停止確認後、同じ ID の確定済みの控えと照合し、破損した記録は控えから一式復旧します。停止や復旧元を確認できなければ再実行せず管理側に相談します。初回扱いにするための削除や書換えは行いません。

**GitHub API の利用制限**　変更11件（1ページ）、版不変、同一条件で承認済みの固定応答で、依存準備は49要求、4工程は50要求です。AT2c だけが実行内で同じ完全 head SHA の tree を再利用します。1版で tree 1回、PR 前後2回と全変更1ページを16組、確定前の PR 1回です。本人、承認履歴、PR 状態と両先端、全変更は毎回照合します。ページ増加・版変更・失敗後の照合で要求が増えます。制限時は保留し、解除後に再照会します。失敗後に取得できなければ初因を残し最新性を判定不能とします。

### 開発確認用の共通4工程

`-PR 123 -RunCommon4` を明示した場合だけ、独立コピー、依存準備、実体照合、下表、停止・最終照合・保存までを同じ新規実行 ID で行います。旧コピー、依存、DB、前回の部分合格は引き継ぎません。管理ツール・承認記録・実行定義はコピーの外にあります。既存の5工程のうち4工程を使うため、許可範囲と条件の版は同じです。事前に本人と有効なレビュー ID、`prepare` と `common`、4試験 ID、準備条件・定義・対応表を確認します。未承認・撤回・許可不足は準備前に終了2です。未登録要件や W の確認待ちだけでは止めません。

| 順・作業先 | 実行内容と確認する証拠 |
| --- | --- |
| 1 backend | 専用 venv の絶対パスで実 Python の Job 登録後、作業先を検索パスの先頭にして `-m pytest` 相当。対象指定なし。CLI テストが呼ぶ Python スクリプトも実体を照合してから許可。JUnit XML の集計と各ケースを照合 |
| 2 frontend | ローカルの `.\node_modules\.bin\vitest.cmd run --reporter=json`。非 watch、全件。JSON の各ケースと集計を照合 |
| 3 frontend | `npm.cmd run lint -- --format json`。固定した `eslint .` の出力、検査ファイル数、エラーを確認 |
| 4 frontend | `npm.cmd run build`。固定した `tsc -b && vite build` の終了、2件のビルド情報、Vite の出力と dist の HTML・参照資材を確認 |

各試験コマンドの上限は暫定600秒。停止確認は5秒単位です。子環境は専用の TEMP・ホーム・キャッシュなどに限定し、両 DB・CORS・Vite・E2E・Python・Node・Playwright の親設定や認証情報を渡しません。pytest は fixture と一時 DB を使います。キャッシュは `work/<ID>/dependencies/pytest-cache` に置き、pytest の任意の `*current` リンクを抑止します。Vitest の `.vite/vitest/…/results.json` と `.vite-temp`、TypeScript の `.tmp/tsconfig.{app,node}.tsbuildinfo` は frontend/node_modules 内、build の出力は frontend/dist 内です。前の生成物の差替え、予定外のファイル・リンク、HEAD、tree、index、追跡・未追跡・無視ファイルを工程ごとに確認します。

Windows では管理側が pytest の起動元と実 Python を別々に記録します。CLI の要求（`.pending`）ごとにランチャー用と実体用の空の Job を作り、台帳に記録してから起動を許可します（`.start`）。CLI ランチャーは [Windows の生成時 Job 指定](https://learn.microsoft.com/windows/win32/api/processthreadsapi/nf-processthreadsapi-updateprocthreadattribute) と一時停止を併用します。引き継ぐハンドルを標準入出力用に絞り、管理側は専用 Job 所属・PID・作成時刻を照合し、承認や保護先を再確認してから再開します。実 Python も role ごとの Job に登録して照合し、再確認後に対象スクリプトの実行を許可します（`.go`）。pytest Job の継承有無も記録します。

[CPython の venv ランチャー](https://github.com/python/cpython/blob/v3.12.10/PC/launcher.c#L782-L818) は実 Python 用に独自の Job を作ります。[Windows の割当条件](https://learn.microsoft.com/windows/win32/api/jobapi2/nf-jobapi2-assignprocesstojobobject)によっては、すでに別の Job にいるプロセスを使用中の他の階層へ追加できません。実体を pytest Job に再割当しません。親 Job の照会と実体用 Job を開く処理は別々に記録します。実体通知前の失敗を含め、保持したハンドルの終了、全 Job の残存0、予定数との一致が必要です。実体・CLI ランチャーの停止要求から最後の通知照合まで共通の5秒を使います。通知ファイルの列挙・照合後にも、同じ期限と丸め前の単調時計を比較します。5秒ちょうどで全確認が完了すれば期限内です。5.0001秒は表示が5.0秒でも期限超過です。ファイル操作が戻るまでに超過した場合も停止未完了にします。

子の `SystemDrive` は `SystemRoot` から設定します。依存と共通試験の専用領域で ProgramData、ALLUSERSPROFILE、LOCALAPPDATA、APPDATA、USERPROFILE を分けます。最初の3か所では、新規の私有領域内だけに空の通常ファイル `Microsoft/Windows` を先に作り、その下への `Caches` ディレクトリ生成を防ぎます。ファイルの同一性とサイズを検査します。OS の機能がこのディレクトリを必要とする場合は失敗する可能性があります。生成済み DB の削除、ACL 変更、無視設定、生成許容は行いません。

通常の管理操作の工程別検査はコピーと専用領域が対象です。通常の ProgramData・LOCALAPPDATA 配下のキャッシュは未測定（`normal_scope=unmeasured`）です。下記の Windows 練習では J は工程別に、B の AT2a・AT2b と C は各練習の前後に別途比較します。

Node 系は観測したプロセスのハンドル、PID、作成時刻、所属、終了と、短命な子孫も含む Job の残存数を確認します。停止要求から親の終了、Job 残存0、観測した全ハンドルの終了通知まで、単調時計で共通の5秒が上限です。各ハンドルの PID と作成時刻を照合します。Job が空になった時点で未通知のハンドルには期限の残りだけを使います。所有や観測が不確か、API 失敗、期限超過なら停止未完了です。再試験も整理も保留します。Job と独立コピーは同一ユーザーで動く任意のコードを隔離するサンドボックスではありません。

### 結果と手動整理

`runs\<実行ID>` の `result.md` と端末で初因、各工程、停止、最新性、次の操作を読みます。`result.json` と最終 `ledger.json` が一致し、読戻し成功・記録確定・終了0が必須です。準備だけの2モードは自動試験なしです。4工程の成功表示は **AT2c 4工程成功／Playwright E2E 未実施／共通5工程未完了／受入未判定** です。サーバー起動、W、手動確認、マージは行いません。

- `first_failure` に工程・理由・判定・元の終了コード、`issues` に二次障害、`stages` に件数・skip・実行時間・子の終了コード・未実施理由、`children` にプロセス証跡を記録します。各工程の `logs/<工程>.stdout`、`.stderr` と `logs/pytest.xml` はローカル限定です。ログの PID・ポート番号だけで終了しません。
- 終了0は要求範囲の正常終了、2は版・承認・取得等の保留、3は準備・起動失敗、4は試験失敗・試験の時間切れ、5は中断、6は停止未完了、7は記録不備、8は0件・必須スキップ・集計不能・証拠不足です。複合時は6 → 7 → 初因の順です。旧版や最新性判定不能の結果を最新合格に使いません。依存実体を照合済みで停止・記録が確定した AT2c は、試験失敗時も同一版の次回の依存比較に使えます。
- 成功時も自動削除しません。`.preparing` が残った場合は実行 ID・所有・停止確認まで再実行と整理を保留します。本人が必要な証拠を保管し、リンク・残存・他の参照がないと確認した今回専用のコピーだけ手で整理します。`runs`、`reviews`、設定、管理用 venv、通常用・既存受入用、他の実行は保持します。
- **個別実行へ戻す場合**は停止・証拠を確認し、[開発ガイド](development.md#開発テストコマンド)に従い、同じ承認版を新規に隔離して専用依存を導入します。通常環境からの設定を引き継がない専用端末で、表の順に backend で `.\.venv\Scripts\python.exe -m pytest`、frontend で `.\node_modules\.bin\vitest.cmd run` → `npm.cmd run lint` → `npm.cmd run build` を個別に実行します。各回直後に `$LASTEXITCODE` と件数・スキップ・出力を控え、異常なら停止します。通常の DB、管理用 venv、前回のコピーを使用せず、個別結果を自動実行の成功と合算しません。

## Windows 11 受入手順

一般権限の **Windows PowerShell 5.1** を使います。既存の信頼済みプロジェクトのルートで開きます。以下は本人確認用で、実 PR の承認・撤回や通常保存先の設定は行いません。既存ツリーの切替、activate、実行ポリシーや ACL の変更は不要です。固定した head の管理コードとアプリの差分・依存・取得先を確認してから進めてください。

- #97 最終 head で本人確認済みの Store 版 Python 3.12.10 ベースの既存 `backend\.venv\Scripts\python.exe`（同梱 pip 25.0.1）、Git for Windows、Node.js 24 系と同じ場所の npm.cmd が必要です。2027年1月1日の #98 旧版の実測は PowerShell 5.1.26100.10248、Git 2.49.0.windows.1、Node 24.15.0、npm 12.0.2 です。
- TEMP は固定 NTFS、開始時に **8 GiB 以上**を目安に確保します。B と C は別々の依存とコピーを保全します。HTTPS で github.com、J で pypi.org・files.pythonhosted.org、B の全件成功後と C はこの2か所に加え registry.npmjs.org、cdn.playwright.dev と公式転送先に接続します。実 API や学習 DB は使いません。目安は A と P が各数分、N は取得後数秒〜1分、J は1〜5分、B が30〜50分、C が10〜30分です。旧版の B は専用試験だけで約22分、#97 の依存準備だけで233.25秒かかりました。通信・ディスク・ACL 検査で変動します。
- **A → P → N → J → B → C** の順です。head 更新後は再レビューし、旧版の合格を持ち越しません。ウィンドウ1で A（実 Python と同梱 pip）→ P（PowerShell 入口2件）→ N（実 Node.js 親子中断1件）→ J（実 pytest と CLI）。新しいウィンドウ2で B（専用全件と両練習）→ C（実取得と4工程）です。各段階で「完了」と同じ完全 SHA、終了0を確認してから次へ進みます。失敗、スキップ、取得不能、版違いがあればそこで停止します。

### A・P・N・J・B の共通ブロック

このガイドの PR 番号と完全 SHA の入力には、再レビューした [#98 の本文](https://github.com/fujihara-masaki/shogi-learning-202606/pull/98) の最終 head を使います。PR 本文の共通ブロックと診断ブロックには値を埋め込んであります。対象の専用試験は331件です。前の版の SHA や J の出力は使用しません。

ウィンドウ1に以下を貼り、続いて下の A の1行を実行します。J 合格後にウィンドウ2でも **この共通ブロック全体** を貼り直します。共通ブロック単独では試験を開始しません。A・P・N・J・B の各呼出しで空の新規フォルダーを作り、PR の head を毎回取得して期待 SHA・リモート先端・展開後の HEAD と固定3資材を照合します。

```powershell
$at2c = @{ Done = $false; Next = 'A' }
$at2cCheck = {
    param([string]$dir)
    $head = git.exe -C $dir rev-parse --verify HEAD
    if ($LASTEXITCODE -or $head -cne $at2c.Sha) { throw '確認用コピーの HEAD 不一致' }
    $state = @(git.exe -C $dir -c 'core.autocrlf=false' status '--porcelain=v1' '--untracked-files=all' '--ignored')
    if ($LASTEXITCODE) { throw '確認用コピーの検査失敗' }
    $new = @($state | Where-Object { $_.StartsWith('??') }).Count
    $ignored = @($state | Where-Object { $_.StartsWith('!!') }).Count
    "確認用コピー  追跡・ステージ $($state.Count - $new - $ignored)  未追跡 $new  無視 $ignored"
    if ($state.Count) { throw '変更あり。削除せず保全して中止' }
}
$at2cRun = {
    param([string]$phase, [string]$jHead, [int]$jWindow)
    $ErrorActionPreference = 'Stop'
    $at2c.Done = $false
    if ($phase -cnotin @('A','P','N','J','B')) { throw 'A・P・N・J・B のいずれかを指定' }
    if ($phase -ceq 'B') {
        if (!$jHead -or $jWindow -le 0 -or $jWindow -eq $PID -or $at2c.Next -cne 'A') {
            throw 'J 合格時に表示した行を、新しいウィンドウで実行'
        }
    } elseif ($phase -cne $at2c.Next) { throw '同じウィンドウで A → P → N → J の順に確認' }
    $at2c.Next = $null
    $v = $PSVersionTable.PSVersion
    if ($v.Major -ne 5 -or $v.Minor -ne 1) { throw 'Windows PowerShell 5.1 が必要です' }
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $who = [Security.Principal.WindowsPrincipal]::new($id)
    if ($who.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw '一般権限で実行' }
    if ($phase -cin @('A','B')) {
        $at2c.Pr = Read-Host 'PR 番号'
        $at2c.Sha = Read-Host '最終 head（40桁）'
    }
    $pr = $at2c.Pr
    $sha = $at2c.Sha
    if ($pr -notmatch '^[1-9][0-9]*$' -or $sha -cnotmatch '^[0-9a-f]{40}$') { throw '番号・SHA 不正' }
    if ($phase -ceq 'B' -and $jHead -cne $sha) { throw 'J と B の確認版が不一致' }
    $ref = "refs/pull/$pr/head"
    $repo = 'https://github.com/fujihara-masaki/shogi-learning-202606.git'
    $before = Get-ChildItem Env: | Sort-Object Name
    $here = (Get-Location).Path
    $py = (Get-Item -LiteralPath '.\backend\.venv\Scripts\python.exe').FullName
    $check = "import sys,ensurepip; print(sys.version,ensurepip.version()); sys.exit(sys.version_info[:3] != (3,12,10) or ensurepip.version() != '25.0.1' or sys.prefix == sys.base_prefix)"
    & $py -I -S -B -c ("import site; site.main(); " + $check)
    if ($LASTEXITCODE) { throw '既存 venv と同梱 pip を確認' }
    git.exe --version
    if ($LASTEXITCODE) { throw 'Git を確認' }
    $node = node.exe --version
    if ($LASTEXITCODE -or $node -notmatch '^v24\.') { throw 'Node.js 24 系を確認' }
    $npm = npm.cmd --version
    if ($LASTEXITCODE -or [version]$npm -lt [version]'9.0') { throw 'npm を確認' }
    "Node $node npm $npm"
    $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($env:TEMP))
    if ($drive.DriveFormat -ne 'NTFS' -or $drive.DriveType -ne 'Fixed' -or
        $drive.AvailableFreeSpace -lt 8589934592) { throw 'TEMP は固定 NTFS、空き 8 GiB 以上' }
    foreach ($name in 'GIT_DIR','GIT_WORK_TREE','GIT_COMMON_DIR','GIT_INDEX_FILE',
                      'GIT_OBJECT_DIRECTORY','GIT_ALTERNATE_OBJECT_DIRECTORIES') {
        if ($null -ne [Environment]::GetEnvironmentVariable($name)) { throw "$name 設定あり。中止" }
    }
    $code = @'
import base64, pathlib, sys, tempfile, stat
parent = pathlib.Path(sys.argv[1])
for p in (*parent.parents, parent):
    if p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        sys.exit('TEMP reparse point')
folder = pathlib.Path(tempfile.mkdtemp(prefix='AT2c-', dir=parent))
print(base64.b64encode(str(folder).encode('utf-8')).decode('ascii'))
'@
    $s = & $py -I -S -B -c $code $env:TEMP
    if ($LASTEXITCODE -or !$s) { throw '新規フォルダー作成失敗' }
    $d = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($s))
    "確認先（ローカル限定） $d"
    $acl = Get-Acl -LiteralPath $d
    $sid = [Security.Principal.SecurityIdentifier]
    $me = $id.User.Value
    if (!$acl.AreAccessRulesProtected -or $acl.GetOwner($sid).Value -ne $me) { throw '継承・所有者不一致' }
    if ((Get-Item -LiteralPath $d).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw '再解析ポイント' }
    foreach ($rule in $acl.GetAccessRules($true,$true,$sid)) {
        if ($rule.IdentityReference.Value -notin @($me,'S-1-5-18','S-1-5-32-544','S-1-3-4')) { throw '想定外の ACL' }
    }
    if (@(Get-ChildItem -LiteralPath $d -Force).Count) { throw '空フォルダーが必要です' }
    git.exe -C $d init -q '--template='
    if ($LASTEXITCODE) { throw 'Git 初期化失敗' }
    git.exe -C $d fetch '--depth=1' '--no-tags' '--no-recurse-submodules' $repo $ref
    if ($LASTEXITCODE) { throw 'PR 取得失敗' }
    $rev = git.exe -C $d rev-parse --verify FETCH_HEAD
    if ($LASTEXITCODE -or $rev -cne $sha) { throw '最終 head 不一致' }
    $tip = git.exe ls-remote --exit-code $repo $ref
    if ($LASTEXITCODE -or ($tip -split '\s+')[0] -cne $rev) { throw 'PR 更新を検出' }
    git.exe -C $d -c 'core.autocrlf=false' -c 'core.hooksPath=.git/no-hooks' checkout --detach $rev
    if ($LASTEXITCODE) { throw '展開失敗' }
    $actual = git.exe -C $d rev-parse --verify HEAD
    if ($LASTEXITCODE -or $actual -cne $sha) { throw '展開版不一致' }
    & $py -I -S -B (Join-Path $d 'tests\acceptance\dependencies_demo.py') --check-materials
    if ($LASTEXITCODE) { throw '固定3資材の ACL・SHA-256 不一致' }
    & $at2cCheck $d
    "取得・照合 OK  $sha"
    Push-Location -LiteralPath $d
    try {
        if ($phase -ceq 'A') {
            & $py -I -S -B .\tests\acceptance\windows_suite.py --preflight-only
            if ($LASTEXITCODE) { throw '先行2件未完了。ここで停止' }
        } elseif ($phase -ceq 'P') {
            & $py -I -S -B .\tests\acceptance\windows_suite.py --powershell-only
            if ($LASTEXITCODE) { throw 'PowerShell 入口2件未完了。N に進まない' }
        } elseif ($phase -ceq 'N') {
            & $py -I -S -B .\tests\acceptance\windows_suite.py --node-only
            if ($LASTEXITCODE) { throw 'Node.js の停止確認未完了。J に進まない' }
        } elseif ($phase -ceq 'J') {
            & $py -I -S -B .\tests\acceptance\cli_demo.py
            if ($LASTEXITCODE) { throw 'Python CLI 確認未完了。B に進まない' }
        } else {
            & $py -I -S -B .\tests\acceptance\windows_suite.py --expected 331
            if ($LASTEXITCODE) { throw '専用テスト失敗・スキップ・件数不一致' }
            & $at2cCheck $d
            & $py -I -S -B .\tests\acceptance\prepare_demo.py
            if ($LASTEXITCODE) { throw 'AT2a 隔離練習未完了' }
            & $at2cCheck $d
            & $py -I -S -B .\tests\acceptance\dependencies_demo.py
            if ($LASTEXITCODE) { throw 'AT2b 依存実取得練習未完了' }
        }
    } finally {
        Pop-Location
        & $at2cCheck $d
        $after = Get-ChildItem Env: | Sort-Object Name
        if (Compare-Object $before $after -Property @('Name','Value')) { throw '環境変数に差分あり' }
        if ((Get-Location).Path -ne $here) { throw '現在位置が変化' }
    }
    if ($phase -ceq 'A') { $at2c.Next = 'P' }
    if ($phase -ceq 'P') { $at2c.Next = 'N' }
    if ($phase -ceq 'N') { $at2c.Next = 'J' }
    if ($phase -ceq 'B') {
        $at2c.Dir = $d
        $at2c.Py = $py
        $at2c.Ref = $ref
        $at2c.Repo = $repo
        $at2c.Done = $true
    }
    "$phase 完了  $sha  環境・現在位置不変  終了0"
    if ($phase -ceq 'J') {
        'ウィンドウ2で共通ブロックを貼り直した後に実行する1行'
        "& `$at2cRun B '$sha' $PID"
    }
}
```

### A の先行2件

```powershell
& $at2cRun A
```

### P の入口2件

「A 完了」後、同じウィンドウで次の1行を実行します。新規取得・照合後、`--powershell-only` で以下の順に各1回実行し、練習や外部依存取得に進まず停止します。

1. `test_inquiry.InquiryTests.test_windows_ps1`
2. `test_python_setup.ProjectVenvTests.test_windows_ps1_reuses_same_root_selection_as_cmd`

```powershell
& $at2cRun P
```

### N の Node.js 親子中断1件

「P 完了」後も **ウィンドウ1** のまま、共通ブロックを貼り直さず実行します。利用者が Ctrl+C を押す必要はありません。

```powershell
& $at2cRun N
```

`--node-only` は `test_common4.RealProcesses.test_node_worker_interruption` だけを実行します。実 Node.js の親とワーカーが同じ専用 Job に属することを中断前に確認し、テスト内で `KeyboardInterrupt` を発生させます。標準エラーの `Node interrupt AT2c stop` 行は管理側の診断です。中断された子の `exit_code` と、試験自体の終了コードは別です。

### J の実 pytest と CLI

「N 完了」後も **ウィンドウ1** のまま、共通ブロックを貼り直さず実行します。

```powershell
& $at2cRun J
```

Store 版 Python 3.12 の実行イメージを確認し、毎回新しい専用 venv に同梱 pip と pytest 8.4.2 等の固定6 wheel を入れます。取得先は PyPI、各 SHA-256 は `tests/acceptance/cli_demo.py` で固定しています。管理側の venv には導入しません。対象アプリや実 PR を使わず、実 pytest 1件が CLI を3回順に起動します。JSON、標準エラー、終了値 0・7・0 を照合します。7は意図した CLI の値です。J 自体は終了0が必要です。

### B の全件と練習

「J 完了」後に表示された **`& $at2cRun B` で始まる1行全体** を控えます。ウィンドウ1を残し、一般権限の Windows PowerShell 5.1 で同じ既存プロジェクトのルートに **新しいウィンドウ2** を開きます。上の **A・P・N・J・B の共通ブロック** を貼り直してから、控えた1行を貼ります。J と同じ head、新しいウィンドウであることを確認します。行を手作りしたり、以前の版の行を流用したりしません。全331件合格後にだけ AT2a → AT2b の順で練習します。

### C のみ

「B 完了」後、B と同じ **ウィンドウ2** で、共通ブロックを貼り直さず次を実行します。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    if (!$at2c.Done) { throw '先に B の全件と両練習を確認' }
    $at2c.Done = $false
    $before = Get-ChildItem Env: | Sort-Object Name
    $here = (Get-Location).Path
    $tip = git.exe ls-remote --exit-code $at2c.Repo $at2c.Ref
    if ($LASTEXITCODE -or ($tip -split '\s+')[0] -cne $at2c.Sha) { throw 'PR 更新または取得不能' }
    Push-Location -LiteralPath $at2c.Dir
    try {
        & $at2cCheck $at2c.Dir
        & ($at2c.Py) -I -S -B .\tests\acceptance\common_demo.py $at2c.Sha
        if ($LASTEXITCODE) { throw 'AT2c 隔離練習未完了' }
    } finally {
        Pop-Location
        & $at2cCheck $at2c.Dir
        $after = Get-ChildItem Env: | Sort-Object Name
        if (Compare-Object $before $after -Property @('Name','Value')) { throw '環境変数に差分あり' }
        if ((Get-Location).Path -ne $here) { throw '現在位置が変化' }
    }
    "C 完了  $($at2c.Sha)  環境・現在位置不変  終了0"
}
```

### 判定・復旧と返信

- A は `test_dependencies.ActualPython.test_python_normal` → `test_dependencies.ActualPython.test_bundled_pip_only_in_new_venv` の順に各1回、「先行試験 2 件成功」「A 完了」、終了0だけが合格です。実体の作成時刻一致、`in_job=True`、停止・孫の待受解放、専用 venv で `pip=absent` → `pip=local`、管理側不変を確認します。ランチャー Job の外でも実体用 Job が必須です。失敗なら依存取得・練習を行いません。`--probe-only` は診断用の1件です。
- P は指定した2 ID と「先行試験 2 件成功」「P 完了」、終了0を確認します。固定応答の未承認 `-PR 92 -RunCommon4` は両入口とも終了2、新規 ID が各1件、全操作で入口ごとに7件です。試験内で「共通4工程・未登録・保留・起動なし」、自動試験・実行許可とも false、結果と最終台帳の一致を検査します。承認発行・コピー作成・依存取得・対象試験は0件。不正引数は終了2で新規記録0件です。
- N は上記 ID、`Ran 1 test`、「先行試験 1 件成功（失敗・エラー・スキップ0件）」「親子の Job 所属・終了を確認、Job 残存0」「N 完了」、終了0を確認します。診断では親子とも `in_job`・`same_pid`・`same_creation`・`signaled`・`stopped` が true、`job_active=0`、`stop_ok`・`finish_ok` が true、`timed_out=false`、`errors` は空です。未検出・重複・失敗・エラー・スキップ・停止不明なら J に進みません。
- J は「Store Python 3.12 実行イメージ確認済み」、新規 venv・同梱 pip・固定6 wheel、実 pytest 1件成功、CLI 3回の stdout・stderr・終了 0/7/0 一致を確認します。CLI ランチャーは3件、親を含む実 Python は予定・観測・照合・許可・停止が各4件です。双方の所属・同一性・終了、全 Job 残存0、隔離先のキャッシュ生成なし、通常キャッシュのメタデータ不変、Git・環境・現在位置不変、「J 完了」、J 自体の終了0が必要です。J 失敗時は B の実行行が出ません。実体と CLI ランチャーの共通の停止期限は最後の通知照合まで5秒です。J・C とも `runtime_timeout=false` と `stopped=true` が必要です。Job 残存0だけでは合格になりません。
- J は開始前、venv、seed、pip、pytest、各 CLI の要求・照合・終了、最終時点を記録します。通常の ProgramData・LOCALAPPDATA 配下の Microsoft/Windows/Caches は一覧・サイズ・更新時刻のみを比較します。`changed` は変化、`unknown` は未取得です。どちらも不変とみなさず J を止めます。失敗時も「CLI 確認先」の `controller.json`、`control`、stdout・stderr と確認用コピーを保全します。
- B は先行2件＋残り329件で「専用テスト 331 件成功（先行2件を含む）」、重複・不足・失敗・エラー・スキップ0件。P の2件と N の1件も残りの中で各1回実行し、A・P・N・J の別実行は加算しません。専用全件直後、AT2a 後、AT2b 後も確認用コピーの追跡・ステージ・未追跡・無視はすべて0が必要です。AT2a は同じレビュー ID で独立コピー2件、元の待受の Job 所属、新所有者は Job 外で保護。AT2b は Python と npm の実導入、Playwright 1.61.0、Chromium と Headless Shell の両方が149.0.7827.55、revision 1228、初回・比較元なし、記録確定、試験未実施。「B 完了」、終了0を確認します。
- C は取得元の完全 SHA と Git blob の照合後、アプリ・テスト・設定・fixture・監査 JSON を練習用の別リポジトリへ入れます。表示の #92 と head は固定応答用です。新規 ID の依存準備、pytest → Vitest → lint → build の各件数・スキップ0・終了0、CLI ランチャー数と要求数の一致、実 Python の予定・観測・照合・許可・停止の件数一致、実 Python と Node 系の Job 残存0、保護対象不変、追加承認0回、記録確定、取得元との再照合、「AT2c 練習完了」「C 完了」を確認します。既存の2練習と同様に練習プロセス内だけ保存先を変えます。本人の通常保存先の ACL は未確認です。
- B の専用331件の実行中は通常キャッシュ未測定です。Windows の B AT2a、B AT2b、C はそれぞれ練習開始前と環境復元後に、通常の ProgramData と LOCALAPPDATA の `Microsoft/Windows/Caches` の一覧・サイズ・更新時刻だけを比較します。「通常キャッシュ前後比較」で両方が `unchanged` であることを確認します。各練習専用先の直下に `cache-comparison.json` を残します。工程別の通常領域は未測定です。前後一致は途中の一時的な変化や他の場所への影響を除外しません。
- `changed`（変化）、`unknown`（未取得）、比較記録の欠落なら練習は非ゼロで停止します。専用先の証拠を保全し、実行時刻・同時に動いていた処理を確認します。変化だけで書込元は特定できません。通常の DB を開いたり削除したりせず、ACL も変更しません。J の結果は後続の練習に持ち越しません。WinError 2・5 の再発有無、生成防止による API 失敗・別の場所への書込みの有無も実機で確認します。
- 中断・不一致・非ゼロ終了なら後続を止めます。確認先と練習開始時に表示されたフォルダーの `ShogiAT\runs\<実行ID>`、`work`、失敗時の標準エラーを保全します。停止不明なら再実行・整理を保留します。停止・所有と記録を確認し、原因解消後に新規ウィンドウ・新規フォルダーでやり直します。head 変更時は再レビューから、A・P・N・J 未完了時や停止不明を解消した後は A からです。同一版で A・P・N・J が確認済みで停止も確定済みなら、J が出した行で新しいウィンドウ2の B から再開します。リンク、ACL、取得先や照合の検査を外して進めないでください。

#### 停止の診断と読み取り専用の確認

N の失敗時は確認用コピー、TEMP の該当 `AT2c-node-*` フォルダー、試験 ID、時刻、標準エラーの診断行を手元に保全します。実工程は `ledger.json` と `result.json` の `children`、端末・`result.md` の停止未完了の診断を確認します。診断中の `null` または項目なしは未取得です。Job の総数 `job_processes` は短命な子を含むので観測数と異なることがあります。

- `shutdown` の `stop_ok` は要求・親終了・Job の確認、`finish_ok` は最終集計と保持ハンドルの確認です。`request_seconds`、`parent_wait_seconds`、`job_wait_seconds`、`finish_seconds`、全体の `stop_seconds`、`timed_out` と `errors` の phase・reason・api・winerror を確認します。先行の失敗後に残存0を観測しても合格にはなりません。
- `members` で親の `pid`、子の `worker_pid` に対応する行の作成時刻、所属、終了を確認します。`signaled_at_check=false` で `signaled=true` なら最初の確認後に通知されました。各 `wait_seconds` は個別待機の秒数です。
- 必要時だけ次を別ウィンドウで実行し、診断にある親または子の PID を1つ入力します。記録の `created_filetime` と作成時刻を突合します。CIM の時刻精度には限界があります。結果なし、PID の一致、後からの終了だけでは試験時点の所属・期限内停止の証明になりません。PID や名前による停止、排他記録の削除、同じ資源での再実行や整理は行いません。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $number = [uint32](Read-Host '診断の PID を1件')
    if (!$number) { throw 'PID を確認' }
    $found = Get-CimInstance Win32_Process -Filter "ProcessId = $number"
    if (!$found) { '現在の該当なし。試験時の停止は未確定' }
    $found | Select-Object ProcessId,ParentProcessId,Name,CreationDate,
        @{Name='CreatedFiletime';Expression={ if ($_.CreationDate) { $_.CreationDate.ToFileTimeUtc() } }}
}
```

#### J・C の不具合を調べる場合

C の失敗時は練習開始時の `AT2c` 専用先を丸ごと保全します。`ShogiAT\runs\<実行ID>` の結果・台帳・ログと、対応する `work\<実行ID>\dependencies\pytest` の通知を手元で照合します。`logs/pytest.controller.log` は管理側専用です。CLI の JSON や stderr と分離しています。停止不明なら再実行、削除、PID 指定の停止を行いません。必要なら上記の CIM 照会を使います。

J・C の調査は一般権限の別ウィンドウで、既存プロジェクトのルートから行います。今回の確認用 Git コピーと、証拠フォルダーを別々に指定します。J は「CLI 確認先」に表示された `controller.json` と `control` の親、C は `ShogiAT\runs\<実行ID>` です。空白や日本語を含む絶対パスも、引用符を付けずに入力します。既存の証拠を読み取るだけで、失敗した実行を再開しません。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $py = (Get-Item -LiteralPath '.\backend\.venv\Scripts\python.exe').FullName
    $d = Read-Host '照合済みの管理コードがある確認用コピーの絶対パス'
    $expected = Read-Host '最終 head（40桁）'
    $actual = git.exe -C $d rev-parse --verify HEAD
    if ($LASTEXITCODE -or $expected -cnotmatch '^[0-9a-f]{40}$' -or $actual -cne $expected) { throw '版不一致' }
    $state = git.exe -C $d -c 'core.autocrlf=false' status '--porcelain' '--untracked-files=all' '--ignored'
    if ($LASTEXITCODE -or $state) { throw '管理コードは同一版の清潔なコピーを使う。証拠は保全' }
    $mode = Read-Host '調査対象 J または C'
    if ($mode -cnotin @('J','C')) { throw 'J または C を指定' }
    $folder = Read-Host 'J の CLI 確認先または C の実行 ID フォルダーの絶対パス'
    & $py -I -S -B (Join-Path $d 'tests\acceptance\inspect_cli.py') $mode $folder
    if ($LASTEXITCODE) { throw '通知の不一致・記録欠落・読取り不能を確認。合格にせず保全' }
}
```

- Python 標準ライブラリで JSON を読み、`head` と `HEAD` を区別します。診断ファイルを直接起動するので PowerShell の `-c` 引用符変換を受けません。C は結果・台帳の SHA-256 を比較します。集計終了0は読み取りの成功だけを表します。実行自体の成否は元の記録を確認します。
- `role=0` は pytest 本体、1以降は各 CLI です。`cli_launchers` と `interpreters` を別々に見ます。全 role の `.pending`、`.start`、`.launcher`、実体通知（数字だけのファイル）、`.go`、`.error` の有無を確認します。role 0 は実体通知と許可だけが通常です。`controller_match False` は遅着・未収集・食い違いの手掛かりです。元の判定は書き換えません。
- `timeline` の作成・起動許可・所属確認・再開・実行許可・停止・Job 解放を追います。`*_ns` は同一 PC の単調時計の順序比較用、`created_filetime` は Windows の作成時刻です。`had_job` は何らかの Job、`in_pytest_job` は pytest Job、`in_launcher_job` は最上位起動元の Job、`in_cli_launcher_job` は当該 CLI 起動元の Job への所属です。`in_job` は各専用 Job の必須確認です。未取得は false や 0 と区別します。
- `primary_control_failure` と `startup_errors` を別々に確認します。`open_target` は launcher、pytest（親照会）、runtime（実体割当用）の区別です。`missing_notification` があれば理由と手元のファイルを照合します。期限内に届かなかったエラーが後で見つかっても停止確認には使えません。J のテスト結果・管理対象の終了値・J 自体の終了値を分けます。C の初因と最終終了は別です。複合時は停止未完了6 → 記録不備7 → 初因の順です。
- 期限超過時は J の `controller.json`、C の `logs/pytest.controller.log` と結果・台帳の pytest 子記録で、`runtime_stop_limit`（5秒）、`runtime_stop_seconds`（表示はミリ秒単位）、`runtime_timeout`、`runtime_timeout_phase`、`runtime_problem`、`stopped` を照合します。最初の時間切れがハンドル待機なら `handles`、Job 残存確認なら `jobs`、最終通知照合なら `reconcile` です。例外や通知不足の診断も一緒に残します。5.0秒表示でも `runtime_timeout=true` は停止未完了です。これは期限内の証明がないという意味で、残存を直接示しません。J は非ゼロで B に進まず、AT2c 本番は初因を残して終了6です。停止確認まで再実行・整理を保留します。
- C の工程別キャッシュ記録の `normal_scope=unmeasured` は通常領域未測定を表します。B・C の練習前後は各練習専用先の `cache-comparison.json` と表示を照合します。管理用の結果・台帳の成否と練習全体の成否を分けます。
- `cache` は工程別に、最初の `findings` の段階・場所・件数・バイト数、通常領域の `normal` を確認します。更新時刻が seed 付近でも、書込み元は未特定です。キャッシュ比較を行えるのは全対象の停止を確認した後だけです。

独立診断は毎回新しい専用先で venv 作成と seed までを実行します。分離と生成防止を行う `guarded`、分離だけの `split`、分離して子の SystemDrive を外す `missing_drive` の3条件です。後者2条件では専用先に DB ができる可能性があります。専用先だけの生成で、起動・停止・通常領域の確認が成功した場合に限って比較を続け、検出時は比較全体を非ゼロで終えます。通常領域の変化や停止不明で後続を開始しません。記録は全条件で保全し、受入の成功数には加えません。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $d = Read-Host '同じ head・差分なしを確認したコピーの絶対パス'
    $py = (Get-Item -LiteralPath '.\backend\.venv\Scripts\python.exe').FullName
    & $py -I -S -B (Join-Path $d 'tests\acceptance\cli_demo.py') --cache-probe
    if ($LASTEXITCODE) { throw 'キャッシュ切り分け未完了。保全して停止' }
}
```

この比較で絞れるのは起動経路と PID の組です。書込元の断定には、すでに利用できるファイル操作記録の作成時刻・PID・対象と突合します。調査のための昇格、監査設定の変更、キャッシュ削除はしません。

返信には次だけを記入します。個人パス、アカウント、環境変数、秘密値、ログ原文、DB は公開しません。

```text
head / Python・pip / Node・npm =
A 先行2件・実体Job・解放・pip・管理側不変・終了 =
P 入口2件・失敗/エラー/スキップ・終了 =
N 対象ID・件数/失敗/エラー/スキップ・親子所属/作成時刻一致/終了・Job総数/残存・終了 =
N 停止秒/各待機秒・stop_ok/finish_ok・初回通知/最終通知・timeout・phase/api/WinError =
J 実 pytest・CLI/各終了・ランチャー観測/照合/再開/停止・実体予定/観測/照合/許可/停止・全Job残存 =
J 初因/phase/open_target/API/WinError・未収集/遅着・管理対象の終了/J自体の終了 =
J・C 実体停止秒/上限/runtime_timeout/runtime_timeout_phase/runtime_problem/stopped =
J キャッシュ初出工程/場所/件数/バイト数・通常2か所の変化/未取得・Git差分 =
B 確認コピー変更/未追跡/無視・全件/失敗/エラー/スキップ・所要・AT2a再占有・AT2b実取得/版・終了 =
B AT2a・AT2b・C 各練習の通常キャッシュ前後比較（ProgramData/LOCALAPPDATA）・記録 =
C pytest/Vitest/lint/build 各件数・skip・各終了・所要 =
C Python 予定/観測/照合/許可/停止・role/phase/API/WinError・初因/最終終了 =
停止/残存・記録・保護対象・追加承認・環境と現在位置 =
初因と未実施理由、未確認事項 =
```

### 同梱 pip の実行方法

[pip 25.0.1 のインストール処理](https://github.com/pypa/pip/blob/25.0.1/src/pip/_internal/commands/install.py#L410-L418)は自身を導入する際に [Windows の保護処理](https://github.com/pypa/pip/blob/25.0.1/src/pip/_internal/utils/misc.py#L571-L595)を呼びます。`argv[0]` が `pip` だと、ランチャーを書き換える起動と判定されます。[CPython 3.12.10 の ensurepip](https://github.com/python/cpython/blob/v3.12.10/Lib/ensurepip/__init__.py#L83-L89) と同様に `runpy.run_module("pip", run_name="__main__", alter_sys=True)` で実行します。管理対象の同じ Python 内で、実行中だけ `argv[0]` が `pip/__main__.py` のパスになり、`sys.modules["__main__"]` も一時的に置き換わります。保護処理は有効です。seed は同梱 wheel だけを `--no-index --no-deps` で専用 venv に入れます。通常の pip も同じ起動方法で、終了コードや例外は呼び出し側へ伝わります。

### 実 Python の起動診断

CPython 3.12.10 の [EnvBuilder](https://github.com/python/cpython/blob/v3.12.10/Lib/venv/__init__.py#L158-L167) は `sys._base_executable` から生成元を決め、[その親を home に記録](https://github.com/python/cpython/blob/v3.12.10/Lib/venv/__init__.py#L211-L223)します。[Windows ランチャー](https://github.com/python/cpython/blob/v3.12.10/PC/launcher.c#L1905-L1959) は `home` 配下の python.exe を呼び、自身のパスを渡します。専用 venv の `home` が管理用 venv の Scripts を指すと、そのランチャーをもう一度通り、実 Python からは管理用 venv に見えます。`executable` と `command` に作成を担当した管理用 Python が記録されること自体は正常です。

[Store 版の起動処理](https://github.com/python/cpython/blob/v3.12.10/PC/python_uwp.cpp#L115-L179) は既知の LocalAppData フォルダーを使い、基盤実行ファイルとランチャーを区別します。[基盤情報がない場合の決定処理](https://github.com/python/cpython/blob/v3.12.10/Modules/getpath.py#L403-L410) ではランチャー自身が基盤として扱われることがあります。通常環境の情報を隔離先に戻さず、管理プロセスの `sys._base_executable` と既存 venv の `home` を照合します。専用 Job に登録した生成処理で、設定を書き出す前にその基盤を生成元に指定します。作成直後と専用 venv の起動前に `home` を再検査し、Scripts 内に別の pyvenv.cfg があれば停止します。

- `AT2B base` の `source` は管理側で選択した基盤の分類です。`isolated` は隔離先が認識した `sys._base_executable` の比較結果で、`base` は選択済み基盤、`launcher` はそのプロセスのランチャー、`other` はそれ以外です。生成元は管理側が選択したものに固定します。`runtime=1` は Python 版・基盤 prefix・Windows で実際に読み込まれた実行ファイルのパスが管理側と一致したことを表します。
- `AT2B site` は site 初期化後の専用 prefix、パッケージ領域、pip の所在を示します。新規作成時は `pip=absent`、同梱 pip 導入後は `pip=local` が必要です。全件確認では専用 venv にだけ同梱 pip を導入して実体を照合します。
- `AT2B path` の `expected` は管理側の指定、`actual` は実 Python が認識したパスの分類です。表示は `windowsapps`、`localcache`、`temp`、`other` に限ります。これらは場所の手掛かりで、許可条件には使いません。
- `1` は一致・合格、`0` は不一致、`x` は確認できなかった項目です。`lexical` はパス表記、`resolved` は実体パスの比較です。両者だけで同一性を決めません。起動前に管理側が取得したボリュームとファイル ID を、起動元・子・孫がそれぞれ自分のパスから取得した値と照合します。
- `layout`（専用 venv の配置）、`file`（python.exe）、`bin`（Scripts）、`root`（専用 venv）、`cfg`（pyvenv.cfg）、`private`（システムのパッケージを無効化）がすべて `1` の場合だけ Job 登録に進みます。同じパス表記でも実体が異なれば停止します。導入時は設定ファイルのハッシュと、site 初期化後の `sys.prefix` が専用 venv で基盤 Python と異なることも確認します。

- `role=0` は起動元の実 Python、`1` は子、`2` は孫です。`phase=wait_ready` では通知を待っていた役割と、起動元の通知前終了・25秒の時間切れを区別します。`exit` は停止処理後の起動元の終了コードです。時間切れ後の強制終了コードを起動失敗の原因と混同しないでください。
- `AT2B` 行の `start` は制御プログラムの開始、`joined` は実 Python 自身による Job 登録成功です。`error` には取得できた API 名・WinError・errno と、呼び出した次の役割の終了コード `child_exit` を表示します。プログラムに到達しない場合などはこれらの値が得られません。
- `in_job` は管理側で照合した専用 Job 所属、`in_launcher_job` は起動時の Job 所属、`released` は待受解放です。`launcher_stopped` と `runtime_jobs_empty` だけでは停止確定になりません。実体のハンドルでの停止確認も必要です。通知前に終了してハンドルを確認できなければ、後から PID が見つからなくても `stopped=False` です。`None` は未取得です。停止を証明できない場合、依存準備は終了6で止めます。
- 専用テスト中の起動エラーは例外の末尾に表示する `stderr.log` を保全します。依存準備の標準エラーは各実行の `runs/<実行ID>/logs/` にあり、結果に対応ファイル名が出ます。子・孫の標準エラーも同じファイルに渡します。原文や個人パス、アカウント名、環境変数は共有しないでください。共有は `AT2B path` の分類と判定、役割、段階、終了コード、API 名と番号、所属・停止・解放の判定に絞ります。

### 確認用コピーの ACL で停止した場合だけの読取診断

`New-Item` で作ったフォルダーには親の継承可能な ACE が適用され得ます。旧手順の固定資材で起きた `storage.py` 97行目の拒否は、本人・OWNER RIGHTS・SYSTEM・Administrators 以外に変更権限を与える有効な許可 ACE に対応します。ログだけでは SID の種別、マスク、継承元は確定できません。[CPython 3.12.10 の mkdtemp](https://github.com/python/cpython/blob/v3.12.10/Lib/tempfile.py#L384) は `0o700` を指定し、[Windows 実装](https://github.com/python/cpython/blob/v3.12.10/Modules/posixmodule.c#L5363-L5372) は継承を遮断した DACL を作ります。SYSTEM・Administrators・OWNER RIGHTS の規則を子に継承させます。通常の LocalAppData の扱いは別件です。

旧フォルダーが残っていれば、そのパスを指定して下記を実行できます。新しい確認先とも比較できます。`行97該当=True` の種別・マスクと `Inherited`、親の `ObjectInherit`・`ContainerInherit`、確認先の継承遮断を見ます。権限を変更する処理はありません。表示された分類だけを共有し、エラー原文は共有しないでください。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $tool = Read-Host '診断する確認用フォルダーのフルパス（引用符不要）'
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $paths = [ordered]@{
        'parent' = Split-Path -LiteralPath $tool
        'tool' = $tool
        'backend' = Join-Path $tool 'backend'
        'requirements' = Join-Path $tool 'backend\requirements.txt'
        'frontend' = Join-Path $tool 'frontend'
        'manifest' = Join-Path $tool 'frontend\package.json'
        'lock' = Join-Path $tool 'frontend\package-lock.json'
    }
    foreach ($key in $paths.Keys) {
        if (!(Test-Path -LiteralPath $paths[$key])) { "$key 未作成"; continue }
        $acl = Get-Acl -LiteralPath $paths[$key]
        $raw = [Security.AccessControl.RawSecurityDescriptor]::new($acl.GetSecurityDescriptorBinaryForm(), 0)
        "$key 本人所有=$($raw.Owner.Value -eq $me) 継承遮断=$($acl.AreAccessRulesProtected)"
        foreach ($ace in $raw.DiscretionaryAcl) {
            $who = switch ($ace.SecurityIdentifier.Value) {
                $me { '本人' }
                'S-1-5-18' { 'SYSTEM' }
                'S-1-5-32-544' { 'Administrators' }
                'S-1-3-4' { 'OWNER RIGHTS' }
                'S-1-5-32-545' { 'Users' }
                'S-1-5-11' { 'Authenticated Users' }
                'S-1-1-0' { 'Everyone' }
                'S-1-15-2-1' { 'All Application Packages' }
                'S-1-15-2-2' { 'All Restricted Application Packages' }
                default { 'その他' }
            }
            $hit = ($ace.AceType -eq 'AccessAllowed' -and !($ace.AceFlags -band 8) -and
                $who -notin @('本人','SYSTEM','Administrators','OWNER RIGHTS') -and ($ace.AccessMask -band 0x500D0156))
            '{0} {1} {2} 0x{3:X8}  行97該当={4}' -f $who,$ace.AceType,$ace.AceFlags,$ace.AccessMask,$hit
        }
    }
}
```

## 通常保存先の ACL 問題

#96 では普段の `%LOCALAPPDATA%` の ACL 検査が `unknown access` となりました。[storage.area](../scripts/acceptance/storage.py) は `ShogiAT` の有無にかかわらず親を検査します。拒否された場合は `python.txt` の保存、承認履歴の読書き、`folders.json` の登録・照合、`work` の作成・使用、`runs` への照会・台帳・結果保存に影響します。明示指定や `-ShowPython` で起動できても、通常領域を再利用できた証拠にはなりません。

**任意の読取診断**　原因 ACE は未特定です。必要なときだけ一般権限で次を実行します。パス、氏名、SID 全体や ACL 全文を公開しないでください。所有者一致、DACL の種別、継承フラグ、マスク、本人・SYSTEM・管理者・OWNER RIGHTS・その他の区別だけを確認します。

```powershell
& {
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $acl = Get-Acl -LiteralPath $env:LOCALAPPDATA
    $raw = [Security.AccessControl.RawSecurityDescriptor]::new($acl.GetSecurityDescriptorBinaryForm(), 0)
    "本人所有=$($raw.Owner.Value -eq $me) DACLあり=$($null -ne $raw.DiscretionaryAcl)"
    foreach ($ace in $raw.DiscretionaryAcl) {
        $group = switch ($ace.SecurityIdentifier.Value) {
            $me { '本人' }
            'S-1-5-18' { 'SYSTEM' }
            'S-1-5-32-544' { 'Administrators' }
            'S-1-3-4' { 'OWNER RIGHTS' }
            default { 'その他' }
        }
        '{0} {1} {2} 0x{3:X8}' -f $group,$ace.AceType,$ace.AceFlags,$ace.AccessMask
    }
}
```

AT2d への引継ぎは、検査失敗箇所と理由の匿名化、実測した ACE の回帰試験、親からの置換・削除を許さない安全な保存条件の確認です。設定先の転送も別に照合します。通常環境の権限変更や一律緩和は行いません。AT2d の通常実行を有効にする前に、本人の通常保存先で設定・履歴を保存し、新しい端末から再利用できることを確認します。
