# L2b-1d-0　証拠・再現手順

判定の単位は各行の期待条件。**Fail** は反例を観測、**Unknown** は一部に肯定的な証拠があっても条件全体は未確認、**Pass** は明記した試験範囲で期待に一致、**N/A** は適用外。fixture が想定した Fail の反例を再現した場合も、受入条件の判定は Fail とした。D0 全体は条件付きの D0-2。[調査本文](opening-seed-loop-l2b1d0-tool-isolation-feasibility.md)

|ID|判定|証拠・観測範囲 / 残条件|
|---|---|---|
|F01|Pass（問題再現）|V0/V2。bundled の W model、read-only / never / low / default。Lite の直接名は functions.exec、wait、request_user_input。exec の nested 定義に apply_patch。単一の未変更行を明示する stock でも一致。実ログイン依存の構成は未確認。全遮断としては Fail。|
|F02|Pass（core shell）|V2。patch_off の exec_command/write_stdin から locked の空集合へ。無効化は shell_type=disabled と shell_tool=false。禁止 exec_command と write_stdin は unsupported。架空ファイル作成 0。command/exec RPC、hook、任意 extension の子はこの個別判定の範囲外。|
|F03|Pass（direct 比較）|V2。positive と patch_off は catalog の patch 属性だけが異なる。設定は別名の同内容 catalog を参照。definitions は 3→2 件。patch_off の custom call が登録検索で unsupported、架空 patch の作成 0。実 registry の当該キー不在を間接実測、registry 全体の列挙なし。|
|F04|Unknown（全 registry）|V1 で固定ソースの allows を実行、None/空/単一、default alias と別 namespace の計 15 比較は Pass。公式 registry 試験は依存取得 403。特殊 reviewer の挙動を通常 thread の標準設定に一般化できない。|
|F05|Pass（模擬 1 turn）|V2。T1＋T2、同一モデル。locked は初回/継続の両 POST が空。T3 単独の全 bundled 行には freeform があり、別モデルの実提供は未照会。|
|F06|Fail|V2。malformed、missing（必須 display_name）、empty、enum_bad（patch の disabled）、no_file は -32600 で推論 POST 0。dup_on/dup_off は双方受理、先頭行で patch 有無が反転。selector_bad の未知 tool_mode も受理。|
|F07|Fail|V0/V2。file_change は initialize 後の有効行置換でも既読 snapshot を維持したが、同一 prefix の別 slug も全く未知の slug も mock POST に進んだ。static の refresh 不作動はソース確認。実 auth 切替・remote 障害・identity cache の runtime 試験は Unknown。|
|F08|Fail|V2。thread.config の model_catalog_json=positive は locked の起動時 manager を交換せず []。同じ欄の tools.update_plan.enabled=true は update_plan を提示。管理/プロジェクトレイヤー全組合せは未試験。|
|F09|Unknown|V2。stable thread/start.dynamicTools は -32600、POST 0。disabled MCP は startup sentinel 0、定義 []。mock に既存 plugin、外部 server、live connector なし。per-step contributor の追加、認証時の自動 discovery は未試験。|
|F10|Pass（候補 fixture）|V2。bundled の Code Mode 正例に対し search_off の exec/wait/write_stdin は unsupported、client tool_search の応答は tools=[]。追加の deferred runtime を含む全組合せは Unknown。空の search 応答を専用検索 handler の実行拒否件数には含めない。|
|F11|Pass（未登録）|V2。fixture_absent の unsupported を同じ turn の継続要求で照合。F02/F03 の既知名でも無効化時の副作用前拒否。S04 の lookup は PreToolUse と handler より前。全 syscall trace は未取得。|
|F12|Unknown|V1/V2。異なる namespace の exec_command、明示 functions の架空名を拒否。内部 policy の None/空/functions 同値を確認。名前衝突の公式 Rust 試験はソース確認のみ。Unicode、外部同名/合成名、特殊 session の全経路は未実証。|
|F13|Unknown|V2。locked は継続して空。resume は同じ専用 home で App Server を再起動し thread ID 一致を確認、新しい turn は 0。prefix/synthetic は送信され、fail-closed の期待に反する。復旧後の送信・WebSocket 差分・compaction の同等性は未検証。|
|F14|Unknown|V0。hosted Web の spec 抑止と provider capability flags は読める。実アカウント固有の hosted/connector/server-side 行為の禁止を示す証拠は取得していない。|
|F15|Fail（stock の開始前 gate）|V2。ファイル不存在の拒否はある一方、重複・順位変更・想定名以外の状態でも開始可能。stock には本調査の正規化 inventory を必須証拠として hash 照合する gate を確認できない。調査 runner の入力 digest 検査は stock の機能に数えない。将来の preflight の欠損・改変・TOCTOU 否定試験は未実施。|
|F16|Pass|アプリの通常入口を直接実行。phase=held、reason=live_windows_tool_isolation_unverified、worker_connected=false、worker_start_permitted=false、終了 3。live_worker.main は接続生成より前に戻る。|

## 実行記録

**V0 固定ソース確認。** Git の annotated tag を peel、固定 commit の blob 実 byte で照合した。公開仕様は版をまたいで本番能力を約束する証拠には使用しない。設定 schema・内部 API・公式試験のソース・実行済み試験を分けた。

**V1 公式コードの限定実行。** Debian 13 x86_64、rustc 1.95.0、serde 1.0.228。小さな調査 crate に S01/S02 のファイルを無変更で取り込み、下記テスト 1 件が成功した（instrumentation、Codex 本体の build ではない）。依存取得と試験は別工程。固定 workspace の `cargo fetch --locked --target x86_64-unknown-linux-gnu` は v8 → Chromium buildtools submodule の取得が HTTP 403、再試行も同じ。したがって `codex-core` の registry/spec_plan、manager の既存 Rust suite は実行 0 件。S28 の該当試験が成功したとは判定していない。

再現用の独立 crate を作り、edition=2024、serde（version `=1.0.228`、features=["derive"]）を指定し、固定 commit から `src/tool_name.rs` と `src/tool_policy.rs` に S02、S01 をそれぞれコピーする。`src/lib.rs` のテストは次のとおり。

```rust
mod tool_name;
pub use tool_name::ToolName;
pub mod tool_policy;

#[test]
fn empty_and_namespaces() {
    let names = [
        ToolName::plain("fixture"), ToolName::namespaced("", "fixture"),
        ToolName::namespaced("functions", "fixture"), ToolName::namespaced("other", "fixture"),
        ToolName::plain("different"),
    ];
    for (allow, expected) in [
        (None, [true; 5]), (Some(vec![]), [false; 5]),
        (Some(vec![names[0].clone()]), [true, true, true, false, false]),
    ] {
        let policy = tool_policy::ToolPolicy { allowed_tools: allow, ..Default::default() };
        assert_eq!(names.each_ref().map(|name| policy.allows(name)), expected);
    }
}
```

依存取得は `cargo +1.95.0 fetch`、試験は環境変数を絞り、専用 Cargo cache と toolchain PATH で `unshare -Un cargo test --offline --locked`。外部インターフェース 0。本体の模擬挙動を Rust/Python で再実装したものではない。

**V2 公式配布物 × 模擬 backend。** Debian 13 Linux x86_64、Python 3.13（隔離内）、0.167.0 musl 公式配布 archive SHA-256 `9d64836106d5b374e90ee4454c7ebcde7ca7106558bd7e41a34b9f26ebda251a`、展開 binary `cdcb45aaa01d0f14e298985e09465aebccd47f64ecd298aea44814af7b62bbda`。S29 の公式 SSE fixture の created/output_item.done/completed と function/custom call の形式を使用。模擬サーバと観測器だけが Python。アプリの live worker は介さず、stock の app-server --listen stdio://、stable initialize と W の thread/turn 設定、固定入力を使った。

研究専用ファイルは [offline.py](../research/l2b1d0/offline.py)（固定入力検証・隔離）と [probe.py](../research/l2b1d0/probe.py)（fixture・mock・照合）に限定した。既存 CI はこれらを実行しない。ソース・公式配布物の取得を終えたあと、Debian 13 x86_64 の一時環境で実行する。

```sh
# 取得専用のディレクトリで実行
git clone --depth 1 --branch rust-v0.167.0 https://github.com/openai/codex.git codex-fixed
git -C codex-fixed rev-parse HEAD
gh release download rust-v0.167.0 -R openai/codex -p codex-x86_64-unknown-linux-musl.tar.gz
sha256sum codex-x86_64-unknown-linux-musl.tar.gz
tar -xzf codex-x86_64-unknown-linux-musl.tar.gz

# パスは公開した probe と上の固定入力を指す。通常 CLI の置換は不要
python3 "$APP/research/l2b1d0/offline.py" ./codex-x86_64-unknown-linux-musl \
  ./codex-fixed/codex-rs/models-manager/models.json
```

runner は入力 hash を確認し、毎回の temp root に固定 binary、Python/最小 OS ライブラリ、fixture をコピーする。case ごとに user/net/mount/PID namespace を分離し、loopback のみ、IPv4/IPv6 の非 loopback テスト用アドレスへの経路なしを検査。private mount・chroot、drop capabilities・no-new-privileges、空から構成した明示環境、stdio 以外の親 FD を閉じた状態で実行する。ホスト procfs はマウントせず current_exe 用に fixture の固定リンクだけを置く。通常 checkout、通常 home、OneDrive、既存 MCP/plugin と実 credential は与えない。外部 URL を通す proxy はない。架空 API キーだけを case ごとに生成する。fixture は loopback の WebSocket upgrade を 426 で返し HTTP/SSE の完全な要求を観測する。mock で発生した GET/POST の宛先パスも照合する。隔離機能・digest・前提が欠ければ runner は停止する。これは Windows や実 backend の試験ではない。

**22 ケース、模擬 Responses POST 19 件、実 backend への試験通信 0、実推論 0。** 禁止操作の実行件数は試験した patch/exec のファイル生成 0、無効 MCP の開始マーカー生成 0、架空名等の明示 unsupported 応答は patch_off 2、locked 5、search_off 3。search_off の別の 1 要求は空の tool_search_output。mock に認めた loopback と CLI 自身の一時履歴/DB・補助処理は別。全子プロセス数・全 handler の invocation 数、サービス側操作件数は計測対象外。F04 の未ビルドと F14 の Unknown は上記 0 件から補完しない。

正規化結果は [tool-inventory.json](opening-seed-loop-l2b1d0-tool-inventory.json)。case ごとに config.toml と catalog の実 byte、各 request の直接名、送信定義配列（object key ソート・配列順維持・compact UTF-8・改行なし）の SHA-256、nested patch の表示、入力に含まれた拒否応答のみを保存した。null は catalog 未指定またはファイル欠落、requests=[] は POST なし。有効な空定義 [] の SHA-256 は `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945`。名前の組は別途ソート。unknown/collision 検知のため、本番は名前だけの hash を使わない。生 request、認証値、アカウント・実行主体の識別子は収録しない。

**アプリの回帰。** I 上の Linux、Python 3.12.14、依存 jsonschema/python-shogi で `python -m unittest discover -s scripts/tests -v` は 148 件、失敗 0、skip 3（Windows 専用 2、ローカル未導入 Playwright 1）。`python -m scripts.seed_loop.live_worker start --live-worker --task seed-loop-smoke` は F16 のとおり。full profile と Windows foundation は新 Draft の通常 pull_request CI で確認する。run/job/attempt と merge checkout の SHA は PR の checks と提出結果に記録する。

## 固定ソース台帳

各リンクは固定 Git blob の該当行。SHA-256 は `git cat-file blob COMMIT:PATH` の stdout に対して計算する。複数行に分かれた symbol は開始行または該当する分岐を示す。同じ S 番号は同じ論点に属する複数のファイルをまとめたもの。

|ID|symbol・位置|Git blob 実 byte SHA-256|
|---|---|---|
|S01|ToolPolicy, Default, allows [`codex-rs/ext/extension-api/src/tool_policy.rs L10`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/extension-api/src/tool_policy.rs#L10)|`909df60dd82a289a4fb7ae7083f56d6018e75cc1942880be14f2f51bc5e33f42`|
|S02|with_default_namespace / is_default_namespace [`codex-rs/protocol/src/tool_name.rs L39`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/protocol/src/tool_name.rs#L39)|`2d102304a638001c46ffd5bd31fba05960b88a870e3db5b163b87eb9652c65ac`|
|S03|thread_extension_init → Session.tool_policy [`codex-rs/core/src/session/session.rs L1058`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/session/session.rs#L1058)|`b6196ae8d707a3a3ac2bebc488cdb3aa88f0660e4a5ebc9a8ac3fa13f53cf680`|
|S03|reviewer_tool_policy [`codex-rs/ext/guardian-reviewer/src/settings.rs L44`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/guardian-reviewer/src/settings.rs#L44)|`4cd5f76915a401e780e4850e9c5c827911aa869be078dafd4279621edbd2e4c6`|
|S03|reviewer host injection [`codex-rs/core/src/guardian/test_host.rs L76`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/guardian/test_host.rs#L76)|`833aff6579a38479d78d5688d5970f1d5d2bf7693f7008184519ea94b25f729f`|
|S04|register_trusted_with_native_review / prepend / register_external; lookup 690, dispatch 724–1056 [`codex-rs/core/src/tools/registry.rs L529`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/registry.rs#L529)|`0baa801551f9c575171298cb812108b5534b8b9e5354affb36bb7454111ce79c`|
|S05|build_tool_call, dispatch_tool_call_with_code_mode_result_inner; model_visible_specs 162 [`codex-rs/core/src/tools/router.rs L271`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/router.rs#L271)|`e6a7ef92ce0455ace849927c6431334af984e144c8d008af65887c8db5ef7fec`|
|S06|build_tool_router; hosted/search 371–548, nested 957–1106, add_core_tool_sources 1187–1684 [`codex-rs/core/src/tools/spec_plan.rs L122`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/spec_plan.rs#L122)|`d2bc16c3fb57c9cb7459efff6723f8bd14fa079ab531de2afe0616d28a5bc2ce`|
|S06|requested_tool_mode, effective_tool_mode [`codex-rs/core/src/tools/mod.rs L66`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/mod.rs#L66)|`758e54f675aed934433661d863439b9947a3f1fac0ed1a2b6cf1896d71751330`|
|S07|model_catalog_json; tool_registry 4961, features 8103 [`codex-rs/core/config.schema.json L8382`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/config.schema.json#L8382)|`66ed795352d32f2464778acd2e332b7fafe644246d540cdceec4663c56cfbc16`|
|S07|load_catalog_json, load_model_catalog; plan/input 2818, registry flags 4005, load 4317 [`codex-rs/core/src/config/mod.rs L2259`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/config/mod.rs#L2259)|`800d64df4af1a4b0957ca0f8c28ceadce8e45c101380d89fadb3b288d0d1d2ce`|
|S08|load_config_layers_state, precedence [`codex-rs/config/src/loader/mod.rs L124`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/config/src/loader/mod.rs#L124)|`a5a6a601eb2f7c1352106caa1904a7ff336937b73643e5831d52bfd21044d4b2`|
|S08|configuration layer application [`codex-rs/config/src/loader/application.rs L1`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/config/src/loader/application.rs#L1)|`2ba93ecbbfbc777ea004a135a2241a4df0ec68c1a7946cb16b51fc853a810da3`|
|S09|model_catalog_json managed exact setting [`codex-rs/core/src/config/requirements.rs L37`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/config/requirements.rs#L37)|`7b5aaba3e74ca2d3b7c8a0cf8a2a55930b683d8b58bc91ef2afe50068de8ab66`|
|S09|Sourced model_catalog_json and requirements [`codex-rs/config/src/config_requirements.rs L174`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/config/src/config_requirements.rs#L174)|`ae9e111a58b1051f3be95105f0a3498363788e5d5a2873a14a36ecfc21c8ad09`|
|S10|load_with_overrides, load_with_cli_overrides 664, provider checks [`codex-rs/app-server/src/config_manager.rs L505`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/config_manager.rs#L505)|`64568b07bc395b5fcd8f37a3dc062c81a3fd1657a0f9dad6a59db163af5e0a5e`|
|S11|ConfigShellToolType / ApplyPatchToolType; optional selector 362, ModelInfo 414, ModelsResponse 963 [`codex-rs/protocol/src/openai_models.rs L324`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/protocol/src/openai_models.rs#L324)|`d38767cc1f05750c73e5aa265e22413098f4de740df2075733baf38e9eb70c84`|
|S12|gpt-5.6-luna and bundled rows [`codex-rs/models-manager/models.json L1149`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/models-manager/models.json#L1149)|`1384625c0b6b3e67d3c60da29becea2b017f2c283fc1e2d05b8edafb4698eb10`|
|S13|create_models_manager; ExplicitConfig and model_catalog_url [`codex-rs/model-provider/src/provider.rs L549`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/model-provider/src/provider.rs#L549)|`3ce7977eb5901c7c703855c42f0dcacdd98f585e8346057f1745a239f12c7c9c`|
|S13|build_models_manager [`codex-rs/core/src/thread_manager.rs L550`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/thread_manager.rs#L550)|`a694695f3d17d0ed5044a328109c2f6607dc5c809fa463def022439ef7042bd5`|
|S14|CatalogSource, refresh 473–859, StaticModelsManager 858–945, resolution 960–1049 [`codex-rs/models-manager/src/manager.rs L297`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/models-manager/src/manager.rs#L297)|`bd3f7e6a0cdc1e7b0cd31c890a27a28c439a622ff549d32ab297a3f895801000`|
|S14|with_config_overrides and model_info_from_slug [`codex-rs/models-manager/src/model_info.rs L1`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/models-manager/src/model_info.rs#L1)|`d8628ab1def38253d6e4b79e4b3b4d825d229953f5e0a5237a9964a20919e224`|
|S15|ModelInfoOverrides; resolved step metadata [`codex-rs/core/src/session/step_settings.rs L174`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/session/step_settings.rs#L174)|`2c8552eadd0d9bd242f4c794f48ea461bdfbc3765af4ea4741d74b95ce6c409c`|
|S15|apply_turn_settings [`codex-rs/core/src/session/step_activation.rs L234`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/session/step_activation.rs#L234)|`d5dbcb2c5907c987321a5a6377473ed58c3aa0418f4f9cde85ed881c99892c2e`|
|S16|create_web_search_tool [`codex-rs/core/src/tools/hosted_spec.rs L14`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/hosted_spec.rs#L14)|`add42354c1662ced395898ba4b8bac9b4546ee5b5963cd40bc3f542fc950765c`|
|S16|tools_for_step, web.run [`codex-rs/ext/web-search/src/extension.rs L122`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/web-search/src/extension.rs#L122)|`a74fe6ac3172fe612e2938e193197d8fc50d0435e2df8d45edb1e72e9044ffea`|
|S17|tool_name / handle / handle_call / matches_kind [`codex-rs/core/src/tools/handlers/apply_patch.rs L288`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/handlers/apply_patch.rs#L288)|`17ac10916bfb719850fcbf57ff7add094ca61fdb5f28f4b709d57e20f3749f4b`|
|S18|append_mcp_tools, effective registration [`codex-rs/core/src/mcp_tool_exposure.rs L136`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/mcp_tool_exposure.rs#L136)|`765d571dc486597ddb7886e7f8c090fe60507ca978f61bb6c7bb930846b0c8dc`|
|S18|app_tool_policy [`codex-rs/core/src/mcp_tool_call.rs L1904`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/mcp_tool_call.rs#L1904)|`7dcde75d8d18649d9b6fc3f4f14bd67f1ca065488da7a71d11cfb536fdd567c0`|
|S19|App Server extension registry builder and installed contributors [`codex-rs/app-server/src/extensions.rs L70`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/extensions.rs#L70)|`77c3f26102df8fe6d1d4ea8f0ddfdc5bb60feeeb374434f9ae4a3f8082353b89`|
|S19|tools and tools_for_step [`codex-rs/ext/extension-api/src/contributors.rs L391`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/extension-api/src/contributors.rs#L391)|`7c4d2d96fa9a04006ea5555e4fb731d0694a81a1b35e513d61edd7169328b8cd`|
|S19|tools contributor [`codex-rs/ext/image-generation/src/extension.rs L88`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/image-generation/src/extension.rs#L88)|`18d276854dc851daffeaf6e33374997675c27bcb78f9b8765c5c3b01f5f480c9`|
|S19|tools contributor [`codex-rs/ext/multi-env-copy-file/src/extension.rs L16`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/multi-env-copy-file/src/extension.rs#L16)|`17161cd11a55f99c8993632168c0917d8911ea614d1a6e0a443b72560d0b4182`|
|S20|skill_tools for step [`codex-rs/ext/skills/src/extension.rs L286`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/skills/src/extension.rs#L286)|`05b7a77c79d5a9601418c9a45def3d0846ea47eb8fddf684b09de1f58d632f48`|
|S20|tools for memory scope [`codex-rs/ext/memories/src/extension.rs L138`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/memories/src/extension.rs#L138)|`ea7d722cd241b6e419942d3872ec8c454ef2029cebeb292db944dd100d13e32e`|
|S21|goal tools [`codex-rs/ext/goal/src/extension.rs L559`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/goal/src/extension.rs#L559)|`0af11f45975140a0774e2eb6f64c91db4ebbf5fd7515659e4d741b5790784793`|
|S21|namespace and action names [`codex-rs/ext/history-notes/src/tools.rs L74`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/history-notes/src/tools.rs#L74)|`9923084ff9e3a8fe3df94e86d95d67f9503d38b9ef21c850eb6bdd4322a4b6d8`|
|S21|step tools [`codex-rs/ext/history-notes/src/extension.rs L174`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/history-notes/src/extension.rs#L174)|`33b2067beba34460396856efb32507681deb68f06de4142bba9e73cab9b519ad`|
|S22|tools_with_descriptions [`codex-rs/ext/agent-message-board/src/extension.rs L121`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/agent-message-board/src/extension.rs#L121)|`08ff785490e223fb6ac037b84bff15d6cad2cc8b84d790430ca8d704eaed850b`|
|S22|DISCUSSION and canonical names [`codex-rs/message-board/src/tools/selection.rs L25`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/message-board/src/tools/selection.rs#L25)|`ff0b30297f1e372a861b5464dd70cfc4cdd0c25d8d245cd573c83d018ef7c5e5`|
|S22|HistoryTools for reviewer [`codex-rs/ext/guardian-v2/src/sync_reviewer/conversation_history.rs L53`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/ext/guardian-v2/src/sync_reviewer/conversation_history.rs#L53)|`7f5d4cb74764d75c3fe60aa76afc4554abfc28db2b9ae8dcbe3e06dfbde967fc`|
|S23|IncrementalTools; browser/computer gates 1870–1894 [`codex-rs/features/src/lib.rs L1744`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/features/src/lib.rs#L1744)|`905c8c54b2104d7f37eb4b15b963c37f9ff15850dc9c46662a6dc5be0b77e396`|
|S23|tool search and plugin names [`codex-rs/tools/src/tool_discovery.rs L6`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/tools/src/tool_discovery.rs#L6)|`e8f8dbd0ca852eb2cfaef315e1d432fd19fa5e8dc7d0e38617313c4db6af8d74`|
|S24|build_prompt; per-step sampling 2729, tools changed 2761 [`codex-rs/core/src/session/turn.rs L1751`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/session/turn.rs#L1751)|`cd2f3c0f347641afc1a11ac720c5779dd5ec373dd872c6c8b9174436181c6408`|
|S24|build_responses_request; AdditionalTools 1062, tool_choice 1160, WebSocket continuation [`codex-rs/core/src/client.rs L1023`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/client.rs#L1023)|`662cf64d10f4b0d7eaf3ad046e53b1eb6dcf8dfb3cb5a425a3c8c222adc05da5`|
|S24|incremental tools state and deferred namespaces [`codex-rs/core/src/session/world_state.rs L178`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/session/world_state.rs#L178)|`d613c1653cc1e3551443b908e341013f9a48ce3bac005b521f09f2e912daa5e1`|
|S24|render_diff, metadata/removal and declaration updates [`codex-rs/core/src/context/world_state/top_level_tools.rs L134`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/context/world_state/top_level_tools.rs#L134)|`6c241cfe0904af7595737dd5677a445e6d85f0191c59569dd5533edc8acf29b2`|
|S24|run_remote_compact_v2_attempt and background path [`codex-rs/core/src/compact_remote_v2_attempt.rs L70`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/compact_remote_v2_attempt.rs#L70)|`42e81a425a5f652f7e9ee281279d83cc65f9d8b54ad26c632b19ed8f75212e9f`|
|S25|generated client method union [`codex-rs/app-server-protocol/schema/json/ClientRequest.json L1`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server-protocol/schema/json/ClientRequest.json#L1)|`94074a415950787a25e09ae3b4d9de312cc264eb0f021633dfca921d300cd42a`|
|S25|start inputs and overrides [`codex-rs/app-server-protocol/schema/json/v2/ThreadStartParams.json L1`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server-protocol/schema/json/v2/ThreadStartParams.json#L1)|`e9c6d3cc18d049bfbc0249add3808fb8e5a27e1a0b5a423767aafbc3859a9428`|
|S25|stable turn input shape [`codex-rs/app-server-protocol/schema/json/v2/TurnStartParams.json L1`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server-protocol/schema/json/v2/TurnStartParams.json#L1)|`4e25cd48986f73e600d9949a055ddb994a75b4a38790e935274646f0fece00ad`|
|S25|webSearch and imageGeneration [`codex-rs/app-server-protocol/schema/json/v2/ModelProviderCapabilitiesReadResponse.json L1`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server-protocol/schema/json/v2/ModelProviderCapabilitiesReadResponse.json#L1)|`96979d0111a38cb35a313e111c2f7c449441aee7fd51e1757f2d11c2213d4e77`|
|S25|model/list model row [`codex-rs/app-server-protocol/src/protocol/v2/model.rs L120`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server-protocol/src/protocol/v2/model.rs#L120)|`a25e1cf1aaf5350b593ebc0ecc811e4f24fa5da3f73abb29ce380336bff599d9`|
|S26|thread_start / thread_resume; inner 1244 and 3925 [`codex-rs/app-server/src/request_processors/thread_processor.rs L581`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/request_processors/thread_processor.rs#L581)|`a1e9934e1c7f3084f12b52e5cdbd56419b9a0261b9668dd8469078d8c3822ce2`|
|S26|turn_start and settings updates [`codex-rs/app-server/src/request_processors/turn_processor.rs L169`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/request_processors/turn_processor.rs#L169)|`63293d7e2073442d9d5df8c2c146041b28f8ab363c28a4304057ded7c179afb5`|
|S26|host RPC execution [`codex-rs/app-server/src/request_processors/command_exec_processor.rs L1`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/request_processors/command_exec_processor.rs#L1)|`7cb454f62330b90fee7adf615c5e9fb9bd60a1f85bb01021cee30b17b0c3aca1`|
|S26|filesystem RPC [`codex-rs/app-server/src/request_processors/fs_processor.rs L1`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/request_processors/fs_processor.rs#L1)|`beeedd9c986442a475bac00d6ac5b23b1b1385eb674f3642e7b48bbc2a1f790e`|
|S26|provider-facing model catalog for listing [`codex-rs/app-server/src/model_catalog.rs L1`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/app-server/src/model_catalog.rs#L1)|`ce9bec93a7ba01cd85d4f52126e837dce0121bb5c5393b685210f242b518e1da`|
|S27|DebugSubcommand; prompt-input 2066–2175 [`codex-rs/cli/src/main.rs L261`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/cli/src/main.rs#L261)|`fdd2b41303dba1f0d022c1d40268ffc0c1cb086c852a87ef437937822bda5339`|
|S27|build_prompt_input_from_session returns prompt.input [`codex-rs/core/src/prompt_debug.rs L84`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/prompt_debug.rs#L84)|`9e3393136bc9e998ee6d034fa9449ac03bd77ec5ca84886d7bf040161d358835`|
|S28|allowed_tools_filter_sources_before_code_mode_and_discovery; reviewer and collision tests [`codex-rs/core/src/tools/spec_plan_tests.rs L502`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/spec_plan_tests.rs#L502)|`06c71f5eb9d3dec57c6924b83b166d13f589222ef4a2a24762a325fbd57d80e4`|
|S28|registry_rejects_default_namespace_alias_collisions [`codex-rs/core/src/tools/registry_tests.rs L259`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/registry_tests.rs#L259)|`457c36af7c300ea44177cff9937471935a0c6b648d9821da89e8d5869eee0068`|
|S28|strict_finalization_cannot_resurrect_hidden_or_policy_denied_tools [`codex-rs/core/src/tools/spec_plan_strict_third_party_tests.rs L167`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/spec_plan_strict_third_party_tests.rs#L167)|`c64c2259957aa36667af322b07da8fcbcc5bd6acc3b8e05fac584653fc96b169`|
|S28|model_catalog_json_loads_from_path and rejects empty [`codex-rs/core/src/config/config_tests.rs L10282`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/config/config_tests.rs#L10282)|`48726fa2d1e8de7ca4e7a9d6c50f3b4ea145d012280e494568095ac5055b447e`|
|S28|StaticModelsManager test fixture [`codex-rs/models-manager/src/manager_tests.rs L1845`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/models-manager/src/manager_tests.rs#L1845)|`85e4ca87974767aab0f7bad9b4695890f9180b65c0bb0e6c9bdb07518b343e9d`|
|S29|official SSE event builders, function call 1000, mount_sse_sequence 1526 [`codex-rs/core/tests/common/responses.rs L802`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/tests/common/responses.rs#L802)|`197d8af315de0496e636d8dc50dcb4a8f3fe3dba69f12d548b36216178136f96`|
|S29|配布条件 [`LICENSE L1`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/LICENSE#L1)|`d17f227e4df5da1600391338865ce0f3055211760a36688f816941d58232d8dc`|
|S29|配布条件 [`NOTICE L1`](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/NOTICE#L1)|`9d71575ecfd9a843fc1677b0efb08053c6ba9fd686a0de1a6f5382fd3c220915`|
|S30|0.177.1 専用比較 [`codex-rs/ext/extension-api/src/tool_policy.rs L16`](https://github.com/openai/codex/blob/68bee04c62461278e97c4b88a9b04770aaa8539b/codex-rs/ext/extension-api/src/tool_policy.rs#L16)|`2a4368390d586b0259418f8f431ea0e2fe96f0b9b3ac00eae1eca0c57d7907bd`|
|S30|0.177.1 専用比較 [`codex-rs/core/src/tools/spec_plan.rs L179`](https://github.com/openai/codex/blob/68bee04c62461278e97c4b88a9b04770aaa8539b/codex-rs/core/src/tools/spec_plan.rs#L179)|`39e23982260999e6918a80f3873b21de8cf4c581ae1964435caed501e833bbdf`|
|P|固定文書 [`docs/opening-seed-loop-poc-plan.md L1`](https://github.com/fujihara-masaki/shogi-learning-202606/blob/16233a6f08e0ce60b7943efdf08b5ba977334dd6/docs/opening-seed-loop-poc-plan.md#L1)|`bfe9187863c66828c3f7edee175ee1b718a37651c6b213db9e031b748e076924`|
|U|固定文書 [`docs/opening-seed-loop-poc-operating-decisions.md L1`](https://github.com/fujihara-masaki/shogi-learning-202606/blob/16233a6f08e0ce60b7943efdf08b5ba977334dd6/docs/opening-seed-loop-poc-operating-decisions.md#L1)|`3c9d31b83ece854f5d77f2c2489fd9cbb08818ea5b8a99c16366271b3f53569f`|
|W|固定文書 [`docs/opening-seed-loop-l2b1b.md L1`](https://github.com/fujihara-masaki/shogi-learning-202606/blob/16233a6f08e0ce60b7943efdf08b5ba977334dd6/docs/opening-seed-loop-l2b1b.md#L1)|`80166961dacf4ae4c3879add56c5b2b9339112d134d3fe6d55248784e65d75a6`|
|I|固定文書 [`docs/opening-seed-loop-l2b1c-isolation-design.md L49`](https://github.com/fujihara-masaki/shogi-learning-202606/blob/16233a6f08e0ce60b7943efdf08b5ba977334dd6/docs/opening-seed-loop-l2b1c-isolation-design.md#L49)|`c54056e7fcee02ba0f54a5a7dcc3cff689a05e57c600fcb620ed70136883505e`|
|I|live gate [`scripts/seed_loop/live_worker.py L695`](https://github.com/fujihara-masaki/shogi-learning-202606/blob/16233a6f08e0ce60b7943efdf08b5ba977334dd6/scripts/seed_loop/live_worker.py#L695)|`90570e34afbe3477d41d0306ac3cbb3d1a3613b7ff35d7abae3951ed6e975a99`|
|I|固定契約 [`scripts/seed_loop/live_worker_contract.py L19`](https://github.com/fujihara-masaki/shogi-learning-202606/blob/16233a6f08e0ce60b7943efdf08b5ba977334dd6/scripts/seed_loop/live_worker_contract.py#L19)|`0f25c7c5c9522b2f57ca6cf0788020116c3c8cdc0785662c24676b2b3f99a165`|
|I|thread_params / turn_params [`scripts/seed_loop/live_turn.py L207`](https://github.com/fujihara-masaki/shogi-learning-202606/blob/16233a6f08e0ce60b7943efdf08b5ba977334dd6/scripts/seed_loop/live_turn.py#L207)|`1934f69ea35a0e2bb00ebed3caa4e3de479f84643de7d7e448f0c01582614de3`|
|I|Ledger [`scripts/seed_loop/live_worker_state.py L16`](https://github.com/fujihara-masaki/shogi-learning-202606/blob/16233a6f08e0ce60b7943efdf08b5ba977334dd6/scripts/seed_loop/live_worker_state.py#L16)|`b555a1d66228287b115efeaef95d6c14bc22470d5ea16e73704558648882752a`|
|I|固定 stdio・所有終了 [`scripts/seed_loop/live_worker_supervisor.py L1`](https://github.com/fujihara-masaki/shogi-learning-202606/blob/16233a6f08e0ce60b7943efdf08b5ba977334dd6/scripts/seed_loop/live_worker_supervisor.py#L1)|`9cdb640dccb70f635548e5ce798c4950fa9b8689973ff4884a0a31db5e9b9a0c`|
|I|Runtime・usage [`scripts/seed_loop/live_usage.py L153`](https://github.com/fujihara-masaki/shogi-learning-202606/blob/16233a6f08e0ce60b7943efdf08b5ba977334dd6/scripts/seed_loop/live_usage.py#L153)|`c5a60885a5ceb4df5d9d2a8956f71e040f84c4739d96b0bb81410d69b6f0ec5e`|
|I|診断・監視契約 [`scripts/seed_loop/live_contract.py L1`](https://github.com/fujihara-masaki/shogi-learning-202606/blob/16233a6f08e0ce60b7943efdf08b5ba977334dd6/scripts/seed_loop/live_contract.py#L1)|`172922282170153a0d739db13fffbc9a78d599eed891f30af43c0ecf2f2ed0b3`|
