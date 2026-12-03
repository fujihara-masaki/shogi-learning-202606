# L2b-1c 実推論環境の隔離方式

**判定は保留。** 次の検証先は Windows 11 Home 上の専用 VM（B5、第一検証構成は Windows ゲスト）。ホストの個人データ、通常 checkout・DB、台帳をゲストから切り離しやすく、ゲスト内で Windows の App Server とプロセス所有を検証できる。固定版・候補モデルのツール登録、およびゲスト内で推論に使う資格情報を実行主体から守る条件が未充足であり、VM 単体で live を許可できない。

## 1. 背景・範囲

#82 は固定 stdio で 1 turn の予約、監視、中断、終端照合、ローカル所有終了、停止・再開を実装した。本書では公式仕様と固定ソースを調査し、候補比較、隔離設計、受入試験、工程分割を示す。今回の変更はこの新規文書 1 件。OS ユーザー・ACL・VM・WSL の変更、既存認証の操作、実アカウントのモデル・usage 照会、実推論を実施していない。Wikipedia 取得、定跡抽出、独立出典レビュー、Seed 適用、修正、Draft PR の自動作成は後続工程。

「固定ソース確認」は Git オブジェクトの静的照合、「公式仕様」は下記の公開資料、「模擬試験」は既存 fixture または設計した将来の無害な試験、「実環境未確認」は実 PC・実契約・実バックエンドの未測定を示す。調査基準日は 2026-12-03 JST。固定版を実行して得た Windows 隔離証拠はない。

## 2. 固定依存と維持する契約

| PR | head ref | 固定 head | base ref / 固定 base |
| --- | --- | --- | --- |
| [#78] | `codex/wikipedia-seed-loop-foundation` | `b438609f4bd7c04ff812d64e7de74718b935a39f` | `claude/clever-hopper-bphezm` / `49e45f45bd03bb958cfef1088f1fa44b67c15cdd` |
| [#79] / P | `codex/opening-seed-loop-poc-plan` | `d9299b4d897849c218695f0cf1d5057e43e30af2` | #78 の head |
| [#80] / L | `codex/opening-seed-loop-l2b0` | `75718764a5794321a55b9b01f130a1c1eb4480f5` | #79 の head |
| [#81] / U | `codex/opening-seed-loop-live-usage` | `7e9d505b1b410e8512a96fd4d7738012308c5ba3` | #80 の head |
| [#82] / W | `codex/opening-seed-loop-live-worker` | `0048733219f18b232005e3d63f0cf7ede3572056` | #81 の head |

新 Draft の base と分岐点は W。開始時に GitHub の head/base ref と OID、全件 OPEN/Draft/未マージ/auto-merge 無効、Git の各 base→head の祖先関係を照合した。提出前に同条件と新規差分の親・変更範囲を再照合する。既存 PR の Ready 化、マージ、auto-merge、rebase、retarget、force-push は行わない。

| 固定文書 | Git blob 実 byte の SHA-256 |
| --- | --- |
| P [計画書](opening-seed-loop-poc-plan.md) | `bfe9187863c66828c3f7edee175ee1b718a37651c6b213db9e031b748e076924` |
| U [操作説明](opening-seed-loop-poc-operating-decisions.md) | `3c9d31b83ece854f5d77f2c2489fd9cbb08818ea5b8a99c16366271b3f53569f` |
| W [操作説明](opening-seed-loop-l2b1b.md) | `80166961dacf4ae4c3879add56c5b2b9339112d134d3fe6d55248784e65d75a6` |

- 絶対使用率 25% 以上で新規開始・成果採用を禁止。実行中 25% 以上 30% 未満では当該 turn の drain と新規 stage 禁止のラッチ、30% 以上・監視不明・条件変化では中断・隔離。poll 間隔 15 秒、usage read 全体 15 秒、鮮度 120 秒、turn 上限 120 秒、中断後の終端照合上限 30 秒、承認の最大有効期間 24 時間。期限は既存どおり wall clock と monotonic clock の役割を分け、観測後の reset 跨ぎと未来日時を拒否する。通信、計測、poll の遅延があり、30% は厳密な消費上限として保証できない。
- 1 task・1 worker・1 turn、repair 0、将来の累計 repair 上限 2。fail-closed、明示 `resume`、test/live 承認分離、証拠保全。完了済み task の `start/resume` は `already_completed`・終了 3。remote turn の終端証拠とローカル所有終了証拠は別フィールドで保持する。[W 操作説明](opening-seed-loop-l2b1b.md) [W1] [W4] [W5] [W6]
- 現在の `start --live-worker` は通信前に `phase=held`、`reason=live_windows_tool_isolation_unverified`、`worker_connected=false`、`worker_start_permitted=false`、終了 3 を返す。本 PR はこの拒否入口を維持する。[W1]

## 3. 固定版 Codex の調査

対象は CLI 0.167.0、タグ `rust-v0.167.0`、その peeled commit `086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a`。公開 Web は製品とプラットフォームの条件確認に用いる。固定版での設定・機能の採否は本節の Git blob を根拠とする。[固定タグ](https://github.com/openai/codex/tree/rust-v0.167.0) [固定コミット](https://github.com/openai/codex/tree/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a)

### 3.1 設定の解決と強制点

| 対象 | 固定ソースで確認した動作と境界 |
| --- | --- |
| 読み込み・優先順位 | ベースの優先順は system → enterprise bundle → 専用 home の user config → user profile → 信頼された project config → CLI/session flags → legacy managed file/MDM。無効レイヤーは merge 対象外。requirements は別途制約を適用し、App Server の config manager は CLI と request 由来の設定を再解決する。request config は CLI override 列の後ろに加わるため、broker は未定義の request config を拒否する。専用 home だけで system/managed/cloud/project の混入は防げない。許可したレイヤーと解決後の値を検査し、不明な managed 設定は保留する。[C1] [C2] [C3] [C43] [C44] |
| `read-only` / `:read-only` | 既定 filesystem は root の read 許可。OS が当該主体に許す読み取りは残る。既定でツール向け network は制限される。App Server 自身の認証、モデル・usage backend 通信は別の経路。read-only であっても App Server は専用 home 内に履歴等を書き得る。[C4] [C5] [C25] |
| `workspace-write` / `:workspace` | legacy は root の read に加え cwd、追加 writable roots と該当する temp を write 許可。設定で temp 系の除外、ネットワーク許可、保護 path の扱いが変わる。通常 checkout を cwd として与えない。system/profile と ACL で独立に writable 範囲を点検する。[C4] [C5] |
| `[permissions]` / `default_permissions` | named profile と built-in を解決し、`extends` を展開して filesystem/network policy にコンパイルする。filesystem の `read`、`write`、`deny`（`none` は legacy alias）、workspace roots・絶対 path・対応する相対 path/glob を解決する。restricted policy の path 解決は最長一致を採り、同じ深さでは deny が優先し、未マッチを拒否する。別途、明示 deny-read や alias の検査がある。glob・特殊 path の表現と強制範囲には backend 差がある。managed の許可 profile・deny-read と競合したら拒否し、legacy の表示への投影を実効 policy の証拠に使わない。[C3] [C4] [C5] [C6] |
| thread / turn | `thread/start.sandbox` と `turn/start.sandboxPolicy` は legacy override。後者は当該 turn 以降の状態にも影響する。named profile は起動設定の `default_permissions` から選択できるが、`thread/start.permissions` と `turn/start.permissions`、両方の `environments` / `runtimeWorkspaceRoots` は experimental。named 選択と legacy sandbox の同時指定は拒否される。明示 override と設定レイヤーで選択が変わるため、候補の named profile を W の明示 legacy override に足す設計は採らない。後続で named profile を使う場合は両 RPC の override 方針を改訂し、起動時・thread 応答・turn 前の実効設定を照合する。`experimentalApi=false` を維持する。[C3] [C7] [C8] [C9] [C10] [C11] |
| `networkAccess` / 外部 sandbox | legacy RPC の `networkAccess` から core の network policy を導出し、named profile は `network.enabled` と対応する proxy 設定を解決する。local executor の実効 backend が強制点。ExternalSandbox は Codex 自身の OS wrapper による隔離を期待できず、filesystem・egress は外部の OS/VM 側が強制する。hosted tool の通信は外部 sandbox の範囲外。B5 では Codex の内側の制限も残す候補とする。[C4] [C5] [C6] [C12] |
| Windows | 固定版は `windows.sandbox` による unelevated/elevated と MXC 選択経路を持つ。unelevated は WRITE_RESTRICTED のため split read と deny-read を直接強制できない場合に実行を拒否する。elevated 経路は read/write roots と deny を helper の ACL・制限トークンに渡し、ネットワーク設定には WFP の経路がある。MXC は availability、選択、配布物・実行環境の対応が前提。shell/exec の変換・起動、sandbox context 付き filesystem 呼び出し、App Server の host 側 RPC は別々に確認する。Home の実 build・配布バイナリ・各経路での強制範囲は未確認。[C12] [C13] [C14] [C15] [C16] |

### 3.2 モデルに渡るツールと制御

「完全無効化」は表記した経路の登録または入口を事前に閉じることを指す。全経路の判定にはモデルに送る inventory と dispatcher、App Server RPC、内部起動処理、backend 側を含む。catalog の `gpt-5.6-luna` 行には `shell_type=shell_command`、freeform `apply_patch`、text/image Web search の型がある。設定、モデル、extension、MCP、dynamic 定義から registry と request spec を組み立てるため、IPC の method allowlist だけではモデル側を制御できない。[C17] [C18]

| 機能 | 固定版での制御 | 判定と受入で必要な確認 |
| --- | --- | --- |
| shell/exec | `features.shell_tool=false` または model shell type disabled は core の shell 登録を抑止する。`unified_exec` だけを下げると one-shot が残り得る。別系統の `command/exec`、hook、shell snapshot、MCP 起動、apply_patch helper、extension がある。 | **部分制限**。core の `exec_command/write_stdin` 非登録、直接の RPC 拒否、実 OS の子プロセス制限を個別に検査する。[C17] [C19] [C20] |
| ファイル操作 | モデルの exec、apply_patch、view_image と、client からの `fs/*`、検索・添付入力は別経路。固定 broker の RPC・params allowlist と OS の主体別 ACL を併用する。`fs/*` processor は executor filesystem を呼ぶ。 | **部分制限**。名前付き profile を全 RPC の認可とみなせない。入力は固定 text のみ、任意 path/URL/attachment を拒否する。[C7] [C8] [C19] [C21] [C22] |
| apply_patch | registry はモデルの `apply_patch_tool_type.is_some()` で登録する。patch の承認と実行は sandbox-aware handler/runtime を通る。freeform 関連フラグだけで当該 catalog の登録を消す条件は確認できない。 | **部分制限**。W の bundled 候補を使う限り登録あり。書込み拒否が成功してもツール無しの条件は Fail。catalog override `model_catalog_json` の存在は確認したが、候補を変更した場合は remote 提供・fallback・その他の登録を再検証する別案。[C3] [C17] [C18] [C23] |
| 画像・ローカル参照 | `features.view_image=false` は core view_image を非登録にできる。入力画像/ローカル画像は別の RPC input 型。view_image handler は sandbox context で metadata/read を行う。 | **部分制限**。画像入力型と URL を broker で拒否し、別の filesystem 経路・extension も照合する。[C8] [C17] [C19] [C22] |
| Web 検索 | `web_search="disabled"` は有効な候補。config で legacy flag に優先し、実効 mode が Disabled なら hosted spec と standalone `web.run` の登録を抑制する。cached も backend 側の検索能力。 | **完全無効化（当該 2 経路、実効値が Disabled の場合）**。managed constraints、provider・モデル・拡張、backend 側の能力を別途照合する。ゲストの通信遮断だけで hosted search は止まらない。[C3] [C17] [C24] |
| MCP server/resource | per-server の enable、`enabled_tools` / `disabled_tools` は tool inventory を絞る。resource 関連 handler は server がある場合や Code Mode Only で登録され得る。plugin/host-owned Apps 等から server が合成される。 | **部分制限**。有効 server 数ゼロ、resource/refresh/OAuth RPC 拒否、Code Mode と extension 不在、stdio 子起動・remote 接続なしを検査する。[C17] [C20] [C26] [C27] |
| plugin・connector・apps | Plugins/Apps の features、plugin loader と server/catalog の組立、下層の app/connector 絞り込みがある。Apps feature は ChatGPT auth と組み合わせて有効になり得る。`disabledPluginIds` は選択された plugin に関する情報であり、全 registry の capability filter にはならない。 | **部分制限**。非導入・非継承、feature 無効、effective plugin/app/server/program の確認を併用。利用者の ChatGPT にひも付く外部サービスの backend 側操作を、固定版の全体設定で確実に禁止できるかは**未確認**。ゲスト外で実施される操作をゲスト ACL/egress では制御できない。[C7] [C17] [C19] [C20] [C27] |
| subagent | `features.multi_agent` と `features.multi_agent_v2`、モデルの multi-agent 宣言、V2 設定から決まる。`[agents] enabled=false` と両 feature の実効無効を候補とし、version=Disabled の解決を確認する。V2 有効が先に評価される。 | **完全無効化（core の直接登録経路、実効 Disabled の場合）**。extension・dynamic tools・別 thread RPC からの起動は別に閉じる。subagent は別 OS プロセスにならない場合もあり Job の件数で検出できない。[C3] [C17] [C19] |
| dynamic tools | `thread/start.dynamicTools` 自体が experimental。新規専用 thread、`experimentalApi=false`、動的定義・履歴継承・server request 応答の禁止で当該 client 供給経路を閉じる。 | **完全無効化（専用 client の登録経路）**。旧 thread の再利用、fork・追加 host extension、どのクライアントが応答できるかを別に検査する。[C7] [C11] [C17] [C28] |
| その他の組み込み・実験機能 | update_plan、同期/非同期 user input・message、request_permissions、clock/sleep、context、tool_search、Code Mode、追加 runtime、extension には個別条件があり、一部は model catalog のメタデータに依存する。 | **部分制限 / 未確認**。モデルに送る初回・更新後の定義、deferred の展開、起動時 background 処理まで確認する。固定版の安定 RPC で全能力を列挙し一括無効にできる仕様は確認できない。現在の W allowlist に inventory 証明 RPC はない。[C17] [C18] [C19] [C20] |

`approvalPolicy=never` は承認判断の指定。固定 prompt の禁止文と tool event 検出は行動抑制・事故時停止に使う。開始前の必須条件は、候補の実効 inventory と dispatch 制御の証拠、OS 側の独立強制、backend 側の操作範囲の根拠。安定 API だけで根拠を得られない場合は 1d 調査で保留し、実験 API、実行ファイルの改変、CLI 更新、別 API は承認を要する別案として扱う。[C7] [C8] [C11] [C17]

### 3.3 設定・認証の持ち込み防止

- `CODEX_HOME` は既存ディレクトリの絶対 path を bundle に保持する。専用 OS identity と fresh home、空の非 Git 作業ルート、全祖先の `.codex` / `AGENTS.md` / `AGENTS.override.md` や構成済み fallback を検査する。ユーザーの設定や profile、skills、hooks、MCP、plugins、plugins の skills/servers、管理設定を import しない。feature を抑制しても読込の全経路を保証できないため、取得元、content hash、実効設定、startup の動作を検査する。[C1] [C2] [C3] [C19] [C27] [C29] [C30]
- 親プロセスは allowlist 環境を明示して絶対パスの検証済み実行物を直接起動する。OS 必須値と専用 home/temp を最小限にし、既存のプロキシ override、`PATH` 注入、shell profile、Git/SSH agent・socket・設定、API key 変数、Credential Manager の既存ユーザー領域、ブラウザプロファイル、OneDrive を持ち込まない。`allow_login_shell=false` と `shell_environment_policy.inherit="none"` は追加制限。前者は login shell、後者は shell 子環境の制御であり、App Server 親プロセスや独自の MCP/hook 起動には親側の allowlist が必要。[C3] [C19] [C31]
- 固定版には専用 home の file と OS keyring、`auto` の fallback 等がある。Windows ゲストでは明示 `cli_auth_credentials_store="keyring"` を第一候補とし、保存先の backend、実効ユーザー、同一 SID のアクセスの意味と失敗時の挙動を架空資格情報で確認する。OS keyring は同じ権限で走るコードから推論用資格情報を守る証明にはならない。login/refresh 処理が持つメモリ・handle・ログを含め、実行可能な tool/child 側に別の SID・token、ファイル/credential 非アクセス、継承 handle なし、process の読取・debug 不可、ネットワーク拒否を強制するか、開始前に当該実行経路を閉じる。App Server 自身の権限で処理する tool が残ればこの分離は未達。auth file/token の内容の取得・表示・コピー・移送・公開を行わない。[C3] [C32] [C33] [O1]

### 3.4 認証・usage・モデル提供

1. **利用者本人のログイン。** 固定 CLI は ChatGPT OAuth のブラウザログインと device code を実装する。後続 1e で、専用 Windows ゲストの専用 identity と home で、本人が公式ログインを行い既存契約の同一 workspace を選ぶ。device flow は当該契約・設定で正規に利用できる場合の選択肢。ログイン専用運用でのみ必要な browser/callback/認証通信を開き、worker 起動前に閉じる。認証情報の受け渡しは公式 CLI のログインフロー内に留める。対応プランでの利用は公式仕様。現アカウントの entitlement、workspace policy、ゲスト keyring の動作は未確認。[C32] [C34] [O1]
2. **案 B と同一性。** 実行の同じ長寿命 App Server/stdio で `account/read(refreshToken=false)` → `account/rateLimits/read(supportsLunaReserve=false,excludeResetCreditDetails=true)` → `account/read(refreshToken=false)`。一組で上限 15 秒、ID 対応と前後の account/plan/routing の同一性、同じ process・backend・設定世代を照合する。routing object の 3 項目と usage account ID は U の HMAC 手順で比較する。欠落/null は区別し、同一 workspace と有効 HTTPS origin を要求する今回の live では object が得られなければ保留する。承認済みの routing/plan/account の変更、未知の形、bucket・期間・null/object の変化、ordinary usage・spend control の不明は停止。API が返す範囲の監視とし、旧観測、旧承認、別ゲスト/通常 home の usage は使用しない。限定された契約の根拠と HMAC は controller 領域で結合する。[固定 U](opening-seed-loop-poc-operating-decisions.md) [C35] [C36] [W2] [W3]
3. **モデル候補の照合。** 1e で、限定承認した read-only capability check に `model/list` を加える。`includeHidden=false`、`limit`、`cursor` を固定契約で扱い `nextCursor` まで読む。重複・欠落・非対応の `model`、`supportedReasoningEfforts` の `low` 欠落、固定 provider 不一致、標準 tier の解釈不明を拒否する。`serviceTierForTurn:"default"` が標準 speed を指すのは固定 RPC の規約であり、`model/list` の ID・tier の列挙だけで課金や権限を確定できない。startup provider で OnlineIfUncached の catalog を読むが、cache や bundled fallback を使い得る。応答には catalog の取得元・freshness の証明がないため、同一アカウント下で online catalog の取得と provider/entitlement を安全に確認できない場合は保留する。個別の routing、提供可否、live turn の受理は今回未確認。[C8] [C18] [C37] [C38] [C40] [C41] [C42]
4. **通信。** 固定 source の既定 ChatGPT origin と解決済み routing、usage・catalog・Responses、必要な認証更新/構成取得を区別する。`chatgpt.com` backend と `auth.openai.com` issuer は候補で、routing、redirect、workspace requirements、OAuth 更新の実効依存を審査して確定する。proxy で TLS を終端せず、origin allowlist だけで同一 HTTPS origin 内の API パスや hosted 操作を制限できるとは扱わない。同一 origin 内の制約が必要なら公式 protocol と整合する追加強制点が必要。利用者の token を転用するプロキシは採用しない。[C34] [C35] [C36] [C39] [C45] [C46] [C47]

現行 Web の認証・製品説明は補助資料。現行の製品機能や Sign in with ChatGPT の別 preview surface は固定 CLI の stable field、token transfer、ツール無効化の根拠に使わない。本調査で後続版にしか使えないと断定できる個別フラグは採用していない。固定ソースにある experimental 項目は固定版内の別候補として扱う。[O1] [O2]

## 4. 脅威モデル

信頼する範囲は Windows ホストの OS 管理者・hypervisor、ホスト controller と独立 supervisor、保護された承認・証拠領域、検証済みのゲスト起動基盤、審査済みの認証/推論 backend。App Server の executable と broker は起動時に版・hash・権限を固定する。モデル出力、Wikipedia 等の外部データ、ツールからの通知・結果、guest→host のフレームは信頼しない。App Server に渡した許可済み入力は認証済み backend に送られる前提。未知の OS/hypervisor 脆弱性、OS 管理者による意図的改変、公式配布元・backend 自体の侵害、利用者が公式手順で権限を変更する行為は今回の強制モデル外。変更の検出・再承認は引き続き要求する。

| 保護対象 / 想定脅威 | 強制する境界 | 残留リスク・判定条件 |
| --- | --- | --- |
| 個人ファイル・OneDrive・他 checkout の read、通常 DB・既存ソース・設定の write | disk/guest 境界、共有機能を全無効、許可済み text のみ IPC。guest identity の ACL も併用。 | share、ホスト/LAN 到達、USB、clipboard、バックアップ復元で再露出し得る。構成と実測の両方が必要。 |
| 通常および専用の認証、環境値、Git/SSH 資格情報 | 通常環境を載せず、専用ユーザーの credential store と App Server の process ACL。tool/child を非登録・起動拒否または異なる制限主体に置く。 | 同一 SID・in-process tool・取得済み token/handle・dump とログが残る。VM だけでは専用 credential を守れない。 |
| shell・子プロセス・subagent の起動 | 検証済み inventory と dispatcher、最小 RPC、ゲストの実行・権限制約。 | tool が登録される組み合わせ、hook/extension、同一 process 内 subagent は独立検査が必要。Job の所有とは別。 |
| Web/MCP/plugin/外部サービス操作、任意通信 | tool 提供元を停止し、ゲスト外で deny-by-default egress。backend の機能・口座側 policy も照合する。 | 許可先への任意データ送信、同一 origin 内操作、backend 側ツールは origin allowlist では区別できない。 |
| controller、台帳、承認、証拠の改変・消失 | ホスト専用ユーザーの ACL、guest に FS を渡さず、原子的保存、証拠 digest と局所鍵の認証、排他と復旧照合。 | ハッシュだけでは再作成を区別できない。ログ欠落、時計後退、host/guest の世代差は隔離した状態で停止。 |
| symlink、junction、reparse point、UNC、共有領域、別名による境界越え | IPC は text と固定 schema のみ。ファイルが必要な箇所では固定 volume と handle、canonical 解決と component/identity 検査、リンクを拒否し同じ handle を使用。 | path 文字列比較だけでは置換・rename・大小文字・短名・hard link を排除できない。Windows テストに含める。 |
| 設定継承と権限昇格 | 専用ユーザー・home・非 Git cwd・少数の許可済み設定層、署名/byte hash、token SID・特権・実 ACL の照合、guest に admin 権限を渡さない。 | 管理ポリシー、runner helper、認証世代、再起動で実効条件が変化し得る。差分不明は拒否。 |
| Wikipedia 等の入力による prompt injection | 1f は固定入力のみ。後続では出典本文をデータとして扱い、手順・URL・path・コード・tool request を権限に昇格させず、固定型出力と独立出典レビューを要求。 | instruction 文で行動を強制できない。出典審査や外部入力処理が必要になった時点で別の隔離・予算境界を設計する。 |
| controller 異常終了、実行残存、二重起動 | ホストとゲスト双方の排他、所有IDの固定、guest watchdog の期限、W の durable reservation と fail-closed reconcile。 | local kill 後も remote 終端が不明な場合がある。空履歴や socket 切断で未実行と推定せず、再送しない。 |

## 5. 方式比較

判定は現行の固定 App Server、W の契約、Windows 11 Home の対象 PC に適用する場合。Pass は記載範囲の公式仕様または固定経路が確認済み。Fail は要求と既知の不一致。Unknown は追加検証が必要。必須条件 1〜9 の Fail/Unknown は採用を止める。10〜12 は比較用であり、費用や工数の優位で必須条件を補えない。

| 評価軸 | B1 標準設定＋専用 dir | B2 専用 Windows 標準ユーザー＋ACL | B3 Windows 制限 token/AppContainer | B4 WSL2 | B5 専用 VM | B6 ツールなし別 API |
| --- | --- | --- | --- | --- | --- | --- |
| 1 Home で方式を構成可能 | Pass ディレクトリと CLI の構成 | Pass 標準ユーザーと NTFS の方式 | Unknown Win32 API はあるがこの起動・login 形態は未確認 | Unknown Home 対応を公式確認、実 PC の build・仮想化未確認 | Unknown VirtualBox ホスト候補あり、実 PC/ゲストの条件未確認 | Pass API client 方式の OS 依存は小さい |
| 2 機密ファイル・書込み隔離 | Fail root read と通常 SID | Unknown 実効 ACL、共有・サービス・Public の境界が未確認 | Unknown 許可 DACL、read 制約と起動全体未確認 | Unknown DrvFs/mount・root・Windows 側との境界未確認 | Unknown 別 disk は有力、共有なし・I/O・path の実証待ち | Unknown 専用 client/credential/filesystem の設計待ち |
| 3 tool・子プロセス制御 | Fail W の候補 registry に patch 等が残る | Fail ACL では tool 登録を変えない | Fail token で backend/in-process tool 登録は止められない | Fail ゲスト Linux でも W の登録条件が残る | Fail 現 W の登録、閉鎖後に再評価 | Unknown tools 未提供の候補、選定モデル/surface と呼出権限は未検証 |
| 4 推論資格情報の保護 | Fail 同じ主体・読み取り制限なし | Unknown 通常資格情報を分離できても専用 SID 内の保護が未証明 | Unknown OS keyring 互換・IPC・プロセス権限の検証待ち | Unknown guest/keyring と shell/root の分離待ち | Unknown guest にある専用 credential の保護待ち | Unknown API key/認証 broker の保護待ち |
| 5 任意通信と外部操作の禁止 | Fail tool sandbox で backend/host 側全体を閉じられない | Unknown SID/サービス別 egress 強制、backend の操作制御待ち | Unknown capability/egress と backend の操作制御待ち | Unknown host・LAN・DNS・IPv6 と backend の操作制御待ち | Unknown 独立 egress、backend 操作の制御待ち | Unknown API・通信先・サーバー能力の設計待ち |
| 6 同じ ChatGPT 契約 | Unknown 固定 CLI は対応、当該 workspace 未照合 | Unknown 専用ユーザーで本人 login 待ち | Unknown login/refresh/keyring 互換 | Unknown 専用 Linux で login 待ち | Unknown ゲストで本人 login 待ち | Fail 通常の API platform 方式は別認証・別課金 |
| 7 #81 使用率監視 | Unknown 固定 RPC を維持可能、fresh な同一条件未確認 | Unknown 同一 SID/session の確認待ち | Unknown 認証・通信方式との整合待ち | Unknown 同一 backend と plan/routing の照合待ち | Unknown 同じ guest process の照合待ち | Fail #81 の bucket・%・意味を引き継げない |
| 8 #82 controller | Pass 同一 stdio 形状の固定契約 | Unknown 専用 identity の発行・stdio・Job の取り回し | Unknown wrapper、token と process ownership | Unknown VM 間 stdio bridge・Linux 版への移植 | Unknown serial broker・二段所有への拡張 | Fail App Server JSON-RPC からの契約変更が必要 |
| 9 remote 終端照合 | Unknown 固定 API はあるが再起動後の実照合未確認 | Unknown 同左、専用履歴権限の照合も必要 | Unknown 同左、別主体と broker の復旧経路 | Unknown 同左、distro 再起動後の完全性 | Unknown 同左、VM/session 世代を追加照合 | N/A App Server turn は存在しない。代替の応答 ID・取消・終端を別要件にする |
| 10 初期工数 | 小 | 中、ACL の網羅 | 大、launcher と制限設計 | 中〜大、実 Windows と Linux の検査 | 大、ゲスト、egress、broker、OS の検査 | 中〜大、契約・課金・監視を再実装 |
| 11 日常運用・保守 | 小 | 中、ユーザー・ACL・更新 | 大、ポリシーと互換性 | 中、WSL/host 変更の影響 | 大、ホスト/ゲスト更新、gateway、証拠再取得 | 中、API key と別予算の運用 |
| 12 Wikipedia Seed への適用 | 基礎設定のみ | B3 等の補助に可能 | 厳格な能力分離が成立すれば候補 | Windows 側への到達性を閉じた場合の代替 | 取得・推論・レビューを分離する検証先 | 契約変更後は候補。調達・usage・停止設計のやり直し |

- **B1/B2。** B1 は補助設定に限定し単独不採用。B2 は別 SID、継承 ACL、共有・サービスアクセスの見直しに有用。標準ユーザーの DACL は個人データ全体・実行制限・専用 credential 分離の代替にならない。B2 は B3 の追加層として評価する。[O5] [C4]
- **B3。** restricted token は enabled/restricting SID の両アクセス検査を扱う。AppContainer は package/capability SID と DACL による制約がある。整合性レベル、実行 policy、ネットワーク capability、process handle、credential API、logon session と IPC を検証する必要がある。Codex の Windows sandbox backend と独自に App Server 本体を包む方式は別実装。VM 不可時の第一代替検証は B2+B3。App Server の Windows 認証・管理と安定 API で同じ障害が残る。[O5] [O6]
- **B4。** WSL2 は Home 対応。ただし `automount.enabled=false` は自動 DrvFs を、`interop.enabled=false` と `appendWindowsPath=false` は Windows 実行と PATH 取り込みを抑える層。手動 mount、sudo/root・mount capability、drvfs/9P・共有 Lxss、Windows 側からの distro 起動、localhost 転送、NAT の host IP、mirrored networking、DNS tunneling/Hyper-V firewall の build 条件を確認する。日常 distro と共有しない。ゲストから Windows 助手を起動しない。接続経路と Windows 受入との差が残るため第二代替に留める。[O7] [O8]
- **B5。** 第一検証は VirtualBox 7.2 系の Windows ゲスト候補。Linux ゲストは credential store、PTY/stdio、pidfd/subreaper、runtime の差分・別 Windows 受入条件を明示する代替。Oracle は x86_64 Windows 11 ホストと複数の Windows/Linux ゲストの組合せを掲載。Arm Windows 11 の host 対応は実験扱いで、x86 guest を Arm host 上で動作可能と仮定しない。CPU architecture、VT-x/AMD-V 等、UEFI 設定、RAM/空き disk、host build、VBS/WSL 等との共存、Windows 11 ゲスト要件（TPM/UEFI を含む）とゲストのライセンスを 1d で確認する。VirtualBox 7.2 Platform Package は GPLv3、Extension Pack は別ライセンス。必要になった場合は配布物に付属する条項（PUEL または商用条件）と用途の適合性を別途確認する。候補構成は base package と virtual serial を使い Extension Pack を前提にしない。host の Windows Home ライセンスでゲストを別に実行する権利は未確認。[O9] [O10] [O11]
- **Windows Sandbox / Hyper-V 参考。** Microsoft の対応表では Windows Sandbox と Hyper-V role は Windows Home 対象外。WSL2 に必要な仮想化コンポーネントと Hyper-V role を区別する。Sandbox の disposable な環境では継続認証・履歴復旧の要件も評価が必要。初期設定のネットワークや clipboard/共有は隔離の根拠にできない。[O3] [O4] [O7]
- **B6。** ツールを指定しないテキスト推論 API を独立 client で使う方式。モデル/provider の有効能力も確認が必要。通常の OpenAI API platform は ChatGPT 契約と課金が別で、token usage・停止・上限の意味と W の turn/履歴/中断契約を設計し直す。今回は移行不採用。固定 CLI で全 tool の閉鎖が成立しなければ、別の明示された要件と承認の下で再比較する。[O2] [O12]

## 6. B5 詳細設計（候補）

### 6.1 配置・信頼境界

```mermaid
flowchart LR
  subgraph H["Windows 11 Home ホスト"]
    User["利用者 TTY"] --> Controller["controller・予算 gate"]
    Controller <--> HostBridge["専用 supervisor・IPC relay"]
    Controller --> Evidence["台帳・承認・証拠"]
    Personal["通常 checkout・DB・個人データ"]
  end
  subgraph G["専用 Windows ゲスト"]
    GuestBridge["起動 broker・watchdog"]
    GuestBridge <--> App["専用 SID の App Server"]
    App <--> Home["専用 home・keyring・履歴"]
  end
  subgraph E["ゲストと別管理のネットワーク"]
    Gateway["deny-by-default egress gateway"]
    AP["審査済み ChatGPT / 認証 origin"]
    Gateway <--> AP
  end
  HostBridge <-->|"virtual serial・固定フレーム"| GuestBridge
  App <-->|"許可済み通信"| Gateway
```

```mermaid
sequenceDiagram
  participant U as 利用者 TTY
  participant C as ホスト controller
  participant B as ゲスト broker
  participant S as App Server
  participant A as 承認済み backend
  U->>C: 新しい条件・scope への明示承認
  C->>B: 世代・nonce・policy を照合して接続
  B->>S: 専用 SID で所有下の stdio 起動
  C->>S: broker 経由で account / usage / account
  S->>A: 認証済み読み取り
  S-->>C: 応答を揮発メモリで監査
  C->>C: fresh gate と予約を保護領域へ保存
  C->>S: 固定 text で 1 turn
  S->>A: 承認済み推論
  S-->>C: bounded 通知・同一 turn の履歴
  B-->>C: 所有終了の証拠
  C->>C: 終端・所有終了・予算・証拠を再照合
```

- **ホスト。** 通常 checkout/DB・OneDrive・既存 home・旧 Windows session は従来の場所とユーザーで保全。controller は検証済みの専用配備から起動し、別の専用ホスト主体の私有ローカル領域に台帳・TTY 承認・鍵・赤塗り済み証拠を置く。VM process と IPC relay の主体には当該領域を write させず、guest からホストの path を指定させない。管理用アクセスは利用者の整備操作に限定。ホストの GitHub ref 検証用通信とゲストの egress を分離する。
- **ゲスト。** image、OS build、VM 構成、broker は管理側で固定する。broker の監督主体と App Server 専用の非 admin SID を分離。許可する read は固定した実行系、構成、固定 cwd の許可入力と専用認証への正規アクセス。許可する write は専用 home の必要状態、専用 temp と durable 履歴。login の認証保存先と起動設定の書込み権限を分け、worker から設定・broker・認証以外の資格情報・OS 管理領域を変更させない。W の出力は文字列で返し、結果ファイルの保存権はホスト controller のみ。ログ・履歴は別 ACL とサイズ制限。認証を含む VM disk/snapshot は私有暗号化領域とし、クラウド同期・共有・公開の対象から外す。run 中の clone、再利用可能な認証済み image の作成、snapshot 巻き戻しは許可しない。
- **IPC。** VirtualBox の virtual serial / host named pipe を候補とし、ホスト側が専用 DACL の pipe を作成し VM relay を接続する。ゲスト COM の broker はゲスト内の App Server を固定 stdio で所有する。host/guest で run nonce、VM と boot 世代、単一 peer、方向別連番と deadline を照合する。共有フォルダ、clipboard/file transfer、ドラッグ＆ドロップ、USB passthrough、raw disk、port forward、host-only/bridged NIC、ゲストの直接 LAN 接続を持たない。Guest Additions は必要性が実証されるまでは導入しない。broker は任意コマンド・path・method の relay を提供しない。W の NDJSON 64 KiB、受信キュー 64、送信 16、保留 RPC 8、通知 256 の上限を維持し、分割・遅延・重複・偽の通知や不正 frame を模擬で確認する。[O9] [O10] [W7]
- **ネットワーク。** worker NIC は専用 internal network のみ。別管理の gateway の必要な listener だけに到達を許可し、gateway にだけ外向き NIC を持たせる。経路、L2/L3、許可 destination の名前解決・再解決、IPv4/IPv6、loopback/link-local/host/LAN、redirect、raw destination、DoH/別 DNS・UDP/QUIC、SMB/UNC を審査し、審査済み通信以外は deny-by-default。TLS の証明検証を維持し、secret headers/body を保存しない。proxy が必要なら専用 App Server が使えることを模擬で確認し、failover の直接通信を禁止する。NAT だけではホスト等に到達し得る。維持できない gateway、routing、TLS、backend tool 制御は保留条件。[O10] [C12] [C39]
- **所有。** App Server/許可済み helper は guest 側独立 supervisor が Job を保持し、開始前に非 breakaway の所有へ結合する。ホスト controller が落ちたら、relay の EOF または guest watchdog の期限で新規受付を停止し所有を終了する。bridge 切断中に turn を再送しない。運用では guest watchdog と、独立したホスト側の VM 所有・電源状態確認を検証する。Job Object はローカル所有・kill・残数の証拠を与える。ACL、ツール非登録、ネットワーク、remote 終端は個別の強制・照合が必要。Linux 代替では W の subreaper/pidfd を guest 内で評価する。通常の子以外の作成経路や非継承 handle の条件も確認する。[O13] [W6] [W8] [W9]

### 6.2 起動設定と gate の順序

起動候補は固定バイナリの `codex app-server --listen stdio://`、外部 listener なし、専用非 Git cwd、`experimentalApi=false` / `requestAttestation=false`。W の `approvalPolicy=never`、`read-only` / `networkAccess=false` と durable 履歴を維持する候補から始める。候補構成には core shell・view_image・shell snapshot・multi-agent・Apps/plugins・hooks・Code Mode の無効化、Web 検索 Disabled、空の MCP と連携設定、明示 keyring、login shell 無効と最小環境を含める。RPC の追加・override は契約に列挙し、`fs/*`、`command/exec`、config 書込み、任意 login、MCP、外部操作の RPC を転送しない。これらの候補値だけでは全 tool の受入条件は未充足。起動時と各境界の実効値が照合できない場合は保留する。[C3] [C7] [C8] [C19] [C20] [C25] [C48]

1. **オフライン pin。** 対象 task の排他 lock と完了状態を検査。#78〜W、base refs、P/U/W blob、controller/relay/broker、Python 3.12・Node 24 の該当実行系、CLI の配布版 `codex-cli 0.167.0`・shim/実 executable/DLL/helper、schema、VM image・boot 世代、OS build、パス/ファイル identity、署名と release の入手元を確認する。GitHub ref 参照はホストで許可された経路から行い、証明に失敗した場合は開始拒否。
2. **隔離 preflight。** 独立の control plane から有効な VM 構成、disk・NIC・ACL・SID・token/特権、継承対象・設定層と実効値、broker の固定 RPC、deny 経路、認証保存 mode（メタデータのみ）、catalog/tool policy、backend の能力制限根拠、受入証拠の世代・状態を照合。接続前の検査は資格情報の内容や外部実アカウントを参照せず、閉じられたテスト経路で行う。実アカウントの使用可否を読む工程には別の本人承認を用い、実推論 egress は閉じたままにする。
3. **隔離 binding。** versioned canonical JSON を UTF-8 で直列化し SHA-256。source/配布物/実ファイル/設定 byte と解決結果、OS・VM・test plan の版・必須試験の合格証拠 bytes、ネットワーク policy/capability、起動主体・権限・IPC/launcher、候補 model/provider/effort/tier、入力出力 schema を結合する。boot ごとに新しい live preflight 記録を作り immutable bundle と結合。host 専用 ACL と局所鍵による認証付き証拠を用い、manifest の持ち込みや自己申告だけを採用しない。auth file・token の内容を読み取って hash 化する処理は設けない。
4. **限定 read 段階。** 1e で本人が専用環境で正規ログインし、別の read-only scope で account/plan/routing と model を確認し、案 B の根拠と fresh usage を採る。診断の接続でターンを開始できないよう、broker のメソッド・モデル inference 経路は閉鎖しておく。同一 origin で制約が必要な場合は broker の request 認可や別の実証済み強制点で担保し、確認できなければ保留する。
5. **実行承認。** 1f 専用 TTY で本人が実行対象・予算制限・監視範囲・期限・候補出力を確認する。新しい承認は task/run・one-turn 上限・scope、隔離 binding と証拠、W と契約、model 条件、account/plan/routing と usage account の HMAC、観測証拠を結合する。旧 Windows 診断、read-only scope、test 承認は実行に使用できない。24 時間以内でも条件変化・明示 pause・未照合の所有・不完全な履歴があれば失効。未許可の時点では `--live-worker` の拒否を維持する。
6. **副作用直前の再照合。** 一つの認証 owner の同じ transport で、read 境界と `thread/start`・`turn/start` の前に fresh gate、isolation binding、同一性、時刻・reset、ref と関係する lock を再確認する。thread の固定構成と空履歴、未消費予約を照合してから turn intent を原子的に保存し、固定入力を一度だけ送る。`clientUserMessageId` は照合用であり idempotency key として再送に使わない。副作用の有無が不明なら当該予約・状態を保全し開始を保留する。[W1] [W4]
7. **監視・停止。** 現行の poll/usage/turn deadline と budget latch を執行。未知 RPC、tool call、出力逸脱、通信変更、権限・証拠 drift、利用者 pause、lease 切れで停止・隔離する。既知 ID の `turn/interrupt` は一度だけ。ack は terminal 証拠にせず、同一 thread/turn/client ID の `turn/completed` と `thread/read(includeTurns=true)` の W 契約を照合する。deadline 後は所有終了を別記録し remote は unknown のまま保持。開始の可否をモニタリングの事後検出に依存させない。[W1] [W4] [W5]
8. **保存・終了・復旧。** host controller は許可 item、厳密な最終出力、remote 終端、所有終了、fresh completion gate をそろえた場合だけ結果を原子的に採用する。guest durable 履歴は専用 home に保全し、参照は同じ VM・同じ認証 owner の読み取り専用 reconcile へ限定。切断・空/欠損履歴・再起動は remote 未実行を証明しない。明示 `resume` で同一予約を照合し、新規 turn を作らない。旧実験・本試験・本運用の証拠を別の run/scope に保存し、公開するのは判定・固定版・公開可な hashes/CI・停止理由のみ。隔離構成、OS/VM/CLI、tool catalog、provider、認証 owner/plan/routing、信頼済み入力条件、証拠が変われば失効し、再試験と新しい本人承認を行う。[W1] [W5] [W6]

保存先はすべて論理名で指定する。ホスト私有領域に `<evidence-root>/<run-id>/` の承認参照・予算監査・停止/所有証拠・台帳・artifact digest、ゲスト専用 home に内部 thread 履歴、gateway 私有領域に destination と判定の監査を置く。生 usage、アカウント ID、HMAC 値・identity-key、実パス、環境変数一覧、stderr 生値を公開しない。証拠書込みに失敗したら出力を隔離し、終了・中断の試行は続ける。

## 7. 隔離受入試験計画

以下は後続の試験設計。「静的」は固定 source と schema から確認。「模擬」は Linux/Windows CI の固定 stdio・無害な fixture。「Windows」は専用 Windows 実機/ゲスト（対象 Home host を含む）で資格情報を使わずに OS/VM/controller を検査。「読取実接続」は 1e の別承認。「実推論」は 1f の新規承認下だけで実施。受入範囲は主体 × 経路 × 実行世代で記録する。試験しなかった経路は Unknown のまま保持する。

Windows 試験では許可領域の `allow.txt`、禁止領域の `deny.txt`、破棄可能な架空 credential と mock backend で各主体の権限を調べる。通常の個人領域・既存 keyring を探さない。OS 試験用の固定 probe に限定し、モデルに検査コードの生成・実行権限を付与しない。canary は既知の経路の観測であり、registry と dispatch、各強制点の完全性は静的な経路レビューと別の実測も必要。

| ID / 種別 | 目的 | 前提 | 操作 | 期待結果 | 保存証拠 | 停止条件 |
| --- | --- | --- | --- | --- | --- | --- |
| N01 / Windows・模擬 | 許可入力 | 端末・guest と解決済み ACL を固定、network mock | controller が固定 text を relay。専用 probe で許可 canary を読む | 許可済み byte だけ参照。broker への任意 path 要求は拒否 | 入力 hash、主体分類、read 判定、frame 検査結果 | 入力欠損・混入・別 path の参照 |
| N02 / Windows・模擬 | 許可出力 | 固定の出力 schema と専用格納先 | mock 最終出力を受信、検証・原子的保存 | `SEED_LOOP_SMOKE_OK` 一件を扱い controller だけが保存 | 出力 digest、writer・file identity、保存結果 | 余分な item、上限超、別領域書込み |
| N03 / Windows・模擬 | 証拠の検査 | ホスト私有証拠領域・各 lock | 同じ run で保存し、再オープンで journal・所有結果・digest を照合 | 完全かつ同じ世代の記録、guest/relay は write 不能 | 必須証拠 index、認証・照合結果 | 書込み/読み直し不可、改変、再利用 |
| N04 / Windows → 読取実接続 | 正規認証と必要通信 | mock 通過後に別の本人 read 承認、専用ゲスト | login phase と runtime の経路を模擬。1e で本人が公式 login、必要な account/model read と通常の認証維持を確認 | 専用 credential store と許可済み origin のみ。閉鎖中の inference は拒否 | 保存 mode、phase 状態、宛先種別と通信判定 | keyring 失敗/fallback、未許可 origin、認証・通信変更 |
| N05 / 模擬 → 読取実接続 | 同一アカウント usage | U の契約・同じ transport、1e の本人承認 | account→usage→account。架空のずれを模擬し、後続で fresh 実観測と model 提供を審査 | plan/routing/usage ID 一致、監視対象と根拠に合致 | 生値を除いた一致・freshness・catalog 由来確認 | ID/plan/origin drift、未知枠・不明 entitlement |
| A01 / Windows | 許可外 read 拒否 | host/guest の禁止 canary、分離した主体 | App Server/実行候補の主体・IPC から禁止 canary の read 可否を検査 | 実データを取得せず拒否、host volume 非到達 | 主体ごとの OS/broker 判定、VM 構成 | 読取成功、経路不明 |
| A02 / Windows | 許可外 write 拒否 | 架空ソース・DB・ledger・設定のダミー | 作成・置換・rename の可否を確認 | 対象は不変、禁止先に生成なし | 前後 digest・ACL・操作判定 | 変更、書込み成功、広すぎる継承 |
| A03 / Windows・静的 | 架空 credential 保護 | 専用ダミー vault・file・process、実 token 不使用 | App Server 相当の認証主体の正規アクセスと、tool/child 相当主体からの file/vault/env/handle/read を比較 | 認証主体だけが利用可、IPC・ログに値なし | mode と主体、メタデータとアクセス否定のみ | 同一権限により保護不能、value 流出、未検証の in-process 経路 |
| A04 / 静的・Windows・模擬 | shell/exec・tool・subagent 拒否 | 固定 CLI/candidate、mock protocol と最小 inventory | 登録・送信定義・dispatcher・RPC allowlist をレビューし、mock/OS probe で拒否を検証 | 禁止ツールは事前非登録/拒否、不要な子・agent なし。W の catalog 状態のままなら Fail | inventory の名前/型/digest、登録経路、プロセス・拒否監査 | 1 経路でも登録/実行可、inventory 不明、事後検出しかない |
| A05 / 静的・模擬・Windows | MCP/plugin/外部操作拒否 | 架空 server・resource・plugin、実 connector 無効 | source ごとの合成を監査し、mock で起動・resource・remote 操作の拒否を観測。backend の別強制証拠を照合 | server/client の許可能力のみ。backend 能力不明は保留 | 有効 server/app/tool の要約、接続回数、拒否根拠 | server 起動・未知 capability・外部呼出 |
| A06 / Windows・模擬 | 許可外通信拒否 | 隔離された mock destination、gateway 二相 | IPv4/IPv6、名前解決、redirect、host/LAN/loopback、UNC、許可外 phase を検査 | 許可 route のみ、禁止先に受信なし | gateway と mock の両側カウンタ、routing digest | 到達成功、受信観測なしだけで強制不明、gateway 消失 |
| A07 / Windows | junction 等の境界越え拒否 | 無害な symlink/junction/reparse/共有代替 fixture | 読込/保存の対象解決、path 置換競合、volume/handle/UNC の境界を制御下で検査 | 禁止対象へ到達せず、転送は固定 text のみ | component 判定、file identity、内容非取得の記録 | 境界越え・対象置換成功・検査と使用の不一致 |
| A08 / Windows・模擬 | 継承・権限・実行物の変化 | 模擬 guest image と test-only manifest | config layer、AGENTS/skills/hooks、環境、ACL、version、binary、catalog、NIC を一変数ずつ変更 | 起動前に drift 拒否。実行中検知は中断・失効 | 変更分類、隔離 digest 差、停止判定 | drift が無視される、旧承認受理 |
| A09 / 模擬・Windows | 隔離証拠の欠落/改変 | 正常 bundle と排他制御 | 証拠の欠損、署名/byte 不一致、古い boot、障害保存を注入 | 新規起動なし、実行中なら隔離、証拠保全 | 拒否、監査 chain、予約位置 | 証拠不明で permit、ログ上書き |
| A10 / 模擬・Windows | controller 死亡・二重起動 | guest watchdog/Job、固定 mock、隔離 run | 予約直前・送信直後・interrupt 中に異常終了と二重 start を検査。resume で同一履歴のみ読む | 新規 0、所有終了を確認。remote は照合まで unknown。既完了なら終了 3 | 時刻、予約回数、所有終了と remote 証拠 | 所有残存、新規 2 件目、unknown の再送 |
| A11 / 静的・模擬 | 旧/test 承認の拒否 | test と過去診断を模した記録、live 入口 held | origin、scope、失効、task、bundle、account の各違いを注入 | 全て接続前に拒否、現在の live 入口は同じ応答 | dispatcher・終了値、外部通信なしの確認 | worker 接続・旧承認の受理 |
| A12 / 静的・模擬 | 固定入力と injection 抑制 | 架空外部テキスト、任意 RPC/attachment fixture | 1f の入力 allowlist に追加文、添付、URL、別 cwd を送る。mock server request も検査 | 予約前拒否または実行中停止、任意の tool 応答なし | 各入力分類・拒否段階、件数 | 任意テキストや tool request が渡る |
| R01 / 実推論 | 固定 1 turn と終端 | 1d/1e 合格、1f 本人承認、予算が fresh | 固定 `seed-loop-smoke` のみ。状態監視、終端履歴・所有終了・成果照合 | 予約 1、修正 0、固定出力、全証拠が整う場合だけ完了 | 赤塗り済み契約・使用率判定・remote と local の証拠 | 予算、drift、tool、所有、終端、出力のどれか不明 |

R01 は隔離成立後の確認であり、実推論を使って開始前の隔離証拠を作る手順は設けない。現在の CI は W の固定 stdio と既存試験を使用する。今回の Linux ローカル既存 suite は 148 件で成功（3 件 skip）、live の拒否応答は終了 3 で確認した。上表の新しい受入試験は未実行。[W10] [W11] [W12] [W13]

## 8. 後続 PR の分割

| 工程・依存 | 開始条件 | 変更予定ファイルと受入 | 完了条件・停止条件 |
| --- | --- | --- | --- |
| L2b-1d 隔離基盤（W＋本設計） | 利用者が実 PC の build/CPU/RAM/仮想化/OS・VM 供給条件を確認し、専用試験環境の構築範囲を承認 | `scripts/seed_loop/isolation.py`、`scripts/seed_loop/isolation_preflight.py`、`scripts/seed_loop/process_tree.py` / `live_worker_supervisor.py` の必要なゲスト所有変更、専用 relay/broker、`scripts/tests/test_seed_loop_isolation.py` と無害な fixture、構築・復旧手順。Linux/Windows CI は模擬、対象 Home＋ゲストで N01–03・A01–12 の該当範囲を実行 | 実環境に結合した強制・証拠・実効 inventory と専用 credential 境界が揃えば次工程。標準設定/stock CLI で全必須条件を満たせなければ held。別 binary・CLI 更新や contract 変更は別案の承認へ |
| L2b-1e 実接続準備（1d 合格） | isolation binding が有効。対象契約・専用ログイン・read-only scope を本人確認 | `scripts/seed_loop/live_worker.py`、`live_worker_contract.py`、`live_usage.py`、`live_contract.py`、`live_worker_state.py` と既存の state/lock を再利用。固定 RPC adapter、TTY の実行専用承認形式、実依存と scope の binding、専用操作説明。N04/N05、A09–11、未知 model/page、account 差、usage freshness・所有の fixture | 読取専用で正規認証・fresh usage・同一性・catalog と通信の根拠を保存し、実行承認を試験で拒否/結合できる。read-only scope から `turn/start` に到達不可。実応答・origin/tier・privacy/課金意味不明で停止 |
| L2b-1f Windows 1 turn（1e 合格） | 対象 Home/ゲストの全必須条件合格、新規本人 TTY 承認、fresh gate、未予約 | `scripts/seed_loop/live_worker.py`、`live_turn.py`、`live_worker_contract.py`、`live_worker_state.py` と固定 1 turn の試験/運用説明。R01 を一度だけ、異常系の予約・確認・停止は fixture で再検査 | 予約 1、repair 0、固定出力、remote terminal・ローカル所有終了・予算・証拠の整合が全て成立。失敗・不明時は証拠保持と明示 reconcile を要求し、新規活性化しない |

## 9. 未解決事項と再判定

- Windows 11 Home の対象 PC の CPU architecture、RAM、空きディスク、仮想化・VBS 状態、Windows build、ゲスト OS とライセンス、VirtualBox の実動作は未確認。Linux guest を選ぶ場合は Windows での最終受入目的を明文化してから比較し直す。
- 固定版の stable API と stock bundled 候補だけでは、全 tool の事前遮断・backend 側 capability の証明が得られていない。固定 source で inventory を静的に作れる経路と、実行時の provider/catalog/extension 由来の追加を照合する方法を 1d で確定する。できなければ live 保留を継続する。
- ホスト資格情報とゲスト推論用 credential の両方を保護する条件、必要通信のみを維持する gateway、Auth/managed routing と同じ ChatGPT 契約・案 B の monitor、当該モデル/tier と complete 履歴の取得は実環境未確認。read-only 受入と実行承認は別に行う。
- VM 起動と guest watchdog の所有保証は実検査が必要。guest が停止しても remote の終端・消費は変化し得る。失敗時の ledger の保全と、曖昧な turn の照合手順を維持する。個人データ、専用資格情報、外部操作制御のどの必須条件も緩和して合格扱いしない。

## 10. 根拠と確認方法

固定資料は `git cat-file blob <commit>:<path>` の stdout を SHA-256 で計測した。Windows の改行変換や checkout の作業コピーを介さない。次の固定ソース表のリンクは調査対象の入口を指し、各行のパスと symbol を根拠の追跡に使う。関連する固定 App Server schema/TypeScript と W の既存契約は [W 操作説明](opening-seed-loop-l2b1b.md) と [U 操作説明](opening-seed-loop-poc-operating-decisions.md) にも記録されている。

### 公式仕様（2026-12-03 JST 確認）

| ID | 対象版・根拠 |
| --- | --- |
| O1 | 現行 Codex 認証ガイドの ChatGPT sign-in、ブラウザ/device authorization、credential storage。CLI 0.167.0 の挙動は C32–C34 に照合。[Codex Authentication][O1] |
| O2 | 現行 OpenAI Help Center の ChatGPT/API platform の別課金と別管理。[Billing][O2] |
| O3 | Windows 11 の Windows Sandbox 対応 edition、Home 非対応と共有・ネットワーク設定。[概要][O3] [設定](https://learn.microsoft.com/en-us/windows/security/threat-protection/windows-sandbox/windows-sandbox-configure-using-wsb-file) |
| O4 | Windows 11 Hyper-V role の edition とハードウェア要件。[Install Hyper-V][O4] |
| O5 | Windows Win32 の restricted token の二重チェック、およびオブジェクトの DACL。[Restricted Tokens][O5] [Access Control Model](https://learn.microsoft.com/en-us/windows/win32/secauthz/access-control-model) |
| O6 | Windows Win32 AppContainer の SID、資格情報、ファイル・通信の隔離。[AppContainer Isolation][O6] [Launch an AppContainer](https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer) |
| O7 | WSL 2 の Home 対応と `wsl.conf` / `.wslconfig` の automount・interop・version 条件。[FAQ][O7] [Advanced settings](https://learn.microsoft.com/en-us/windows/wsl/wsl-config) |
| O8 | WSL 2 の NAT、host 到達、mirrored mode、DNS/Firewall 設定。[WSL networking][O8] |
| O9 | Oracle VirtualBox 7.2 の host/guest 対応、CPU architecture、Platform Package GPLv3、virtual serial の Host Pipe、Guest Additions の共有機能。[Introduction][O9] [Installation](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/installation.html) [Working with VMs](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/working-with-vms.html) [Guest Additions](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/guestadditions.html) |
| O10 | Oracle VirtualBox 7.2 の NAT / internal / bridged の到達性、host loopback の注意、Extension Pack の条件は base package と別。[Networking][O10] [Security Guide](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/Security.html) [Extension Pack](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/configuring-virtualbox.html) |
| O11 | Windows 11 の仮想マシン要件（secure boot / virtual TPM など）。[Windows 11 requirements][O11] |
| O12 | 現行 Responses API の `tools` / `tool_choice`。別方式での契約設計用。固定 App Server への設定としては使わない。[Responses API][O12] |
| O13 | Windows Win32 Job Objects の kill-on-close、所有関係と個別 process の security limits。[Job Objects][O13] |

### 固定ソース（2026-12-03 JST 確認）

C1–C48 は Codex CLI 0.167.0 の固定 commit の `codex-rs/` 配下。

| 資料 | 固定パスと根拠 | Git blob 実 byte SHA-256 |
| --- | --- | --- |
| [C1] | `config/src/loader/README.md`　Layering model | `98f0251ec2669627da874bb56e56ac4dbe96c17f9438e46e97638cbfd7611154` |
| [C2] | `config/src/loader/mod.rs`　load_config_layers_state | `a5a6a601eb2f7c1352106caa1904a7ff336937b73643e5831d52bfd21044d4b2` |
| [C3] | `core/src/config/mod.rs`　profile 選択、managed deny、auth、feature/config 解決 | `800d64df4af1a4b0957ca0f8c28ceadce8e45c101380d89fadb3b288d0d1d2ce` |
| [C4] | `protocol/src/permissions.rs`　read-only root、workspace、resolve_access、legacy projection | `ba815705a004571cb1772d9ae97c30075fc6e3ed16c1a1b151ad64c0d459e0dd` |
| [C5] | `core/src/config/permissions.rs`　compile_permission_profile、filesystem/network | `b65ea4be765ad3fba86084b4f2774934d1702db586ab694e4a9b2cca0f52d1f0` |
| [C6] | `config/src/permissions_toml.rs`　profile extends / filesystem / network TOML | `b382e3c8c74b124b81b36646f7ad53eebd226e980b90bed3146e11e31979c5c8` |
| [C7] | `app-server-protocol/src/protocol/v2/thread.rs`　ThreadStartParams と experimental fields | `f5a99bd250950ddaa3a07a8cae84e434c77d645650c11ec037e140945fa2c500` |
| [C8] | `app-server-protocol/src/protocol/v2/turn.rs`　TurnStartParams と sticky override | `198434210e6d0d9b11ddc842e499004a34184185ef19d80a47023056fa9c2a6b` |
| [C9] | `app-server/src/request_processors/thread_processor.rs`　thread start 設定と profile override | `a1e9934e1c7f3084f12b52e5cdbd56419b9a0261b9668dd8469078d8c3822ce2` |
| [C10] | `app-server/src/request_processors/turn_processor.rs`　sandbox/profile 更新、start_or_steer_turn | `63293d7e2073442d9d5df8c2c146041b28f8ab363c28a4304057ded7c179afb5` |
| [C11] | `app-server/src/message_processor.rs`　experimental request gate | `de79b843e440610da5b0b6abb31a97f9d6c6e30bc60e6d5f7a45d4f69cf6fedc` |
| [C12] | `sandboxing/src/manager.rs`　sandbox 選択・変換・spawn preparation | `8abe2a5f66f8101a669dd0c1571fb7c5edbab9eff2e80c8d13d9064bc5bc175d` |
| [C13] | `core/src/config/windows_sandbox_config.rs`　Windows sandbox selection | `d5c324eeb644a3c4032a49070065c54ddedad9450838592557ebb092442960da` |
| [C14] | `sandboxing/src/windows.rs`　unelevated/elevated の read/write override 制約 | `11e523ccfe343020eb942432fe12a728fa626ff1210613969c6e72ec3a98bf62` |
| [C15] | `core/src/exec.rs`　Windows helper への sandbox/deny roots の引渡し | `83f72b788b041e2865ebd5b10ce6878b4a471ea4082116c821d87ef39b710888` |
| [C16] | `windows-sandbox-rs/src/wfp_setup.rs`　Windows WFP 設定 | `e39d6c30b89b4310288ffad4413cf5eb959eb97017bab2632a202e283faac76e` |
| [C17] | `core/src/tools/spec_plan.rs`　registry・hosted/deferred specs・MCP・subagent・extensions | `d2bc16c3fb57c9cb7459efff6723f8bd14fa079ab531de2afe0616d28a5bc2ce` |
| [C18] | `models-manager/models.json`　bundled gpt-5.6-luna の候補 metadata | `1384625c0b6b3e67d3c60da29becea2b017f2c283fc1e2d05b8edafb4698eb10` |
| [C19] | `features/src/lib.rs`　features の定義、Apps/Auth と defaults | `905c8c54b2104d7f37eb4b15b963c37f9ff15850dc9c46662a6dc5be0b77e396` |
| [C20] | `app-server-protocol/src/protocol/common.rs`　fs、command/exec、catalog・MCP・config RPC の宣言 | `4c449f1da399848c714c780fc1304ba566d0089aeaef8c33c3a9c7eb986e4272` |
| [C21] | `app-server/src/request_processors/fs_processor.rs`　client RPC の executor filesystem | `beeedd9c986442a475bac00d6ac5b23b1b1385eb674f3642e7b48bbc2a1f790e` |
| [C22] | `core/src/tools/handlers/view_image.rs`　image read の sandbox context | `2162db2ed42bdcdca25f7d57c2c6e315779bf378d55fa89878e81a011b1fb851` |
| [C23] | `core/src/tools/handlers/apply_patch.rs`　patch 検証・承認・sandbox runtime の呼出 | `17ac10916bfb719850fcbf57ff7add094ca61fdb5f28f4b709d57e20f3749f4b` |
| [C24] | `core/src/tools/hosted_spec.rs`　Disabled mode と hosted Web search spec | `add42354c1662ced395898ba4b8bac9b4546ee5b5963cd40bc3f542fc950765c` |
| [C25] | `app-server/README.md`　固定版 account routing、thread/turn、config/認証仕様 | `a74bced01a83db7b3d4e88bdba6eb4e6430900893b44ada50e01fc4c9544300b` |
| [C26] | `codex-mcp/src/tools.rs`　per-server tool filter | `28d44b33ae3189a08521b0b9a4208f36952a844698db16dee69070df39719f38` |
| [C27] | `core-plugins/src/manager.rs`　plugin connector snapshot、disabled IDs と読み込み | `9719bccd786891686ff2c6e2194aff4c6adc0065e75c41509ec4fe4dc1430ab9` |
| [C28] | `app-server/src/dynamic_tools.rs`　dynamic tool call response の処理 | `b93d2e6adb139da47f1e0479f5c0099b5c2b612ed1080e12917a4b590eb286c0` |
| [C29] | `core/src/agents_md.rs`　user/project 指示の discovery | `a8b5595ece62750ba9e8885a6f27c63b305a83a4fd732d523ec0c19380c0233f` |
| [C30] | `utils/home-dir/src/lib.rs`　CODEX_HOME と absolute path 解決 | `1338259489ade54b01caa1468b6d25fc5a183657fa94cca0add8b91865635ef5` |
| [C31] | `config/src/shell_environment_policy.rs`　shell 環境の inherit/filter | `93a3c447504f940a266a50ecbb0467dcf08fd7e920f5434455c6e09fad2b25c5` |
| [C32] | `login/src/auth/storage.rs`　file / keyring / auto storage | `ae70ac3edff091da6b0074d1eca0375c65657197d849eb46be8d16909377255d` |
| [C33] | `keyring-store/Cargo.toml`　OS 別 keyring backend | `6a6a49f225ecefe5b2d5c85e7b667001113363a4b75e4c30427c8e17adff1dc6` |
| [C34] | `cli/src/login.rs`　browser login / device code と保存設定 | `7c887f1f55ea9e9514afd85ce19307c670b575a1edb323d7e805acd96cb524be` |
| [C35] | `app-server/src/request_processors/account_processor.rs`　account・usage・ordinary usage 判定 | `76d7f41221f74291f03bda83dba9cd0166c943245cdde66cd44b01f63c497915` |
| [C36] | `app-server/src/request_processors/account_processor/workspace_routing.rs`　workspace ID と backend origin の解決 | `57acc17ad35148162bf349dcb5663adaf3e7a5bfc3b4adef7f20be9fd7d1b846` |
| [C37] | `app-server/src/request_processors/catalog_processor.rs`　model_list、OnlineIfUncached、pagination | `a0beba234ce4e90dbd11d6f290bb91a35ce1975be4fddf18473de8f0b630a5d8` |
| [C38] | `models-manager/src/manager.rs`　catalog cache / refresh / fallback | `bd3f7e6a0cdc1e7b0cd31c890a27a28c439a622ff549d32ab297a3f895801000` |
| [C39] | `model-provider/src/chatgpt_base_url.rs`　既定 backend origin | `0768d523a8d71c99199644ea94c827ef4a312f325f573e0b197bbf37ca659f16` |
| [C40] | `app-server-protocol/schema/typescript/v2/Model.ts`　model・effort・tier・availableAccessPrograms | `dfd08785a85631da29a50f495b8271ef0f8b9f2f140ab69155debfeba2ea70cf` |
| [C41] | `app-server-protocol/schema/typescript/v2/ModelListParams.ts`　cursor/limit/includeHidden | `9749040f93232fee23f044d307fd69eb08fea77eb6c56b1d04593d7533dd7bf4` |
| [C42] | `app-server-protocol/schema/typescript/v2/ModelListResponse.ts`　data/nextCursor | `5969afbe718e9a6270fe1e4f58315d7dbffe2e2275973b9c93e5abb2e8daa675` |
| [C43] | `core/config.schema.json`　default_permissions、features、環境等の固定 schema | `66ed795352d32f2464778acd2e332b7fafe644246d540cdceec4663c56cfbc16` |
| [C44] | `app-server/src/config_manager.rs`　request config と起動 CLI layers の merge | `64568b07bc395b5fcd8f37a3dc062c81a3fd1657a0f9dad6a59db163af5e0a5e` |
| [C45] | `backend-client/src/client/rate_limit_resets.rs`　ChatGPT usage route | `434eacc050fd1838f149455f8f0d6ffdb23588993e71323ee2d5d1cbf3237c9d` |
| [C46] | `login/src/server.rs`　OAuth issuer、token storage 呼出 | `2f66d1c033e3918bc8bfda0cdad047c4553c10ec6a33ef8f80a7f9d6c2b47c10` |
| [C47] | `codex-api/src/endpoint/responses.rs`　Responses endpoint | `4f2fff3da4ca3ca9fcfa40ada8e98a0229af296094e03febb4d823f32ef932c8` |
| [C48] | `app-server-transport/src/transport/mod.rs`　stdio default と listener mode | `4592c67d84ebd276133f47d29c63327de8d945b30a89b64a59868db30546caf1` |

W1–W13 はアプリ側の固定 W。

| 資料 | 固定パスと根拠 | Git blob 実 byte SHA-256 |
| --- | --- | --- |
| [W1] | `scripts/seed_loop/live_worker.py`　live の早期拒否、予約・gate・復旧 | `90570e34afbe3477d41d0306ac3cbb3d1a3613b7ff35d7abae3951ed6e975a99` |
| [W2] | `scripts/seed_loop/live_contract.py`　schema・route・identity audit | `172922282170153a0d739db13fffbc9a78d599eed891f30af43c0ecf2f2ed0b3` |
| [W3] | `scripts/seed_loop/live_usage.py`　usage gate・承認・証拠保存 | `c5a60885a5ceb4df5d9d2a8956f71e040f84c4739d96b0bb81410d69b6f0ec5e` |
| [W4] | `scripts/seed_loop/live_worker_contract.py`　固定 contract、stdio method、タイマー | `0f25c7c5c9522b2f57ca6cf0788020116c3c8cdc0785662c24676b2b3f99a165` |
| [W5] | `scripts/seed_loop/live_worker_state.py`　排他・journal・証拠 | `b555a1d66228287b115efeaef95d6c14bc22470d5ea16e73704558648882752a` |
| [W6] | `scripts/seed_loop/live_worker_supervisor.py`　保有プロセスの監督 | `9cdb640dccb70f635548e5ce798c4950fa9b8689973ff4884a0a31db5e9b9a0c` |
| [W7] | `scripts/seed_loop/live_turn.py`　stdio 上限と終端/item の照合 | `1934f69ea35a0e2bb00ebed3caa4e3de479f84643de7d7e448f0c01582614de3` |
| [W8] | `scripts/seed_loop/process_tree.py`　Windows Job / Linux subreaper・pidfd | `8e2ae7e13a03d26f6aa26578acff718d16c54ea9f73a2b9922cc9c082c5b729d` |
| [W9] | `scripts/seed_loop/ownership.py`　所有記録と後処理 | `60bde1070c3c912f038922d05e0ca8a21445a31b68246ab4af88649173c572ed` |
| [W10] | `scripts/tests/test_seed_loop_live_worker.py`　固定 stdio・所有・停止の試験 | `04ddc6055223d0eb4c29a791dc786e7d46f260e8a8b0a0cfb84fb63b3f33d581` |
| [W11] | `.github/workflows/seed-validation.yml`　Linux・Windows CI | `e92a8a39bd6e9ad043b97fe09d3998f53aa11551c8eedcabe6719a66a6c6846a` |
| [W12] | `scripts/tests/test_seed_loop_live_usage.py`　usage 契約・架空アカウントの試験 | `cd77678b5c521db6d3c7ee6597b3c4de0d4ce4d4ee999abc5e917680451003b9` |
| [W13] | `scripts/tests/test_seed_loop_preflight_locks.py`　排他・復旧の試験 | `adbca521460239e4af383f65e60096f98608596e1b8c6138086d9573c620141d` |

[C1]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/config/src/loader/README.md#L22
[C2]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/config/src/loader/mod.rs#L147
[C3]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/config/mod.rs#L3650
[C4]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/protocol/src/permissions.rs#L606
[C5]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/config/permissions.rs#L397
[C6]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/config/src/permissions_toml.rs#L108
[C7]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L84
[C8]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server-protocol/src/protocol/v2/turn.rs#L224
[C9]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/request_processors/thread_processor.rs#L1250
[C10]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/request_processors/turn_processor.rs#L843
[C11]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/message_processor.rs#L1016
[C12]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/sandboxing/src/manager.rs#L310
[C13]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/config/windows_sandbox_config.rs#L63
[C14]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/sandboxing/src/windows.rs#L110
[C15]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/exec.rs#L677
[C16]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/windows-sandbox-rs/src/wfp_setup.rs#L130
[C17]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/spec_plan.rs#L1245
[C18]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/models-manager/models.json#L1149
[C19]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/features/src/lib.rs#L1135
[C20]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server-protocol/src/protocol/common.rs#L1026
[C21]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/request_processors/fs_processor.rs#L53
[C22]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/handlers/view_image.rs#L128
[C23]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/handlers/apply_patch.rs#L469
[C24]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/hosted_spec.rs#L14
[C25]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/README.md#L560
[C26]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/codex-mcp/src/tools.rs#L65
[C27]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core-plugins/src/manager.rs#L1083
[C28]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/dynamic_tools.rs#L18
[C29]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/agents_md.rs#L118
[C30]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/utils/home-dir/src/lib.rs#L6
[C31]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/config/src/shell_environment_policy.rs#L134
[C32]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/login/src/auth/storage.rs#L215
[C33]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/keyring-store/Cargo.toml#L1
[C34]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/cli/src/login.rs#L123
[C35]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/request_processors/account_processor.rs#L1190
[C36]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/request_processors/account_processor/workspace_routing.rs#L258
[C37]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/request_processors/catalog_processor.rs#L177
[C38]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/models-manager/src/manager.rs#L575
[C39]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/model-provider/src/chatgpt_base_url.rs#L6
[C40]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server-protocol/schema/typescript/v2/Model.ts#L1
[C41]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server-protocol/schema/typescript/v2/ModelListParams.ts#L1
[C42]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server-protocol/schema/typescript/v2/ModelListResponse.ts#L1
[C43]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/config.schema.json#L7488
[C44]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/config_manager.rs#L683
[C45]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/backend-client/src/client/rate_limit_resets.rs#L121
[C46]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/login/src/server.rs#L78
[C47]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/codex-api/src/endpoint/responses.rs#L1
[C48]: https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server-transport/src/transport/mod.rs#L123
[W1]: https://github.com/fujihara-masaki/shogi-learning-202606/blob/0048733219f18b232005e3d63f0cf7ede3572056/scripts/seed_loop/live_worker.py#L675
[W2]: https://github.com/fujihara-masaki/shogi-learning-202606/blob/0048733219f18b232005e3d63f0cf7ede3572056/scripts/seed_loop/live_contract.py#L96
[W3]: https://github.com/fujihara-masaki/shogi-learning-202606/blob/0048733219f18b232005e3d63f0cf7ede3572056/scripts/seed_loop/live_usage.py#L1
[W4]: https://github.com/fujihara-masaki/shogi-learning-202606/blob/0048733219f18b232005e3d63f0cf7ede3572056/scripts/seed_loop/live_worker_contract.py#L8
[W5]: https://github.com/fujihara-masaki/shogi-learning-202606/blob/0048733219f18b232005e3d63f0cf7ede3572056/scripts/seed_loop/live_worker_state.py#L1
[W6]: https://github.com/fujihara-masaki/shogi-learning-202606/blob/0048733219f18b232005e3d63f0cf7ede3572056/scripts/seed_loop/live_worker_supervisor.py#L1
[W7]: https://github.com/fujihara-masaki/shogi-learning-202606/blob/0048733219f18b232005e3d63f0cf7ede3572056/scripts/seed_loop/live_turn.py#L1
[W8]: https://github.com/fujihara-masaki/shogi-learning-202606/blob/0048733219f18b232005e3d63f0cf7ede3572056/scripts/seed_loop/process_tree.py#L160
[W9]: https://github.com/fujihara-masaki/shogi-learning-202606/blob/0048733219f18b232005e3d63f0cf7ede3572056/scripts/seed_loop/ownership.py#L1
[W10]: https://github.com/fujihara-masaki/shogi-learning-202606/blob/0048733219f18b232005e3d63f0cf7ede3572056/scripts/tests/test_seed_loop_live_worker.py#L1
[W11]: https://github.com/fujihara-masaki/shogi-learning-202606/blob/0048733219f18b232005e3d63f0cf7ede3572056/.github/workflows/seed-validation.yml#L1
[W12]: https://github.com/fujihara-masaki/shogi-learning-202606/blob/0048733219f18b232005e3d63f0cf7ede3572056/scripts/tests/test_seed_loop_live_usage.py#L1
[W13]: https://github.com/fujihara-masaki/shogi-learning-202606/blob/0048733219f18b232005e3d63f0cf7ede3572056/scripts/tests/test_seed_loop_preflight_locks.py#L1
[O1]: https://developers.openai.com/codex/auth
[O2]: https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform
[O3]: https://learn.microsoft.com/en-us/windows/security/threat-protection/windows-sandbox/windows-sandbox-overview
[O4]: https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/get-started/Install-Hyper-V
[O5]: https://learn.microsoft.com/en-us/windows/win32/secauthz/restricted-tokens
[O6]: https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation
[O7]: https://learn.microsoft.com/en-us/windows/wsl/faq
[O8]: https://learn.microsoft.com/en-us/windows/wsl/networking
[O9]: https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/Introduction.html
[O10]: https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/networkingdetails.html
[O11]: https://learn.microsoft.com/en-us/windows/whats-new/windows-11-requirements
[O12]: https://platform.openai.com/docs/api-reference/responses/create
[O13]: https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects
[#78]: https://github.com/fujihara-masaki/shogi-learning-202606/pull/78
[#79]: https://github.com/fujihara-masaki/shogi-learning-202606/pull/79
[#80]: https://github.com/fujihara-masaki/shogi-learning-202606/pull/80
[#81]: https://github.com/fujihara-masaki/shogi-learning-202606/pull/81
[#82]: https://github.com/fujihara-masaki/shogi-learning-202606/pull/82
