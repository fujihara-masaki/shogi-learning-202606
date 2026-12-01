# L2b-1b 固定stdioによる1 turnの実行準備

このDraftは固定stdioによる準備実装です。 `--live-worker` はWindowsでも `live_windows_tool_isolation_unverified`（終了3）で停止します。実アカウントのusage、実行承認、推論は未実施です。Wikipedia取得、定跡抽出、Seed変更、独立レビュー、artifact適用、修正turn、controllerからのGitHub書き込みは対象外です。

## 固定した依存と今回の条件

| PR | head ref | SHA |
| --- | --- | --- |
| #78のbase | `claude/clever-hopper-bphezm` | `49e45f45bd03bb958cfef1088f1fa44b67c15cdd` |
| #78 | `codex/wikipedia-seed-loop-foundation` | `b438609f4bd7c04ff812d64e7de74718b935a39f` |
| #79 / P | `codex/opening-seed-loop-poc-plan` | `d9299b4d897849c218695f0cf1d5057e43e30af2` |
| #80 / L | `codex/opening-seed-loop-l2b0` | `75718764a5794321a55b9b01f130a1c1eb4480f5` |
| #81 / U | `codex/opening-seed-loop-live-usage` | `7e9d505b1b410e8512a96fd4d7738012308c5ba3` |

- Pの計画書Git blob実byte SHA-256は `bfe9187863c66828c3f7edee175ee1b718a37651c6b213db9e031b748e076924`。[固定P](https://github.com/fujihara-masaki/shogi-learning-202606/blob/d9299b4d897849c218695f0cf1d5057e43e30af2/docs/opening-seed-loop-poc-plan.md)
- Uの操作説明Git blob実byte SHA-256は `3c9d31b83ece854f5d77f2c2489fd9cbb08818ea5b8a99c16366271b3f53569f`、usage契約hashは `4a7a3cd710a5a8dfd3e7c2264e2f46ce0656993174802fa33f925ac41d4385f0`。[固定U](https://github.com/fujihara-masaki/shogi-learning-202606/blob/7e9d505b1b410e8512a96fd4d7738012308c5ba3/docs/opening-seed-loop-poc-operating-decisions.md)
- 固定taskは `seed-loop-smoke`。1 checkoutにつき同時worker 1、turn予約上限1、修正0。後続のtask累計修正上限2（初回除外）を契約に記録します。模擬経路は固定pinへの結合までを扱います。将来のliveで必要な状態・refの副作用直前の再照合は、今回の拒否入口の先には実装していません。
- 固定入力は「次の文字列だけを出力してください：SEED_LOOP_SMOKE_OK。ツールを使わないでください。」。最終assistantメッセージ1件の `final_answer` を `SEED_LOOP_SMOKE_OK` と完全一致で比較します。前後の空白や改行も拒否します。通常repo・任意入力を使わず、専用sandboxディレクトリと固定fixtureを使用します。
- モデル候補は固定版catalogの `gpt-5.6-luna`、provider `openai`、effort `low`、`serviceTierForTurn: "default"`（標準）です。catalog記載は個別アカウントでの提供を確認したことにはなりません。将来はpinした `model/list` 等の読み取りを別途許可して提供条件を検証する必要があります。今のallowlistに `model/list` は含まれません。
- #81の案B監視と既存のraw監査・正規化・予算判定を使用します。試験の初期設定は架空のprimary 10080分・secondary明示nullです。既存A/Bの既定とWindows 2026-11-28 JSTの読取専用受入はそのままです。過去の1%や承認は今回の入力に使いません。
- 絶対使用済み割合25%以上で新規開始と成果採用を保留します。実行中25〜30%未満は現turnをdrainし、値が戻っても新stage禁止をラッチします。30%以上または監視不明・条件変化なら中断・隔離します。
- UTC wall clockで承認期限・snapshotの未来、120秒鮮度、reset跨ぎを検査します。monotonicでpoll開始間隔15秒、usage一連の応答上限15秒、turn開始送信をキューに入れる直前から最大120秒、中断判断から終端確認上限30秒を管理します。保存、スケジューリング、通信・provider計測の遅延はあり得ます。割合は消費の厳密上限を表しません。

`contract` のhashはこの設定と各pinを結合します。模擬候補は実装・文書・fixtureの作業コピー、試験実行ID、観測、所有終了、アカウント/routingとpermission監査を追加で結合します。実行候補と承認は新しい `seed-loop-worker-test-candidate` / `seed-loop-worker-test-approval` v1、scope `fixed-stdio-one-turn-test-only` です。試験用の明示確認から最大24時間で、旧診断承認・別task/実行ID・未承認候補は利用できません。実行中の証拠・条件不一致は旧試験承認の再利用を拒否します。

## 固定版のAPIと実接続保留の根拠

公式タグ `rust-v0.167.0` のpeeled commit `086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a` に固定しました。生成schema、TypeScript、Rustソースを静的に照合しました。[固定版ソース](https://github.com/openai/codex/tree/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs)

| メソッド／イベント | 確認内容 |
| --- | --- |
| `initialize` / `initialized` | `experimentalApi=false`、`requestAttestation=false`。テストversionマーカーを検証します。実CLIバイナリの版証明には使えません。 |
| `account/read` / `account/rateLimits/read` | `refreshToken=false`、`supportsLunaReserve=false`、`excludeResetCreditDetails=true`。同じstdioでusageの前後に account/read。ChatGPT／plan／routing HMACとusage account HMACを#81の監査で比較します。通知からsnapshotを構築しません。 |
| `thread/start` | `approvalPolicy=never`、`sandbox=read-only`、`ephemeral=false`、固定cwd/model/provider/effort。レスポンスのsandbox（`readOnly`、`networkAccess:false`）、設定、履歴パスの有無を模擬照合。新規専用threadの空履歴を `thread/read` で確認。 |
| `turn/start` | `threadId`、固定のtext input、`clientUserMessageId`、明示sandbox/approval/model/effort/標準tier。Rustは `start_or_steer_turn` を呼びます。client IDは入力の属性であり、重複排除の保証を確認できません。一度だけ送信します。 |
| `turn/interrupt` | 既知の `threadId` と `turnId` を指定。Rustはactive IDを検査し、通常は `TurnAborted` で空objectを返します。空objectは終端の代わりに使いません。 |
| `turn/completed` / `thread/read` | 通知はthread IDとTurn。通知がRPC応答より早い場合はturn IDが照合できてから利用。 `includeTurns=true` のfull履歴で1 turn、client ID、固定入力、終端、許可済みitemを確認します。ロードできない履歴や `inProgress` は停止。実プロセス再起動時に完全履歴が常に読める保証は確認できていません。 |
| item・server request | methodとidを持つserver requestをRPC応答として扱いません。ツールitem、未対応イベント、過大フレーム、飽和は停止・隔離します。 |

固定版のread-only filesystem既定はrootに読み取りを許します。 `approvalPolicy=never` は承認の方針であり、無承認で動作可能なツールの一律無効化ではありません。catalogの候補モデルはshell tool typeを持ち、tool registryは別のfeature/configで組み立てられます。 `disabledPluginIds` の応答フィールドはcapability filterを保証しません。一部の環境制御はexperimentalであり、今回のcapabilities制約下で全ツール、MCP、外部連携、shell、subagent、ファイル、Web検索の無効化と実Windowsでのデータ隔離を確認できません。固定promptや後追いのtool event検出では開始前の隔離を証明できないため、live workerを保留します。

実通信用のlauncher、live専用TTY承認、実アカウントの監視との結合、実GitHub refのruntime照会、実Windows上のsandbox・tool隔離、ローカル履歴の保存先と完全性、provider側の終端はいずれも今後の確認範囲です。模擬経路の `path` はfixture値です。将来のliveでは通常のApp Server履歴をローカルで保全し、対象の保存場所と権限を確認してから着手する必要があります。既存CODEX_HOMEの認証移動・変更は不要です。

### 確認資料のGit blob実byte SHA-256

下表の相対パスは固定commitの `codex-rs/` 配下です。 `schema/json/v2/` と `schema/typescript/v2/` は `app-server-protocol/` 配下です。initializeとusageの生成資料は既存Uのhashを継承します。

| パス | SHA-256 |
| --- | --- |
| `schema/json/v2/ThreadStartParams.json` | `e9c6d3cc18d049bfbc0249add3808fb8e5a27e1a0b5a423767aafbc3859a9428` |
| `schema/json/v2/ThreadStartResponse.json` | `dfacf835b6b46a9f087b3e89a81f44f1ed0620518a7a957a3d06681bd86b6944` |
| `schema/json/v2/ThreadReadParams.json` | `dfe040c6ac71d30795b8be3f3ff232e66f362a37f883b491e5d1ea367f470db4` |
| `schema/json/v2/ThreadReadResponse.json` | `4b1a0bb5d6896a5ef1c03045e35ca262b21471e07d4e322d874995b6fd31c094` |
| `schema/json/v2/TurnStartParams.json` | `4e25cd48986f73e600d9949a055ddb994a75b4a38790e935274646f0fece00ad` |
| `schema/json/v2/TurnStartResponse.json` | `b75b88c2f507685b948d06166b5436678fd320c9878883d97f5a17f620a25116` |
| `schema/json/v2/TurnInterruptParams.json` | `6dff382dae73d1dbc58406ed045605f647e7a49660e2540fbd2c6c24d60c5f2b` |
| `schema/json/v2/TurnInterruptResponse.json` | `531de6be06fe979b5963f249bab82498a175e614bf65ac12fb2e849dfe60bcf1` |
| `schema/json/v2/TurnCompletedNotification.json` | `00b691508bb0187ecc5f080bb1608add7137672698daed6922967ad90bcb16e1` |
| `schema/json/v2/ItemCompletedNotification.json` | `0bbb11679b32e39a58546d3b532ccae2c1f8f9051a20ce2b4947edb84fc35f08` |
| `schema/json/v2/ModelListParams.json` | `de29a536c00a5b8f46f34dba417dabd93365305571a8ed200e33bea85db68b5a` |
| `schema/json/v2/ModelListResponse.json` | `2fb387a2ed258fc74258828ea342d68f89ce4e8e22cd0329ca59d2b423f9108b` |
| `schema/typescript/v2/ThreadStartParams.ts` | `0303dcced2de5d056ba552a810dde3cf5d5cf699da9353abdfc788599829881c` |
| `schema/typescript/v2/ThreadStartResponse.ts` | `2ecc3c074f9f4092ee0e8703e9c2bcecbe9544cf70663c15e82b325a1fd2efcf` |
| `schema/typescript/v2/ThreadReadParams.ts` | `c24743cb5655b4c71a853a2a290412d78e1a27e0278f2a0cde9bd9d9b78118a8` |
| `schema/typescript/v2/ThreadReadResponse.ts` | `fca8c7190ea9b83a8b1b39fc2aa82b1c266878f04924cdf218e7a8d33c61bfe6` |
| `schema/typescript/v2/TurnStartParams.ts` | `abaede48b0df0c0c597dc120331b88558bf000630ddca49901cf015208bfff08` |
| `schema/typescript/v2/TurnStartResponse.ts` | `974c520197188b7399836fda0ef1b11e43df618d25295463d2e229e1efa88ffd` |
| `schema/typescript/v2/TurnInterruptParams.ts` | `643034c3d25c23c7700236d4d1ff16286565786d48148e85b0c4761fe46d3804` |
| `schema/typescript/v2/TurnInterruptResponse.ts` | `3994cb114b2c4a2e81ba3a349c3a7d1f13ce1b165776b2162b52c9a114c24bc4` |
| `schema/typescript/v2/TurnCompletedNotification.ts` | `1f56d73cb06876533fb224cd285634d3e090b21b647009be0e7c622937e40d3e` |
| `schema/typescript/v2/ItemCompletedNotification.ts` | `f995b1554728867f7464f6f26154e0a0a947f0e6b7b247bdcd24214484cfa836` |
| `schema/typescript/v2/ModelListParams.ts` | `9749040f93232fee23f044d307fd69eb08fea77eb6c56b1d04593d7533dd7bf4` |
| `schema/typescript/v2/ModelListResponse.ts` | `5969afbe718e9a6270fe1e4f58315d7dbffe2e2275973b9c93e5abb2e8daa675` |
| `schema/typescript/v2/ThreadItem.ts` | `3cb8211f7a24818527d5b9f2d77b1e606bcd164959f821f162611f7497a7d605` |
| `schema/typescript/v2/Turn.ts` | `6ca94cbd4890035e943056cac6d6d910285a412e34545697780d85993819a28f` |
| `schema/typescript/v2/TurnStatus.ts` | `c69049363f97e97844e9fc851f0cd4122da057ba1371de003a28c00ab7a6ef1a` |
| `schema/typescript/v2/SandboxPolicy.ts` | `f5a4b24c0de4945e77c1573306ae4cb98a29103a6c64ee23264dc9d35a977e85` |
| `schema/typescript/v2/Model.ts` | `dfd08785a85631da29a50f495b8271ef0f8b9f2f140ab69155debfeba2ea70cf` |
| `app-server-protocol/src/protocol/v2/thread.rs` | `f5a99bd250950ddaa3a07a8cae84e434c77d645650c11ec037e140945fa2c500` |
| `app-server-protocol/src/protocol/v2/turn.rs` | `198434210e6d0d9b11ddc842e499004a34184185ef19d80a47023056fa9c2a6b` |
| `app-server/src/request_processors/thread_processor.rs` | `a1e9934e1c7f3084f12b52e5cdbd56419b9a0261b9668dd8469078d8c3822ce2` |
| `app-server/src/request_processors/turn_processor.rs` | `63293d7e2073442d9d5df8c2c146041b28f8ab363c28a4304057ded7c179afb5` |
| `app-server/src/request_processors/catalog_processor.rs` | `a0beba234ce4e90dbd11d6f290bb91a35ce1975be4fddf18473de8f0b630a5d8` |
| `core/src/tools/spec_plan.rs` | `d2bc16c3fb57c9cb7459efff6723f8bd14fa079ab531de2afe0616d28a5bc2ce` |
| `models-manager/models.json` | `1384625c0b6b3e67d3c60da29becea2b017f2c283fc1e2d05b8edafb4698eb10` |
| `protocol/src/permissions.rs` | `ba815705a004571cb1772d9ae97c30075fc6e3ed16c1a1b151ad64c0d459e0dd` |

## 台帳、監視、中断、再開

保存先は `.seed-loop/live-worker/test/tasks/seed-loop-smoke/`。実行IDを運用引数にせず、anchor作成時に一度だけ割り当てます。 `anchor.json` と `checkpoint.json` はv1 envelope。 `journal/` に連番、前レコードhash、状態hash、累計を保存します。 `evidence/` はv1 envelopeで、監査ID、時刻、raw分類（正規化前の許可済み項目のみ）、usage値と判定、承認・境界・予約・終端・出力hashを保持します。 `owners/` は別プロセスのtoken付き所有記録とcleanup結果です。dumpや生のエラー本文は保存しません。IDや試験fixtureのtraceを含むディレクトリ全体を公開しないでください。

`worker.lock` は別controllerを排他し、 `publication.lock` は予約・pause・境界の記録を直列化します。stdioの応答待ちはpublication lockの外です。副作用前にintentを書き、 `turn/start` の予約時に一度だけ累計を消費します。保存後に前提が失効した場合も、予約済みattemptを返却しません。予約書き込み前に失効した場合は累計0です。台帳の一部が欠けると新規処理を拒否します。別checkoutを跨ぐ排他はありません。単一の専用checkoutで使用する設計です。台帳を完全に消した場合や同一ユーザーが全ファイルを整合するよう書き換えた場合の耐性はありません。

1本の長寿命stdioをrequest IDで多重化します。usageの前後のaccount/readを同じtransportで行うため、監視とturnのprocess間同一性を仮定する必要がありません。usageとturnのdeadlineを別々に管理します。フレーム64 KiB、受信キュー64、送信キュー16、保留RPC 8、通知合計256を上限とします。途中断片は成果候補にしません。usageのraw全体、stderr、RPC error本文も保存しません。

独立supervisorがLinux subreaper/pidfdまたはWindows Job Objectを使い、controller pipeのEOFで所有プロセスを終了します。強制終了後にusage監視やremote interruptを継続する仕組みはありません。EOF時にlocalが終了しても、remote terminalは別途照合します。孤立した履歴の不在から未実行を推定しません。単一リクエストのinterrupt intentや結果書き込みに失敗しても、既知の同一turnの中断を優先します。結果の採用には証拠保存と所有終了が必要です。

| 状態／条件 | 操作／遷移 |
| --- | --- |
| `initialized` / `preflight` | 観測・模擬候補・試験承認。fresh gate、pause確認後に `thread_reserved`。 |
| `thread_reserved` / `thread_created` | thread応答不明なら保留。作成済みなら空履歴と別のfresh gateを照合し `turn_reserved`。 |
| `turn_reserved` / `in_progress` | 初回予約1。pauseまたは25〜30%未満ならdrain。30%・timeout・監視不明なら `stopping`。 |
| `stopping` / `result_unknown` | ID照合済みの場合のみinterruptを1回送信。終端が不明ならcleanupを別記録して保留。 `resume` は同じthreadの履歴を照合するだけです。 |
| `terminal_observed` | 完全履歴、出力契約、副作用itemなしの模擬証拠を確認。終了用fresh read、所有終了、最終境界の後に `completed` または `stopped`。 |
| `stopped`（予約前） | 原因を解消し、明示resumeでfresh gate。必要なら新しい模擬候補と承認を使用。 |
| `stopped`（健全な成功候補、pauseまたは25%） | 別controllerで明示resume。fresh gateを再実行して同じ候補を採用できます。turn/start増分0。 |
| `stopped`（予算停止、失敗、異常、隔離） | 出力の再採用と新turnを拒否。1 turnの累計を維持します。 |
| `completed`（完了確定済み） | `status` は完了記録を表示。 `start` と `resume` は `already_completed` で停止します。 |

## 固定stdioの操作

Python 3.12で専用checkoutのrootから実行します。CIでは認証不要の固定fixtureだけを使います。 `observe` は固定stdioで新しい模擬観測と未承認候補を作ります。 `approve` の `--confirm-test` はtest専用です。CLIやApp Serverのログイン状態を変更しません。

```powershell
$Task = 'seed-loop-smoke'
python -m scripts.seed_loop.live_worker contract
python -m scripts.seed_loop.live_worker init --test-origin --task $Task
$Candidate = (python -m scripts.seed_loop.live_worker observe --test-origin --task $Task) | ConvertFrom-Json
$Confirmation = 'APPROVE-TEST ' + $Candidate.candidate_hash
python -m scripts.seed_loop.live_worker approve --test-origin --task $Task --approval-id $Candidate.candidate_id --confirm-test $Confirmation
python -m scripts.seed_loop.live_worker start --test-origin --task $Task --approval-id $Candidate.candidate_id
python -m scripts.seed_loop.live_worker status --test-origin --task $Task
```

別ターミナルでpauseを要求できます。停止理由をstatusで確認し、完了未確定のtaskは別プロセスでresumeできます。

```powershell
python -m scripts.seed_loop.live_worker pause --test-origin --task seed-loop-smoke
python -m scripts.seed_loop.live_worker resume --test-origin --task seed-loop-smoke --approval-id $Candidate.candidate_id
```

| 状態・操作 | 終了コードと結果 |
| --- | --- |
| 完了確定済みの `status` | 台帳と参照証拠が健全なら0。過去の `phase=completed`、attempt 1・repair 0、pauseの有無を表示します。 |
| 完了確定済みの `start` / `resume` | 台帳と所有証拠を検証後、3と `reason=already_completed` を返します。承認IDの有無・期限やpauseの有無によらず、完了記録を保存したまま通信なしで停止します。 |
| 成功済みturnを保持する完了未確定の `resume` | 試験承認、全証拠と所有終了、fresh usageの照合がすべて通れば0で完了確定します。停止条件は3です。新しい `turn/start` は発行されません。 |

入力・OS lock・保存・証拠の検証に失敗した場合は終了2です。 `status` が示すのは記録済みの情報です。未承認の設定見本は文書用です。 [設定見本](opening-seed-loop-l2b1b.example.json)

## Windowsでのレビュー後の確認

このHEADでWindows利用者が安全に確認できる範囲は、ref・blob・模擬動作・live拒否です。実接続は隔離条件を実装・確認した別HEADで受け入れます。このHEAD上で実観測や実行承認を作る必要はありません。既存の通常checkout、 `windows-usage-routing`、過去の失敗sessionは別途保全してください。

PowerShell 7で、対象DraftのheadをGitHubから取得して別checkoutを用意します。各親の最新のref/SHA、Draft・未マージ・auto-mergeなしを上表と確認した後に進みます。

```powershell
$Repo = 'fujihara-masaki/shogi-learning-202606'
$Branch = 'codex/opening-seed-loop-live-worker'
$Checkout = Join-Path $env:USERPROFILE 'Documents\shogi-l2b1b-worker'
foreach ($Number in 78..81) {
    gh api "repos/$Repo/pulls/$Number" --jq '{number,head_ref:.head.ref,head_sha:.head.sha,base_ref:.base.ref,base_sha:.base.sha,state,draft,merged,auto_merge}'
    if ($LASTEXITCODE -ne 0) { throw 'Parent lookup failed' }
}
$DraftNumber = gh pr view $Branch --repo $Repo --json number --jq '.number'
if ($LASTEXITCODE -ne 0) { throw 'Draft lookup failed' }
$New = gh api "repos/$Repo/pulls/$DraftNumber" | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or -not $New.draft -or $New.state -ne 'open' -or $New.merged -or $New.auto_merge -or
    $New.base.ref -ne 'codex/opening-seed-loop-live-usage' -or
    $New.base.sha -ne '7e9d505b1b410e8512a96fd4d7738012308c5ba3') { throw 'Draft or base mismatch' }
git clone --branch $Branch "https://github.com/$Repo.git" $Checkout
if ($LASTEXITCODE -ne 0) { throw 'Clone failed' }
Set-Location $Checkout
if ((git rev-parse HEAD) -ne $New.head.sha) { throw 'HEAD mismatch' }
py -3.12 -m venv .venv
$Python = Join-Path $Checkout '.venv\Scripts\python.exe'
& $Python -c "import hashlib,subprocess; refs=[('d9299b4d897849c218695f0cf1d5057e43e30af2:docs/opening-seed-loop-poc-plan.md','bfe9187863c66828c3f7edee175ee1b718a37651c6b213db9e031b748e076924'),('7e9d505b1b410e8512a96fd4d7738012308c5ba3:docs/opening-seed-loop-poc-operating-decisions.md','3c9d31b83ece854f5d77f2c2489fd9cbb08818ea5b8a99c16366271b3f53569f')]; assert all(hashlib.sha256(subprocess.check_output(['git','cat-file','blob',ref])).hexdigest()==expected for ref,expected in refs)"
if ($LASTEXITCODE -ne 0) { throw 'Blob hash mismatch' }
& $Python -m scripts.seed_loop.live_worker start --live-worker --task seed-loop-smoke
if ($LASTEXITCODE -ne 3) { throw 'Expected live hold' }
& $Python -m unittest discover -s scripts/tests -p test_seed_loop_live_worker.py -v
```

live拒否の期待値は `phase=held`、 `reason=live_windows_tool_isolation_unverified`、 `worker_connected=false`、 `worker_start_permitted=false`、終了3です。live用台帳や新しいsessionは生成しません。上記の利用者向けPowerShell手順は開発環境の実Windowsでは未実行です。模擬試験の証拠は上記test領域にのみ保存します。

今後のWindows実接続受入では、隔離確認済みの版で公式schemaと追加fieldを照合し、利用者本人の新観測、新診断承認、新規1 turn専用の実行承認、fresh readを順に検査します。15秒未満で自然終了した場合はpoll未観測として記録し、追加turnを実行しません。実中断、強制終了、provider停止は模擬から実績に移しません。

## 検証と受入

1. **実装受入**。専用unittest、全foundation、既存full profile、Linux／Windows Draft CI、コードレビュー。
2. **Windows実接続受入**。利用者による後日の別工程。現在は隔離未確認で保留。
3. **Wikipedia Seed 1件PoC**。未開始。

```text
python -m unittest discover -s scripts/tests -p test_seed_loop_live_worker.py -v
python -m unittest discover -s scripts/tests -v
python -m scripts.seed_loop validate --profile full --run-id l2b1b-final
```

試験は本番と分けた固定stdio、実OS lock、所有プロセス、実ファイルを使用します。実アカウントの認証・推論・sandbox・providerの終端は検査対象外です。時刻境界の一部は注入時計と同期eventで進めます。実Windowsの隔離未確認のため、実行承認連携、実CLI版照合、live親ref照合の受入ケースは保留です。同様に、全ての強制終了位置・ストレージ故障を個別に網羅する試験は今回の範囲に含めていません。
