# UGK!

UGK!（ウゴケ）は、NES / NMOS 6502 に特化した独立言語処理系の PoC です。名前は ACTION! へのオマージュとして「動け！」→ UGOKE! → UGK! としたものです。

高度な最適化を必要とせず実用的な NES ゲームを開発できる、小さなコンパイラを目指します。コンパイラは 6502 アセンブリによる単一実装、PC ホストは Rust / mos6502 とし、Rust 製の参照処理系は設けません。VTLXX の言語互換・後継化、他 CPU 対応、自己ホストは初期目標ではありません。

## 開発状況

UG02では独立した Cargo workspace、NMOS 6502 実行ホスト、ソース結合と完成PRGの検証・公開を実装しています。CLI は起動しますが、製品コンパイラはまだ存在しません。開発段階・対象範囲・進捗は Tracker を確認してください。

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
### ソースから単一ファイルを公開するまで

`ugk6502 compile SOURCE --format prg -o OUT [--max-cycles N]`。入力と出力の検査はコンパイラ起動前に行います。format は明示し、cycle 上限は省略するか正の整数を指定してください。現段階で NES/CHR option は受理しません。

- ファイル先頭の空行・行頭コメントの間で `#@import "relative/path.ugk"` を使用できます。区切りは半角空白またはタブ。依存先を記載順に先行し、同一 canonical path は一回、循環はエラーです。各通常ファイルを一回読み、ヘッダー以外を字句解析しません。各ファイル冒頭の BOM を拒否。import 行の LF / CRLF を残し、ファイル間に必要な LF のみ補います（末尾の単独 CR を合成 LF で合法な CRLF に変えてしまう場合だけ、結合エラー）。
- 結合結果は最大65,535 byte。それ以降は入力を開き直しません。コンパイラ診断は分類と flat byte offset から元ファイルの1始まりの行・byte列を示します。合成 LF は前ファイルの EOF、全体 EOF は root の EOF に対応します。読み進めた位置ではなく、コンパイラが返した原因位置を使います。
- 明示成功・既定の全通知byte・全ソース消費に続いて、32 KiB の長さ、user終端・entry/NMI範囲、未使用user域のゼロ、3本のvectorとentry/NMI呼出しoperandを組立metadataと照合します。hostは生成内容を修正しません。この検査は言語の意味や全生成命令の証明ではありません。
- Linuxで、検証済みの単一PRGのみ同じディレクトリの排他的tempに全量を書き、closeの成功を確認してから rename で出力先を一括置換します。入力自身・入力のsymlink/hardlink別名は拒否。置換失敗時の先行削除や直接上書きはしません。電源断に対する永続化、他プロセスとの競合、複数成果物の同時置換やコンパイラ状態のrollbackは対象外です。Windowsネイティブは未検証で、安全公開に未対応のOSでは明示エラーです。

Linuxでの実CLI確認（上の `crates/ugk` から）:

```sh
d=$(mktemp -d)
printf 'const V=1;' > "$d/dep.ugk"
printf '#@import "dep.ugk"\r\nbyte @;\r\n' > "$d/root.ugk"
cargo run --locked --bin ugk6502 -- compile "$d/root.ugk" --format prg -o "$d/game.prg"
# この段階では host error: compiler not implemented / 非0終了
test ! -e "$d/game.prg"
```

言語コンパイラと製品runtimeは未実装です。現在の検証ではテスト専用の guest と独立した数値fixtureで成功・異常の経路を識別します。実CLIはfixtureを選択できず、有効な入力でも完成物を作りません。同一runtime組立由来のlabelとの製品結合・最初の実PRGは #1270、NES包装はUG04で扱います。製品compilerのstack予算や実機動作は未検証です。

## 読み始める場所

- [共通 AGENTS.md](../../AGENTS.md) と [UGK! 固有 AGENTS.md](AGENTS.md)
- [全体 Tracker #1069](https://github.com/kkismd/vtlxx/issues/1069)
- [開発構成 ADR #1074](https://github.com/kkismd/vtlxx/issues/1074)
- [初期設計 Tracker #1071](https://github.com/kkismd/vtlxx/issues/1071)

個別の設計判断は採用済み ADR を正本とします。現行の実装事実はコードとテストを正本とします。
