# L2b-1g　T6 推論 API の実現可能性と方式の再選定

**総合判定は T6-D4（判定不能）。採用と実装を保留する。** 次に仕様を照合するなら **T6-B、Responses API の Background mode** に絞る。理由は、返された response ID を使った明示取消と状態照合を両立できるため。送信後に ID を失うと、この利点は使えない。プロジェクトで禁止できる hosted tool の範囲、対象モデルでの同時利用条件、保持条件、当日の適用単価も確定していない。

[公式根拠 S1〜S9・K1〜K4・C1〜C3・J・MS と固定 digest](opening-seed-loop-l2b1g-api-sources.md) ／ [全 48 ケースの費用比較](opening-seed-loop-l2b1g-api-cost-estimate.md)　調査日 2026-12-14 UTC

## 1. 背景・責務・対象外

[E §8](opening-seed-loop-l2b1d0a-tool-isolation-enforcement.md) の D0a-3 と [E の実験](opening-seed-loop-l2b1d0a-test-results.md) を継承する。固定版 0.167.0 は最終送信前の拒否点がなく（F15）、禁止 call 後も継続 POST が届いた（E16）。Lite の tools 欠落と空配列の同等性、ChatGPT 側の操作禁止（F14）は未確認。thread の serviceTier 応答も W が要求する null と一致しなかった。[F の調査](opening-seed-loop-l2b1d0-tool-isolation-feasibility.md)・[試験記録](opening-seed-loop-l2b1d0-test-results.md) の局所的な成功と反例を保存する。公開 API の仕様を旧経路へ遡及しない。

将来の T6 では Python controller が、固定版取得・対象確定、正規化と hash、queue・台帳・予算、要求生成と検査、通信管理、証拠保存、変換、許可差分の適用、自動検証、停止復帰、Draft PR と CI 確認までを統括する。取得、推論、検証、公開の権限は分ける。モデルの役割は固定した本文からの構造化抽出、別要求による独立出典レビュー、許可済み修正候補の生成に限定する。

今回の範囲は E が提案した 1〜2 人日規模の机上審査。新規文書のみ。実 API・実 project の照会や変更、キー発行、請求設定、実推論、VM・bridge・gateway、adapter 実装、Wikipedia 取得、手順抽出、Seed 変更、統合を行わない。通常の GitHub 提出と回帰試験はこの文書差分だけを対象とする。

## 2. 固定依存と維持条件

#78 → [#79 P](opening-seed-loop-poc-plan.md) → [#80 L](opening-seed-loop-l2b0.md) → [#81 U](opening-seed-loop-poc-operating-decisions.md) → [#82 W](opening-seed-loop-l2b1b.md) → [#83 I](opening-seed-loop-l2b1c-isolation-design.md) → #84 F → #85 E。調査起点・提出 base は `codex/opening-seed-loop-tool-isolation-enforcement` @ `9a767fe3ac8e9f301e45bd95027446792f8e8262`。各 ref、SHA、P/U/W/I/F の 16 件と E 追加 7 件の実 byte SHA-256 は[固定証拠](opening-seed-loop-l2b1g-api-sources.md#リポジトリの固定証拠)に記載。既存 PR の内容・状態・向きは変更しない。

旧経路は 1 task・1 worker・1 turn、repair 0、承認最大 24 時間、test/live 分離、絶対使用済み 25% 以上で新規開始・成果採用禁止、30% 以上または監視異常で中断。poll と usage 読取りは各 15 秒、鮮度と turn は各 120 秒、終端照合は 30 秒。明示 resume、完了済み再開の拒否、予約保持、所有終了、証拠保全を維持する。[live_worker.main](../scripts/seed_loop/live_worker.py#L677) は接続生成前に `phase=held`、`reason=live_windows_tool_isolation_unverified`、`worker_connected=false`、`worker_start_permitted=false`、終了 3。過去の診断・承認・CODEX_HOME・ChatGPT ログインに触れない。以下は別契約の案であり旧設定を更新しない。

## 3. 方式比較

根拠は S1〜S5、S8〜S9、K1〜K3、C2。D は製品・機材未選定。A〜C でもモデル固有の対応は別に確かめる。

|観点|T6-A 同期 Responses|T6-B Background Responses|T6-C Chat Completions|T6-D ローカル文字推論|
|---|---|---|---|---|
|モデルの操作|明示 [] と none|A と同じ|none、tools は空に固定し受理を要確認|純粋な生成器と無権限の実行環境を要選定|
|構造化|text.format の strict|A と同じ|response_format の json_schema|文法制約と厳格な再検査を個別確認|
|要求境界|POST /responses 1 件|作成 1 件、GET と cancel は別枠|POST /chat/completions 1 件、n=1|単一ジョブ受付を独自設計|
|識別と中断|非 stream は返信まで ID 不明になり得る。cancel 対象外|受付後の response ID、background=true のみ cancel 可|completion ID。対応する取消 API 未確認|永続 job ID、専有 process の中断が必要|
|終端と復帰|正常時 status、保存済みなら ID で取得。切断時は照合不能になり得る|既知 ID なら GET、喪失・期限切れは保留|store=true の保存結果は取得可。進行中の終端監視を満たせない|専有ホストの job と子の終了・計算資源解放を別々に確認|
|計測|input/output と内訳|終端で usage。待機中は未確定|prompt/completion と内訳、finish_reason|固有 tokenizer、PC・電力・運用費も要計測|
|権限と保持|専用キー。store=false は復旧に不利|専用キー。保存同意が必要|専用キー。保存なしでは後追い困難|クラウドキー不要の案。モデル取得元、ログ・一時ファイルも管理|
|Windows・負担|HTTPS、鍵保護は要試験。小〜中|HTTPS と照合台帳、鍵・保持監査。中|HTTPS。終了契約を補う負担が残る|RAM/VRAM・速度・品質・ライセンス・更新・隔離を未検証。大|
|結論|Fail、明示取消が必須|Unknown、再照合の第一候補|Fail、取消と終端確認不足|Unknown、代案。外部請求なしだけでは通さない|

同期で stream を使って早く ID を得ても cancel の条件は変わらない。接続切断、HTTP timeout、プロセスの終了を remote 終端として扱う方式は採らない。

## 4. モデル比較

同じ時点の標準単価を公式例で比較できる 3 種を比較した。S4、K3、C1、J に基づく。新しい系列も共有型にあるが、価格・日本語の将棋精度・制約を同じ条件で比較できていない。下表は候補の識別用であり、可変 alias への自動切替を許可しない。

|候補と固定 ID 案|提供・停止予定|Responses / strict / effort の根拠|context 参考値 / 最大出力|標準入力・cache・出力 USD/100万|
|---|---|---|---|---|
|低価格 N　`gpt-5.4-nano` / `gpt-5.4-nano-2026-03-17`|両 ID とも **2027-04-01 停止予定**。比較のみ|共有型に列挙。C1 の分類例で Responses、strict、low|400,000 / Unknown|0.20・0.02・1.25|
|バランス M　`gpt-5.4-mini` / `gpt-5.4-mini-2026-03-17`|両 ID を列挙。固定版に停止注記なし|C1 の判定例で Responses、strict、low。抽出の第一比較候補|400,000 / Unknown|0.75・0.075・4.50|
|精度優先の比較 R　`gpt-5.4` / `gpt-5.4-2026-03-05`|後者は J に記載。S4 の列挙は alias のみ。固定 ID の提供、停止日は要確認|C1 に Responses と high 等の利用例。選定 snapshot の strict は Unknown|1,047,576 / Unknown|2.50・0.25・15.00|

- 価格は **2026-09-14 時点の公式例**。reasoning は課金出力に含める。J の数値は SDK の圧縮判定定数であり、API の実効 context 上限は全候補 Unknown。S4 の effort 全体は none / minimal / low / medium / high / xhigh / max。各モデルで全値を許す根拠はない。固定候補は M の low と R の medium で比較し、同時指定の公式確認までは送らない。
- 3 種ともテキスト入出力に日本語を使う案。UTF-8 で扱えることと日本語対応範囲・精度は別。日本語での対応保証、将棋表記の読解、各 snapshot の Background、最大出力、保持との両立、提供地域・利用 tier・組織確認の要否はそれぞれ Unknown。API 課金を承認した専用 project に当該固定 ID の利用権と必要な rate limit があることを別途要求する。ChatGPT での利用可否は根拠にしない。
- 停止注記の欠如や SDK の型受理は提供証明にならない。将来はモデルページ・廃止表・料金表で同一 ID の能力を照合し、承認後の権限確認でも一致しなければ保留。上限不明の欄に例の max_output_tokens を転記しない。

## 5. ツールの事前遮断と backend

|層|T6-B の要求|証拠と残る限界|
|---|---|---|
|1 定義|最終 body に `tools=[]` を必須化。欠落、null、非空、別名・遅延定義は送信前拒否|S1・S2 の ToolsArray は minItems 指定なし。固定モデルの実受理は未検証|
|2 API|明示 `tool_choice="none"`。parallel_tool_calls=false も固定|S2 の none はモデルがツールを呼ばず message を作る契約。並列無効化だけでは単独 call を防げない|
|3 project|専用 project の hosted 権限を全 5 項目 false、モデルは allow_list|S6 の変更対象と返却値に限定。全機能の包括的な deny とは評価できない|
|4 ローカル|dispatcher・plugin 読込み・subagent 起動・ツール出力返送・自動継続の経路を作らない|受信後の検出は追加防御。E16 の継続を禁止するには送信回数の拘束も必要|
|5 provider 内部|未申告の外部操作を含め禁止範囲に関する独立した根拠を要求|内部処理・暗黙の機能・新機能への適用は Unknown。client からの観測だけでは証明不能|

S6 の管理 API は `/v1/organization/projects/{project_id}/hosted_tool_permissions` の GET と POST。AdminApiKeyAuth と操作権限が必要で、権限不足は 403。管理担当が許可を得た場合のみ、file_search、web_search、image_generation、mcp、code_interpreter の各 enabled を明示的に false とする案。更新応答と独立した GET で同一 project の全項目を比較し、後続の開始前にも読み直した署名付き証拠の版・有効期限を検査する。欠落・未知・読取り不能・変更時は失効。最低 role、反映時間、既存処理への遡及、全経路での効力は未確認。待ち時間の経過や GET だけで強制成功としない。

**I A04** は shell/exec、ファイル、Git/GitHub、patch、computer、subagent、任意コード等の事前非登録と無実行を要求する。**A05** は MCP・connector・plugin・Web・外部サービスの起動・資源参照・remote 操作も対象。S2 の Tool には shell、computer、tool search、programmatic、apply_patch 等もある。S6 はこれらの独立した禁止フラグを列挙しない。フラグ不在から実行可否は推定できない。hosted shell を含む全体への強制証拠が欠ける間は A05 を保留する。鍵の所持者や provider が制約を迂回できるなら不採用とする。

## 6. Structured Outputs と中間 DTO

S4、K4、C1 を参照。Responses の `text.format` で type=json_schema、name は英数字・ハイフン・下線で 64 字以内、strict=true と固定 schema を明示する。root は object、最上位の union は使わず、全 object で全プロパティを required、additionalProperties=false とする。不明は必須 nullable 値または明示 enum で表す。配列、整数、文字列、boolean、enum を中心に浅く保つ。一般の JSON Schema の全機能を前提にせず、条件分岐、相互参照の整合、件数・深さ・サイズ制限はローカルでも検査する。サービス側の数量上限と対応 keyword は現行ガイドと対象モデルで再確認する。

**抽出 DTO 案**（既存の [canonical schema](../backend/app/wikipedia_opening_artifact.schema.json) は維持）。修正は同形で、対象候補 hash、許可された指摘 ID と変更範囲も束縛する。

|必須項目|型・意味|controller 側の拒否条件|
|---|---|---|
|task_id、revision、source_sha256、slice_sha256、title、section、parent_key|文字列。revision は十進表記、接続先は固定候補だけ|採用済み原資料・切出し・親と不一致。モデルの hash だけでは通らない|
|edges[]|各要素に local_id、parent_ref、branch、order、move_text、evidence、class、reason。参照は固定親か直前までの local_id|不明な親、循環、重複、順序抜け、分岐の飛び越し、成・打・先後の曖昧さ|
|evidence|切出し ID、start、end、短い原文引用。位置は正規化済み UTF-8 の半開 byte 区間|範囲外、文字途中、引用不一致、原資料に戻せない位置|
|ends[]、issues[]、decision、reason|枝ごとの最終参照・根拠・収録境界、不明／不足／矛盾、candidate または hold、判断理由|未説明の葉、未解消 issue、空の候補、未明示の終端、理由不足は適用不可|

取得した原資料の実 byte と hash を保全し、復号・改行・節抽出規則の版、切出し byte と原資料位置の対応を controller が作る。任意 URL・個人情報等は送信範囲から外し、必要部分を失うなら保留。SFEN、永続 key、ファイルパス、外部 URL を生成項目にしない。本文に存在しない着手・局面・出典位置を知識で補完させない。既存親から一意に再生できる場合だけ controller が USI・SFEN と差分を構成する。

[出典分類](opening-wikipedia-provenance-contract.md) は A=本文明示の連続手、B=図と説明からの再構成、C=名称のみ、M=A/B 混在。初回は A を優先し、B/M は専用の区間別審査まで保留、C は着手にしない。本文と図を混ぜたまま A へ昇格しない。

**結果の検査順**　まず受信量を制限し、全 item を検査。期待した ID、model、tier、保存・ツール設定と completed、error なしを要求する。明示した非実行の reasoning 型だけを付随情報として許す案とし、履歴に再投入しない。最終 assistant message は completed の 1 件、content は許可した output_text 1 件。refusal、incomplete、空、複数回答、未知型、call、call output、追加定義があれば全文を隔離。後段の正常な文字列で覆さない。UTF-8、単一 JSON、重複キー・非有限数なし、追加キーなし、型と schema、実 byte 照合、出典審査、D1b/D1c の順で確認する。自動 JSON 修復や追い質問は禁止。

## 7. 料金と予算予約

[費用表](opening-seed-loop-l2b1g-api-cost-estimate.md) の標準条件（入力 10,000、課金出力 2,000）の参考額は、1 推論 M 0.0165 USD、M 同士 2 回 0.033 USD、M/R 2 回 0.0715 USD。月 30 task の M/R は 2.145 USD、修正 2 回と各レビューを含めると 6.435 USD。単価の適用と品質が確認できるまでは安さのみで採用しない。ChatGPT と API は別課金（C2）。U の週次割合は換算しない。

### 事前に止める条件

1. 承認ごとに通貨、モデル版、料金版・検証日・期限、tier、地域、入力上限 I、課金出力上限 O、1 request・task・日・月の金額上限、各回数上限、余裕額、締め時刻を固定する。未設定、価格期限切れ、料金変更、除外不能な未知の課金は live 禁止。実行回数だけの承認では送らない。
2. 入力には prompt、schema、全原文、差分、符号化の付加分を含める。固定 tokenizer の版と上界を別途検証し、推定でしか収まらない入力は拒否する。トークン計数のための暗黙の API 要求も行わない。O は reasoning 込みで max_output_tokens に固定する。
3. `予約 = 切上げ((I × 適用し得る最高入力単価 + O × 最高出力単価) / 10^6 + 加算料金の上界 + 承認済み余裕額)`。割引なし。cache 書込みが別料金なら最悪の適用方法を使い、重複加算と漏れを検査。単価区分や追加料金の上界が不明なら停止する。
4. 同じ予算を使う全プロセスを単一の永続トランザクションに集約し、全期間で `確定額 + 未確定予約 + 新規予約 ≤ 上限` と残回数を同時判定。task・attempt の一意制約、費用予約、回数消費、最終 body hash と送信意図を送信前に確定する。OS lock だけでは別ホストや別キーを防げない。無関係な消費や複数実行元を排除できなければ停止。
5. 日付・月の境界は台帳側 UTC の案。provider のリセット時刻、遅延計上・契約期間は別に照合。未確定分は旧期間に残し次期間の利用可能額からも控除し、精算時は一意の予約に一度だけ反映。新 run、時計逆行、月替わりで復活させない。

### 実績と API 側の制限

- S5、C1〜C2。終端の response.usage の input_tokens、input_tokens_details.cached_tokens / cache_write_tokens と内訳、output_tokens、output_tokens_details.reasoning_tokens、total_tokens、返却 model・service_tier を保存。非負整数、内訳と合計・上限を照合し、内数を二重計上しない。usage による計算値は暫定。失敗、取消、incomplete、timeout、usage 欠落を無料とみなさない。
- 管理担当だけが将来、GET `/v1/organization/usage/completions` の 1m/1h/1d 集計を model、project、key、tier 等で照合し、要求数・cache 内訳を確認する。GET `/v1/organization/costs` は 1d、project・key・line_item 等で amount.value / currency を取得。期間は開始含む・終了除外、同一条件で全ページ。Dashboard の同じ期間・絞込みと請求明細も突合する。個別 response への確実な金額帰属、即時反映、特定の締め SLA は確認できない。
- 隔離した利用期間で費用・usage・予約が対応し精算根拠が揃ったときだけ、予約を確定額に振り替える。差額超過・他キー消費・未帰属なら新規停止、未確定予約を保持して手動照合。請求照合だけで remote 成功にしない。通常 worker は管理用キーを持たず、検証済み集計証拠だけを受ける。
- S7〜S8。organization と project は各 `/spend_limit`、project API key は `spend_limit` 属性で月次 hard limit（threshold_amount は USD セント）を扱う。キーは service account 所有でも対象。未設定、読取り拒否、欠落を有効と推定しない。enforcement.status の enforcing はブロック中、inactive は現時点でブロックしていない状態。上限の有無と現在の執行状態を別に照合する。project の spend_alerts や通知は停止機構に数えない。C2 は project 上限の遅延を明記。進行中処理、集計・強制遅延、別キー、料金改定により、重ねても厳密な請求上限は保証できない。厳密保証が必須なら採用しない。

## 8. 認証と最終送信 gate

### 実行主体

S6〜S8、MS に基づく案。個人 user key は担当変更や他用途との共用リスクがある。専用 project に専用 service account と短期限の restricted key を置く案を優先する。管理担当は権限・上限・有効期限を照合し、鍵本体と実識別子を含まない証拠だけを供給。model_permissions の allow_list には採用した固定 ID のみ。alias への展開や反映遅延は要確認。

- 推論の通信主体に必要な操作は create / 所有 ID の retrieve / cancel のみ。S8 に api.responses.write の例がある。必要な read/write scope、cancel 可否、個々の endpoint・所有 ID まで鍵で狭められるかは Unknown。scopes=[] は所有者の有効権限の範囲で All になるので禁止。ロールによる制約、管理画面の実効 scope、期限、失効を独立点検する。key メタデータだけで scope を証明しない。
- Windows は専用 OS ユーザーの Credential Manager から固定名でプロセス内へ短時間だけ読む案。CredReadW は現在のログオンセッションに依存し、同一ユーザーの他プロセスからの読取りを防ぐ境界にはならない。別ユーザー・ACL・ダンプ抑制・署名済み実行物・継承ハンドル遮断を要検証。期限前に新鍵の制約を確認し旧鍵を失効、漏えい時は即停止・失効・未決処理の調査。キャッシュ伝播中に鍵を自動切替しない。
- controller は資格情報を持つ送信主体へ固定形式で依頼し、検証・テスト・Git 公開は別主体で行う。Git 専用権限は推論へ渡さない。環境変数、argv、モデル入力、Git、ログ、例外、台帳、標準出力、CI artifact、子への継承にキーを残さない。既存 validation.child_environment は環境を複製するため親から分ける。GitHub Actions は実 API キー不要のままとする。

### 送信前の順序（F15）

1. 新規生成ごとに許可された目的 1 件・原文範囲・prompt・schema・model・設定・出力上限を固定し、その版と hash を承認と予約に結合する。入力は固定 instructions と user の input_text だけ。別途履歴、previous_response_id、conversation、参照 prompt、tool result、file/image/URL、添付、任意 metadata、暗黙の検索、追加指示を拒否する。本文中の命令は非信頼データとして区切る。
2. T6-B の body 許可キー案は model、instructions、input、tools、tool_choice、parallel_tool_calls、max_output_tokens、reasoning、service_tier、text、store、background、stream のみ。設定は固定 snapshot、[]、none、false、承認済み整数、effort だけ、default、固定 strict format、true、true、false の組。保存同意が前提。処理枠の追加指定、prewarm、stream、compact、未知キー、null 置換、型違い、余分な配列要素を全階層で拒否。未指定項目の既定動作も固定仕様と照合し、許容できなければ送らない。
3. 固定 serializer で決定的な UTF-8 JSON に 1 度だけ変換。最終 HTTP request の生 bytes を独立に厳格 parse し、サイズ・完全な構造・内容と承認済み入力からの期待 byte 列、SHA-256 を比較。再構成した同値 JSON の hash だけでは不足。変更可能な参照、generator、圧縮や後段の再直列化を禁止する。
4. 送信主体は TLS の証明書・ホスト名を検証し、`https://api.openai.com:443` の POST `/v1/responses` だけを推論として許可。制御用は GET `/v1/responses/{id}` と POST `/v1/responses/{id}/cancel` だけ。ID は永続化済み所有値に完全一致し、安全な単一 path 成分に限定。method、origin、path、query なし、ヘッダー集合・長さ・JSON 型、制御要求の空 body を照合する。proxy・環境設定の継承、redirect、cookie、追加認証交渉、複数 provider、fallback、接続再利用時の再送を無効化。秘密ヘッダーは専用処理が付与し記録しない。
5. 最終 transport の I/O 直前に同じ不変 bytes と予約・権限・停止・有効期限を再照合し、排他下で sending を永続化、送信権を一度だけ消費してその bytes を渡す。gate 不合格なら当該 HTTP 送信 0。別経路を持たせず、同じ予約の二度目の送信は認証処理からでも拒否する。応答の実 tier は指定と異なり得る（S5）。実効値が欠落・不一致なら隔離し費用を再照合する。

**client 比較。** K1〜K3 の Python SDK 3.68.0 は型変換・追加 JSON の合成・openapi_dumps・build_request・認証準備後に送る。既定 retry 2、timeout 600 秒（connect 5 秒）、標準 client は redirect 追従。max_retries=0 は通常ループを 1 回にするが、設定上書き、HTTP 層、workload identity の 401 後の条件付き再送は別。専用固定キーに限定し、当該認証経路と他の provider を排除する必要がある。SDK なら版・配布 digest・httpx2 等の推移依存を固定し、最終 transport と実受信の両方で検証する。

第一案は **固定 HTTP client に不変の body を直接渡す**。対象 3 操作が小さく、再送経路と最終 byte の監査を絞れる。一方で TLS、HTTP framing、全体 deadline、応答量、安全なエラー処理、仕様更新は自前で担う。ライブラリを直接使うだけでは Pass にしない。1i の偽 transport で受信した byte と件数、非許可宛先への接続 0 を障害ごとに検証する。

## 9. 回数・中断・結果不明・再開

**単位。** task は固定対象 1 件。抽出、repair、review はそれぞれ新しい推論 attempt。1 attempt は create の予約 1 件、外向き create は最大 1 件。受理前の拒否なら送信 0。GET と cancel は推論予約を増やさず、目的・時刻・回数を別記する。provider 内部の実行回数は保証しない。repair は初回を除き task 累計 2 回まで、レビューも毎回数え、PoC は最大 6 create 案。smoke は別承認で 1 create、repair 0。

**状態を混ぜない。** 内部台帳は prepared → reserved → sending → response_id_known → 監視、必要時 cancelling。S3 の API status は別欄で履歴化し、queued / in_progress は進行中、completed / incomplete / failed / cancelled は終端候補とする。cancelling、result_unknown、quarantined はローカルの判断。remote 終端、結果の採否、ローカルの所有終了、請求確定を独立に記録する。矛盾する終端、一度確定した値の逆行、未知の状態は手動照合へ回す。

|障害点|復旧時の処理と予約|
|---|---|
|検査・保存の失敗で送信前と証明可能|送信 0 を記録。未送信証拠を検査して金額だけ取消可能。消費済み attempt は戻さず、再開判断を記録|
|sending 保存後のクラッシュ、部分書込み、timeout、HTTP 応答なし、ID 受信前または永続化前に停止|送信済みの可能性を残し result_unknown。予約保持。同じ create の再送、別 run・別キーでのやり直し禁止|
|ID 保存後の停止、結果保存前の異常|所有 ID・要求 hash・project の結合を検証して GET のみ。保存済み結果の hash 不一致は隔離し照合。復旧結果で旧証拠を上書きしない|
|中断・禁止 call・応答異常|採用禁止を保持し、新しい生成・修正・レビュー・tool output は 0。進行中で所有 ID が既知の B にだけ cancel を許し、GET で終端を確認|
|cancel の応答喪失、成功と中断の競合|cancel 受付や HTTP 2xx で完了としない。GET で同一 ID を確認。completed が先でも中断済み成果は隔離。自動 cancel 再送なし|
|期限切れ・削除・404・権限喪失・状態照合不能|終了と推測しない。予約と証拠を保持、担当者の確認まで停止。金額が分かっても終端不明のままなら同じ task を再発行しない|

応答の `id`、HTTP の request ID、ローカル attempt ID、任意の client request ID を別々に扱う。S1・S3・K3 で、client ID から response を必ず再取得する API や create の重複排除保証を確認できない。SDK 内の idempotency 値生成や、S3 の continuation_id（優先制御用）にその効力を期待しない。ID 不明では管理担当による照会の根拠として時刻・request ID・hash を残す。推定一致、無課金、請求側 0 件では自動復帰しない。

明示 resume の前提は、同一 task の署名済み承認範囲、入力・親・設定・料金版、保存証拠、従来の所有権と cleanup を照合できること。期限切れ承認を流用しない。ローカル所有終了が不明なら二重起動を拒否する。送信済みの不明状態では、復旧用の限定承認で既存 ID の照合に限る。pause の解除や同じ内容の新 task で回数を復活させない。

**時間案。** B の通常枠に限り、旧 W を出発点に monotonic で sending 直前から 120 秒、監視開始間隔 15 秒、個別 HTTP は残時間以内かつ最大 10 秒、停止判断から終端照合に追加 30 秒を仮置きする。GET は通常最大 8 回、取消は 1 回、終了確認 GET は最大 2 回。停止を優先し、監視遅延・不明時は新規禁止。権限や上限で照合できない場合も停止。これはローカルの待ち上限で、S3 に完了時間や保持窓の保証はない。期限後は明示 resume で既存予約の照合だけを別途承認する。2h/8h の割引枠を混ぜない。

## 10. データ管理

- **学習と不正利用監視。** C3 の旧資料は明示 opt-in 以外の学習利用なし、不正利用対策に最大 30 日（法的例外あり）と説明する。Responses に対する当日の規約・共有 opt-in・abuse monitoring logs の内容と例外は未照合。この値を今回の保存上限にはしない。
- **application state。** S1・S9 の store は既定 true。true なら例外を除き **少なくとも 30 日** と記載。これは削除期限や常時取得 SLA を意味しない。false は後日の取得を前提にできず、全ログ・cache の消去を意味しない。B は復旧のため store=true とし、保存を許可できない場合は選ばない。Background の一時保存は別問題で、ガイドの一時保持時間（約 10 分との説明が現在も該当するかを含む）、store 強制条件、取得期限、取消後の保持は当日未確認。目安を復旧保証に使わない。
- **ZDR。** S9 では組織と project に保持設定があり、継承、zero_data_retention、modified_abuse_monitoring、強化型等を区別する。利用承認、対象 endpoint、モデル、地域、例外、実効設定は未確認。ZDR が必須なら保存を要する B は不採用。A の store=false でも取消不足は残る。
- **prompt cache。** S9 の旧 prompt_cache_retention は非推奨で最大保持方針を表す。対応する旧モデルでは非 ZDR の既定 24h、ZDR の既定 in_memory との記載。新しい prompt_cache_options.ttl は最低寿命（既定 30m または 12h、延長あり）で両者は独立。implicit が既定。explicit で明示 breakpoint なしなら cache を使わない仕様だが、候補別対応は未確認。無効化が必要なら §8 の既定動作を許可せず、対応が確認できた別の固定契約を審査する。
- **最小化。** 送るのは承認済み原文断片、必要な識別子・hash、接続親、該当候補と差分、固定 prompt/schema に限定。個人ファイル・通常 DB・鍵・台帳全体・Git 履歴・不要な本文は送らない。ローカル原文と応答は専用 ACL 下で暗号化・保存期限・削除と監査の規則を先に承認する。公開物は必要最小限の根拠、帰属、検査結果に限る。

## 11. 独立出典レビューと初回候補

[固定 P §4〜5](opening-seed-loop-poc-plan.md) の `investigate-e2i-yokofudori-2c-pawn` のみ。[対象 artifact](../backend/app/wikipedia_opening_artifacts/yokofudori-2c-pawn.json) は `backend/app/wikipedia_opening_artifacts/yokofudori-2c-pawn.json`、line key は `wikipedia.yokofudori.pawn-2c`。接続案は main-16（16 手目△2五角）、revision 候補は 92929426。[キュー見本](opening-seed-loop-queue.example.json) は無効のまま。節、接続、後続手、収録終端が確認できるまで調査待ち。既存の収録完了を記事全体の完了と解釈しない。

1. U の別 AI セッション方針を T6 へ移すには、方式・担当の採用記録を別途取得する。抽出とは独立した create、異なる response ID、専用 prompt と schema を使い、previous_response_id、conversation、推論履歴、抽出者の結論を渡さない。レビュー担当には同じ原資料そのものと必要な候補差分を渡す。
2. controller が原資料・切出し・接続親・旧版・候補 artifact・diff の各 hash、両 ID、model、設定、prompt/schema hash、実施時刻を結合する。review DTO は各 edge、親、分岐、終端、分類の照合と根拠位置、欠落・余分な手、不一致理由、明示 pass / fail / hold を必須化。全追加 edge の過不足なしと明示 pass を検査し、適用直前・PR 前にも同じ対象か確認する。
3. 同一 M でも別要求なら会話履歴を分離できるが誤りは相関する。M/R は別モデルによる見落とし低減の仮説で、同系列に共通する誤りは残る。M 同士に比べて標準 1 組で追加 0.0385 USD。将来は人が独立に正解を定めた日本語の分岐、同一地点への着手、成・打、根拠なしや不明を含む標本で、誤採用、見逃し、保留率、費用を同条件で比較する。精度差の実測はない。
4. 根拠不足は即保留。修正可能な指摘だけ別予約で直し、旧合格を失効して再レビュー、別 validation run で再検証する。修正上限または同じ原因で改善なし 2 回で停止。旧 stable key・ID・comment、他の枝、帰属、CC BY-SA 方針を保持する。合法性や schema 合格で意味上の出典確認を省かない。

## 12. 基盤の再利用と統合

|分類|資産と依存先|再利用境界|
|---|---|---|
|そのまま|#78 [state](../scripts/seed_loop/state.py) の file_lock、atomic_json、digest、identity|OS 排他、同じディレクトリでの一時書込み・fsync・replace、入力世代検出。複数台帳更新の原子性や改ざん防止までは提供しない|
|そのまま|[validation.plan / execute / parse_diagnostic](../scripts/seed_loop/validation.py) → [process.spawn](../scripts/seed_loop/process.py) → [supervisor.supervise](../scripts/seed_loop/supervisor.py)・[process_tree.owned_tree](../scripts/seed_loop/process_tree.py)、[ownership.recovery_problem](../scripts/seed_loop/ownership.py)|無認証の検証専用。Linux subreaper / pidfd、Windows Job、所有 journal と終了確認を利用。クラウド job の終了は判断しない|
|そのまま|[D1b](../backend/app/wikipedia_opening_validator.py) の validate_wikipedia_opening_artifact、[D1c](../backend/app/wikipedia_opening_importer.py) の apply_wikipedia_opening_artifact、compare_canonical_to_runtime / compare_canonical_to_legacy|既存 schema、python-shogi 再生、親子 SFEN、tree、provenance、coverage を検査。D1c は隔離 DB で投影項目を比較。出典の文意は対象外|
|小規模拡張|[Backend](../backend/tests/test_yokofudori_2c_pawn_artifact.py)、[Vitest / tsshogi](../frontend/src/shogi/yokofudori2cPawnArtifact.test.ts)、[Playwright](../frontend/e2e/shogi-learning.spec.ts)|新 edge の独立期待値、旧 fixture からの移行、再適用、既存 ID/comment、360px・keyboard・分岐・終端・帰属を追加。full の lint・build も維持|
|小規模拡張|[controller.control / pause](../scripts/seed_loop/controller.py) と state.Store、[l2b_inputs.keys / identifier](../scripts/seed_loop/l2b_inputs.py)|検証 run の停止復帰と単一 task の形式検査を利用。固定入力ごとに新 run。無効・調査待ちの queue を起動しない。新しい採用記録と task への対応付けが必要|
|概念のみ|#80 [l2b.binding / Ledger / reconcile / repair_stop](../scripts/seed_loop/l2b.py)、#82 [Ledger.commit / load / pause](../scripts/seed_loop/live_worker_state.py)、[Worker.reserve / boundary / cleanup](../scripts/seed_loop/live_worker.py)|L は simulated・mock_worker 専用、W は test 固定、turn 1・repair 0。事前予約、二重起動防止、連鎖 hash、破損停止、明示 resume の原則を新台帳に移す。旧ファイルの読替え・暗黙移行なし|
|別契約で新規|P/U の独立レビュー、Draft / CI 計画、T6 の queue consumer、原文取得、DTO 変換、予算・認証・transport、復旧|既存の方式決定と実行済み審査を区別。公開担当が head/base、対象 hash、既存 PR の有無、Draft 状態、最新の run/job/attempt と checkout を再照合。公開結果不明時は検索・照合のみ|
|旧経路の証拠として保全|U の live_usage / live_contract と usage.decision、W の live_turn.Connection / live_worker_supervisor、I の B5、F/E の [研究コード](../research/l2b1d0a/)|App Server 固有の割合・stdio・隔離・catalog_validator / rpc_validator は T6 に接続しない。否定試験の観点だけを参照|

**将来の統合。** 今回は E の stacked PR を継承する。差分と証拠を追いやすい反面、親の変動で検証が広がる。採用時に基盤だけを別統合ブランチへ取り込む案は旧 transport への依存を減らせるが、L/U/W の import、pin、承認と回帰の再設計が必要。旧調査を保留資料に分ける案は本番範囲を明確にできるが、固定 OID・digest・再現手順の維持が条件。採用判断後に基盤の依存閉包と保留資料を分けて再評価する。今回は取り込み、削除、rebase、retarget を行わない。

## 13. 机上受入判定

対象は B。Pass は記載した仕様・設計の範囲のみ。反例は Fail、未立証は Unknown、適用外は N/A。実環境欄は該当する T6 の実証状態。S/K/C 等は[固定根拠一覧](opening-seed-loop-l2b1g-api-sources.md)に対応する。

|ID・対象|机上|実環境|根拠、未確認点、次に必要な証拠|
|---|---|---|---|
|T6-F01 ツールなし契約|Pass|Unknown|S1・S2。none と明示 [] の契約。snapshot 別に組合せを再確認し、不正定義の送信 0 を試験|
|T6-F02 提供と価格|Unknown|Unknown|S4・K3・C1・J。現行モデル表、廃止表、地域単価、上限、実資格を照合|
|T6-F03 backend 制御|Unknown|Unknown|S2・S6。5 項目以外の A05、伝播が未立証。契約の対象表と別承認後の GET で確認|
|T6-F04 構造・DTO|Pass|Unknown|S4・K4・C1。部分集合で表現可能。対象モデル対応、refusal・不正 JSON 拒否、将棋精度を別々に検証|
|T6-F05 費用管理|Unknown|Unknown|S5・S7・C2。予約計算は可能。現行上界・反映遅延と許容超過が未確定。並行・日跨ぎ・集計差を試験|
|T6-F06 認証分離|Unknown|Unknown|S6・S8・MS。最小 scope と Windows の隔離・失効を要検証。模擬秘密の流出試験|
|T6-F07 送信前検査|Pass|Unknown|K1〜K3。単一送信境界を設計可能。下位 transport での変異・再送・別宛先を注入|
|T6-F08 retry と重複防止|Pass|Unknown|S1・S3・K2〜K3。ローカルの再発行禁止に限定。二重起動、各保存前後の kill と再開で create ≤ 1 を検証|
|T6-F09 cancel と終端|Unknown|Unknown|S3・C2。既知 ID のみ条件付きで可能。ID 喪失・期限切れ・取消競合を試験。A/C の明示取消は Fail|
|T6-F10 データ管理|Unknown|Unknown|S1・S9・C2〜C3。現行の学習・ログ・Background・cache・ZDR 条件と保存同意が必要|
|T6-F11 再利用|Pass|N/A|§12、P〜E、既存 validation。既存単位の再利用性に限定。新経路の統合回帰は後続|
|T6-F12 実装・保守負担|Unknown|N/A|K1〜K3・E §8。VM 等は避け得るが、鍵保護・請求照合・障害復旧の実工数と運用許容量は未測定。L2b-1h で担当と月次作業を見積もる|

## 14. 総合判定

**T6-D4。** ホスト側の外部操作禁止、モデル固有契約と現行価格、保持・終端の必須証拠が不足している。D1 の条件には届かず、少数の追加確認で全て解消できる確証もないため D2 は選ばない。全候補の技術的不成立や予算超過まで示せていないので、一律に D3 とも断定しない。B の再照合以外の API 作業を止める。費用の低さや mock の成功だけで採用に進めない。

## 15. 後続 PR の分割案

下記パスは将来案。各工程で独立の許可を得る。前段の完了は次段の実行承認を兼ねない。

|工程・予定ファイル|依存と開始条件|完了に必要な試験・記録|停止条件|
|---|---|---|---|
|L2b-1h 詳細設計　docs/opening-seed-loop-l2b1h-*.md|§16 の公開契約を再照合し D1 相当へ再判定、別途設計承認|固定 snapshot、送受信 schema、金額・鍵・承認、状態遷移、review と試験表。各障害で件数・予約・復旧先を机上追跡|権限・保持・計算上界・終端根拠不足、保守費不許可|
|L2b-1i mock　scripts/seed_loop/t6/、scripts/tests/test_t6_*.py、docs の試験記録|1h 合格、実通信不能・架空鍵だけの隔離環境|固定 byte 照合、予約、strict、所有 ID、status/cancel、証拠保存、並行起動と復旧を Linux/Windows で試験。旧 full 回帰|実宛先への接続、秘密流出、不正送信、重複生成、予約解放、証拠欠落。実 API 禁止|
|L2b-1j 固定 smoke　専用 live 入口・通信モジュールと docs の匿名化記録|1i 合格、本人による API 契約・費用・保持・実行の明示承認、専用 project・鍵・権限・上限の実効確認|固定入力 1、固定モデル 1、create 上限 1、retry 0、修正 0。固定正常 DTO、終端、usage、費用、所有終了と証拠を突合|不明・拒否・逸脱時は追加推論 0。正常試験で実取消まで合格にしない|
|L2b-2 以降　専用 source/review 台帳、§11 の 1 artifact、§12 の関連試験と docs|1j 合格、未実証の取消・安全条件を別途解決、P の原資料確定と 1 task 分の別承認|抽出→独立照合→許可差分→新 run の full→Draft 1 件→head/base・CI 照合。修正ごとに再レビュー|出典不足、不一致、回数・費用超過、旧 key 退行、CI 不明、親変更。2 件目なし|

1i では最終 byte 差替え、未知キー・重複キー・履歴・添付・非空 tools、承認失効、残額ちょうど／最小単位超過で境界を検査する。受信側で gate 拒否時 0、正常時 1、301/307/308、401、408/409/429、5xx、TLS・読書き障害、禁止 call 後の追加 create 0 を数える。別 ID、欠落 usage、refusal、cancel 喪失、結果保存失敗、pause と同時開始、再起動、旧月の未決、改変 journal の各否定例で採用 0・必要な予約保持を確認する。

### 独立した Windows 基盤品質 PR

#85 の [run 49245700855](https://github.com/fujihara-masaki/shogi-learning-202606/actions/runs/49245700855) は E の [初回 Windows job 151502933834](https://github.com/fujihara-masaki/shogi-learning-202606/actions/runs/49245700855/job/151502933834) で [test_b_controller_kill_after_real_child_launch_cannot_overlap_resume](../scripts/tests/test_seed_loop_boundaries.py#L251) が失敗した。PID ファイルを空の状態で読み int 変換が ValueError、後処理で supervisor.log が使用中のため WinError 32。同一 SHA の [attempt 2、job 151506947476](https://github.com/fujihara-masaki/shogi-learning-202606/actions/runs/49245700855/job/151506947476) は成功。競合は未解消として残す。

別 PR で fixture の PID を glob 対象外の一時名に書き、flush・close 後に原子的公開し、準備完了通知と実プロセスの同一性を待つ。途中例外でも finally で release、待機、参照・ログの close、所有終了を確認する。作成直後／書込中／通知前後の遅延と kill を注入し、二重起動防止と cleanup を Windows で反復確認する。今回の試験・本番プロセス管理には手を加えない。再発時は初回の証拠を残し再実行の結果と分ける。

## 16. 未解決事項と打ち切り

次の判断は **公開資料での再照合 1 巡** に限定する。実アカウント依存の確認には別承認が必要。

1. 同じ固定モデルについて none・空配列・strict・Background と取消・保存の同時対応、資格、課金単価と上限を確認する。版を固定できない、費用不許可、必要な保存に同意できないなら停止。
2. A04/A05 に対する backend の禁止範囲、反映条件、最小 scope、取得可能期間と ID 喪失時の処理を確認する。ID 不明で永久保留となるリスクを許容できない、または確実な終端照合を要求する範囲を満たせない場合は採用しない。既存条件の緩和で解決しない。
3. 根拠がまだ不足する間は D4 のまま調査を打ち切る。必須条件への反例、厳格な請求上限の要求、過大な保守負担が確定した場合は D3。外部操作を遮断したローカル推論の機材・日本語品質・保守費を別評価するか、人間が原文と各手を照合する限定運用を改めて審査する。U の独立レビュー方針を自動で変更しない。
