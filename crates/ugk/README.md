# UGK!

UGK!（ウゴケ）は、NES / NMOS 6502 に特化した独立言語処理系の PoC です。名前は ACTION! へのオマージュとして「動け！」→ UGOKE! → UGK! としたものです。

高度な最適化を必要とせず実用的な NES ゲームを開発できる、小さなコンパイラを目指します。コンパイラは 6502 アセンブリによる単一実装、PC ホストは Rust / mos6502 とし、Rust 製の参照処理系は設けません。VTLXX の言語互換・後継化、他 CPU 対応、自己ホストは初期目標ではありません。

## 開発状況

UG02の最初の実装は、独立した Cargo workspace と NMOS 6502 コンパイラ用ホストです。CLI は起動しますが、製品コンパイラはまだ存在しません。開発段階・対象範囲・進捗は Tracker を確認してください。

| 項目 | 計画 |
| --- | --- |
| 開発先 | `crates/ugk/` |
| Cargo package | `ugk` |
| CLI | `ugk6502` |
| ソース拡張子 | `.ugk` |



## ホストを検証する

Rust stable（edition 2024）、mos6502 **0.10.1**（UGK! 専用 lockfile）、cc65 V2.19 の ca65 と ld65 を使用します。Linux での確認手順（リポジトリの root から、Git、C コンパイラ、make が必要）:

```sh
tools=$(mktemp -d)
git -C "$tools" init -q
git -C "$tools" fetch --depth=1 https://github.com/cc65/cc65.git 555282497c3ecf8b313d87d5973093af19c35bd5
git -C "$tools" checkout --detach FETCH_HEAD
make -C "$tools" -j2 ca65 ld65
export PATH="$tools/bin:$PATH"
ca65 --version
ld65 --version
cd crates/ugk
cargo fmt --all -- --check
cargo build --workspace --locked
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
```

fixture の image・link map・ラベルを直接確認するには、同じディレクトリで:

```sh
out=$(mktemp -d)
ca65 --cpu 6502 tests/asm/stop.s -o "$out/stop.o"
ld65 -C asm/compiler.cfg "$out/stop.o" -o "$out/stop.bin" -m "$out/stop.map" -Ln "$out/stop.lbl"
cat "$out/stop.map" "$out/stop.lbl"
```

`stop.s` はテスト専用で、コンパイラでも runtime でもありません。CODE は13 B（$4000..$400C、上限16 KiB）。先頭で SEI / CLD / LDX #$FF / TXS を実行し、terminal 0A の STA が終わった時点で停止します（14 cycles、PC=$400A、SP=$FF）。末尾の PRG への書込みは実行されません。これはテスト用の値で、製品のコード量・stack 使用量ではありません。

### ホストの責務と未実装部分

- 各実行で新しい 64 KiB を用意し、ZP $0000..$00FF、物理stack $0100..$01FF、作業RAM $0200..$3EFF、mailbox $3F00..$3FFF、読取専用コンパイラ $4000..$7FFF、仮PRG $8000..$FFFF に分離します。link の CODE load/run・サイズおよび entry と image 長を照合してロードし、PC を $4000 に直接設定します。reset vector は使わず、IRQ/NMI は発生させません。仮PRG は32 KiB 全ゼロから始まり、ここで実行しません。
- [#1265](https://github.com/kkismd/vtlxx/issues/1265) の12 Bだけが有効です。長さはLE、入力portの読取りごとに1 byteを消費します。出力の書込み済みbyteは値と別に記録します。範囲外・方向違反・過剰読取り・輸送異常は最初の異常を保持し、以降の副作用を抑え、同じ命令の終了時に破棄します。mos6502のBusは全ハードウェアdummy cycleを報告するとは限らず、正規のASM adapterは絶対番地LDA/STAを使い、portでのRMW/indexedアクセスには依存しません。
- terminal 書込み命令の完了（上限と同値も可）で停止します。明示上限を超えたら terminal より timeout 優先です。未指定では固定上限なし。一般の無限ループ検出はしません。BRK、JAM、非公式opcode、実image外への実行は正常停止にしません。
- `cargo run --locked --bin ugk6502 -- compile example.ugk --format prg -o out.prg` は現段階では **非0終了** し、出力を作成・上書きしません。ホストが成功通知のfieldを受け取ることと、完成したPRGの検証・公開は別です。fixtureは CLI に接続していません。
- ソース結合・位置対応・完成物の一括置換、言語の解析・コード生成・runtime、NES包装は未実装です。実コンパイラの64 B物理stack予算、Windowsネイティブ・実機の動作は未検証です。

## 読み始める場所

- [共通 AGENTS.md](../../AGENTS.md) と [UGK! 固有 AGENTS.md](AGENTS.md)
- [全体 Tracker #1069](https://github.com/kkismd/vtlxx/issues/1069)
- [開発構成 ADR #1074](https://github.com/kkismd/vtlxx/issues/1074)
- [初期設計 Tracker #1071](https://github.com/kkismd/vtlxx/issues/1071)

個別の設計判断は採用済み ADR を正本とします。現行の実装事実はコードとテストを正本とします。
