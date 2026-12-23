# VTLXX repository

小型コンピュータ向けの言語処理系を設計・開発・検証するリポジトリです。

## VTLXX

VTLXX は、Classic VTL の簡潔なプログラミングモデルを発展させた、小型コンピュータ向けの実験的なプログラミング言語およびコンパイラです。

Rust の参照実装と actual NMOS 6502 向けネイティブコンパイラがあり、共通の言語意味論、単純な構造、限られた資源での実行可能性を重視します。M01 の独立したブートストラップ計画は廃番とし、自己ホストを現行の必須目標にはしていません。歴史的な M01 の issue・ADR・実装・PR は保存します。

## UGK!

UGK!（ウゴケ）は、NES / NMOS 6502 に特化した独立言語処理系の PoC です。VTLXX の互換方言や後継処理系としての採用を前提としません。開発の目的・現状・予定は [UGK! README](crates/ugk/README.md) と [全体 Tracker #1069](https://github.com/kkismd/vtlxx/issues/1069) を参照してください。

## 読み始める場所

- repository で設計・実装・テスト・レビューを行うときの共通ルールは [`AGENTS.md`](AGENTS.md) を確認してください。
- 処理系固有の開発規則は [VTLXX AGENTS.md](crates/vtlxx/AGENTS.md) と [UGK! AGENTS.md](crates/ugk/AGENTS.md) を対象に応じて確認してください。
- VTLXX の現行 source surface、実行方法、記述例、formatting rule は [実用 README](crates/vtlxx/README.md) を参照してください。
- **現在の実装名**: Rust package は `vtlxx`、path は `crates/vtlxx/`、Rust CLI は `vtlxx`、6502 CLI は `vtlxx6502` です。実行コマンドは実用 README に従ってください。
- 現在の開発段階、対象範囲、進捗は対応する GitHub Tracker / マイルストーン issue を確認してください。VTLXX の名称・開発方針は [ADR #540](https://github.com/kkismd/vtlxx/issues/540) を正本とします。
- VTLXX の重要な個別言語設計は従来ECVTLの現在有効な採用済みADR、現在の実装事実はコードとテストを正本とします。

README は入口と実用上の案内です。Tracker、ADR、コード、テストと食い違う場合は README を確定仕様として扱わず、対象に適用される `AGENTS.md` の確認順序に従って現在状態を確認してください。

## 開発環境

以下は現在の VTLXX 開発環境の案内です。UGK! の独立 workspace・CI・hook の接続は後続の設計・実装で整備します。

`sh scripts/install-git-hooks.sh` を各 clone で一度実行すると、push 対象のコミットに対して Clippy が自動実行されます。失敗した場合、push は中止されます。Rust と Clippy が必要です。既存の `core.hooksPath` がある場合、スクリプトは上書きせず手動統合を求めます。フックはローカルの補助であり、GitHub Actions でも引き続き検証します。

既定の hooks ディレクトリに実行可能なフックがある場合も、無効化を避けるため登録を中止します。Clippy は毎回一時ディレクトリで実行され、既存の `target` は再利用しません。ローカル登録を解除するには `git config --local --unset core.hooksPath` を実行します。グローバル設定がある場合は解除後にその設定が適用されます。
