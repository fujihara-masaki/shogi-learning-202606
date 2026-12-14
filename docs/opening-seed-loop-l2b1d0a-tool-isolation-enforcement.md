# L2b-1d-0a　固定版 App Server の送信前検査と継続判断

**D0a-3　アーキテクチャの再選定を推奨する。** 外部入力は絞れるが、固定版の通常クライアントで送信ごとに最終内容を審査して拒否する方法を確認できなかった。禁止 call を返した模擬試験では、1 turn の内部から次の POST が実際に届いた。ChatGPT 側で外部操作を禁止する契約も未確認。#83 の A04/A05 を維持し、VM 構築と実推論を保留する。次は T6 の契約と費用を机上で比較し、成立しなければ自動推論を見送る。

[試験記録・固定値・再現手順](opening-seed-loop-l2b1d0a-test-results.md) ／ [F の調査](opening-seed-loop-l2b1d0-tool-isolation-feasibility.md) ／ [F のソース台帳 S01–S30](opening-seed-loop-l2b1d0-test-results.md) ／ [I の必須条件](opening-seed-loop-l2b1c-isolation-design.md)

## 1. 固定境界と課題

#78 → #79 P → #80 L → #81 U → #82 W → #83 I → #84 F の head/base と実 byte は試験記録に固定した。起点は F の `465d671b505a7396213f59502b5ba0aa01ec6a5a`。研究用コードのみ。公式 [rust-v0.167.0](https://github.com/openai/codex/tree/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a) のソースと Linux 配布物 0.167.0、固定文 1 turn を対象にした。実認証、実アカウント・実 backend 接続、実推論、VM、認証 broker、TLS 復号、専用 build、アプリへの組込みは行っていない。

|条件|stock での反例|今回の境界|
|---|---|---|
|F06|重複行の順で patch が変わる。未知の selector も通る|Gate 1 で起動前拒否|
|F07|最長 prefix や Synthetic でも別 slug を送る|Gate 1 の固定選択と Gate 2 の thread/turn 完全一致。内部 fallback は残る|
|F08|thread の config だけで update_plan が戻る|Gate 2 で不要なキーをすべて拒否。環境や管理レイヤーは別問題|
|F15|開始前に全登録・最終送信内容を強制照合しない|Gate 3 不成立。STDIN の検査後も CLI が独立に要求を作る|

## 2. Gate 1　固定 catalog と入力の保全

[実装](../research/l2b1d0a/catalog_validator.py) は F の `prepare("locked")` と独立に、S12 の実 byte SHA-256 を確認し、該当する唯一の `gpt-5.6-luna` 行から次の値を固定する。

|項目|契約|
|---|---|
|モデル行|apply_patch_tool_type は明示 null、shell_type は disabled、tool_mode は direct、multi_agent_version は disabled、experimental_supported_tools は []、supports_search_tool は false|
|その他の属性|指示、reasoning の選択肢、Web の種別、Lite、modalities、tier 情報等を含め全階層で元の行と同じ。未承認の緩和・追加・省略なし|
|実行選択|model の完全一致、provider=openai、effort=low、tier=default を別に照合。提供資格・課金・認証・サービス側の利用権限を catalog で変更しない|

UTF-8 の JSON、重複キーなし、有限数、root は models だけ、配列 1 行。型・キー・列挙・値をソート済み JSON 同士で照合し、さらに改行を含む入力そのものを固定 digest に照合する。false と 0、null と欠落、同じ意味の異なる byte 列も区別する。serde の補完前に拒否する。汎用モデル追加機能は設けない。

**保全範囲。** [隔離 runner](../research/l2b1d0a/offline.py) は F の固定ソース・binary・fixture を検査し、ケースごとの専用 root で生成と実行を分離する。実行前に catalog と config を 0400、専用親を 0700 にし、各ファイルと /case を個別に read-only bind mount、home の専用親も mount point とする。権限を落とした側でも read-only と書込み open の失敗を確認。絶対パスの各成分を親 FD 基準で no-follow、単一 link の通常ファイル、所有者、mode、親とファイルの device/inode、サイズと時刻、読取り中と読取り後の identity、固定 hash を検査する。検査後に起動直前、各 RPC 前と終了時に再照合する。実際の推論送信直前には再照合できない。

- S07–S15 の明示 catalog は startup の static manager が保持する。F の file_change と thread_override は既読行を交換しなかった。thread/turn の設定、provider、step の実効値は別に解決される。実行 fixture は空の cwd・専用 home・固定 config・明示環境。任意の profile、親 project、管理設定、plugin、別 client の混入を本番で排除した証拠はない。
- E07 は書換え、同一内容の rename 置換、親・末端 symlink、相対参照、hard link、再起動時の差替え等を確認した。独立したファイル名を CLI が再 open する。ホストの同一実体への別経路、特権者の再 mount、短時間の差替え復元を hash だけで排除できない。再開・再起動は旧承認を流用せず、既存予約の照合と再検査を要求する。
- Windows は未試験。ACL と実行主体を分離し、全親の junction・reparse point、volume/file ID、link 数、書込み・削除共有、既存ハンドル、置換の競合、設定再読と復旧後の同一性を実機で検証する必要がある。今回の Linux 境界を移植可能とは判定しない。

## 3. Gate 2　固定 stdio の入力

[RPC validator](../research/l2b1d0a/rpc_validator.py) は W の 8 method の部分集合を状態別に許す。1 フレーム UTF-8、LF 込み 4096 byte 以下、複数行・batch・重複キー不可。固定版 stdio の形式で `jsonrpc` は付けない。request は id、method、params のみ。正整数 1 から連番で再使用不可。initialized は method のみ。値・全キー・型の一致を確認し、比較した正規形の byte だけを渡す。異常時は停止する。

|順序|許す入力と状態|
|---|---|
|initialize → initialized|F の fixture/1、experimentalApi=false、requestAttestation=false。研究用 clientInfo。返信を待ってから通知|
|模擬専用の別分岐|account/read（refreshToken=false）→ account/rateLimits/read（supportsLunaReserve=false、excludeResetCreditDetails=true）→ 同じ account/read で終了。この分岐では初期化を含め転送用 byte を一切返さない。監視の代用にはしない|
|thread/start|W の専用 /empty、model、modelProvider、serviceTier=null、never、read-only、ephemeral=false、config は model_reasoning_effort=low だけ。dynamicTools、instructions、feature、permissions、MCP、plugin、catalog 上書きなどは禁止|
|turn/start|直前に作成した専用 thread に予約した fixture-1 を一度だけ使う。W の固定 text と空 text_elements の 1 項目、model、low、serviceTierForTurn=default、never、readOnly・networkAccess=false。画像、URL、ファイル参照、出力注入等を許さない|
|turn/interrupt と thread/read|現在の thread と受理された turn の組だけを中断できる。read は所有 thread と includeTurns=true のみ。実行中または中断・不明後に照合 1 回で送信経路を閉じる。thread/resume、別 turn、再発行は不可|

予約は送信前に消費し、書込みや結果が不明でも戻さない。成功は所有者の一致、completed、単一の `SEED_LOOP_SMOKE_OK`、禁止 call なしが必要。研究用状態はプロセス内限定。実際のクラッシュ耐性・応答認証・永続化は W の代替にならない。

**互換性に関する追加の反例。** W の [new_thread_id](../scripts/seed_loop/live_turn.py#L224) は応答の serviceTier に null を要求する。固定した thread/start に対し、この模擬環境では文字列 default が返った。w_reply でこの必要条件を適用すると turn 前で停止する。以後の mock 観測は研究用に応答を明示 default に固定して行った。W の受入条件は維持し、両者の互換性は未合格とする。さらに [service_tier_for_request](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/protocol/src/openai_models.rs#L1125) は明示 default を送信時に省く。thread 応答、turn 指定、wire、実課金を同一視できない。

## 4. Step A / Gate 3　送信前に止められるか

固定版の config schema、CLI、安定 thread/turn schema、[App Server RPC](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server-protocol/src/protocol/common.rs)、hook、送信実装を照合した。**標準設定・安定 API による強制点は確認できず、Step C は打ち切った。** 以下は静的な経路の根拠。S 番号と併せて参照する。

|経路|検査可能な対象と限界|
|---|---|
|設定 → policy|S01–S10。内部 ToolPolicy の Some([]) は全拒否。host が ExtensionDataInit へ注入し復旧時も再供給する。通常の stock thread が使える設定や安定 RPC は確認できない。既定 None は通常選択|
|registry → prompt|S04–S06。各 step の core、external、hosted、合成ツールの登録後に model_visible_specs。[build_prompt](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/session/turn.rs#L1751) は incremental 時に prompt.tools を空にし得る。[world_state](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/session/world_state.rs#L177) の履歴も必要。model/list、MCP status、capabilities、debug 出力に全 registry と送信内容を拘束する機能はない|
|PreModelRequest|[hook 入力と結果処理](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/hooks/src/events/model_request.rs#L1) は観測専用。ID、cwd、model 等だけで、stdout の制御らしい JSON も診断用。非 0 は hook 失敗記録。[hook_runtime](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/hook_runtime.rs#L1130) は結果を通知し、[turn](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/session/turn.rs#L2809) は拒否分岐なしで stream へ進む。同期実行でも veto はない。PreToolUse、PreCompact、UserPromptSubmit は別のイベント|
|内部 contributor|[ModelRequestInput](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/extension-api/src/model_request.rs#L1) と [prepare](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/model_request.rs#L10) は metadata の追加と応答 stream 処理。最終 request を返却前に許可・拒否する契約がない。trace と通知も許可証にはならない|
|HTTP/SSE|[build_responses_request](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/client.rs#L1023) → [metadata・routing・入力の調整](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/client.rs#L1969) → [encode](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/codex-api/src/endpoint/responses.rs#L70) → [retry と transport.stream](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/codex-api/src/endpoint/session.rs#L122)。prompt の検査だけでは最終 byte、header、経路を拘束できない|
|WebSocket|[接続・差分・bounded_input](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/client.rs#L2145) → [送信](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/codex-api/src/endpoint/responses_websocket.rs#L1045)。generate=false の prewarm、previous_response_id、再接続、差分入力がある。HTTP 観測だけでは復元できない|
|継続と retry|[sampling loop](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/session/turn.rs#L1792)、[再試行](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/responses_retry.rs#L121)、[426 と fallback](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/client.rs#L2193)。同一 turn に複数 attempt があり、transport 切替は session に残る。RPC の消費回数とは一致しない|
|remote compaction|[provider の V2 選択](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/model-provider/src/capabilities.rs#L34)、[事前・自動 compact](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/session/turn.rs#L1631)、[履歴と tools](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/compact_remote_v2_attempt.rs#L172)、[別要求](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/compact_remote_v2.rs#L286)。foreground は client_session.stream と retry、background は HTTP executor を直接使用。公開 API の /responses/compact だけを想定した制限では覆えない|

**経路を無効にできる範囲。** 固定設定は [incremental_tools](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/session/step_context.rs#L55) を無効にし、新規 window に限定する。[組込み OpenAI](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/model-provider-info/src/lib.rs#L601) は WebSocket 有効。[provider マージ](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/model-provider-info/src/lib.rs#L788) の openai 項で変更できるのは制限付き catalog URL。[旧 WS・remote_compaction_v2 フラグ](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/features/src/lib.rs#L2264) は Removed。provider 独自の capability を変えられる場合でも、この固定 provider で全経路を禁止する根拠はない。mock の 426 は相手側の仕様。HTTPS CONNECT や宛先制限は暗号化本文を審査しない。独自中継や証明書検証の緩和は対象外。

### 定義の厳格な解釈

[Lite 分岐](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/client.rs#L1059) は prompt.tools が非空なら developer の additional_tools を作り、トップレベルを None にする。空なら追加 item も作らない。[serde](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/codex-api/src/common.rs#L280) は None のキーを省略する。通常 Responses の Some([]) と wire が異なる。F の inspect_request は欠落も空配列に正規化するため、今回は元のキーの有無を確認した。

- 明示 `tools=[]` でも証明できるのはその配列だけ。欠落はこの Lite 実装で説明できるが、サービス上の空集合との同等性は未証明。null・欠落・不明形を許可しない。空の additional_tools item もこの fixture の「item なし」と区別し、非空、namespace、nested、deferred、hosted を含め未対応形式は拒否する。
- tool_search_output の明示 [] は当該返却だけの情報。過去の tool state、incremental の追加・削除、暗号化された履歴、WS 差分を再構成できない場合も拒否。試験の observer は受信後の記述に限定し、未取得 inventory は null。正常な模擬出力も送信許可の実証には使わない。

|必要条件（依頼 §8.2）|固定版での判定|
|---|---|
|1 全要求、2 検査と送信の一致|初回・継続を受信後に観測。全送信を同期的に承認する API は未確認|
|3 厳格解釈、4 追加・遅延・hosted|内部表現と履歴が分かれる。全登録・合成定義を取得し強制する経路は未確認|
|5 model/provider/route、6 未知・欠落拒否|入力の固定まで。認証後の routing と最終本文を一体で拒否できない|
|7 不合格時の送信 0、8 故障閉鎖|Gate 1/2 の対象 RPC は 0。最終送信には適用不能。hook 失敗が拒否にならない|
|9 reconnect/retry/切替、10 送信台帳|attempt ごとの不可迂回性と未送信・送信済みの原子的な識別は未実証。W の予約だけでは足りない|

## 5. 禁止 call と継続の扱い

[output_item.done](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/stream_events_utils.rs#L316) は call を記録し dispatch を予約して needs_follow_up を立てる。[router](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/router.rs#L271) が function/custom、client 検索を解決する。[registry](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/registry.rs#L748) は計数・trace 後、名前未登録なら RespondToModel を返す。PreToolUse と handler に達しないが、履歴や計数は残る。default namespace の省略・空・functions は同値。別 namespace、正規名の衝突、external の先着・合成名の予約は別扱い。error_on_tool_collisions は検出済みの衝突に限る。

[公式テストの hidden MCP](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/router_tests.rs#L466) は登録済みで、[deferred dynamic](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/router_tests.rs#L518) は提示から除外できる。非表示の登録済み handler への独立 deny-all、動的な extension の全別名は未実証。検索の [空出力への変換](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/context.rs#L403) もあり、空の検索結果を検索 handler 拒否の証明にしない。公式 Rust テストはソース確認のみ。

**停止契約。** 禁止・不明 call を検出したら成功を不可逆に取り消し、途中出力を隔離し artifact に渡さない。既存予約を保持し所有中の thread/turn にだけ interrupt、remote 終端を照合し、別にローカル所有終了を確認する。結果不明時は held、明示再開は既存予約の照合のみ。試験の判定器は注入した禁止応答を知っており、最終文字列が一致しても held にした。stock の通知後に中断しても handler 起動前や次の POST 前に間に合う保証はない。後続 POST の阻止と登録済み handler の事前拒否はそれぞれ未解決。

## 6. Gate 4　サービス側の保証

- [hosted Web の登録](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/spec_plan.rs#L693) は mode と provider、standalone の選択に依存。web_search=disabled、apps・plugin・画像等の固定設定はクライアントの宣言を絞る。[管理設定](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/config/src/config_requirements.rs#L1034) は個別 app の enabled、tool の approval、MCP・許可 Web mode 等を扱う。[App Server 仕様](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/README.md#L195) には discovery を経ない hosted resource read もある。研究 RPC は許可しない。
- [workspace routing](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/README.md#L553) は認証主体と送信先の選択。API-key fixture は ChatGPT の discovery を再現しない。個人アカウント・workspace の実効管理設定、provider 独自の選択、connector、server-side extension、compaction 内の外部操作を一括で禁止する公式契約は確認できない。禁止されていないと断定もできず **F14 は Unknown**。
- 固定 client は [tool_choice を auto に固定](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/client.rs#L1156)。安定 API に none への変更点を確認できない。別契約の公開 OpenAPI 2.3.0（`f74d8bb259ed286efbe570540c2d7afbf6eff4d0`）では Responses の [ToolChoiceOptions](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L81276) の none はモデルによる tool call を禁止する。[project 権限](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L15458) と [対象 5 種](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L62534) は file_search、web_search、image_generation、mcp、code_interpreter の enabled を扱う。API project の仕様であり、ChatGPT の個人・workspace・包括的な内部操作禁止に適用できる証拠はない。いずれも設定変更・実照会なし。

## 7. F01–F16 の再判定

[個別 E01–E18](opening-seed-loop-l2b1d0a-test-results.md) と F の V2 再実行による。Pass は表の局所条件のみ。実サービスでの合格は付けない。F16 は既存アプリ入口。

|ID|stock / 既存判定|研究用入力検査・模擬 backend|本番の限界・根拠|
|---|---|---|---|
|F01|Pass 問題再現|bundled で exec 内に patch|全遮断は Fail、S06/S12|
|F02|Pass core shell|locked の exec、search_off の write_stdin は unsupported|別 RPC・子・hook は範囲外、S06|
|F03|Pass direct 比較|patch 定義が消え、custom call を拒否|全 filesystem は未確認、S04/S17|
|F04|Unknown|内部空 policy の論理は F V1。全登録のダンプなし|安定設定と全 source の網羅性なし、S01–S06|
|F05|Pass F の模擬提示範囲|初回・継続に追加定義なし。厳格な空 inventory は Unknown|Lite の欠落と明示 [] は区別、§4|
|F06|Fail|**Gate 1 Pass** 重複両順・selector を起動前拒否|stock は受理、S11/S14|
|F07|Fail|**Gate 1/2 Pass** 選択・入力の完全一致|内部 prefix・Synthetic・実 auth 変更を排除できない、S13–S15|
|F08|Fail|**Gate 2 Pass** thread 上書き拒否|実効 layer の全組合せ未確認、S08/S10|
|F09|Unknown|dynamic を転送前拒否。F の無効 MCP マーカーなし|実 plugin、connector、毎 step の contributor は不明、S18–S22|
|F10|Pass F fixture|合成名拒否と空の検索結果|検索 handler 全体は未確認、§5|
|F11|Pass 未登録|unsupported と canary 不変|登録済み hidden は別、S04|
|F12|Unknown|default alias、別 namespace の限定例|重複名・全別名・hidden の実行を網羅せず、§5|
|F13|Unknown|継続を観測。F の復旧は新規 turn 0。研究経路は resume 拒否|再接続、復旧後送信、差分、compaction は不明|
|F14|Unknown|模擬サービスの能力は対象外|実サービスの包括禁止契約なし、§6|
|F15|Fail 開始前の強制|前段検査のみ成立、禁止 call 後に再送信あり|送信ごとの強制は未実証、§4|
|F16|Pass|live は接続前に held 終了 3|解除しない|

## 8. 継続判断と代替

D0a-1 は Gate 3/4 と W 応答照合が不足。D0a-2 の部分成果は残るが、残課題を標準設定で解消する具体的な機能が見当たらない。D0a-4 に該当する環境不足は Windows・実契約等の部分に限る。**D0a-3** は個人開発の負担と現時点の証拠に基づく。固定版での数学的な実現不能を主張しない。

|評価軸|T1＋T2 固定版＋外部検査|T4 別の公式版|T5 専用 build|T6 ツールなし別 API|
|---|---|---|---|---|
|事前遮断|入力のみ|安定拒否 API が条件|空 policy と全登録・dispatch を強制する設計|送信スキーマを単一化、none の対応を要確認|
|全要求|自動継続等が残る|全 transport 再監査|全 serializer・retry・復旧の改修|専用 client で単一路線、SDK 自動 retry も禁止・検査|
|backend|Unknown|契約再確認|改造してもサービス保証は別|project 権限＋契約検証が必要|
|資格情報|CLI 保護と隔離が必要|配布版の認証再審査|秘密を扱う独自配布物の監査|専用 project、最小権限、鍵の隔離・失効|
|ChatGPT 契約|W の前提、実資格未確認|互換性要確認|サポート・認証条件の確認必須|別契約・別課金として本人判断|
|usage|U 案 B 維持|schema・bucket 再検証|変更追随が必要|費用と token の別監視を新設|
|turn・中断・終端・重複|W の予約は残る。tier 差・内部継続あり|全状態機械を再試験|内部 attempt と台帳の結合が可能|response ID・取消条件・結果不明時の照合を再設計|
|Windows|B5 未検証|新配布物と B5 再試験|署名・配布・ACL・隔離|専用 client と鍵保護の実機試験|
|初期工数|入力は小、残る強制が大|中～大、適合版が前提|特大、再現 build・監査|中、課金設計を含む|
|保守|固定版の追随と経路再監査|版ごとに再認証|最大、脆弱性・依存・署名・ライセンス|API 変更と料金・上限の監視|
|構造化抽出|固定文以外は未承認|同左|抽出用途には維持費が重い|固定資料からの構造化出力と相性が良い。独立検証は必須|

T4 の具体例は F S30 の 0.177.1 に限る。HostToolPolicy は Rust host の機能。固定版の安定設定に算入しない。T5 は設計比較に留める。

**次工程と打ち切り条件。** T6 の机上審査にまず 1～2 人日を見積もる。候補 API・model での none、全 hosted 能力の禁止範囲、保持・課金・予算・認証分離、送信前の固定化、取消と結果不明時の重複防止を契約で確認する。[公開 Responses の cancel](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L23490) は background=true 限定。接続切断を remote 終端に数えない。別承認後の試験案は偽 transport で送信 0、追加定義、retry、失敗時の予約、取消・二重開始、費用見積りの境界を検査すること。根拠欠落、費用不許可、終端確認不能なら停止する。今回の API 利用・移行はない。

再利用候補は validation runner、task 台帳の予約・履歴保全、出典の独立レビュー、artifact validator。通信、承認 binding、応答形式、時間・費用の監視は新契約に分離する。#81 の使用率を API 課金に換算しない。T1＋T2 の再開条件は、全 attempt を拘束するサポート済み機能とサービス側禁止契約が新たに示されること。根拠が出た場合のみ 1 人日程度の仕様照合後、§4 の 10 条件を全 transport の障害注入で否定試験し、1 経路でも迂回可能なら打ち切る。

**維持する現行契約。** CLI 0.167.0、両 capability false、使用済み 25% 以上で新規開始禁止、30% 以上で停止・中断。poll と usage read timeout 各 15 秒、鮮度と turn 上限各 120 秒、中断後終端照合 30 秒、承認期限最大 24 時間。監視遅延等により 30% の厳密な上限保証はない。1 task・1 worker・1 turn、repair 0（将来累計上限 2）、fail-closed、明示 resume、remote 終端とローカル所有終了の区別、test/live 承認分離、完了済み start/resume は already_completed・終了 3、証拠保全を維持する。
