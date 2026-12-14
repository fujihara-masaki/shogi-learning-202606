# L2b-1g　公式根拠と固定依存

[主文書](opening-seed-loop-l2b1g-api-feasibility.md) ／ [費用試算](opening-seed-loop-l2b1g-api-cost-estimate.md)　調査日 2026-12-14 UTC。S・K・C・J・MS と下記の補助資料は Codex による静的確認。H は依頼者から共有された ChatGPT 側の公開資料確認結果。実アカウント・project の実効値は全て未確認。

## 公開 API の仕様

**S** は OpenAI 公開 [openai-openapi](https://github.com/openai/openai-openapi/tree/f74d8bb259ed286efbe570540c2d7afbf6eff4d0) の OpenAPI 3.1.0、OpenAI API 2.3.0。固定 commit は `f74d8bb259ed286efbe570540c2d7afbf6eff4d0`（2026-12-12）。[YAML](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L1) の SHA-256 は `d1f351d3f92877951e801480d90329f0eb46f3e76ae80fa72ed4ae9c0c99fc1c`、同じ版の [JSON](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.json) は `0a5eb4ebb255f437ed0438ec4633e4eb884d809226e672fcdbef3d14d2cf0a95`。YAML の行と JSON の paths / components.schemas を照合した。API バージョン名だけではこの内容を再現できない。

|記号|固定仕様の参照箇所|読めることと限界|
|---|---|---|
|S1|[Responses POST](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L21910)・[CreateResponse](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L51907-L52078)・[ResponseProperties](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L76573-L76624)・[入力](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L58251-L58405)|input、履歴、background、store、max_output_tokens、text、tools。履歴等を許す広い仕様なのでローカルで縮小する|
|S2|[Tool / ToolChoiceOptions / ToolsArray](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L81147-L81405)・[OutputItem](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L61955-L61994)・[Chat の none](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L47502-L47533)|none はモデルの呼出しを禁じる。出力型と権限表の列挙範囲は異なる|
|S3|[GET](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L23261)・[cancel](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L23490)・[Response](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L74178-L74238)・[処理枠](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L92292)・[Chat 作成](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L2389)・[保存済み Chat の取得](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L3527)|ID 指定、status、background 限定の取消。POST /responses の引数に再送の一意性保証を見いだせない|
|S4|[モデル型と停止予定](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L60792-L61005)・[effort](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L74058)・[出力形式](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L80983-L81048)・[Chat JSON Schema](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L75514)|共有型は任意文字列も許す。全モデルの機能行列や提供保証にはならない|
|S5|[service tier](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L80774)・[usage](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L77925-L77969)・[集計](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L18351)・[集計結果](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L82140)・[Costs](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L12144-L12244)・[金額](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L48310)|実処理 tier、cache write を含む内訳、管理者用集計の粒度と絞込み|
|S6|[hosted 権限 GET/POST](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L15458-L15625)・[enabled](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L57418)・[5 項目](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L62534-L62600)・[model 権限](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L15626)・[mode](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L62626)|AdminApiKeyAuth、project ごとの効力。反映完了の時間や包括的な禁止は記載を確認できない|
|S7|[組織と project の上限](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L30648-L30968)・[状態と金額](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L95753-L95953)・[project 通知](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L16414)・[キー上限](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L92085-L92191)|hard spend limit と通知の別リソース。設定済みでも遅延を見込む|
|S8|[キー管理](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L14301-L14576)・[キーの返却項目](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L62182)・[service account](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L16008)・[専用キー](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L31046-L31118)・[作成型](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L96042)|role、scope、期限、削除、既存 key 更新、認証キャッシュ。API の例に api.responses.write がある|
|S9|[組織の保持](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L12364)・[project の保持](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L15025)・[種別](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L62394)・[store](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L52006-L52015)・[旧 cache 指定](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L61368-L61379)・[cache options](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L92370-L92404)|保存例外・ZDR の利用資格・モデルごとの適用範囲は運用前に別途確認|

## 実装と解説の根拠

**K** は [openai-python](https://github.com/openai/openai-python/tree/249599d8c6a48288735a5815cbabbd52c03f13de) の [3.68.0](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/_version.py)、commit `249599d8c6a48288735a5815cbabbd52c03f13de`（2026-12-12）。以下は同期 HTTP の経路を追った結果。この SDK の実行・インストール・実認証は行っていない。

|記号|固定ソース|確認点|
|---|---|---|
|K1|[Responses](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/resources/responses/responses.py#L1432-L1486)・[build](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/_base_client.py#L626-L727)・[UTF-8 化](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/_utils/_json.py#L11-L26)|maybe_transform、extra_json 合成、openapi_dumps、HTTP request 組立ての順|
|K2|[既定値](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/_constants.py#L6-L10)・[retry 条件と redirect](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/_base_client.py#L1031-L1076)・[試行ループ](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/_base_client.py#L1284-L1405)・[認証再送](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/lib/_client_auth.py#L278-L345)・[送信先](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/_base_client.py#L1199-L1209)|通常 retry と workload identity の再送は別。HTTP 依存も [pyproject](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/pyproject.toml) では範囲指定|
|K3|[header](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/_base_client.py#L563-L583)・[初期値](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/_base_client.py#L492)・[retrieve と cancel](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/resources/responses/responses.py#L1634-L1750)・[モデル](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/types/shared/chat_model.py#L18-L26)・[廃止注記](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/types/shared/chat_model.py#L102-L110)|ID の内部生成と header 送付、サーバーの重複排除契約は別|
|K4|[Python strict 変換](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/lib/_pydantic.py#L27-L75)・[公式 Node SDK 解説](https://github.com/openai/openai-node/blob/c407729b6b24a1752ff38ab63407c4bd5703be7d/docs/structured-outputs.md#L230-L244)・[未完了時の挙動](https://github.com/openai/openai-node/blob/c407729b6b24a1752ff38ab63407c4bd5703be7d/docs/structured-outputs.md#L42-L46)|root object、全項目必須、nullable、追加キー制限。ライブラリの parse 成功だけで採用しない|

**C** は公式 [OpenAI Cookbook](https://github.com/openai/openai-cookbook/tree/70ddb44b10ae224e8ae03e4c8a046c41957a7462) の commit `70ddb44b10ae224e8ae03e4c8a046c41957a7462`。例示と規範を区別する。

- C1　[単価表](https://github.com/openai/openai-cookbook/blob/70ddb44b10ae224e8ae03e4c8a046c41957a7462/examples/agent_optimization/simulation.py#L22-L53) と [検証日・モデル・課金の説明](https://github.com/openai/openai-cookbook/blob/70ddb44b10ae224e8ae03e4c8a046c41957a7462/examples/agent_optimization/optimizing_agents_for_cost_and_quality.ipynb)、[抽出と判定の例](https://github.com/openai/openai-cookbook/blob/70ddb44b10ae224e8ae03e4c8a046c41957a7462/examples/agent_optimization/live_api.py#L253-L369)、[処理設計](https://github.com/openai/openai-cookbook/blob/70ddb44b10ae224e8ae03e4c8a046c41957a7462/examples/agent_optimization/live_api.py#L70-L111)。価格データは 2026-09-14 確認分。simulation.py の SHA-256 は `5727a1c5fc92e853f6fd4309104cecc2bd0172313aa5b22c94c5059e203e04c6`。例の推論コードは未実行。
- C2　[費用予約の解説](https://github.com/openai/openai-cookbook/blob/70ddb44b10ae224e8ae03e4c8a046c41957a7462/articles/per_run_spending_controller_responses_api.md#L366-L372) と [timeout 時の注意](https://github.com/openai/openai-cookbook/blob/70ddb44b10ae224e8ae03e4c8a046c41957a7462/articles/per_run_spending_controller_responses_api.md#L275-L277)。同期・単一プロセス前提の例。架空の単価は不使用。別途 [公式 Live Console](https://github.com/openai/openai-live-console/blob/5f64ecb3009d8274da9953c825d469ea6b6b67c3/README.md#L9) で ChatGPT と API の別課金を確認。
- C3　[旧資料の収録例](https://github.com/openai/openai-cookbook/blob/70ddb44b10ae224e8ae03e4c8a046c41957a7462/examples/data/oai_docs/models.txt#L172-L185)。学習・不正利用対策の歴史的説明に限定。Responses の現行規約を示すものではない。
- J　[公式 Agents JS の圧縮用定数](https://github.com/openai/openai-agents-js/blob/57aa3a0e07d01d1e24905d566e55f39543ca6e27/packages/agents-core/src/sandbox/capabilities/compaction.ts#L60-L81) と [モデルの対応](https://github.com/openai/openai-agents-js/blob/57aa3a0e07d01d1e24905d566e55f39543ca6e27/packages/agents-core/src/sandbox/capabilities/compaction.ts#L145-L199)。API の保証値には使わない。
- MS　[Microsoft CredReadW](https://github.com/MicrosoftDocs/sdk-api/blob/656e9656bfaef34dd29cd7ee9e1146aec17e924c/sdk-api-src/content/wincred/nf-wincred-credreadw.md#L59-L95)。現在の token のログオンセッションと資格情報の関係。

## 追加照合した固定資料

2026-12-14 に Codex が S の YAML・JSON と C1 の simulation.py を再取得し、上記 3 digest と一致。K の型・送信・認証経路、J の定数も同じ commit で再照合した。固定資料から言える範囲は次の通り。

|参照|今回の確認点|
|---|---|
|S4・K3　[Responses からの参照](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L76573-L76599)・[共有列挙](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L60886-L60910)・[Python 型](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/types/shared/chat_model.py#L7-L25)|ModelIdsResponses → ModelIdsShared に `gpt-6-luna`、`gpt-6.1-terra`、`gpt-6.2-sol`、`gpt-6.3-astra`。両固定版の共有列挙では 4 ID の日付版・停止注記を確認できず。nano とその日付版は [S4 の停止注記](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L60985-L61002) と K3 ともに 2027-04-01|
|S1・S3・S6　[Astra の作成例](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L23131-L23167)・[取消応答例](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L23542-L23557)・[model_permissions 例](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L62626-L62660)|Astra で reasoning.effort=high の例、別に background=true で cancelled の例。allow_list の例は Astra と Sol。各例を結合して同時利用可能とは判定しない|
|S1・S3・K1　[作成時の入れ子](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L51914-L51940)・[枠の定義](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L92286-L92304)・[Python 型](https://github.com/openai/openai-python/blob/249599d8c6a48288735a5815cbabbd52c03f13de/src/openai/types/responses/response_create_params.py#L380-L399)|`background_options.completion_window` の既定は `soonest`。割引枠 2h / 8h は Background・標準・非 stream を要求。S5 の標準 tier は `default`。優先制御用 continuation_id は復旧キーにしない|
|S9　[cache の対応範囲](https://github.com/openai/openai-openapi/blob/f74d8bb259ed286efbe570540c2d7afbf6eff4d0/openapi.yaml#L92370-L92413)|prompt_cache_options は gpt-5.6 以降。ttl は最低寿命、mode は暗黙の breakpoint を制御。アカウントの保持例外、モデル別の請求額までは分からない|

**G（補助資料）**　公式 openai/codex の commit `af745241256fd0964b6301e010da742e425f7a45` に同梱の [移行資料](https://github.com/openai/codex/blob/af745241256fd0964b6301e010da742e425f7a45/codex-rs/skills/src/assets/samples/openai-docs/references/upgrading-to-gpt-6-astra.md#L170-L211) は Luna と Responses、GPT-6 系一般の Structured Outputs・cache、Luna の reasoning の none に言及。[選定用の補足](https://github.com/openai/codex/blob/af745241256fd0964b6301e010da742e425f7a45/codex-rs/skills/src/assets/samples/openai-docs/references/latest-model.md#L1-L16) は 6.2 Sol の Responses 対応を記すが、現行性を保証しないと明記。旧 Astra・Sol の仕様や CLI 設定値を別版の API 上限に転用しない。G は比較の手掛かりに限り、固定依存には追加しない。

## 公開ページの照合範囲

**H1〜H7 は ChatGPT 側が 2026-12-14 に確認したという依頼者の報告の要約。** 同日 Codex から下記の developers.openai.com、help.openai.com の計 27 URL へ公開ページの取得を試みたが、再試行を含め CONNECT 時に 403。原典本文・更新日・ページの存在・SHA-256 は独自確認できていない。固定資料との一致と報告だけで補った部分を分ける。

|記号・確認先|報告された内容と境界|
|---|---|
|H1　[モデル一覧](https://developers.openai.com/api/docs/models)・[選定ガイド](https://developers.openai.com/api/docs/guides/model-selection)・[料金](https://developers.openai.com/api/docs/pricing)・[リリースノート](https://help.openai.com/en/articles/9624314-model-release-notes)・[changelog](https://developers.openai.com/api/docs/changelog)|2026-12-11 API 提供開始の GPT-6.3 Astra が確認時の最新フラッグシップ。GPT-6 系 4 ID と mini・5.4 の通常入力・cached 入力・出力は[費用表](opening-seed-loop-l2b1g-api-cost-estimate.md)に記載。S4・K3 で 4 ID を照合。公開開始日・最新性・GPT-6 の料金は報告に依拠|
|H2　[5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini)・[5.4](https://developers.openai.com/api/docs/models/gpt-5.4)|両 snapshot・context・最大出力・effort、mini の Responses と Structured Outputs、地域別処理 +10%、5.4 の入力 272K 超の追加課金条件を主文書 §4 と費用表に反映。標準単価は C1 と一致|
|H3　[Background](https://developers.openai.com/api/docs/guides/background)・[Cancel](https://developers.openai.com/api/reference/resources/responses/methods/cancel)|既知 ID で取得、Background の取消、queued / in_progress の監視は S3 と整合。同じ response の cancel の冪等性は報告に依拠。create 再送や ID 喪失時の復旧保証は導けない|
|H4　[Spend limits](https://developers.openai.com/api/docs/guides/spend-limits)・[Projects](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform)|組織・project・API key の hard limit と通知の区別は S7・S8 と整合。強制後の対象要求は 429。遅延による超過があり得る。S7 の設定項目だけから 429 の原因は特定できない|
|H5　[Your data](https://developers.openai.com/api/docs/guides/your-data)|明示同意なしの学習利用なし、abuse monitoring logs は原則最大 30 日、store=true は原則少なくとも 30 日（S9 と整合）、Background 既定枠での一時保存。例外、ZDR、Modified Abuse Monitoring、各枠の保持条件は別途照合|
|H6　[Python Responses](https://developers.openai.com/api/reference/python/resources/responses)・[Hosted tool permissions](https://developers.openai.com/api/reference/resources/admin/subresources/organization/subresources/projects/subresources/hosted_tool_permissions/methods/update)|S2 の none と S6 の 5 項目に一致。全内部処理の禁止や実 project の強制を証明しない|
|H7　[Request ID](https://developers.openai.com/api/reference/overview)|X-Client-Request-Id は通信異常時のサポートによる受理調査の手掛かり。S3・K3 からも重複排除・response ID 逆引き・終端保証は得られない|

**追加の照合先（H の確認報告なし）**　[Luna](https://developers.openai.com/api/docs/models/gpt-6-luna)・[Terra](https://developers.openai.com/api/docs/models/gpt-6.1-terra)・[Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol)・[Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra)・[nano](https://developers.openai.com/api/docs/models/gpt-5.4-nano)・[廃止表](https://developers.openai.com/api/docs/deprecations) は固定版の有無、個別機能、停止日、nano の最新価格を確認するための候補 URL。[Create](https://developers.openai.com/api/reference/resources/responses/methods/create)・[Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)・[Reasoning](https://developers.openai.com/api/docs/guides/reasoning)・[Prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching) は同時指定、数量制限、effort、保持・加算、[請求](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform)・[Costs](https://developers.openai.com/api/reference/resources/admin/subresources/organization/subresources/usage/methods/costs) は請求主体と精算条件の照合先。いずれも未取得。

**実環境**　提供資格・地域・実効 tier、モデルと権限・scope、保持・共有 opt-in、上限・請求・反映時間、同時指定の受理・取消・復旧は実アカウントで照会していない。承認、mock、実機で必要な証拠を[主文書](opening-seed-loop-l2b1g-api-feasibility.md) §13〜16 に分離した。

## リポジトリの固定証拠

#78 の base は `claude/clever-hopper-bphezm` @ `49e45f45bd03bb958cfef1088f1fa44b67c15cdd`。以下の head は `codex/` 配下。#79 からは直前行の ref / SHA が base。開始時と提出直前の照合対象は双方の ref と SHA、同一 repo、open、draft=true、merged=false、auto_merge=null、各 base→head の `git merge-base --is-ancestor`。#86 の固定 base は E、追加照合の開始 head は `697a456cb9811a342b24e90a97dd280da7e69f8c`。

|PR|head ref|head SHA|
|---|---|---|
|#78|wikipedia-seed-loop-foundation|`b438609f4bd7c04ff812d64e7de74718b935a39f`|
|#79 P|opening-seed-loop-poc-plan|`d9299b4d897849c218695f0cf1d5057e43e30af2`|
|#80 L|opening-seed-loop-l2b0|`75718764a5794321a55b9b01f130a1c1eb4480f5`|
|#81 U|opening-seed-loop-live-usage|`7e9d505b1b410e8512a96fd4d7738012308c5ba3`|
|#82 W|opening-seed-loop-live-worker|`0048733219f18b232005e3d63f0cf7ede3572056`|
|#83 I|opening-seed-loop-isolation-design|`16233a6f08e0ce60b7943efdf08b5ba977334dd6`|
|#84 F|opening-seed-loop-tool-isolation-feasibility|`465d671b505a7396213f59502b5ba0aa01ec6a5a`|
|#85 E|opening-seed-loop-tool-isolation-enforcement|`9a767fe3ac8e9f301e45bd95027446792f8e8262`|

各行は `git cat-file blob "$commit:$path" | sha256sum` に相当する Git blob 実 byte。P/U/W/I/F の固定値は [E の台帳](opening-seed-loop-l2b1d0a-test-results.md) と [F の I 行](opening-seed-loop-l2b1d0-test-results.md) に対して、各固定 head、F、E、提出 head で照合する。E のみの 7 件は F..E の追加ファイルを列挙し、E と提出 head を比較する。CRLF 変換後の作業コピーや Git の object ID で代用しない。

|固定時点とパス|SHA-256|
|---|---|
|P `docs/opening-seed-loop-poc-plan.md`|`bfe9187863c66828c3f7edee175ee1b718a37651c6b213db9e031b748e076924`|
|U `docs/opening-seed-loop-poc-operating-decisions.md`|`3c9d31b83ece854f5d77f2c2489fd9cbb08818ea5b8a99c16366271b3f53569f`|
|W `docs/opening-seed-loop-l2b1b.md`|`80166961dacf4ae4c3879add56c5b2b9339112d134d3fe6d55248784e65d75a6`|
|I `docs/opening-seed-loop-l2b1c-isolation-design.md`|`c54056e7fcee02ba0f54a5a7dcc3cff689a05e57c600fcb620ed70136883505e`|
|F `docs/opening-seed-loop-l2b1d0-tool-isolation-feasibility.md`|`d99d21142ec9896c74c67c227b8ff8ede06857e374f1d7db92f8a3bd263ba224`|
|F `docs/opening-seed-loop-l2b1d0-test-results.md`|`6cb5a8ba4228ef4799ea96d10dc9b8b46d0945a1d7ae1e8da7c5162946af542d`|
|F `docs/opening-seed-loop-l2b1d0-tool-inventory.json`|`742b78e13dd632ecc254929d5a956fc4b6e944dcbc9ba72025d884a7e0542f04`|
|F `research/l2b1d0/offline.py`|`cbb9a1eb64ee6612a22054a5f0837c02a1ade935acfc8a0a5221b1185ef6f185`|
|F `research/l2b1d0/probe.py`|`e2fbbf672ff10fcb2765e5d8efb93cedc5c118580a68ba5e0869780bc3cc183e`|
|I `scripts/seed_loop/live_worker.py`|`90570e34afbe3477d41d0306ac3cbb3d1a3613b7ff35d7abae3951ed6e975a99`|
|I `scripts/seed_loop/live_worker_contract.py`|`0f25c7c5c9522b2f57ca6cf0788020116c3c8cdc0785662c24676b2b3f99a165`|
|I `scripts/seed_loop/live_turn.py`|`1934f69ea35a0e2bb00ebed3caa4e3de479f84643de7d7e448f0c01582614de3`|
|I `scripts/seed_loop/live_worker_state.py`|`b555a1d66228287b115efeaef95d6c14bc22470d5ea16e73704558648882752a`|
|I `scripts/seed_loop/live_worker_supervisor.py`|`9cdb640dccb70f635548e5ce798c4950fa9b8689973ff4884a0a31db5e9b9a0c`|
|I `scripts/seed_loop/live_usage.py`|`c5a60885a5ceb4df5d9d2a8956f71e040f84c4739d96b0bb81410d69b6f0ec5e`|
|I `scripts/seed_loop/live_contract.py`|`172922282170153a0d739db13fffbc9a78d599eed891f30af43c0ecf2f2ed0b3`|

|E が追加した 7 件|SHA-256|
|---|---|
|`docs/opening-seed-loop-l2b1d0a-test-results.md`|`bcae48162d9cc769449ef21ea04e4908fb8bc8d24c1dbacc1886b48d46639256`|
|`docs/opening-seed-loop-l2b1d0a-tool-isolation-enforcement.md`|`380b80e16cba489711d2c1ab16e69db7b681337a3a015d4676dbf64024407894`|
|`research/l2b1d0a/catalog_validator.py`|`94106f915d547cf8b60d7a7dd059672e51b6147d6f70ec6e708a9a57c019f38e`|
|`research/l2b1d0a/experiment.py`|`fca5ffadf963de343e142055a81127cb275ef9e230ea6419e0c140b993cc545a`|
|`research/l2b1d0a/offline.py`|`a04d380b29bb7df3e0cdbd26f2cb47df53c6afb8afce368d347e5f909a38ad1a`|
|`research/l2b1d0a/rpc_validator.py`|`78e17ca839b3c4036382e994d7128e73067013ae463815df3ec7474a94bc70cf`|
|`research/l2b1d0a/test_validators.py`|`75a146a52b3aaa0d021316bbe2591b55d51407c288eeb697c7343022b686d036`|
