# L2b-1d-0　固定版 Codex のツール事前遮断

**判定は D0-2（条件付き候補）。** 公式 Linux CLI 0.167.0 の通常の App Server に専用 catalog と標準設定を渡すと、模擬 backend への初回・継続リクエストで tool definitions を空にできた。同じプロセスで未登録の patch・exec 要求は handler 解決前に拒否された。一方、同じ CLI が重複 slug を受理し、thread 設定で `update_plan` を再登録する反例も得た。実アカウントの hosted 能力、Windows の強制、送信ごとの本番照合は Unknown。B5 の構築前に、T1＋T2 を後続の調査候補として扱うか利用者の判断を待つ。

### 1. 目的と固定境界

対象は固定文 `SEED_LOOP_SMOKE_OK` のみ。受入集合は空（非空の例外 0）。I §3.2 の bundled model に残る patch、§5 の B5、§6.2 の起動順、§7 A04/A05、§8–9 の保留条件を検査した。Windows 11 Home、ChatGPT ログイン、#81 案 B、`experimentalApi=false`、`requestAttestation=false` を前提とする。

1 task・1 worker・1 turn、repair 0（将来の累計上限 2）。使用済み 25% 以上で新規開始を禁止、30% 以上または監視異常で停止。poll と usage read timeout は各 15 秒、鮮度と turn 上限は各 120 秒、中断後終端照合 30 秒、承認期限最大 24 時間。test/live 承認を分け、fail-closed、明示 resume、証拠・通常 DB の保全を継承する。完了済み task の start/resume は `already_completed`・終了 3。実認証・実アカウント接続・実推論・VM 構築は実施していない。F16 は既存アプリの入口を直接確認した。

| PR | head ref（`codex/` 配下） | 固定 head | base |
|---|---|---|---|
|78|wikipedia-seed-loop-foundation|`b438609f4bd7c04ff812d64e7de74718b935a39f`|`claude/clever-hopper-bphezm` @ `49e45f45bd03bb958cfef1088f1fa44b67c15cdd`|
|79 P|opening-seed-loop-poc-plan|`d9299b4d897849c218695f0cf1d5057e43e30af2`|#78 head|
|80 L|opening-seed-loop-l2b0|`75718764a5794321a55b9b01f130a1c1eb4480f5`|P|
|81 U|opening-seed-loop-live-usage|`7e9d505b1b410e8512a96fd4d7738012308c5ba3`|L|
|82 W|opening-seed-loop-live-worker|`0048733219f18b232005e3d63f0cf7ede3572056`|U|
|83 I|opening-seed-loop-isolation-design|`16233a6f08e0ce60b7943efdf08b5ba977334dd6`|W|

分岐点と新規 PR の base は I。依存 6 件の head/base（ref・OID）、Open・Draft・未マージ・auto-merge 無効、base→head の Git 祖先関係と P/U/W/I 文書の Git blob を照合。Codex はタグ `rust-v0.167.0` の peeled SHA `086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a`。以下の S 番号はファイル・symbol・行・blob SHA-256 に対応する。[固定資料・試験手順](opening-seed-loop-l2b1d0-test-results.md) ／ [模擬要求の正規化 inventory](opening-seed-loop-l2b1d0-tool-inventory.json)

### 2. ToolPolicy と設定の入口

- S01–S05。内部 Rust 型の `allowed_tools: Option<Vec<ToolName>>` は既定 `None` で通常選択、`Some([])` は全拒否。denylist、glob、名前だけの全 namespace 一致はない。`allows` は name と namespace の組を比較し、namespace の省略・空文字・`functions` を同一視する。任意の別名を正規名へ変換する機構はない。`require_managed_sandbox=false`、`require_unified_exec=false`、`expose_additional_permissions=true` が既定。前三者のフィルターの有無と、権限要求引数を提示するかは別の条件。
- host が thread 作成前の `ExtensionDataInit` に Rust オブジェクトを供給し、Session が `Arc` を一度捕捉する。指定なしの通常 session は既定、特定の Guardian reviewer は専用 policy。モデルや turn の変更で同じ Session の上限は緩まないが、選ばれるツールは毎 step 再計算する。復旧時には host が再供給する契約であり、role や reviewer の流用は W の起動経路ではない。
- S06–S10、S25–S27。CLI の引数・`-c`・config.toml・named permission profile・requirements/managed・安定 App Server の thread/turn schema に、通常 thread のこの型を設定する入口を確認できなかった。任意キーを JSON/TOML に書くだけでは生成されない。`experimentalApi=true` にする必要性・有効性を示す根拠もない。MCP/app 個別の allow/deny は対象が限定される。permission profile は filesystem/network、approval は操作の審査に適用される。
- S04–S06。trusted、prepend、external は正規化後、登録前に `allows` を検査。MCP、dynamic、extension は external 系。hosted spec にも finalize で plain name の retain、合成の search と Code Mode の exec/wait にも制限がある。contributor の構築・起動や backend の活動全体に対する認可ではない。
- `features.tool_registry` は表。既定 false の `error_on_tool_collisions` は検出済み衝突を finalize でエラーにする。`turn_metadata_includes_tool_info` は Lite の namespace metadata であり、全登録を禁止しない。trusted の重複、external の先着・collision、合成名の予約、異なる namespace の同名を区別する。任意の正規名も既定の policy は許す。dispatcher は現在の registry を検索する。別の ToolPolicy 判定を全実行の直前に行う構造は確認できない。

### 3. model_catalog_json の解決

| 論点 | 固定版の動作と影響 |
|---|---|
|入力と型（S07、S11）|設定 schema はパスを検査し、core はファイルを `ModelsResponse` に serde で復号する。`{"models":[…]}` の非空配列が必要。各行の必須値は slug、display_name、supported_reasoning_levels、shell_type、visibility、supported_in_api、priority、support_verbosity、truncation_policy、experimental_supported_tools。ネストした型にも要件がある。指示は `model_messages.instructions_template` または旧 `base_instructions` を要求。任意 field、serde default、未知 field の無視、未知 selector が None に落ちる挙動があり、厳格な manifest validator としては使えない。|
|候補行（S06、S11、S12）|bundled の luna は `apply_patch_tool_type="freeform"`、`shell_type="shell_command"`、`experimental_supported_tools=[]`、`tool_mode="code_mode_only"`、multi-agent v1、tool search と Responses Lite が有効、Web は text_and_image。patch は Option の None（null または省略）、Some の variant は freeform のみ。文字列 disabled は不正。shell は disabled または unified_exec（旧 default/local/shell_command は後者の alias）。|
|属性別の制御|patch は `is_some()`、shell は model.disabled または ShellTool 無効で非登録。experimental_supported_tools が空でも feature と extension 由来が残る。web_search_tool_type は内容種別、web_search の実効 mode と provider が検索を選ぶ。supports_search_tool は deferred の探索、tool_mode は Direct/CodeMode/CodeModeOnly の選択で feature より優先する。multi_agent_version、use_responses_lite、input_modalities、node_repl、model_messages、モデルの capability と実効 feature/profile を合わせて固定する。|
|起動・再解決（S07、S13–S15、S25）|OpenAI provider は startup catalog があれば ExplicitConfig の StaticModelsManager を先に返す。この manager は cache/remote/ETag を読み込まず auth 変更の既定 refresh は no-op。同じ manager の既読行はファイル編集だけでは更新されず、thread.config の有効な別パスにも差し替わらなかった。設定の再読時の parse error、再起動、新規 manager/provider や復旧は別途 gate。|
|明示パスなし|通常 manager は bundled を起点に資格・discovery・refresh strategy に応じて identity 付き disk cache と remote を取得・合成する。offline、通信失敗、アクセス拒否で常に同じ集合になる保証はない。provider の `model_catalog_url` はネットワーク型の ExplicitProvider（bundled fallback を抑止、認証失敗時の扱いも異なる）。ローカルパスの static manager と区別する。|
|slug と fallback|同一 slug を排除しない。最長 prefix、限定的な provider/suffix、該当なしで Synthetic metadata を構築し要求 slug を再設定し得る。default-model 選択にも provider fallback 条件がある。V2 は重複の順番だけで patch の有無が反転し、prefix と完全な未知 slug の両方が模擬送信に進んだ。部分一致、origin 不明、重複、選択・tier の不一致を事前拒否する外部検査が必要。|
|再開・更新|thread/turn の model 選択と設定の上書きは startup catalog の交換と異なる。既存 session に同じファイルを示し続けても実効設定は変わる。V2 では config 上書きで plan が出現した。専用 catalog はローカルのメタデータであり、ChatGPT の利用資格・provider 権限・課金・backend のモデル提供を変更しない。|

### 4. 登録経路と強制点

表の Pass は記載した範囲だけを指す。既定 namespace は `functions`。A は直接提示、D は遅延、C は Code Mode 経由、H は hosted、内部はモデル呼出以外を表す。通常のローカルツールは spec_plan → registry の登録制限 → router の名前解決 → registry lookup → 個別 handler に進む（S04–S06）。全 registry のメモリダンプは未取得。未知の外部 namespace の実名を静的に列挙することはできない。

|正規名・namespace / 別名|登録元・条件とモデル提示|実行と事前制御・証拠|判定|
|---|---|---|---|
|exec_command、write_stdin|S06 add_shell_tools、ShellTool と shell_type。unified 無効時は one-shot exec が残り得る。A/C|unified exec handler → executor/OS。shell_tool=false と shell_type=disabled。F02 で両名を拒否|Pass（模擬）|
|apply_patch|S06 add_core_utility_tools、Some なら追加。A/C。bundled では exec のネスト定義にも掲載|S17 ApplyPatchHandler → sandbox/patch。null の直接比較と custom call の unsupported、canary 不変 F03。shell が受けるパッチ経路は shell 自体も閉じる|Pass（T2 模擬）、Fail（bundled）|
|view_image、画像入力、fs/*|S06 ViewImage、A/C。入力画像と filesystem RPC は別の入口|feature off、入力を固定 text のみ、RPC を broker で制限。ホスト側 read/attach は OS 境界も必要|Pass（模擬提示）、Unknown（OS）|
|web_search、web.run|S06、S16、S19。provider/mode/Lite/extension で H または standalone A/C。cached/indexed/live も操作|web_search=disabled、実効 provider と standalone 設定を固定。hosted は backend、web.run は extension|Pass（模擬提示）、Unknown（backend）|
|list_mcp_resources、list_mcp_resource_templates、read_mcp_resource、MCP の server/tool|S06 add_mcp_resource_tools、S18 append_mcp_tools。server があるか CodeModeOnly で resource、tool は定義と名前空間を合成。A/D/C|実効 server/per-server enabled/disabled tools と全供給元を検査。MCP manager → stdio/HTTP。F09 の disabled fixture の起動 canary 0|Pass（fixture）、Unknown（追加 server）|
|apps/connector、list_available_plugins_to_install、request_plugin_install|S06 utility、S18–S19。候補・presentation・app/プラグイン設定、ChatGPT 資格。A/D/C|登録除外と別に discovery、install、OAuth、resource、remote call の RPC と自動起動を閉じる|Unknown（実契約）|
|multi_agent_v1.{spawn_agent,send_input,resume_agent,wait_agent,close_agent}、V2 の spawn_agent、send_message、followup_task、interrupt_agent、list_agents、wait_agent|S06 add_collaboration_tools。V1 A/D、V2 namespace/config と露出、深さ・モデル・機能で選択|core agent controller。agents.enabled=false、V1/V2 feature false、metadata disabled。プロセス増加だけでは検出できない|Pass（模擬提示）、Unknown（全実行経路）|
|dynamic 任意名・namespace|S06 append_dynamic_tool_runtimes、function/namespace の member を external 登録。A/D/C|handler → client server request。新規 thread の dynamicTools は experimentalApi=false で拒否。履歴や別 client は別経路|Pass（F09 の入力）|
|extension、image_gen.imagegen、multi_env_copy_file|S06 extension_tool_executors、S19。step ごとの contributor。画像生成は feature、認証/plan、provider、画像 modality で選択|extension handler、ローカル/リモート依存。インストール集合・実効 contributor と startup side effect を固定|Unknown（任意追加）|
|tool_search、Code Mode exec/wait、内部 nested 名|S06 finalize_tool_router、register_code_mode_executors。検索可能な deferred があると合成、Code Mode は名前正規化・衝突処理後の nested definitions を exec へ。A/D/C|direct、supports_search_tool=false、code_mode 系無効。V2 は合成名の拒否と search 結果 []。登録された deferred を非表示にするだけでは不十分|Pass（F10 の入力）|
|request_user_input、request_user_input_async、send_message_to_user_async、update_plan|S06 add_core_utility_tools。async input の metadata の旧名 send_user_message_async。input 設定、root/モデル/feature、plan 設定。A/C または direct-only|UI 通知・plan 状態。tools.experimental_request_user_input と tools.update_plan を明示無効、feature と属性も検査。thread override で plan が戻る|Fail（設定上書き耐性）|
|request_permissions、clock.curr_time、clock.sleep、wait_for_environment、new_context、get_context_remaining、test_sync_tool|S06 utility。permission feature、clock 属性/時刻 reminder・sleep mode、deferred executor、token budget、test 用属性。A/C・一部 direct-only|個別 handler。名前・namespace を固定し feature とモデル宣言を除く。内部 clock、deadline はツールを使わず維持可能|Pass（模擬提示）|
|skills.{list,read,installations}、memories.{list,read,search,add_ad_hoc_note}、get_goal/create_goal/update_goal|S19–S21。step/thread store、skill provider、memory mode、goal service 等に依存。A/D/C|実効 contributor、skill roots、feature を閉じる。prompt instructions 注入、memory background、状態 DB は別の内部処理|Unknown（全供給元）|
|history.{list_windows,list_items,read_item,search_contents}、notes.{list_files_by_prefix,read_file,search_contents,append_to_file,write_file}、reviewer 用履歴|S19–S22。条件付き extension・特殊 reviewer。A/D/C|専用 scope の選択、reviewer 起動や別 store を制限。読み取りと書込み双方を照合|Unknown（特殊 session）|
|board の create_channel/get_channels/list_threads/search_posts/read_thread/read_post/subscribe/unsubscribe/post|S19–S22。binding があると DISCUSSION 9 件、namespace は設定依存|local/remote board。multi-agent と board feature、接続・handler を閉じる|Unknown（別 binding）|
|browser/computer、node_repl 等の外部 tool 名|S06、S18–S19、S23。対象フラグがあっても core に同名の固定 handler があるとは限らない。MCP/connector/extension・外部 runtime から A/D/C|server/program/route と feature を照合。ブラウザー、desktop、実 connector は模擬環境に無い|Unknown（実環境）|
|hooks、skills instructions、queue、shell discovery、compaction、background、command/exec・fs/*・mcpServer/tool/call|S03、S19、S24–S27。内部処理または client RPC。tool definitions の母集団とは異なる|startup/step hooks、子・endpoint・RPC/broker・OS/egress の各入口で制限。usage・監視・interrupt 等の内部機構は分離|N/A（モデル直接名）、Unknown（副作用隔離）|

### 5. 実効 definitions、dispatcher、backend

1. config layer と requirements を解決し、provider、origin、catalog、model・feature を選ぶ。session の ToolPolicy を捕捉する（S01–S03、S07–S15）。
2. 各 step の router が core、MCP、extension、dynamic を registry に組み込み、hosted、tool search、Code Mode、direct/deferred/hidden、namespace を整合させる。`registered_tool_names_for_test` は試験用。最終提示は `model_visible_specs()`（S04–S06）。
3. `build_prompt` → `build_responses_request` が最終観測点。Responses は `tools`、Lite は `input[].type=additional_tools`。incremental mode では world state の追加・削除と履歴を再構成し、WebSocket の差分は前の request と合わせて読む。Code Mode の exec description 内、`tool_search_output.tools`、各 step の contributor も検査する。mock の direct 候補では incremental_tools=false、HTTP を使用した（S24）。
4. `build_tool_call` は function/custom の namespace を正規化し、client tool search を専用 payload にする。router から `dispatch_any_with_state` が現在の map を検索し、未登録を unsupported として返す。登録済みでも payload 型不一致は拒否。その後に環境解決、PreToolUse、review、handler/OS・外部サービスが続く。予約・カウンタ・telemetry は lookup より先のものもある。非表示と非登録、tool event の事後検知と副作用前の拒否は独立（S04–S05、S17）。
5. V2 で mock が返した未知名、別 namespace、default alias、無効化した patch/exec 等の返却値を継続 POST で照合し、patch/exec のファイルが生成されないことを確認した。CLI が拒否をモデルに返して次の sampling に進む挙動も観測した。本番での即停止・予約保全には controller 側の別条件が要る。任意の登録済み hidden tool に対する独立した deny-all、全 process/file syscall の計数は未実証。
6. `model/list` はモデル選択肢、`modelProvider/capabilities/read` は provider の能力、MCP status は当該 server 群。`codex debug models` は catalog、`debug prompt-input` は別 extension 構成の prompt.input を返す。stable API に全 registry＋最終 wire definitions を推論前に固定・照合する操作を見いだせなかった。公式 Rust 試験は内部 registry/hosted/衝突を観測できる。mock は stock の到達点、instrumentation は同一地点の内部状態を調べられるが別 build。ここでは stock に instrumentation を入れていない（S25–S28）。
7. client の `tool_choice="auto"`、provider 能力、tier、metadata、authorization/routing、暗号化履歴、remote compaction の別要求、MCP/apps のサービス選択は `tools=[]` から復元できない（S16、S24–S27）。hosted Web の宣言は抑止できる。サービス固有の操作、要求外の server-side extension が実行不能であることやアカウント固有の統制に関する保証は固定 client ソースからは得られない。A05 は Unknown。模擬 API キーは ChatGPT 契約の代用証拠にしない。

### 6. 方式比較と判断

|方式|確認結果|採否・契約への影響|
|---|---|---|
|T1 標準設定・Policy|個別設定は有効。内部空 allowlist は Rust probe で確認。通常 thread に渡す公開入口は見つからず、bundled の patch が残る|単独 Fail|
|T2 専用 catalog|同一 slug の patch を null にして個別に排除。shell_type、tool_mode、search、multi-agent を指定可能。重複と fallback を許す|T1＋T2 を固定版の条件付き調査候補。単独では feature/hosted/extension を閉じられない|
|T3 別モデル|固定 bundled の全 12 行が freeform patch。gpt-5.5 は Lite 以外の比較対象だが patch は残る|T1＋T3 のみでは Fail。T2＋T3、T1＋T2＋T3 は T2 と同じ drift/backend 課題があり、提供資格も再確認。モデル変更の根拠なし|
|T4 別の公式版|0.177.1（`68bee04c62461278e97c4b88a9b04770aaa8539b`）には各 step の HostToolPolicy と startup ceiling の intersection、Remove が実在する。host が callback を供給する Rust 機能。通常 CLI に空 allowlist を指定して全経路を閉じる版は確認できなかった（S30）|バージョン変更だけを採用する根拠なし。変更時は binary/protocol/認証・usage・全 F を再承認|
|T5 専用 build|thread 作成・復旧時に空 policy を必須化し、全 source の登録と hosted/final serializer、dispatch、step drift、起動 side effect を独立拒否。hash 付き registry/送信前 API を用意|Rust toolchain・Cargo.lock・固定依存・build flags/target を固定し、二系統再ビルド、成果物 digest/署名、SBOM・Apache-2.0/NOTICE と第三者ライセンス、脆弱性・差分追跡、更新ごとの全否定試験と配布責任が必要。今回ビルド・配布採用なし|
|T6 ツールなし別 API|Responses API で tools を渡さず tool_choice=none を使う設計案。provider の契約と server-side 範囲を別に確認する|API キー・別課金、利用枠/監視方式、取消と終端・重複防止を再設計。ChatGPT usage 案 B と同一扱いできない。本人の別承認が必要。[API 仕様](https://platform.openai.com/docs/api-reference/responses/create) ／ [課金の区分](https://help.openai.com/en/articles/8156019)|

D0-1 は全経路の強制と設定変化の検出が不足。D0-2 を採る根拠は stock の部分的な事前拒否と、上書きによる反例の双方。D0-3 は標準設定で空の模擬要求を作れたため全面不可と判定できない。D0-4 に該当するのは公式 core suite の依存取得など未実施部分で、今回の全体判定を妨げない。ケース別の期待・結果・残条件は[試験記録](opening-seed-loop-l2b1d0-test-results.md)。

### 7. 次工程への引継ぎ

- **固定する候補。** CLI/tag/source、対象 OS ごとの配布物、`gpt-5.6-luna/openai/low/default`、認証 mode、単一明示 catalog の blob、allowlist 化した config layers、feature と provider の実効値を束ねる。mock 用 loopback や架空認証を live 設定に採用しない。Windows 配布物の identity、実アカウントの資格は未固定。
- **Preflight と再承認。** 入力 byte SHA-256、解決後の厳格な schema・単一完全一致 slug・origin、registry の (namespace,name,type,exposure,source)、合成/遅延/hosted、wire 定義・継続履歴を正規化して別々に hash 化する。空配列の hash と未取得を区別する。起動・再開・各送信直前に同一 binding を原子的に照合し、検査後の再読・置換を防ぐ。override、未知の追加、provider/model/資格/boot/CLI/設定/台帳証拠の変化、観測器の欠落は開始前拒否・実行中停止・承認失効。再開は既存予約の照合に限定する。この強制は後続実装であり F15 は未合格。
- **L2b-1d-1。** 利用者が T1＋T2 の追加調査を選択した場合、VM 購入・構築前に Windows 11 Home の仮想化、CPU・RAM・ディスク、ライセンス、guest OS、二主体 credential 分離、local/hosted 強制の成立条件を机上照合。特に stable な送信前照合手段と backend の契約上の制限を先に解決できるか判断する。
- **L2b-1d-2。** 別承認で専用 guest・共有禁止・ACL/Job/egress gateway、RPC allowlist、watchdog、preflight/manifest、fixture と所有終了証拠を実装。I の A01–A12、とくに A04/A05 は全登録 source、step 切替、compaction、extension、禁止 call と backend を含めて再試験する。
- **L2b-1e。** 分離成立後のみ、別の読取専用承認で正規 ChatGPT 認証・model/plan/tier、routing・usage account 一致、案 B の鮮度と監視を確認。提供者の文書化された server-side 制約・管理設定を照合し、確認不能なら Unknown。read-only 検証では turn を開始しない。
- **L2b-1f。** 全必須項目合格、fresh gate、本人の新しい live 承認と未消費予約、固定入力/終端・所有照合が条件。現行 `--live-worker` は `phase=held`、`reason=live_windows_tool_isolation_unverified`、両 worker flag=false、終了 3 のまま。
