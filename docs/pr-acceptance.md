# PR の照会・一括承認・撤回と独立コピー・依存の準備

[受入試験自動化計画](pr-acceptance-automation-plan.md)の AT2b です。**`-PrepareOnly` は独立コピーと初期検査まで、`-PrepareDependencies` は新規コピーを作って依存の準備まで**進みます。 番号だけなら照会、`-ReviewAndRun` は承認の保存・再利用までです。いずれも対象アプリの試験は未実施、受入は未判定です。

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
| 0 | 照会完了（未承認を含む）、発行・再利用・撤回成功、設定・実体確認成功、または指定した範囲の準備完了。閉鎖・マージ済みの照会では履歴を読みません |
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

### 依存を準備するとき

`-PR 123 -PrepareDependencies` は毎回、新しい実行 ID で上記の初期検査から始めます。`-PrepareOnly` のコピーは流用しません。管理用 Python は従来の信頼済み venv を直接指定できます。Node と npm は PATH 上の同じ信頼済みの場所に置きます。Node は 20.19 以上の20系、22.13 以上の22系、24以上、npm は9以上です。初回の実機確認には Node 24 系を推奨します。

**許可の境界**　`isolated-1` は独立 clone、PyPI、npm registry、Playwright 配布元と導入処理を含みます。AT2b ではそのうち [管理側で照合する3ファイル](../scripts/acceptance/resolution.py) が #96 マージ時の SHA-256 と一致する場合だけ続行します。要件や lock が変わる PR は一度保留します。変更内容を管理側でもレビューし、取得元・処理・許可範囲を広げる場合は準備条件を改版して再承認します。信頼できない PR は承認しないでください。Job は同じアカウントで実行する任意コードの隔離機能を持ちません。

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

**GitHub API の利用制限**　変更ファイル11件（1ページ）で版が変わらない固定応答では、同梱 pip 前の再照合により依存準備1回の要求数が45から49に増えました。認証なしでの再試行は制限にかかり得ます。AT2d までに、同一実行・同一 head SHA のコミットから取得した tree の再利用を検討します。PR の状態・両先端・全変更・本人・承認履歴の再照合を維持し、更新や取得不能で停止することを試験します。

### 結果と手動整理

`runs\<実行ID>` の `result.md` と端末で、理由・次の操作・停止状態を確認します。`result.json` と最終 `ledger.json` が一致し、**記録 確定、終了0、独立コピー・初期検査完了または依存準備完了**のときだけ準備完了です。対象アプリの試験は未実施・受入未判定です。実行 ID、`review_id`、承認版 `expected`、実測版 `local`、API の再照合 `observations`、実体・所有確認 `objects` を照合できます。ファイルの欠落や不一致、未確定は成功に数えません。

- 失敗時は最初の理由を確認します。終了6、7、最初の原因の順で優先します。Ctrl+C や時間切れでは今回の子だけを停止します。`.preparing` が残った場合は前回の停止を確認できるまで再実行しません。ログの PID やポート番号だけで停止せず、別の待受には触れません。
- **コピー・証拠の自動削除はありません。** 作業を戻すには準備を止め、照会と従来の手動準備に戻ります。失敗・中断時もまず証拠を保全し、他の作業やプロセスが使っていないことを確認します。停止が不明なら保留します。異常終了後の `.preparing` は前回の終了を確認してから別名で保管します。
- 整理する場合は本人が台帳の実行 ID、`work` 直下の該当1件、所有者、実体、リンクや予期しない変更がないことを再確認し、不要になったそのコピーだけを手で整理します。`runs`、`reviews`、設定、管理用 venv、通常用・既存受入用、他の実行は残します。生の証拠はローカル限定です。共有内容は SHA、終了コード、件数、判定、個人情報を除いた理由に絞ります。

## Windows 11 受入手順

Windows 11 の一般権限で Windows PowerShell 5.1 を使います。信頼済みプロジェクトのルートで開き、PR 番号と PR 本文の最終 head を指定します。各回は同じウィンドウで番号順に貼り付け、各段階の `OK` を確認します。エラー・スキップ・件数不一致があればそこで停止します。PS1 の取得、実行ポリシーや通常設定の変更、実 PR の承認は不要です。

既存の管理用 `backend\.venv`（Store 版 Python 3.12.10、同梱 pip 25.0.1）、Git for Windows、Node.js 24 系と npm、固定 NTFS ドライブの TEMP に空き4 GiB 以上が必要です。既存の作業ツリーは切り替えません。

- **A** は新しいウィンドウで **1 → 2 → 2.5 → 3 → 4A**。GitHub からの対象版取得後に、実 Python の親・子・孫、次に同梱 pip を各1件実行します。外部依存の取得と練習は行いません。
- **B** は A 合格後、別の新しいウィンドウで **1 → 2 → 2.5 → 3 → 4B**。新規フォルダーに同じ head を再取得します。先行2件を含む183件で、A の結果は加算しません。実取得には PyPI、files.pythonhosted.org、registry.npmjs.org、cdn.playwright.dev と転送先への HTTPS 通信が必要です。

**1　実行環境と対象版**

```powershell
$at97 = @{ Step = 0 }
& {
    $ErrorActionPreference = 'Stop'
    if ($PSVersionTable.PSVersion.ToString(2) -ne '5.1') { throw 'Windows PowerShell 5.1 が必要です' }
    $at97.Ref = 'refs/pull/' + (Read-Host 'PR 番号') + '/head'
    $at97.Sha = Read-Host '最終 head（40桁）'
    if ($at97.Ref -notmatch '^refs/pull/[1-9][0-9]*/head$' -or $at97.Sha -cnotmatch '^[0-9a-f]{40}$') { throw '番号・SHA 不正' }
    $at97.Env = Get-ChildItem Env: | Sort-Object Name
    $at97.Here = (Get-Location).Path
    $at97.Py = (Get-Item -LiteralPath '.\backend\.venv\Scripts\python.exe').FullName
    $check = "import sys,ensurepip; print(sys.version,ensurepip.version()); sys.exit(sys.version_info[:3] != (3,12,10) or ensurepip.version() != '25.0.1')"
    & ($at97.Py) -I -S -B -c $check
    if ($LASTEXITCODE) { throw 'Python 3.12.10・同梱 pip 25.0.1 を確認してください' }
    $node = node.exe --version
    if ($LASTEXITCODE -or $node -notmatch '^v24\.') { throw 'Node.js 24 系が必要です' }
    Get-Command -Name @('git.exe','npm.cmd') -CommandType Application | Out-Null
    $at97.Step = 1
    "1 OK  $node"
}
```

**2　専用フォルダーの作成と ACL 確認**

```powershell
& {
    $ErrorActionPreference = 'Stop'
    if ($at97.Step -ne 1) { throw '手順1を確認してください' }
    $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($env:TEMP))
    if ($drive.DriveFormat -ne 'NTFS' -or $drive.DriveType -ne 'Fixed' -or
        $drive.AvailableFreeSpace -lt 4294967296) { throw 'TEMP の種類・空き容量を確認してください' }
    $code = @'
import base64, pathlib, sys, tempfile
folder = pathlib.Path(tempfile.mkdtemp(prefix='AT2b-', dir=sys.argv[1])).resolve(strict=True)
print(base64.b64encode(str(folder).encode('utf-8')).decode('ascii'))
'@
    $s = & ($at97.Py) -I -S -B -c $code $env:TEMP
    if ($LASTEXITCODE -or !$s) { throw '専用フォルダー作成失敗' }
    $d = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($s))
    $acl = Get-Acl -LiteralPath $d
    $sid = [Security.Principal.SecurityIdentifier]
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    if (!$acl.AreAccessRulesProtected -or $acl.GetOwner($sid).Value -ne $me) { throw '継承・所有者不一致' }
    if ((Get-Item -LiteralPath $d).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw '再解析ポイント' }
    foreach ($r in $acl.GetAccessRules($true,$true,$sid)) {
        if ($r.IdentityReference.Value -notin @($me,'S-1-5-18','S-1-5-32-544','S-1-3-4')) { throw '想定外の ACL' }
    }
    $at97.Dir = $d
    $at97.Step = 2
    "2 OK  確認先（ローカル限定） $d"
}
```

**2.5　Git 初期化前の確認**

```powershell
& {
    $ErrorActionPreference = 'Stop'
    if ($at97.Step -ne 2) { throw '手順2を確認してください' }
    if (@(Get-ChildItem -LiteralPath $at97.Dir -Force).Count) { throw '確認先が空ではありません' }
    $names = 'GIT_DIR','GIT_WORK_TREE','GIT_COMMON_DIR','GIT_INDEX_FILE',
             'GIT_OBJECT_DIRECTORY','GIT_ALTERNATE_OBJECT_DIRECTORIES'
    foreach ($name in $names) {
        if ($null -ne [Environment]::GetEnvironmentVariable($name)) { throw "$name 設定あり。中止" }
    }
    $at97.Step = 25
    '2.5 OK  空フォルダー・Git 環境変数6件を確認'
}
```

**3　PR の取得と固定資材の照合**

```powershell
& {
    $ErrorActionPreference = 'Stop'
    if ($at97.Step -ne 25) { throw '手順2.5を確認してください' }
    $at97.Step = 0
    $d = $at97.Dir
    $repo = 'https://github.com/fujihara-masaki/shogi-learning-202606.git'
    git.exe -C $d init -q '--template='
    if ($LASTEXITCODE) { throw 'Git 初期化失敗' }
    git.exe -C $d fetch '--depth=1' '--no-tags' '--no-recurse-submodules' $repo $at97.Ref
    if ($LASTEXITCODE) { throw 'PR 取得失敗' }
    $rev = git.exe -C $d rev-parse --verify FETCH_HEAD
    if ($LASTEXITCODE -or $rev -cne $at97.Sha) { throw '最終 head 不一致' }
    $tip = git.exe ls-remote --exit-code $repo $at97.Ref
    if ($LASTEXITCODE -or ($tip -split '\s+')[0] -cne $rev) { throw 'PR 更新を検出' }
    $files = 'scripts','tests/acceptance','backend/requirements.txt','frontend/package.json','frontend/package-lock.json'
    git.exe -C $d -c 'core.autocrlf=false' checkout $rev '--' @files
    if ($LASTEXITCODE) { throw '展開失敗' }
    & ($at97.Py) -I -S -B (Join-Path $d 'tests\acceptance\dependencies_demo.py') --check-materials
    if ($LASTEXITCODE) { throw '固定資材の ACL・SHA-256 不一致' }
    $at97.Step = 3
    "3 OK  $rev"
}
```

**4A　先行2件だけ実施して停止**

```powershell
& {
    $ErrorActionPreference = 'Stop'
    if ($at97.Step -ne 3) { throw '手順3を確認してください' }
    $at97.Step = 0
    $py = $at97.Py
    Push-Location -LiteralPath $at97.Dir
    try {
        & $py -I -S -B .\tests\acceptance\windows_suite.py --preflight-only
        if ($LASTEXITCODE) { throw '先行2件未完了。ここで停止' }
    } finally {
        Pop-Location
        $after = Get-ChildItem Env: | Sort-Object Name
        if (Compare-Object $at97.Env $after -Property @('Name','Value')) { throw '環境変数に差分あり' }
        if ((Get-Location).Path -ne $at97.Here) { throw '現在位置が変化' }
    }
    "A 完了  先行2件のみ  $($at97.Sha)  環境・現在位置不変  終了0"
}
```

**4B　全件合格後に AT2a と AT2b を実施**

```powershell
& {
    $ErrorActionPreference = 'Stop'
    if ($at97.Step -ne 3) { throw '手順3を確認してください' }
    $at97.Step = 0
    $py = $at97.Py
    Push-Location -LiteralPath $at97.Dir
    try {
        & $py -I -S -B .\tests\acceptance\windows_suite.py --expected 183
        if ($LASTEXITCODE) { throw '専用テスト失敗・スキップ・件数不一致' }
        & $py -I -S -B .\tests\acceptance\prepare_demo.py
        if ($LASTEXITCODE) { throw 'AT2a 隔離練習未完了' }
        & $py -I -S -B .\tests\acceptance\dependencies_demo.py
        if ($LASTEXITCODE) { throw 'AT2b 依存実取得練習未完了' }
    } finally {
        Pop-Location
        $after = Get-ChildItem Env: | Sort-Object Name
        if (Compare-Object $at97.Env $after -Property @('Name','Value')) { throw '環境変数に差分あり' }
        if ((Get-Location).Path -ne $at97.Here) { throw '現在位置が変化' }
    }
    "B 完了  183件・両練習  $($at97.Sha)  環境・現在位置不変  終了0"
}
```

**合格条件**

- A は `--preflight-only` で `test_dependencies.ActualPython.test_python_normal` と `test_dependencies.ActualPython.test_bundled_pip_only_in_new_venv` が順に各1回成功し、「先行試験 2 件成功」「A 完了」を表示します。1件目の失敗・スキップ時は2件目も中止します。既存の `--probe-only` は実 Python 1件のみです。
- 先行2件では `home`、実体ごとの作成時刻・専用 Job 所属・停止、孫の待受解放を確認します。同梱 pip は導入前 `pip=absent`、導入後 `pip=local`、専用 venv 内1か所、初期配布物は pip 25.0.1 のみ、管理用 venv の既存ファイルは不変です。環境変数・現在位置不変、終了0が必要です。
- B は先行2件と残り181件が各1回、重複・不足・失敗・エラー・スキップ0件で「専用テスト 183 件成功（先行2件を含む）」を表示します。割込み・時間切れ、撤回・本人変更・保護先変更、head・base・全差分・コピーの変更は自動確認します。異常系の試験で意図した終了2も、試験自体は `ok` が必要です。
- AT2a は独立コピー2件、同じレビュー ID、追加承認0回、元の待受 `in_job=True`、新所有者 `in_job=False`、保護対象不変です。
- AT2b は Python・npm 依存を実導入し、Chromium と Headless Shell の両方を実取得して `149.0.7827.55` と照合します。専用 Job 所属と停止確認済み、記録確定、初回・比較元なし、追加承認0回、保護対象不変、環境変数・現在位置不変、「B 完了」、終了0を確認します。練習は使い捨て Git、固定応答、練習用承認とダミー DB を使います。**依存準備完了まで。対象アプリの試験は未実施・受入未判定です。**

**失敗時のみ**

- 画面の失敗箇所と手順2の確認先を保全します。実 Python の実行エラーは「標準エラー（ローカル限定）」に表示された `stderr.log` を確認します。各練習は開始時に表示された練習先の `ShogiAT\runs\<実行ID>` にある `result.md`、`result.json`、`ledger.json` と、該当する `logs`、`ShogiAT\work` を保全します。停止不明なら再実行・整理を保留します。
- 下記でログや結果ファイルを1件ずつ読めます。共有するのは SHA、A/B、版、件数、失敗した試験・工程、終了コード、所属・停止・解放、個人情報を除いたエラー要旨だけです。パス、アカウント、環境変数、ログ原文はローカルに留めます。

```powershell
Get-Content -LiteralPath (Read-Host '読み取るファイルのフルパス（引用符なし）') -Encoding UTF8 -Tail 60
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

補足 PR の候補は、検査失敗箇所と理由の匿名化、実測した ACE の回帰試験、親からの置換・削除を許さない安全な保存条件の確認です。設定先の転送も別に照合します。通常環境の権限変更や一律緩和は行いません。AT2d の通常実行を有効にする前に、本人の通常保存先で設定・履歴を保存し、新しい端末から再利用できることを確認します。
