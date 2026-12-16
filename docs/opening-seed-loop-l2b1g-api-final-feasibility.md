# L2b-1g 最終判定　T6-D4 正式採用と今回の調査終了

**本人は PR #88 の調査成果物を受入承認し、T6-D4（判定不能・今回の調査打ち切り）を正式採用した。** Wikipedia Seed 拡張ループの L2b-1g 技術調査は終了。T6-B（Responses API Background mode）の採用は保留し、L2b-1h 以降は開始しない。

**承認 A は失効。B〜E は未承認。旧 App Server live は held。** 現在の運用状態は #88 の本判断を参照する。#87 の文書と PR 本文は当時の承認記録として保全する。

[本人判断](#本人判断の記録) ｜ [採用理由](#d4-の採用理由と技術判定) ｜ [承認 A](#承認-a-の失効) ｜ [終了範囲](#終了範囲と後続工程) ｜ [再開条件](#再調査の条件) ｜ [資産と課題](#既存資産と未承認の課題) ｜ [追加調査の記録](#追加調査の記録)

## 本人判断の記録

#86 の実現可能性調査と #87 の運用判断は当時の T6-D2（条件付き継続）として保存する。#88 の初版（2026-12-15 UTC）は [R01〜R06 に基づく D4 提案](#再判定と本人判断)までを扱った。その後、本人が初版を確認し、依頼「L2b-1g最終判定・T6-D4本人判断の文書化」で次の 12 件を明示した。

**正式判断日時は未確定。** 依頼文に日時の指定はない。Codex が依頼文の受領を確認した時点の時計は `2026-12-16T13:47:49Z`（UTC）。この確認時刻を本人の判断時刻・承認 A の失効時刻とみなさない。日時が未確定でも旧承認 A は再利用できない。

| ID | 判断事項 | 本人判断 |
|---|---|---|
| J01 | PR #88 の調査成果物 | 受入承認 |
| J02 | T6-D4 | 正式採用 |
| J03 | T6-B の今回の技術調査 | 終了 |
| J04 | T6-B の採用 | 保留 |
| J05 | A04・A05 | 現行の安全要件と受入条件を維持 |
| J06 | 承認 A | 運用方針の実質的変更により失効。過去の承認記録は保全 |
| J07 | 承認 B〜E | すべて未承認を維持 |
| J08 | L2b-1h 以降 | 開始保留 |
| J09 | 旧 App Server 方式 | held を維持 |
| J10 | 既存 PR・実装・調査資産 | 保全 |
| J11 | T6-B の再調査 | A05 の新たな独立根拠について具体的な入手見通しがある場合に限り検討 |
| J12 | 別方式の検討・実装 | 今回は承認しない。別途計画と本人判断が必要 |

受入対象は [#88 の修正前文書](https://github.com/fujihara-masaki/shogi-learning-202606/blob/18738779d3a0c205648f551ad34d92d4f1a0bfb4/docs/opening-seed-loop-l2b1g-api-final-feasibility.md)。[固定依存](#固定依存と検証記録)の 26 件と #87 の運用決定文書に加え、次の値で照合する。

- 修正前 HEAD　`18738779d3a0c205648f551ad34d92d4f1a0bfb4`
- 本書の修正前 Git blob ID　`c901a7b80a2790f336fa3f9e6ad966fd204d7c5d`
- 同 blob の実 byte SHA-256（`git cat-file blob` の出力）　`ad8d36f8f5b0b452155bb98d878c8f532743bb919ddb25ccba3909400220a59c`

## D4 の採用理由と技術判定

[R01](#r01-外部操作の禁止) で、A05・F03 が求める **API backend 側で未承認の外部操作を禁止する独立した強制根拠** を確定できなかった。モデルの tool call を介さない操作、暗黙の外部リソース参照、Webhook の送信・再配信、顧客管理の外部保存、委任・動的ツール等を包括的に遮断する契約も、その具体的な入手見通しも確認できていない。

禁止構成でもこれらが不可避に作動することや、制御を迂回できることは立証されていない。T6-B の危険性や必須要件の不成立を断定できず、D3 を選ぶ根拠は足りない。Codex の調査環境での資料取得不能から公式契約の不存在も推定しない。現行要件の下で採用候補を確定できず、追加調査でこの不足を解消できる見通しも立たないため、本人は D4 を選んだ。

R02〜R05 の最小権限・認証分離、固定 mini の全設定同時対応、追加課金込みの費用上界、実請求額・最大超過額、保存・保持・取得・削除・取消の条件も Unknown のまま。[R06](#r06-開発と保守) の初期 **76〜152 人時**、定常 **月 45〜75 分**、異常対応 **1 件 55〜140 分** は概算で、実測値はない。開発・保守の負担も調査終了の判断材料とした。

総合判定は T6-D4 正式採用。[技術判定表](#技術判定表)の個別判定と適用範囲は変更しない。

- A04 は Unknown（実効性未検証）。A05 と机上 F03・F06・F12 は Unknown。
- 机上 F01・F04・F07・F08・F11 は各記載範囲に限り Pass。F02（比較）・F05（予約設計）・F09（既知 ID）・F10（保存案）も従来の限定 Pass。
- 実環境 F01〜F10 はすべて Unknown、F11・F12 は N/A。本人判断や通常 CI を技術的な合否の根拠に加えない。

## 承認 A の失効

[#87 の正式記録](opening-seed-loop-l2b1g-api-operating-decisions.md#承認-a-の記録)では、本人が **`2026-12-15T23:11+09:00`** に O01〜O12 の運用方針のみを承認した。方針承認 9 件、条件付き承認 3 件。当初の有効期限は **`2027-01-14T23:11+09:00`**（30 日間）、自動延長は禁止。

初版の D4 提案時点では O01 を変更していない。今回、本人が O01 の条件付き継続から調査終了へ方針を変更した。これが期間内でも適用される「運用方針版の実質的変更」に該当し、**J06 により旧承認 A は失効した**。当初の期限まで使い続けることはできない。新たな A は発行しない。将来 T6-B の運用を再開するには、新しい運用方針と本人の新たな承認 A が必要となる。

条件付き承認 3 件の未解決事項も引き継ぐ。O03 は公式契約に依存できる内部処理の範囲、O08 は実契約・請求超過の許容額と実課金の可否、O09 は公開資料に限った送信・保持・削除・共有条件と `store=true` の採否が残る。

## 終了範囲と後続工程

| 工程 | 本人判断後の状態 |
|---|---|
| L2b-1g 実現可能性調査（#86） | 完了 |
| L2b-1g 運用決定・本人判断（#87） | 履歴として保全 |
| L2b-1g 追加調査・最終採用可否判定（#88） | D4 により今回の調査を終了。T6-B の採用は保留、未実装 |
| L2b-1h 詳細設計 | 未開始・B 未承認 |
| L2b-1i mock adapter 実装 | 未開始・C 未承認 |
| 実環境準備 | 未開始・D 未承認 |
| L2b-1j 実 API 固定 smoke | 未開始・E 未承認 |
| L2b-2 以降の Wikipedia Seed 拡張 PoC | 未開始 |

## 再調査の条件

1. **入手先を特定する。** 固定 mini・通常版 Responses API・Background の対象構成で A05 を裏付ける新たな独立根拠に限る。対象に適用される公式契約、既定拒否・例外・適用範囲・反映条件を示す公式仕様、同等の独立した強制機構の一次資料、または対象構成に適用できる API 提供者の明確な技術回答が候補となる。
2. **本人の承認を得る。** 根拠を本人に提示し、再調査の承認を得た後に限り R01 から再評価する。新たな根拠を得ても調査・設計・実装を自動で開始しない。
3. **移行を別途判断する。** D1 相当への移行と L2b-1h の開始には、残る必須契約の確定、O03・O08・O09 を含む必要な本人判断、新たな承認 A、別途の承認 B がすべて必要。前 3 条件を満たした証拠で D1 相当に再判定した後、詳細設計について本人の承認 B を求める。

同じ資料の再取得、新モデルの公開、SDK や OpenAPI の版更新、正常な推論応答、ローカル mock 試験の成功、公式 API 契約を信頼するという本人同意だけでは、再調査の条件を満たさない。

## 既存資産と未承認の課題

今回終了するのは L2b-1g の技術調査に限る。将棋学習アプリ全体の開発は中止せず、次の資産を将来の再利用候補として保全する。

- task queue・task ledger、停止・明示再開、二重起動防止・排他制御、原子的保存、予算管理・証拠保全、所有プロセスの終了確認。
- D1b/D1c、canonical artifact validator、合法性・SFEN・provenance・coverage 検証、独立出典レビュー、Backend・Vitest・Playwright。
- 既存の Draft PR と CI 管理計画、旧 App Server 方式・T6 方式の調査記録。旧 live の通信前拒否、U の 25%・30% 閾値と旧承認の扱いは[従来どおり](#固定依存と検証記録)とする。

人間参加型・半自動型の Seed 生成、ローカル LLM による限定推論、手動生成と自動検証、試験・プロセス管理の品質改善は将来の候補に留める。別途計画と本人判断が必要で、今回の検討・採用・詳細設計・実装・実験は未承認。安全要件も緩和しない。

次の 3 件は **未修正**。再実行の成功から原因の確定や解消を判断せず、別の基盤品質改善 PR の候補として記録する。

- #85　Windows の PID ファイル空読み・WinError 32。
- #87　Playwright 起動待ち試験の一時失敗。
- #88　Linux ローカルの [`test_zero_targets_parser_timeout_interrupt_and_not_run`](../scripts/tests/test_seed_loop.py#L156-L166) で、制限時間 0.1 秒のときに期待値 `operational_error` に対し `timeout` が返った。初回と再実行の証拠は PR 本文に分けて残す。

---

## 追加調査の記録

以下は **2026-12-15 UTC の #88 初版** における技術提案・根拠・検証記録である。当時は T6-D4 を推奨し、本人の採否決定と工程承認は未了だった。以下の「今回」は初版の調査を指す。現行の決定は冒頭の [J01〜J12](#本人判断の記録) に従う。

Wikipedia Seed 生成ループの固定 smoke について、[前回の技術判定](opening-seed-loop-l2b1g-api-feasibility.md)と[運用方針](opening-seed-loop-l2b1g-api-operating-decisions.md)で残った必須条件を再審査した。最大の不足は **A05 のうち、モデルの tool call を介さない外部操作を誰がどう禁止するか** である。

- 公式 OpenAPI には、Background の終端イベントを登録先へ配信し、非 200 で再試行する Webhook がある。外部保存にも別の設定がある。モデルの呼出し制御、project の hosted 5 項目、ローカルの無実行だけでは範囲が足りない。
- これらは条件付きの経路である。**登録なしでも送信される、または固定条件下で遮断を迂回できると確認した事実はない**。A05・F03 は Unknown。D3 を提案するには証拠が足りない。
- 料金や保存の個別条件には追加の照合先がある。一方、暗黙の外部参照まで含む禁止の適用範囲と例外を確定できる具体的な資料・提供予定は特定できなかった。[再開条件](#再判定と本人判断)を満たす新証拠が出た時だけ再審査を提案する。

[承認](#固定範囲と承認) ｜ [R01](#r01-外部操作の禁止) ｜ [R02](#r02-最小権限と主体分離) ｜ [R03](#r03-固定-smoke-の整合性) ｜ [R04](#r04-費用と上限) ｜ [R05](#r05-保持と復旧) ｜ [R06](#r06-開発と保守) ｜ [判定表](#技術判定表) ｜ [台帳](#新規根拠台帳) ｜ [提出](#固定依存と検証記録)

## 固定範囲と承認

> 初版の調査時点の記録。現在は [J06 による失効](#承認-a-の失効)が適用される。

対象は `fujihara-masaki/shogi-learning-202606` の #78〜#87。[#86 の根拠台帳](opening-seed-loop-l2b1g-api-sources.md)の S・K・C・MS は固定資料、H1〜H7 は本人から共有された ChatGPT 側の確認報告。本書の N・W・C0 は今回 Codex が原典で確認した箇所。金額例と工数は試算である。#87 の方針と本書の技術提案は別に記録する。

| 項目 | 維持する内容 |
|---|---|
| 承認 A | [対象版と正式記録](opening-seed-loop-l2b1g-api-operating-decisions.md#承認-a-の記録)の O01〜O12 の運用方針のみ。方針承認 9 件、O03・O08・O09 は条件付き承認 3 件。O01 の条件付き継続と #87 の D2 は当時の記録として保存 |
| 期間 | `2026-12-15T23:11+09:00` から `2027-01-14T23:11+09:00` 満了まで 30 日。判断受領日から数えない。満了時失効、自動延長禁止 |
| 失効・再承認 | 運用方針版の実質的変更、API 契約・提供条件の変更、信頼境界・A04/A05 受入条件の変更、予算・保存・保持・超過リスクの変更、期限経過、本人撤回のいずれかで失効。本人の再承認が必要 |
| 今回の影響 | 調査時は期間内。Webhook と外部保存は #86 の固定仕様にもある。今回の差分で固定 mini の条件を変える改定は確認できず、未取得の契約を含めた不変保証はない。既存禁止の確認対象を具体化した範囲で A を維持。D4 の提案自体で O01 を書き換えない。打ち切りを方針版の実質変更として採用する場合や新たな外部送信・保持・費用条件を受け入れる場合は A を取り直す |
| 工程 | O12 の B（詳細設計）、C（通信なし mock 実装）、D（実環境準備）、E（実推論）は全て未承認。A を接続・支払・実行の許可に転用しない |

以下、M は `gpt-5.4-mini-2026-03-17`、作成は通常版の HTTPS `POST /v1/responses`、標準処理・Background・soonest・非 stream・テキスト限定。[#86 §15](opening-seed-loop-l2b1g-api-feasibility.md#15-後続-pr-の分割案)の一組だけを扱う。個別モデルの適用が確認できない共通仕様はその旨を示す。

## R01 外部操作の禁止

**O03・O04／A04・A05／T6-F03。** [I の隔離受入試験](opening-seed-loop-l2b1c-isolation-design.md#7-隔離受入試験計画)と [#87 の五つの強制点](opening-seed-loop-l2b1g-api-operating-decisions.md#a04-と-a05-の五つの強制点)を維持する。O03 の内部処理は契約に記載された推論・安全監視、別途承認した保存と cache、usage 計測・課金の範囲に限る。provider 自体の侵害は従来どおり対象外。本文の指示、生成結果、外部参照、未知の設定は信頼しない。

### 強制点と適用証拠

| 層 | 公式仕様と既定・例外 | 必要な適用証拠と限界 |
|---|---|---|
| 1 定義 | N01。明示 `tools=[]` は配列に最小件数の指定なし。省略時の実効 inventory は不明 | 最終送信 byte、全定義の名前・型・digest と登録元を照合。欠落・null・非空・追加・別名・遅延定義は送信 0。空配列の実受理は未確認 |
| 2 モデル | N01・N07。`tool_choice="none"` はモデルが tool を呼ばず message を生成する指定。Responses の選択省略時に依存しない。`parallel_tool_calls=false` は並列だけを無効化、既定 true | 明示した両値、固定版・処理枠・実効値の一致が必要。単発呼出しの禁止は none に依存。禁止 call 検出時は全体隔離、追加 create 0 |
| 3 project | N02。`hosted_tool_permissions` の取得型では下記 5 項目全てが必須。更新型では各項目を省略・null にでき、指定したオブジェクトには boolean の enabled が必須。例は既定値を保証しない。`model_permissions` は mode と model_ids を別管理 | 管理主体が将来別承認下で 5 項目全ての `enabled=false` と `allow_list` の M だけを更新応答・独立 GET・開始前再読で照合。同一 project、署名、版・期限、変更履歴、反映と実効拒否が必要。alias 展開、適用開始、処理中への遡及は不明 |
| 4 controller | #87 の要求。dispatcher・任意実行・拡張読込・出力返送・自動継続・再送を持たない | 静的経路監査、模擬で禁止定義・実行・追加送信 0、Windows で権限拒否と不要な子・agent 0 を確認する必要。未実装・未検証 |
| 5 backend | N03〜N05。モデル呼出しの外にも入力参照、イベント配信、保存先設定がある。全経路に適用される外部操作拒否契約は未確認 | M・上記 endpoint・処理枠・project で既定、例外、継承、反映、処理中・終了後も含む強制範囲を定めた公式根拠と適用証拠を要求。1〜4 の合算で代替不可 |

第 3 層の管理対象は `/v1/organization/projects/{project_id}/` 配下。両設定の GET・POST は AdminApiKeyAuth。実行主体から管理権限を除く。未知項目、欠落、読取不能、証拠切れ、変更、反映不明で停止。モデルの許可リストは操作の許可リストを兼ねない。

### 禁止操作別の照合

全行に上記 5 層を適用する。下表は操作別に追加で必要な拒否と証拠。記載したテストは将来の確認事項で、実施済みの結果はない。**個別の設定や型があっても、各行の第 5 層は全て Unknown**。

| 禁止操作 | controller・OS での事前拒否と確認 | 独立した制限の適用範囲・例外 | backend で残る立証 |
|---|---|---|---|
| shell・exec・任意コード・hosted shell | 子起動・評価・実行 API を除外し、プロセスと拒否監査を照合 | N03 の shell は local、container 自動生成・参照を区別。container の network policy の disabled はその外向き通信だけを拒否。shell 専用の第 3 層は未確認 | 既存環境・暗黙起動を含む無実行。network policy からコード実行禁止は導けない |
| 任意ファイル・検索・apply_patch | 任意 path、file ID、添付、差分適用を拒否。読書き監査と前後 hash | `file_search` 無効。N03 の patch は作成・更新・削除用。N04 の入力参照は検索とは別 | 検索外の読書き、取得、patch・別名経由の拒否 |
| Git・GitHub・外部サービス更新 | 公開担当以外に資格・書込・実行権限を渡さない。模擬宛先の操作 0 | `mcp` 無効は対象の MCP に限定。Git、外部更新全般の禁止条項は未確認 | 非 MCP の委任・送信・更新を含む遮断 |
| Web・URL・外部リソース | 文字列を解決しない。画像・ファイル URL、履歴・参照 ID、redirect を拒否。模擬リンクへの接続 0 | `web_search` 無効。N03 の Web tool 内では `external_web_access` は既定 true、false でも cache 検索は残る。N04 の URL 入力は別経路 | preview・本文の暗黙取得、事前取得、外部キャッシュ参照の禁止。tool 内の既定を空配列に転用しない |
| MCP・connector・plugin・resource | 登録・起動・discovery・認証委譲・読込なし。架空 server への接続・読取 0 | `mcp` 無効。N03 では server URL・connector・tunnel が選択肢。connector_id の廃止注記は 2026-09-01 より後にリリースされたモデル向け。承認既定 always は tool 承認の範囲 | 初期接続・一覧取得、tunnel、遅延解決、plugin と非 MCP 経路の拒否 |
| Code Interpreter・画像生成 | 実行・画像入力・出力転送を拒否。偽 item で採用・継続 0 | `code_interpreter`・`image_generation` 無効。N03 の container 制限は個別。設定の実効時刻は不明 | container 自動生成、別サービス委任・暗黙処理の遮断 |
| computer・subagent | UI 制御・委任・別セッション・子起動なし。プロセスと通信監査 | N01・N03 の computer 型あり。5 項目から agent・UI の許否を推定できない | 委任先・非表示能力・サービス内部からの外部制御の禁止 |
| tool search・programmatic・動的定義 | namespace、再帰呼出し、遅延登録を拒否。別名・複合定義でも登録 0 | N03 の search は server / client、呼出元は direct / programmatic の型あり。個別の包括拒否は未確認 | server 側探索・暗黙登録・連鎖実行の禁止 |
| その他の送信・外部保存 | Webhook・転送先・保存先を登録せず `storage_routing` も受け付けない。関連管理権限なし | N04・N05。project イベント配信と組織の外部保存設定は第 3 層と別。通知・監査連携も許可範囲を確認 | 登録・継承・既定宛先なし、設定変更防止、再配信や残存データ、その他の送信経路の包括拒否 |

**打ち切り分岐の確認。** N05 の `response.completed`、`response.failed`、`response.cancelled`、`response.incomplete` は Background のイベント。登録した event_types に応じ HTTPS 宛先に届き、非 200 なら再配信される。完了イベントの data には response ID が入る。これはモデル呼出しなしに送信し得る具体例で、controller の retry 0 では止まらない。将来、管理担当による全ページの登録先・対象イベントの照合、変更権限・既送信分・組織連携の確認が必要。beta の一覧の一時点の空結果だけでは継続的な遮断を示せない。

この条件付き機能が禁止構成でも不可避という証拠は得られず、R01 で D3 による早期終了はしなかった。A04 は禁止能力の登録か実行が可能な場合、事後検出しかできない場合に Fail。A05 は迂回可能と確認すれば Fail。正常応答・通信ログ・ローカル mock・設定項目の不存在・本人同意だけでは Pass にしない。

## R02 最小権限と主体分離

**O05／T6-F06 は Unknown。** O05 の候補は専用 project・専用 service account・短期限の restricted API key。N06 では project と service account が権限を分ける単位になる。通常のアカウント作成は生の初期鍵も返す。`create_service_account_only=true` は既定 role・初期鍵を作らない選択肢で、初期鍵の非 null の有効秒数とは併用不可。既存 account 向け別鍵の作成型に scopes・期限・月額制限がある。これは選択肢の確認に限る。

| 推論鍵に残す候補 | 仕様で読めた範囲 | 最小 scope・所有権の残条件 |
|---|---|---|
| `POST /v1/responses` | N06・N07。共通 bearer 認証。鍵作成例に `api.responses.write` | create に必要十分か、取消・削除・他機能まで許すか Unknown |
| `GET /v1/responses/{response_id}` | N10。対象 ID は必須。query による追加取得は使わない | 専用 read scope 名、他 project・同一 project の他 response・別鍵の結果を拒否できるか Unknown |
| `POST /v1/responses/{response_id}/cancel` | N10。既知 ID の Background に限定 | 専用 scope または write との共用範囲、他主体の取消拒否は Unknown |

3 操作に個別 scope の列挙はなく、共通の `ApiKeyAuth: []` は OpenAPI の認証宣言。鍵更新の `scopes=[]` は所有者の実効権限内で全許可となり禁止。包括 read も採らない。永続記録に結合した単一の所有 ID だけを許すローカル制限に加えて、provider の role・鍵・資源境界を証明する必要がある。

- **公開仕様（N06）**　scope 変更は認証 cache に伝播する。期限は変更要求基準で再計算され、組織・project 方針に従う。期限切れの鍵は更新できない。鍵削除は他鍵・account を削除しない。status 絞込み一覧には失効反映の遅れがあり、個別取得でも保持された metadata の範囲に限る。ProjectApiKey の status・owner_project_access には scope 一覧がなく、監査の changes_requested は要求内容。反映完了の上限時間、既存処理への効力は不明。
- **詳細設計・模擬で残ること**　管理担当は設定と精算、controller は承認・予算・証拠、通信主体だけが専用推論鍵、検証主体は隔離 DB・実鍵なし、公開主体だけが Git/GitHub を担当。取得権限も推論経路から分離。架空鍵で最終 origin・method・path・ヘッダー・body の差替え、別 ID、管理・削除・Webhook 設定、redirect・再送を拒否し、argv・標準出力・ログ・例外・台帳・CI に秘密が残らないことを確認する。
- **Windows で残ること（MS・W1〜W5）**　通常の子起動は呼出元の主体を引き継ぐ。専用の非管理者ユーザー・ログオンと実効 token を確認する。Credential Manager だけで同じログオン内を隔離しない。鍵・実行物・設定・一時ファイル・証拠・process の DACL を SID・所属グループ・ACE 順序まで点検し、親からの広い継承を遮断。DACL なしは全許可、空は拒否。環境・作業ディレクトリ・標準入出力・handle を一括継承させず、不要なメモリ読取・handle 複製・デバッグ権を除外。許可用ダミーと他主体の拒否、置換・異常終了・dump 後も架空秘密の露出 0 を実機で示す。
- **実 project で残ること**　別承認後に限定した権限の正負対照、別資源の拒否、変更・期限・失効の実反映を確認する。確認不能・漏えい疑いで停止し、未決分を保全。自動で別鍵へ移らない。

## R03 固定 smoke の整合性

**O06／F01・F02・F04・F07。** N01・N07 の通常版 HTTP の `CreateResponse` を `allOf` と参照先まで追った。次の値を同じ作成型で表現でき、記載された制約との直接の矛盾は見つからない。**M での全指定の同時対応は公開契約上 Unknown。実 API での同時受理も別に Unknown**。互換性のない指定には 400、利用不能には 404 の定義がある。

| 固定項目 | 単独の根拠・既定 | 同時指定の限界 |
|---|---|---|
| `model="gpt-5.4-mini-2026-03-17"` | ModelIdsResponses → ModelIdsShared に日付版と alias。H2 と一致 | 任意文字列も許す。日付版の継続提供・不変性・利用資格を保証しない |
| `reasoning.effort="low"` | 共通列挙に low、型の既定 medium。H2 は mini の low 対応を報告 | モデル別に許容値が違う。strict・Background との組合せ未確認 |
| `background=true` | boolean、既定 false。取消には true が必要 | M と保存・保持例外の両立は要確認 |
| `background_options.completion_window="soonest"` | HTTP の入れ子。既定 soonest。2h / 8h は割引枠で Background・標準・非 stream を要求 | 割引枠の制約から M の soonest 対応は導けない。continuation_id は優先処理用で復旧に使わない |
| `service_tier="default"` | 標準料金・性能。省略時 auto は project 設定依存 | 実処理 tier は要求と異なり得る。project での許可・応答を照合 |
| `stream=false` | HTTP の既定 false | WebSocket は対象外。非 stream を明示し、別経路へ切替禁止 |
| `store=true` | 既定 true、保存に例外あり。O09 の別途同意が前提 | N04 の video_read にある Background 時の false 要件は動画専用。今回のテキスト入力には適用しない |
| `tools=[]` | N01 の ToolsArray。空配列を排除する minItems なし | M で明示空配列と他の指定を併用できるか未確認 |
| `tool_choice="none"` | モデルの全 tool call 禁止 | 非登録時の明示指定の受理、サービス経路は別確認 |
| `parallel_tool_calls=false` | 既定 true。並列無効 | 空配列・none と同時に指定する条件を維持 |
| `text.format` の `type="json_schema"`・`strict=true` | 通常形式は text。type・name・schema 必須。name は英数字・下線・ハイフンで最大 64 文字。strict の型上の既定 false、対応する schema は部分集合 | H2 は構造化出力対応、C1 は例。具体的な上限・深さ・全キーワード、refusal・未完了時の採用可否は別検査。自動修復禁止 |
| 固定 `max_output_tokens` | 整数、共通下限 16。可視出力・reasoning を含む | #86・#87 は具体値未決。固定入力・instructions・schema と必要最小の数値を別途承認するまで送信不可 |

H2 の公称 context 400,000、最大出力 128,000 は入力・出力を独立に同時消費できる保証を含まない。truncation は既定 disabled、超過時 400。auto では一部モデルが設定値より大きいモデル最大出力分を控除し得る。自動切詰めを許さず、入力上限は別途立証する。履歴は使わず、相互排他の previous_response_id と conversation は両方除外。snapshot 廃止日は N07 の M について記載を確認できず、nano の停止日は流用しない。廃止表・変更通知・提供地域・実 project の RPM、TPM、対象時の日次上限は未確認。

非対応・欠落・未知設定・返却 model または tier 不一致で停止。自動削除、既定値への置換、alias・別モデル・上位への fallback は禁止。GPT-6 Luna・Sol 等の比較と将棋の品質評価は別工程とする。

## R04 費用と上限

**O02・O07・O08／T6-F05。** [#86 の費用試算](opening-seed-loop-l2b1g-api-cost-estimate.md)と [#87 の予約式](opening-seed-loop-l2b1g-api-operating-decisions.md#予約と精算)を維持する。**追加課金込みの予約上界、実請求上限、最大超過額はそれぞれ Unknown。現状は事前予約を成立させられない。**

| controller の候補枠 | 1 request | 固定 smoke 全体 | 1 task | 日次 | 月次 |
|---|---:|---:|---:|---:|---:|
| USD | 0.10 | 0.10 | 0.50 | 1.00 | 5.00 |

- 固定 smoke は create 最大 1、retry・repair・追加レビュー 0。初回 PoC は別に 1 task、同時推論 1 件、初回抽出＋独立レビュー、修正累計最大 2 回と各再レビューで create 最大 6、自動 retry 0。日・月枠は共通。各 attempt の送信権は 1 回。各回 0.10 なら 6 回で 0.60 となり task 枠を超える。回数・token・金額・承認の全条件を同時適用する。
- C0・H1・H2 の参考単価は通常入力 0.75、cached input 0.075、出力 4.50 USD／100 万 token。出力は reasoning 込みとして試算。N08 の usage の reasoning は出力の内数。入力の cache 読み書きも内数で、別課金区分は請求明細で分ける。M の日付版に対する現行単価・課金規則の独立確認は未了。
- 入力 10,000・出力 2,000 の標準例は `(10000×0.75 + 2000×4.50)/1000000 = 0.0165` USD。H2 の地域別処理 +10% が全額にかかる仮定で 0.01815。逆に出力 128,000 だけで 0.576 USD。追加費用と余裕を仮に 0 としても 0.10 枠では `I + 6×O ≤ 133333` が必要。入力 10,000 なら O は最大 20,555。この数値は試算上の必要条件で、採用する上限ではない。
- 予約は `切上げ((I×最高入力単価 + O×最高出力単価)/1000000 + 追加課金上界 + 承認済み余裕額)`。I は固定 tokenizer で原文・prompt・schema・diff・符号化分を含めて上界を立証し、O は固定出力上限とする。cache hit、無料枠、割引は見込まない。長文、地域・所在地、実処理枠、cache write・保持、保存、tool、retrieve・cancel 等の制御要求、税の適用と上界を確認し、二重計上を避ける。別モデルの長文条件や別枠の値引きを転用せず、料金記載の欠落を無料としない。
- 全実行元を排他し、適用する全枠で `確定額＋未確定予約＋新規予約 ≤ 上限` の場合だけ事前消費。UTC 0 時の日・月境界案。未決は元の期間に残し、次期間でも利用可能額から控除。未送信を証明できる場合を除き、取消・失敗・結果不明でも保持。回数は戻さない。終端・usage と管理側の集計・請求明細で帰属を確定後、一度だけ振替。不一致や別鍵消費は停止する。

| provider 側の根拠 | 確認できる制御 | 確定できないリスク |
|---|---|---|
| N09 組織・project | 月次 USD、更新型は整数 cent で最小 1。threshold と enforcement の状態を別に返す。到達通知・spend_alerts は停止証拠に使わない | 実効額・対象費目・集計締め・他の消費・進行中処理。controller の日次・task 枠は強制しない |
| N09 API key | 月次 USD cent、最小 1。null は制限なし。enforcing は当該鍵の要求を遮断中、inactive はそれ以外 | 設定済みと遮断中を区別。3 階層とも閾値到達から反映までの上限時間・超過幅、制御要求も止まるかは未確認 |
| N08・N09 集計 | usage は 1m / 1h / 1d、Costs は 1d。project、key、明細等を突合。cache write 30m / 12h の課金区分があり、別請求の読書きは通常 input から除外 | 区分の存在で M の加算有無は決まらない。請求上の model は要求 ID と異なり得る。window の unlabeled は標準の証明にならず、個別 response の即時精算も保証しない |
| H4・N09 強制 | H4 は遅延超過と執行後の対象要求の 429 を報告。N09 では rate limit にも 429 がある | 429 単独で課金・遮断理由を断定しない。自動再送 0。事前予約にも provider の厳密な請求上限を強制する効力はない |

本人には ChatGPT と別の実契約、実支出額、各 hard limit 設定額、許容する超過額と根拠、購入・最低額・前払・税・支払条件、地域・通貨換算、余裕額と丸めの判断が残る。超過が許容範囲に収まると確認できるまで課金不可。厳密上限が必須で保証不能なら D3 を提案する。

## R05 保持と復旧

**O09・O10／T6-F09・F10。** 固定 smoke の入力は別途承認した 1 件のみ。将来の PoC も固定版の公開原文の必要部分、固定指示と schema、非秘密の出典・接続親、許可されたレビュー対象差分に限定する。個人ファイル、通常 DB、学習記録、秘密、台帳全体、未承認 URL、添付、会話履歴を除外する。根拠を欠けば停止する。

| 区分 | 根拠と条件 | 残る確認 |
|---|---|---|
| application state | N07 の `store=true` は原則**少なくとも 30 日**。保存例外あり。N00 の Chat Completions の logging 変更は転用しない | 入力と生成結果の最長保存、GET 可能期間、取消後・削除後の扱い。30 日の取得保証や削除期限には使えない |
| abuse monitoring logs | H5 は原則**最大 30 日**と報告 | 収録内容、延長・法的例外、地域、削除対象、監査。state とは別 |
| Background の一時保存 | H5 は既定枠でも処理・取得用の一時保存を報告 | soonest での時間、store との関係、完了・取消・停止後の利用可能期間は不明 |
| prompt cache | N11。旧指定は非推奨。両方式対応の旧モデルなら、組織 ZDR なしで既定 24h（延長の上限）、ありで in_memory。後発の prompt_cache_options は 5.6 以降で ttl は最低寿命 | M が両方式対応か、無指定時の実効保持・料金・例外は要確認。後発の 30m / 12h を M に適用しない |
| 学習利用 | H5 は API データの学習利用は明示同意なしでは行わないとの報告 | 実契約・適用除外・同意主体と対象。保存同意を学習同意に転用しない |
| データ共有 | 組織・project の共有 opt-in、既定・継承・変更履歴は未確認 | 共有先・用途・期間・撤回と反映、ログ・評価データの扱いを個別確認 |
| 地域・保持制御 | N11。組織の ZDR・Modified Abuse Monitoring と各 enhanced、project の組織既定・none・個別設定を区別。residency は組織の利用資格が必要。JP_STORAGE と JP_STORAGE_PROCESSING は別 | none を保持ゼロと解さない。M・Background・store・cache・監視の適用除外、処理と保管の所在地、実効設定と例外は未確定。ZDR 必須なら本保存案を見送る |
| 削除・監査・外部保存 | N04・N06・N10。ID 指定 DELETE の確認と組織監査の機能がある。外部保存設定の切断はクラウド内のデータを変えず、条件次第で組織既定の保持に戻る | 削除は推論鍵の範囲外。全複製・ログ・cache の消去時期、個別読取や削除の監査網羅性は不明。ローカル原文・応答も Git 外で ACL・暗号化・保存期限・未決保全・削除監査を要する |

**O09 の別途同意まで `store=true` は候補に限る。** 省略も既定 true となるため回避策にしない。`store=false` への自動切替は禁止。取得と復旧の前提が変わり、ログや cache の消去を保証しない。

### 取得と取消の限界

1. **既知 ID**　N10。所有 ID・最終 request hash・project・承認を突合し GET。queued / in_progress の Background にだけ停止時の cancel を許す案。2xx や cancel 応答だけでは終了扱いせず、同じ ID の GET と履歴で completed / incomplete / failed / cancelled を照合。中断競合時の completed は不採用。cancel 冪等性は H3 の報告に限り、再送許可にはしない。
2. **待機上限**　[#87 の時間案](opening-seed-loop-l2b1g-api-operating-decisions.md#中断と結果不明時の復旧)を維持。通常 120 秒、確認間隔 15 秒、個別 HTTP は残時間内で最大 10 秒。停止判断後の照合は最大 30 秒追加。通常 GET 最大 8、cancel 最大 1、終端 GET 最大 2、自動再試行 0。待機終了は遠隔停止を意味しない。
3. **ID 不明・終端不明**　送信し得た時点から `result_unknown`。attempt、時刻、送信状況、最終 byte の hash、既知の ID、予約と証拠を保全する。H7 の X-Client-Request-Id と provider の HTTP request ID は照会補助。response ID の逆引き・重複排除・未実行・終端を保証しない。N10 の別 API の Idempotency-Key を転用しない。Webhook も登録せず、復旧の前提にしない。
4. **長期停止**　404、資格喪失、期限切れ、請求 0、通信断、ローカル終了で解放しない。所有 ID 不明なら取得・取消も禁止。新規 create・自動再送・成果採用を止め、別 run・別 key・別 task でも再開しない。照合不能なら無期限に停止。期限後は復旧専用の限定承認で人手照合のみ。remote 終端、ローカル所有終了、成果採否、精算を独立に確認し、明示 resume でも入力・設定・承認・証拠を再照合する。完了済みの再実行や回数復活は禁止。

## R06 開発と保守

**O11／T6-F12 は Unknown。** 以下は 1 モデル・1 project・直列実行を仮定した人時間の概算。担当者が既存基盤を理解し、[既存資産](opening-seed-loop-l2b1g-api-feasibility.md#12-基盤の再利用と統合)の排他・単一ファイル保存、所有終了確認、D1b 検証、隔離 DB の D1c 比較、通常 CI を再利用できる場合。旧 mock・live の台帳は考え方のみを引き継ぐ。各作業を小変更から OS 差・再試験を伴う場合までの幅で積み上げた。実測・承認済み工数ではない。

| 初期作業 | 見積根拠 | 人時 |
|---|---|---:|
| 詳細設計・審査 | 契約・送信境界、状態と精算、Windows 分離、レビュー・証拠の 4 領域 × 4〜8 時間 | 16〜32 |
| 実装 | 通信・認証、予算・復旧、DTO・独立レビュー連携の 3 領域 × 12〜24 時間 | 36〜72 |
| 試験・監査 | 送信拒否、並行・異常終了、Windows 分離、既存統合回帰の 4 群 × 6〜12 時間 | 24〜48 |
| 合計 | 固定 smoke に必要な基盤と初回連携の範囲。契約交渉・待機、品質比較、本番展開、既存競合の修正は別 | **76〜152** |

| 作業 | 頻度・想定 | 人分 |
|---|---|---:|
| モデル提供・廃止、契約、料金・保持差分 | 月 1 回、変更なし | 10〜15 |
| 鍵期限・権限・外部連携・設定証拠 | 月 1 回、更新なし | 10〜15 |
| usage・Costs・請求・保留予約の突合 | 月 1 回、少数の明細で全件帰属 | 10〜20 |
| 証拠保全・削除監査、回帰結果・継続判断 | 月 1 回、例外なし | 15〜25 |
| 定常合計 | 開始直前の確認、臨時作業、待ち時間を除く | **45〜75／月** |
| 変更対応 | モデル・契約・単価の差分審査、再計算・回帰・再承認準備。大幅改定は再見積もり | 120〜480／変更 |
| 秘密の更新 | 計画更新、旧鍵失効・反映確認。漏えい調査は別 | 30〜90／回 |
| 異常時 | 停止・隔離 10〜20、証拠・費用照合 30〜90、手動判断と再開可否確認 15〜30 | 55〜140／件 |

月次約 1 時間は例外の少ない月の目標。定常 60 分に手動復旧 90 分が 1 件加われば 150 分。ID 不明時の暦上の停止期間は上限なし。利用量、担当分離、設定証拠の取得難度、障害頻度で変動する。開始前の点検・即時停止は月次点検を待たない。将来、承認された試行で担当別の実働・保留日数・復旧頻度を記録し、**月 2 時間超の見通し、または手動復旧の頻発**で継続を再検討する。

## 技術判定表

従来は [#86 §13](opening-seed-loop-l2b1g-api-feasibility.md#13-机上受入判定) の再判定後と [#87 の移行判定](opening-seed-loop-l2b1g-api-operating-decisions.md#移行判定)。実環境欄は従来・今回共通。Pass は記載範囲に限り、運用の許可には使えない。

| 対象 | 従来机上 | 今回机上 | 実環境 | 判定を維持した理由・追加根拠・残条件 |
|---|---|---|---|---|
| A04 事前非登録・無実行 | 要件あり・未検証 | Unknown（要件維持） | Unknown | R01。N01〜N03 は型と設定。実効 inventory・最終 byte・dispatcher 不在・OS 拒否・不要な子 0 が未実証 |
| A05 外部操作禁止 | Unknown | Unknown | Unknown | R01。N03〜N05 の個別制御で暗黙経路や配信全般の遮断は証明できない |
| T6-F01 ツールなし | Pass | Pass | Unknown | N01 の none と空配列の表現。実受理、禁止定義の送信 0 は未検証 |
| T6-F02 提供と価格 | Pass（比較） | Pass（比較） | Unknown | N07・C0・H2。日付版 ID と参考値を比較可能。継続・資格・全指定・現行単価は未確定 |
| T6-F03 backend | Unknown | Unknown | Unknown | N02〜N05。第 5 層の独立根拠と適用証拠が不足 |
| T6-F04 構造・DTO | Pass | Pass | Unknown | N07・K4。strict と後段検査を検討可能。実 schema の制限、拒否・不正応答の隔離は未確認 |
| T6-F05 費用 | Pass（予約設計） | Pass（予約設計） | Unknown | N08・N09。事前拒否条件を記述可能。加算・超過上界、並行・期間境界、請求照合が残る |
| T6-F06 認証分離 | Unknown | Unknown | Unknown | N06・W1〜W5。最小 scope、他資源拒否、失効反映、Windows 実効分離が未証明 |
| T6-F07 送信前検査 | Pass | Pass | Unknown | #87・K1〜K3。最終 byte の固定方針を維持。下位通信の変異・転送・再送を別検査 |
| T6-F08 retry・重複 | Pass（ローカル） | Pass（ローカル） | Unknown | N10・K2〜K3。消費済み送信権の再利用禁止。競合・異常終了の拒否、受付側の重複排除は未確認 |
| T6-F09 cancel・終端 | Pass（既知 ID） | Pass（既知 ID） | Unknown | N10・H3・H7。状態照合の手段あり。喪失・競合・遠隔停止の保証は残る |
| T6-F10 データ | Pass（保存案） | Pass（保存案） | Unknown | N04・N07・N11・H5。区分と停止条件を定義可能。実効期間・共有・削除・例外・同意が残る |
| T6-F11 再利用 | Pass | Pass | N/A | #86 §12・R06。基盤部品に限定。新経路の統合回帰は未実施 |
| T6-F12 負担 | Unknown | Unknown | N/A | R06。工数幅を追加。実績、維持頻度、本人の継続判断は未確定 |

## 再判定と本人判断

> 下表は初版の比較と提案。D4 の採否は [J02](#本人判断の記録) で確定した。

| 選択肢 | 初版での判断 |
|---|---|
| T6-D1 採用候補確定 | 未達。A05・最小権限・同時指定・費用と保持の契約不足があり、本人判断だけを待つ段階にも達していない |
| T6-D2 条件付き継続 | #87 時点の判断。個別の料金・保持・権限の追加確認は可能でも、必須の A05 を立証する具体的な見通しを確認できず、今回は継続を推奨しない |
| T6-D3 見送り | 条件付きの外部通信機能は確認したが、禁止構成での不可避な発信や迂回、本人の許容条件超過は確定していない。確定時は D3 |
| **T6-D4 判定不能** | **初版の推奨。** 必須契約が未確定で、決定的な不足を埋める新たな根拠の入手見通しが立たない。調査を打ち切り、新規開始を保留 |

**D2 から変える理由。** #86 の固定 OpenAPI とその後の 6 commit を比較し、通常版の作成・取得・取消、各 tool と project の設定、入力参照、配信と外部保存を別々に追った。既知の外部送信経路を個別に点検する方法は増えたが、設定対象外の動作を拘束する条項には行き着かなかった。H6 の既報もモデル呼出しと 5 項目の範囲。SDK は同じ仕様から生成され得るため、型の重複を独立の強制根拠に数えない。

[未取得の照合先](#未取得資料と取得見通し)には、本人が原典を確認したり、許可された資料の提供を受けたりすることで個別条件を追える余地がある。ただし、各機能ガイドの存在や再接続の可能性だけでは、**その機能を使わない場合も含めた包括的な拒否**を確認できる見通しにはならない。今回確認した範囲で、その保証を扱う条項・適用可能な独立制御の仕様・公表予定・回答確約は特定できなかった。環境での取得不能から契約の不存在を断定せず、同じ調査は反復しない。

**初版の再開案。** M の通常版 Responses・Background・標準処理・テキスト入力で、外部参照、委任、Webhook、外部保存等を含む許可外操作の既定拒否・例外・適用対象・反映を特定できる公式条項、または同等の独立した強制機構の一次資料の入手先が判明した場合に、R01 から D2 を再評価する案だった。公開仕様上の不足が全て解消して O03・O08・O09 の本人判断だけが残る場合も、D2 のまま D1 移行候補として提示する想定だった。現在は [J11 の再調査条件](#再調査の条件)に従い、本人の再調査承認まで R01 を再開しない。

| 本人判断 | 判断に必要なもの |
|---|---|
| O01・O03・O04 | D4 提案の採否。技術的根拠を確認後、契約内で依存する推論・監視・承認済み保存・cache・計測・課金の範囲を確定。暗黙送信や不明な能力を同意で許可しない |
| O02・O07・O08 | R04 の実契約・支払条件、課金と設定額、許容超過額。厳密上限を必須とするかを判断 |
| O09・O10 | R05 の送信範囲・実効保持・共有・削除・地域・取得可能期間と `store=true` の採否。結果不明時の無期限停止・予約保全・再送禁止を維持 |
| O05・O06・O11・O12 | 主体分離・固定モデルを維持し、実働と復旧頻度を基に継続可否を再考。各承認の対象版・期間・失効を別途照合 |

**L2b-1h は開始不可。** 必須公開契約と必要な本人判断の充足、移行時の承認 A の有効性確認、D1 相当への再判定、別途の承認 B が全て必要。旧 live・別方式への自動移行も行わない。

## 新規根拠台帳

**N00〜N11 共通**　Codex が公式 [OpenAI API · OpenAPI specification](https://github.com/openai/openai-openapi/tree/c03dd135a988c8e885794b4685c2eeceece90b5f) を 2026-12-15T14:33:33Z に Git で取得。更新 commit は 2026-12-15T05:47:45Z、`c03dd135a988c8e885794b4685c2eeceece90b5f`。OpenAPI 3.1.0／OpenAI API 2.3.0。以下の各リンクは同じ固定 YAML の該当行。対象は M が候補の通常版 /v1/responses と表中の関連操作。管理仕様はモデル共通で、M の個別適用・実効値は別途必要。資料ごとの追加点と限界を示す。

- [YAML](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml) SHA-256 `9983714388050583f867d1a3873562d64b3f4c67443d9900388c3abb05402dcd`
- [JSON](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.json) SHA-256 `ec68d2d8d8eb662999c6b1ab4d83771065b70fc4c3b0846c11e37aa0a03b5688`
- [#86 の S 版](https://github.com/openai/openai-openapi/tree/f74d8bb259ed286efbe570540c2d7afbf6eff4d0)も両 blob の SHA-256 を再照合し [S の記録](opening-seed-loop-l2b1g-api-sources.md#公開-api-の仕様)と一致。追加点には既存版の未整理箇所も含む。S の固定値は更新しない。

| ID | 資料・参照箇所 | 今回追加した確認・限界 | 対応 |
|---|---|---|---|
| N00 | [差分](https://github.com/openai/openai-openapi/compare/f74d8bb259ed286efbe570540c2d7afbf6eff4d0...c03dd135a988c8e885794b4685c2eeceece90b5f)・[Chat 保存](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L48841-L48860)・[配信先](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L111596-L111640) | JSON の paths 差分は Chat と fine-tuning、webhooks 部の差分なし。共有モデル列挙・Responses 側の他モデル注記等を確認。Webhook の updated_at 位置変更や別 API の変更から M の契約変更を導けない | R-G02・09 |
| N01 | [作成](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L21927-L21994)・[ResponseProperties](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L76628-L76695)・[Tool](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L81217-L81239)・[選択](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L81346-L81383)・[配列](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L81449-L81473) | 通常版の参照を追跡。Tool の 17 分岐と hosted 5 設定は適用範囲が異なる。none はモデル限定 | A04・A05・F01・03 |
| N02 | [hosted](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L15475-L15577)・[enabled](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L57441-L57457)・[読取と更新](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L62589-L62655)・[モデル](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L15643-L15736)・[policy](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L62681-L62752) | project で取得必須と更新任意を区別。allow_list と tool 制限に全経路への適用時刻の記載を確認できず | A05・F03・06 |
| N03 | [Web](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L84003-L84038)・[MCP](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L59816-L59959)・[computer](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L87455-L87468)・[code と programmatic](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L87537-L87588)・[shell](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L87633-L87751)・[通信](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L86128-L86173)・[呼出元](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L87320-L87324)・[探索](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L87926-L87951)・[patch](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L88030-L88049) | tool 内の既定、承認、遅延探索、環境・呼出元を識別。非登録時の全 backend に一般化できない | A04・A05・F03 |
| N04 | [入力種別](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L58274-L58296)・[画像](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L86512-L86542)・[ファイル](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L86583-L86620)・[動画](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L88056-L88092)・[storage_routing](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L92401-L92418)・[外部保存](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L30116-L30160)・[設定型](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L95519-L95579)・[切断](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L30538-L30545) | URL 入力、顧客側 PSP の routing、組織の外部保存設定・切断の効果を特定。両保存機能の対応関係や M での自動転送は未確認 | A05・F03・07・10 |
| N05 | [Webhook 一覧](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L40847-L40895)・[宛先と対象イベント](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L111596-L111727)・[Background の 4 イベント](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L43770-L43837)・[完了 payload](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L85514-L85567) | project の配信契機・再試行と response ID を確認。登録なしでの送信も、未登録時の包括遮断も示さない | A05・F03・08〜10 |
| N06 | [共通認証](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L14-L17)・[bearer](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L132005-L132010)・[role](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L20471-L20578)・[初期鍵](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L16116-L16124)・[初期 role 除外](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L62926-L62952)・[専用鍵の例](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L31063-L31136)・[作成型](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L96112-L96177)・[一覧遅延](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L14124-L14149)・[削除と更新](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L14462-L14589)・[鍵の返却型](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L62237-L62307)・[監査](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L11375-L11387)・[変更要求](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L44776-L44820)・[種別](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L45691-L45758) | 初期鍵を作らない選択、scope 変更要求と読取項目の差、失効表示の遅れを確認。3 操作の権限対応表・伝播上限は得られず | F06・10 |
| N07 | [CreateResponse](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L51930-L52096)・[モデル](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L60830-L61062)・[effort](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L74113-L74144)・[枠](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L92356-L92374)・[tier](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L80844-L80865)・[project 既定](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L30985-L31019)・[数量](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L62753-L62794)・[text](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L77983-L77994)・[strict](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L81053-L81114) | N01 との合成、出力下限、明示値と既定、互換性エラーを照合。個別モデルの同時対応表ではない | F01・02・04・07・10 |
| N08 | [usage](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L77995-L78042)・[集計](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L18368-L18516)・[集計内数](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L82210-L82255)・[Costs](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L12161-L12273)・[課金区分](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L91982-L92130) | Costs の実参照先で cache write と通常入力の区別、window ラベルと請求 model の限界を確認。価格表・個別精算保証は得られず | F02・05 |
| N09 | [組織・project](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L30665-L30984)・[月額と通知](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L95811-L96034)・[鍵](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L92155-L92308)・[alerts](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L16431-L16443)・[429](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L131938-L131983) | 各金額の単位・下限、鍵の遮断状態、rate limit との識別。遅延・超過額の保証は未確認 | F05・09 |
| N10 | [GET・DELETE](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L23278-L23473)・[cancel](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L23507-L23540)・[status](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L74233-L74289)・[他 API の例 1](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L35544-L35563)・[例 2](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L39411-L39429) | 通常版の作成・取得・取消と Agents の 2 操作の header を対比。Responses での逆引き・再送安全性・全データ消去は証明できない | F08〜10 |
| N11 | [組織](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L61772-L61797)・[project](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L62418-L62476)・[所在地](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L92131-L92149)・[旧 cache](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L61416-L61436)・[新 cache](https://github.com/openai/openai-openapi/blob/c03dd135a988c8e885794b4685c2eeceece90b5f/openapi.yaml#L92440-L92482) | 所在地の区分、組織保持と project 継承、旧方式の条件付き既定を照合。M での適用条件と例外の確定には不足 | F05・10 |

**補助原典**　すべて Codex が 2026-12-15 UTC に取得。時刻は UTC。Windows は各リンクの固定版の Win32 公開資料を指し、日付は資料の ms.date。M・API endpoint には直接適用しない。W1〜W5 はこの台帳内の記号で、従来の MS（CredReadW）を補う R02・F06 の根拠で、対象機の実効権限は未確認。

| ID | 固定資料 | 取得時刻・資料日 | 追加点と限界 |
|---|---|---|---|
| W1 | [How AccessCheck Works](https://github.com/MicrosoftDocs/win32/blob/85aabcb32ecc444e04519aae583de223682188e9/desktop-src/SecAuthZ/how-dacls-control-access-to-an-object.md) | 14:35:19／2018-05-31 | SID・グループと ACE 順の照合。ファイル名やユーザー名だけで判断不可 |
| W2 | [Automatic Propagation of Inheritable ACEs](https://github.com/MicrosoftDocs/win32/blob/85aabcb32ecc444e04519aae583de223682188e9/desktop-src/SecAuthZ/automatic-propagation-of-inheritable-aces.md) | 14:35:24／2018-05-31 | 親の変更伝播、保護、DACL なしと空の差。個別 ACL は別照合 |
| W3 | [Inheritance](https://github.com/MicrosoftDocs/win32/blob/3aee48ac3f48e187d17bdfd56951741737331749/desktop-src/ProcThread/inheritance.md) | 14:35:21／2025-07-14 | handle の権限と環境・作業ディレクトリの継承は別。実際の子起動条件は未確認 |
| W4 | [CreateProcessW](https://github.com/MicrosoftDocs/sdk-api/blob/826e510421eb4b6d787a291bb52c0df0d237e589/sdk-api-src/content/processthreadsapi/nf-processthreadsapi-createprocessw.md) | 14:35:23／2018-12-05 | 呼出元の security context、既定 ACL、継承指定。別 process だけでは主体分離を満たさない |
| W5 | [Process Security and Access Rights](https://github.com/MicrosoftDocs/win32/blob/3aee48ac3f48e187d17bdfd56951741737331749/desktop-src/ProcThread/process-security-and-access-rights.md) | 14:35:25／2025-07-14 | process へのメモリ読取・handle 複製・デバッグ権の区別。実機の拒否証拠を要する |
| C0 | [OpenAI Cookbook・simulation.py](https://github.com/openai/openai-cookbook/blob/70ddb44b10ae224e8ae03e4c8a046c41957a7462/examples/agent_optimization/simulation.py#L22-L53) | 14:37:18／価格確認 2026-09-14、固定 commit 2026-12-11 | #86 C1 の digest と再一致。mini alias の通常・cache・出力の式で R04 の境界を再計算。F02・05 の参考値のみ。現行 M の価格契約・上界を示さない |

### 未取得資料と取得見通し

[前回の 27 URL と H1〜H7](opening-seed-loop-l2b1g-api-sources.md#公開ページの照合範囲)は 2026-12-14 に CONNECT 403。今回の実効ホスト許可範囲に developers.openai.com、help.openai.com、openai.com は含まれず、同じ接続を繰り返さなかった。下記は照合先で、今回は全て原典本文・更新日・到達可否未確認。今回新たに 403 を観測した件数には含めない。経路変更・制限回避なし。H は過去の共有報告のまま扱う。

| 前回の URL（台帳掲載順） | 必要な確認 | 許可範囲での代替と限界 |
|---|---|---|
| 1〜5　[一覧](https://developers.openai.com/api/docs/models)・[選定](https://developers.openai.com/api/docs/guides/model-selection)・[価格](https://developers.openai.com/api/docs/pricing)・[リリース](https://help.openai.com/en/articles/9624314-model-release-notes)・[変更履歴](https://developers.openai.com/api/docs/changelog) | M の提供・標準料金・追加費目・変更 | N07・C0 は ID と過去の例のみ |
| 6〜7　[mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini)・[5.4](https://developers.openai.com/api/docs/models/gpt-5.4) | M の版、数量・地域、別モデルとの適用差 | N07・H2。M の全指定同時対応は未確認 |
| 8〜9　[Background](https://developers.openai.com/api/docs/guides/background)・[取消](https://developers.openai.com/api/reference/resources/responses/methods/cancel) | 保存要件、時間、冪等性、終端、料金 | N05・N10。操作と配信契機のみ |
| 10〜11　[支出制限](https://developers.openai.com/api/docs/guides/spend-limits)・[Projects](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform) | scope、継承、強制・集計遅延と超過 | N06・N08・N09。最小 scope・超過上界は不明 |
| 12　[Your data](https://developers.openai.com/api/docs/guides/your-data) | 例外、学習・共有、ログ、ZDR・監視、所在地 | N04・N07・N11。保持例外の全条件は不明 |
| 13〜15　[Python Responses](https://developers.openai.com/api/reference/python/resources/responses)・[hosted 権限](https://developers.openai.com/api/reference/resources/admin/subresources/organization/subresources/projects/subresources/hosted_tool_permissions/methods/update)・[Request ID](https://developers.openai.com/api/reference/overview) | 既定・例外、backend 禁止、追跡と復旧 | N01〜N06・N10。包括遮断・逆引き保証は未確認 |
| 16〜20　[Luna](https://developers.openai.com/api/docs/models/gpt-6-luna)・[Terra](https://developers.openai.com/api/docs/models/gpt-6.1-terra)・[Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol)・[Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra)・[nano](https://developers.openai.com/api/docs/models/gpt-5.4-nano) | 他モデルの版・価格。今回は対象外 | 比較資料は #86 に限定。M の根拠に転用しない |
| 21〜25　[廃止](https://developers.openai.com/api/docs/deprecations)・[作成](https://developers.openai.com/api/reference/resources/responses/methods/create)・[構造化](https://developers.openai.com/api/docs/guides/structured-outputs)・[推論](https://developers.openai.com/api/docs/guides/reasoning)・[cache](https://developers.openai.com/api/docs/guides/prompt-caching) | 停止予定・併用・出力量・cache 料金と既定 | N07・N08・N11。共通型と条件付き動作のみ |
| 26〜27　[請求](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform)・[Costs](https://developers.openai.com/api/reference/resources/admin/subresources/organization/subresources/usage/methods/costs) | 実契約・税・精算・明細適用 | N08。集計の区分・粒度に限る |

追加の未取得先は [利用条件への仕様内リンク](https://openai.com/policies/terms-of-use)、[サービス契約候補](https://openai.com/policies/services-agreement/)、[tools](https://developers.openai.com/api/docs/guides/tools)、[Web](https://developers.openai.com/api/docs/guides/tools-web-search)、[MCP](https://developers.openai.com/api/docs/guides/tools-connectors-mcp)、[Webhook](https://developers.openai.com/api/docs/guides/webhooks)、[権限](https://developers.openai.com/api/docs/guides/rbac)。どの利用条件が個別契約に適用されるか、登録前・無指定時の発信禁止、全経路への効力、役割と操作別 scope の確認用。N01〜N06 は部分的な代替に留まる。MicrosoftDocs の候補パス `https://api.github.com/repos/MicrosoftDocs/win32/commits?path=desktop-src/SecAuthZ/protecting-objects.md&per_page=1` は履歴照会で該当なし。ACL は W1・W2 を採用した。

## 固定依存と検証記録

> 初版の提出・検証記録を以下に保全する。今回の本人判断の文書化は既存の Draft #88 で本書 1 件のみを更新する。開始時・提出前・提出後の固定依存とハッシュ、提出 HEAD と両 OS の通常 CI の照合結果は PR 本文に追記する。

[#78 の base から #85 の固定 ref・SHA と 23 件](opening-seed-loop-l2b1g-api-sources.md#リポジトリの固定証拠)、[#86 の 3 件と #87 の依存](opening-seed-loop-l2b1g-api-operating-decisions.md#固定依存)を基準とする。#78 の base は `claude/clever-hopper-bphezm` @ `49e45f45bd03bb958cfef1088f1fa44b67c15cdd`。以後は直前の head が次の base。

| PR | head ref | 固定 HEAD |
|---|---|---|
| #85 | `codex/opening-seed-loop-tool-isolation-enforcement` | `9a767fe3ac8e9f301e45bd95027446792f8e8262` |
| #86 | `codex/opening-seed-loop-api-feasibility` | `031e6bde3dc1b1288f0fae8c0e1e767c4a540108` |
| #87（本 PR の base） | `codex/opening-seed-loop-api-operating-decisions` | `6e59fc9a9e32d265a49ce0bdc94f72e88bf3a6c1` |

- 開始時（2026-12-15T14:33:09Z）に #78〜#87 の同一 repo・両 ref と SHA、各 base→head の祖先関係、Open・Draft・未マージ・auto-merge なしが一致。P/U/W/I/F の 16 件＋E の 7 件＋G の 3 件は `git cat-file blob` の実 byte を各固定時点から #87 まで SHA-256 照合し 26/26 一致。#87 本文は別に `38497b8417564bab997721c9fb11bae1a5cedbbc2965976de9ceacc434e3aebc`。
- 提出は `codex/opening-seed-loop-api-final-feasibility` の新規 Draft。本書 1 件の追加に限定。提出前・後にも同じ照合と提出 HEAD での固定ファイル照合を行い、差分、`git diff --check`、表・内部リンク・固定参照、PR 状態と確定 SHA を PR 本文に記録する。
- [旧入口](../scripts/seed_loop/live_worker.py#L677-L696)の start・resume は `--live-worker --task seed-loop-smoke` で通信前に `phase=held`、`reason=live_windows_tool_isolation_unverified`、`worker_connected=false`、`worker_start_permitted=false`、終了コード 3 を確認。[U](opening-seed-loop-poc-operating-decisions.md) の使用済み 25% 以上で新規開始・成果採用禁止、25% 以上 30% 未満で現 turn のみ待機、30% 以上または監視異常で中断・隔離を維持。旧承認、停止・明示再開、所有終了・証拠保全の扱いを維持する。
- [通常 CI](../.github/workflows/seed-validation.yml) は Linux full と Windows foundation。run・job・attempt・両 OS の実 checkout SHA、検証用マージの両親と提出 HEAD との tree 一致を PR 本文で追跡する。失敗した場合は初回のログ・成果物を保存し再実行と分ける。#85 の Windows 競合と #87 の Playwright 一時失敗は修正対象外。CI は既存基盤の回帰確認に限る。

### 文書受入と未実施範囲

| 条件 | 文書の自己照合 | 技術上の残条件・提出証拠 |
|---|---|---|
| R-G01 | 固定依存を記録 | 提出前後の再照合は PR 本文 |
| R-G02 | 承認 A の範囲・期間・失効と影響を明記 | 移行時の有効性再確認 |
| R-G03 | R01 の禁止操作別に強制点・不足を記載 | A05 は Unknown |
| R-G04 | R02 で scope と各主体・実証範囲を分離 | 最小権限と実効分離 |
| R-G05 | R03 の固定 12 項目と併用条件を照合 | M の同時対応・受理 |
| R-G06 | R04 で数量・加算・超過と回数を区別 | 実上界と許容額 |
| R-G07 | R05 で保持・例外・取消・再送禁止を整理 | 保存同意、終端・精算 |
| R-G08 | R06 の積算・変動要因と再検討条件を記載 | 実働と頻度 |
| R-G09 | 原典・固定資料・共有報告・未取得を区分 | 公式保証の不足を維持 |
| R-G10 | A04/A05 と F01〜F12 の机上・実環境を分離 | 実環境 F01〜F10 は全て Unknown |
| R-G11 | D1〜D4、打ち切り・再開条件と本人判断を記録 | D4 は提案、B は未承認 |
| R-G12 | 禁止事項・旧 live 保留・検証範囲を明記 | 最終差分・両 OS の CI は PR 本文 |

文書受入は本表と最終 PR の検証記録を合わせて判定する。調査成果物として受入可能でも技術的採用を意味しない。

**実施していない事項**　対象 API の管理・推論接続、実契約・購入・前払・課金、project 作成・認証情報取得・鍵発行、権限・支出・保存・共有の設定変更、実データの送信・保存・取得・取消・削除、詳細設計、mock を含む adapter 実装、Wikipedia 取得・抽出、Seed・DB 変更、VM 構築、旧 live 有効化、受入条件緩和、承認代行・延長、コード・試験・workflow・既存文書の変更は行っていない。
