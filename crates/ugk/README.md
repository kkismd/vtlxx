# UGK!

UGK!（ウゴケ）は、NES / NMOS 6502 に特化した独立言語処理系の PoC です。名前は ACTION! へのオマージュとして「動け！」→ UGOKE! → UGK! としたものです。

高度な最適化を必要とせず実用的な NES ゲームを開発できる、小さなコンパイラを目指します。コンパイラは 6502 アセンブリによる単一実装、PC ホストは Rust / mos6502 とし、Rust 製の参照処理系は設けません。VTLXX の言語互換・後継化、他 CPU 対応、自己ホストは初期目標ではありません。

## 開発状況

現在は基本設計段階です。実行可能なコンパイラや CLI はまだありません。開発段階・対象範囲・進捗は Tracker を確認してください。

| 項目 | 計画 |
| --- | --- |
| 開発先 | `crates/ugk/` |
| Cargo package | `ugk` |
| CLI | `ugk6502` |
| ソース拡張子 | `.ugk` |

これらは採用済みの名称・構成方針であり、動作する実装の存在を示すものではありません。

## 読み始める場所

- [共通 AGENTS.md](../../AGENTS.md) と [UGK! 固有 AGENTS.md](AGENTS.md)
- [全体 Tracker #1069](https://github.com/kkismd/vtlxx/issues/1069)
- [開発構成 ADR #1074](https://github.com/kkismd/vtlxx/issues/1074)
- [初期設計 Tracker #1071](https://github.com/kkismd/vtlxx/issues/1071)

個別の設計判断は採用済み ADR を正本とします。現行の実装事実はコードとテストを正本とします。
