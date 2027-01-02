# ドキュメント索引

READMEは起動までの入口に絞り、詳細を次の文書に分けています。

## 利用・運用ガイド

- [利用ガイド](user-guide.md) — 画面、操作、判定の意味、既知の制限
- [データ管理ガイド](data-management.md) — データの取り込み・検証、サンプル抽出、DBのバックアップと差し替え

## 開発ガイド

- [PR の照会・一括承認・撤回と独立コピー・依存の準備・共通4工程](pr-acceptance.md) — AT2c の初期設定、承認版の準備と4工程の実行・結果保存、Windows 11 の受入手順
- [開発ガイド](development.md) — 技術構成、環境変数、テスト、E2E、API、DBの概要
- [現行UX/UIの画面構成と学習の流れ](ux-ui-current-state.md) — 画面遷移・操作時の状態変化と、共通部品・実装・回帰テストの対応

## 仕様・監査資料

- [Wikipedia定跡 provenance / coverage 監査契約](opening-wikipedia-provenance-contract.md)
- [`opening-wikipedia-provenance-audit.json`](opening-wikipedia-provenance-audit.json) と [schema](opening-wikipedia-provenance-audit.schema.json) — 旧D0監査データ

## 実装計画・設計記録

以下は検討時点の現状、計画、完了済み項目を含む履歴資料です。現在の機能や操作の根拠にはREADMEと上記ガイド、最終的には実装・テストを使用してください。

- [PR受入試験自動化計画](pr-acceptance-automation-plan.md) — Windows 11 での対象版・承認の照合、共通試験、実画面確認と結果保存の開発計画
- [定跡分岐学習・Wikipedia import計画](opening-branch-learning-wikipedia-import-plan.md)
- [高度な定跡分岐可視化 follow-up計画](opening-visual-branch-tree-followup-plan.md)
- [次の一手 UX/UI改善設計](next-move-improvement-plan.md)
- [メニュー整理実装計画](menu-cleanup-implementation-plan.md)
- [将棋盤・駒画像テーマ実装計画](shogi-appearance-implementation-plan.md)

計画書、監査資料、テストfixtureのファイル名は、履歴と既存参照を保つため変更していません。
