# UGK!

UGK!（ウゴケ）は、NES / NMOS 6502 に特化した独立言語処理系の PoC です。名前は ACTION! へのオマージュとして「動け！」→ UGOKE! → UGK! としたものです。

高度な最適化を必要とせず実用的な NES ゲームを開発できる、小さなコンパイラを目指します。コンパイラは 6502 アセンブリによる単一実装、PC ホストは Rust / mos6502 とし、Rust 製の参照処理系は設けません。VTLXX の言語互換・後継化、他 CPU 対応、自己ホストは初期目標ではありません。

## 開発状況

UG02では独立した Cargo workspace、NMOS 6502 実行ホスト、ソース結合、完成PRGの検証・公開、6502の逐次lexerと共有作業表を実装しています。実製品CLIから6502で最小の通常手続きとentryをコンパイルし、完成した32 KiBのraw PRGを生成できます。開発段階・対象範囲・進捗は Tracker を確認してください。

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

### ホストの責務

- 各実行で新しい 64 KiB を用意し、ZP $0000..$00FF、物理stack $0100..$01FF、作業RAM $0200..$3EFF、mailbox $3F00..$3FFF、読取専用コンパイラ $4000..$7FFF、仮PRG $8000..$FFFF に分離します。製品linkの CODE/RESET/RUNTIME の連続load・各run/size・entry・patch位置を実imageと照合してロードし、PC を $4000 に直接設定します。reset vector は使わず、IRQ/NMI は発生させません。仮PRG は32 KiB 全ゼロから始まり、ここで実行しません。
- [#1265](https://github.com/kkismd/vtlxx/issues/1265) の12 Bだけが有効です。長さはLE、入力portの読取りごとに1 byteを消費します。出力の書込み済みbyteは値と別に記録します。範囲外・方向違反・過剰読取り・輸送異常は最初の異常を保持し、以降の副作用を抑え、同じ命令の終了時に破棄します。mos6502のBusは全ハードウェアdummy cycleを報告するとは限らず、正規のASM adapterは絶対番地LDA/STAを使い、portでのRMW/indexedアクセスには依存しません。
- terminal 書込み命令の完了（上限と同値も可）で停止します。明示上限を超えたら terminal より timeout 優先です。未指定では固定上限なし。一般の無限ループ検出はしません。BRK、JAM、非公式opcode、実image外への実行は正常停止にしません。
### ソースから単一ファイルを公開するまで

`ugk6502 compile SOURCE --format prg -o OUT [--max-cycles N]`。入力と出力の検査はコンパイラ起動前に行います。format は明示し、cycle 上限は省略するか正の整数を指定してください。現段階で NES/CHR option は受理しません。

- ファイル先頭の空行・行頭コメントの間で `#@import "relative/path.ugk"` を使用できます。区切りは半角空白またはタブ。依存先を記載順に先行し、同一 canonical path は一回、循環はエラーです。各通常ファイルを一回読み、ヘッダー以外を字句解析しません。各ファイル冒頭の BOM を拒否。import 行の LF / CRLF を残し、ファイル間に必要な LF のみ補います（末尾の単独 CR を合成 LF で合法な CRLF に変えてしまう場合だけ、結合エラー）。
- 結合結果は最大65,535 byte。それ以降は入力を開き直しません。コンパイラ診断は分類と flat byte offset から元ファイルの1始まりの行・byte列を示します。合成 LF は前ファイルの EOF、全体 EOF は root の EOF に対応します。読み進めた位置ではなく、コンパイラが返した原因位置を使います。
- 明示成功・既定の全通知byte・全ソース消費に続いて、32 KiB の長さ、user終端・entry/NMI範囲、未使用user域のゼロ、3本のvectorとentry/NMI呼出しoperandを組立metadataと照合します。hostは生成内容を修正しません。この検査は言語の意味や全生成命令の証明ではありません。
- Linuxで、検証済みの単一PRGのみ同じディレクトリの排他的tempに全量を書き、closeの成功を確認してから rename で出力先を一括置換します。入力自身・入力のsymlink/hardlink別名は拒否。置換失敗時の先行削除や直接上書きはしません。電源断に対する永続化、他プロセスとの競合、複数成果物の同時置換やコンパイラ状態のrollbackは対象外です。Windowsネイティブは未検証で、安全公開に未対応のOSでは明示エラーです。

### 実製品で最小手続きをコンパイルする（#1270）

Linuxで上記ビルド後、`crates/ugk` から:

```sh
d=$(mktemp -d)
printf 'proc main() { return; } entry main;' > "$d/main.ugk"
cargo run --locked --bin ugk6502 -- compile "$d/main.ugk" --format prg -o "$d/game.prg"
wc -c "$d/game.prg"                         # 32768
od -An -tx1 -j 512 -N 4 "$d/game.prg"       # 60 60 00 00
```

通常の `proc 名前() { … }` を定義順に生成します。本文は空または0個以上の `return;` のみ。各returnはRTS、通常末尾にもRTSを置きます。末尾の到達不能部分も解析し、不正な文を読み飛ばしません。公開済みの通常手続きひとつを `entry 名前;` で指定します。entry以後の定義も全入力を検査します。名前重複・予約名・前方参照・entry欠落/重複を拒否します。引数/clobber、宣言・演算・call、NMI entry等は未対応です。ホストはコンパイラの診断時にPRGを公開しません。

- build.rs が `asm/compiler.s`（parser/名前表/命令出力および `runtime.s`）を組立て、同一ld65 linkでcompiler image、label、mapを作ります。バイナリにはこのimageとlabelを組で埋め込み、実行時にアセンブラを起動しません。fixtureへの切替CLIはありません。
- templateは実際のNES番地でリンクし、格納はcompiler image内です。6502 compilerが二つのtemplateをcopyし、登録したentryのJSR operand、NMI bodyの安全RTS stub、RESET/NMI/IRQの3 vectorを解決し、完備した成功metadataを通知します。hostの言語fixupはありません。NMI指定なしはRTI stub、IRQ/BRKは停止先です。
- RESETページはPPUを早期disableし、SP・APU・予約ZPを初期化して2回のVBlank観測後にPPU設定を再確立、別ページへJMPします。通常startupはentryをJSR、return後はbusyを立てて表示/APUを停止し固定loopへ。NMI wrapperのbusy/RESET-page抑止、正常完了通知とfresh waitを含みますが、この最小言語からはNMI bodyやwaitは使えません。ゲームRAM/VRAM/OAMの一括初期化や自動描画開始はありません。
- cc65指定版の実リンク: compiler CODE 1,570 B + RESET 52 B + runtime 89 B = 1,711 / 16,384 B。target RESETは `$8000..$8033`、runtimeは `$8100..$8158`（各予算256 B、残りzero）。user codeは `$8200..$FFF9` 最大32,250 B。上の例の排他終端は `$8202`。compiler ZP 43 B、名前/制御共有の残量15,552 B不変。target ZPはbusy/frame_readyの2 B、予約通常RAMは0 B。
- compiler stackの最長経路は top → expect_name → token → is_word → is_letter（または数値のdigit_value → is_digit）の4 JSR = 8 B。begin_global → reserve_name → require_spaceはtopから3 JSR、emit/lookupはこれ以下。反復はJMP/分岐で、入力長や定義数で深くなりません。別CPUで最小source・複数proc・不正source・return 400個を実行して最小SP=$F7（設計予算64 B）。生成targetのstackとは別です。通常entryはstartupのJSRのみ2 B、NMIなし。この段階で実機・CPU単独RESETの全位相・PPUタイミング・Windows公開は検証していません。NES header/CHR包装はUG04です。

同一linkのmapとlabelを再現するには:

```sh
out=$(mktemp -d)
ca65 -I asm asm/compiler.s -o "$out/compiler.o"
ld65 -C asm/product.cfg "$out/compiler.o" -o "$out/compiler.bin" -Ln "$out/compiler.lbl" -m "$out/compiler.map"
cat "$out/compiler.lbl" "$out/compiler.map"
```

### 6502 字句・名前表の実装（#1269）

`asm/adapter.s` が残量（固定長と供給位置）を確認した場合だけ絶対番地 LDA で1 byte読む。2 byte の局所先読み、次の未消費位置、token 開始位置は別。EOF は長さ自身（最大65535）。言語/資源エラーは開始位置の両byteを通知して停止する。コメント中の不正な単独CR/NUL、文字列内の不正byte/閉じ引用符のないEOFは、そのbyte/EOF自身を指す。輸送異常は字句エラーではない。

`asm/lexer.s` の `token` は単字記号ならASCII、名前/正確な16bit整数/予約語/複合演算子なら専用の種別を返す（`front.inc` および `keyword_entry`）。`"` は開始だけを表し、後続の宣言parserが `string_byte` を閉じ引用符まで呼ぶ。文字列の長さ制限はここで宣言成功として検査しない。演算子は途中の空白を飛ばさない。例: `<+>` は1 token、`<+ >` は3 token、`<<=` は2 tokenであり代入演算の追加ではない。名前は全綴りを保持し、63 byteまで。sourceやtoken列を全部保持する経路はない。

`asm/work.s`: 名前は低位から「長さ1、種別1、値2、綴りn」の4+n B、構造記録は高位から「種別1、値2」の3 B。値は呼出側が与える。各予約前に16bitの残りを引き算で確かめる。公開済みglobal、予約中globalの後ろの完成localだけを探索し、localが優先。local名解放は名前表のカーソル変更でありターゲットRAM allocatorは呼ばない。重複・予約名・宣言検査は宣言parserの責務。構造記録はアドレス等を保持するだけでpatchを発行しない。容量超過05、長すぎる名前0B、不正字句02、内部不変条件異常0Aは別。異常後の表のrollback・実行再開はない。

| 字句・名前表部分の実配置（製品全体は上記） | 用途 |
|---|---|
| ZP `$00..$26`（39 B） | 入力・整数・名前ポインタ等。所要分だけ初期化 |
| work `$0200..$023E`、`$023F` | 現在名63 B、スコープ状態1 B |
| work `$0240..$3EFF`（15,552 B） | 名前/制御の共有残量。制御だけなら5,184記録。固定の言語件数上限ではない |
| image（上限16,384 B） | adapter 115 B、字句処理＋予約語/演算子表715 B、名前・制御385 B、計1,215 B。テストドライバを含む実リンクはmode 0/1/2で1,390/1,329/1,478 B |

`SEI; CLD; LDX #$FF; TXS` 後、IRQ/NMIなし。下表は最上位からの最初のJSRも含む最大同時使用量。JMPによる末尾呼出し、ループ、分岐は加算せず、全経路でPHA/PHPは0。

| 呼出し経路（同じ深さの経路はまとめる） | HW stack |
|---|---:|
| driver → source_init/work_init、finish_local/global、pop_control | 2 B |
| driver → token → peek/drop/mark/文字判定、string_byte → peek/drop、lookup → search、push_control → require_space | 4 B |
| driver → token → is_word → is_letter、token → digit_value → is_digit、begin_global/local → reserve_name → require_space | 6 B |

`token` から識別子/数値/演算子/コメントへは分岐かJMP。`bad_here` から mark を呼んでも上界内。エラー通知で積み戻す必要はない。二色のstack塗りつぶしから、短い入力と大量token/5,000制御記録の最深使用6 B（最低SP=$F9）を実CPUモデルで確認。64 Bのcompiler内部設計予算、256 Bの物理stackとも別に照合した値で、生成ゲームのstack上限ではない。#1270以降の呼出し追加時には再評価する。

上記のtoolchainで `crates/ugk` から再現:

```sh
cargo test --locked --test host_asm front::
out=$(mktemp -d)
ca65 --cpu 6502 -I asm -D mode=2 -D paint=0 tests/asm/front.s -o "$out/f.o"
ld65 -C asm/compiler.cfg "$out/f.o" -o "$out/f.bin" -m "$out/f.map" -Ln "$out/f.lbl"
cat "$out/f.map"
```

これらのテストは本物のASMモジュールを呼ぶ専用driver。観測データは仮PRGにだけ残し、テスト終端は独自マーカーと0Aで識別する（製品成功01ではない）。製品CLIの生成・異常非公開・独立CPU実行は別の製品テストで確認します。

## 読み始める場所

- [共通 AGENTS.md](../../AGENTS.md) と [UGK! 固有 AGENTS.md](AGENTS.md)
- [全体 Tracker #1069](https://github.com/kkismd/vtlxx/issues/1069)
- [開発構成 ADR #1074](https://github.com/kkismd/vtlxx/issues/1074)
- [初期設計 Tracker #1071](https://github.com/kkismd/vtlxx/issues/1071)

個別の設計判断は採用済み ADR を正本とします。現行の実装事実はコードとテストを正本とします。
