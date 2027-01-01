# UGK!

UGK!（ウゴケ）は、NES / NMOS 6502 に特化した独立言語処理系の PoC です。名前は ACTION! へのオマージュとして「動け！」→ UGOKE! → UGK! としたものです。

高度な最適化を必要とせず実用的な NES ゲームを開発できる、小さなコンパイラを目指します。コンパイラは 6502 アセンブリによる単一実装、PC ホストは Rust / mos6502 とし、Rust 製の参照処理系は設けません。VTLXX の言語互換・後継化、他 CPU 対応、自己ホストは初期目標ではありません。

**UGK! でプログラムを書く方へ：** [ハンドブック](handbook/README.md)は、環境の準備・最初のプログラムから、[推奨コードスタイル](handbook/language.md#style)・[言語リファレンス](handbook/language.md)、[NESの入力・描画の実践](handbook/nes.md)までを案内します。

## 開発状況

UG02では独立した Cargo workspace、NMOS 6502 実行ホスト、ソース結合、完成PRGの検証・公開、6502の逐次lexerと共有作業表を実装しています。実製品CLIから6502で通常手続き・entry・定数・通常RAM byteの転送・演算と構造制御をコンパイルし、完成した32 KiBのraw PRGを生成できます。UG03では通常手続きのABI、明示call・限定呼出し代入、entryのスタック上界、静的local・明示ZP・配列領域の割付け、byte配列とOAMの要素操作、PRG内の読取り専用byte列、wordの転送・演算と明示幅変換、方向付きのbyte MMIOを追加しました。[UG03の実行例と資源表](#ug03の横断実行例)で、これらを組み合わせた正式CLIの生成物を確認できます。開発段階・対象範囲・進捗は Tracker を確認してください。

| 項目 | 計画 |
| --- | --- |
| 開発先 | `crates/ugk/` |
| Cargo package | `ugk` |
| CLI | `ugk6502` |
| ソース拡張子 | `.ugk` |



## 単音BGM「Pocket Lantern」

[サンプルのソース](examples/nes-bgm.ugk) を次のようにビルドし、生成したROMをNTSCのNESエミュレータで開いてください。画面は黒いままで、操作は不要です。Pulse 1で約6.49秒の曲を繰り返します。このサンプルは迷路ゲームから独立しています。

```sh
# crates/ugk から
cargo build --release --locked
target/release/ugk6502 compile examples/nes-bgm.ugk --format nes -o /tmp/pocket-lantern.nes
```

`pitch` と `length` の同じ位置が1イベントです。音高は `period_lo`/`period_hi` の添字（255は休符）、長さは1～255フレーム。イベント数を変更するときは両表の要素数と `events` もそろえます。[譜面の確認・独立CPUテスト・Mesen録音手順](tests/bgm/README.md) を参照してください。

## 3声BGM「折返し回廊 / Switchback」

[Switchback](examples/switchback/switchback.ugk) は、旋律（Pulse 1）・低音（Triangle）・打楽器（Noise）で、4/4の8分刻みを基本にした16小節を繰り返します（1周1,536 NTSCフレーム）。残りのPulse 2で効果音を鳴らしても曲は途切れません。ゲームとPocket Lanternから独立した黒画面の自動再生サンプルです。

```sh
# crates/ugk から
cargo build --release --locked
target/release/ugk6502 compile examples/switchback/switchback.ugk --format nes -o /tmp/Switchback.nes
```

Aを押すと6フレームの効果音が1回鳴ります。Startで停止、RESETで先頭から再生します。[譜面の編集・CPU検査・録音手順](tests/switchback/README.md)を参照してください。

## UG04の小サンプル

[表示・入力のソース](examples/ug04.ugk)と[3枚のタイル](examples/ug04.chrtxt)を、正式CLIでカートリッジにします。以下は `crates/ugk` から実行します。

```sh
cargo build --release --locked
target/release/ugk6502 compile examples/ug04.ugk --format nes --chr-text examples/ug04.chrtxt -o ug04.nes
```

起動すると中央付近に非対称な背景タイル2枚とスプライト1個が見えます。最初の公開で背景の左右が入れ替わり、スプライトが右下へ移動します。その後も3更新ごとに同じ背景の並びと、入力に応じたスプライト位置を公開します。右を押していると公開位置は通常の x=120 から144へ変わります。入力は1P。Aは公開準備時にパルス波の短い単音を鳴らし、次の更新で止めます。Startで終了し、RESETで初期画面に戻ります。

- 通常処理が `wait_frame` で新しいNMIを待ち、背景用の2バイトとOAMのYを先に準備します。次のNMIは入力だけを取得し、表示は旧画面のままです。
- 通常処理がOAMのXを決め、最後に `ready = 1` を書きます。次のNMIだけが背景2バイトの転送、OAM DMA、スクロール復元を実行し、最後に `ready = 0` を返します。通常処理は公開中のデータを書き換えません。各バイトの同時更新を仮定しないための例です。

Linuxでの任意の実ROM試験（Mesen Agent v0.1.0、Python 3、PNG画素の読み出しにFFmpegを使用）。`out` はまだ存在しないディレクトリを指定してください。

```sh
python3 tests/probe_ug04.py target/release/ugk6502 /path/to/mesen-agent out
```

試験は同じソースのraw PRGとROM内のPRGを全域照合し、別に用意したCHR期待値を確認します。初期・準備途中・公開後の画素、パッド4経路、停止・エミュレータRESET、意図的な誤実装3件を検証します。初期画面と保持画面のPNGは一致し、公開時にはじめて画面が変わります。音はAPUレジスタ列の確認であり聴感評価ではありません。実機RESET、任意の割込み位相、ゲーム全体の性能はこの例の対象外です。

### UG04横断検証と実機での確認

再現基準は [#1338 統合時のソース](https://github.com/kkismd/vtlxx/tree/31393deacbf31e45ee7006c03f4d632ce1d43f27/crates/ugk)。生成物は NES 2.0 / NROM-256、40,976 B。上の手順で生成した `ug04.nes` の SHA-256 は `2b867c2a5a9837c47873d3f4bce4ec1e4f30401da9c564f846c61bb1894ba232` です。ヘッダ16 B、同じソースから別途生成したraw PRG 32,768 B、独立に定めたCHR 8,192 Bを全域照合しました。

| 確認方法 | 確認できたこと | この結果からは言えないこと |
|---|---|---|
| 独立NMOS CPU・命令境界注入（`probe_nmi.py`, `probe_reset.py`） | NMI登録あり／なし、古い通知と新しい通知の区別、合成call深さ121成功／122拒否。PPU/APU状態を保持したCPU単独RESETモデルは通常・wait・NMI・停止の4状態、起動prefix 196条件、PCHの全256 SP、11個のRESET負対照を検証。 | 外部edgeは試験で供給する。実際のボタン配線、PPUの画素、任意の割込み位相の保証ではない。 |
| 正式ROM・Mesen（`probe_ug04.py`） | cold boot、準備中の旧画面と公開後の新画面、1P入力4経路、Start停止→同じROMのエミュレータRESET→再停止。8経路・44 RTI、全画面7枚を各61,440画素で照合。readyの早期公開、未公開DMA、padの7回読取りの3負対照を識別。 | この環境のRESETは `emu.reset()`。実機CPU単独RESETの代用にはしない。音はAPUレジスタの確認で、実際の音を聴いた結果ではない。 |
| Famicom／NES本体 | 下記の実機試験に渡す同一ROMと参照画面を生成できる。 | **両機種の実機結果は未確認。** [#1339](https://github.com/kkismd/vtlxx/issues/1339) のソフトウェア検証完了に際し、利用者の明示判断で実機試験を後工程 [#1353](https://github.com/kkismd/vtlxx/issues/1353) に持ち越した。採用要件 [#1234](https://github.com/kkismd/vtlxx/issues/1234) は維持する。 |

**コンパイル時**（Linux、Rust 1.101.0、cc65 `5552824`、py65 1.2.0）。製品イメージは6,065 / 16,384 B（compiler code 5,924 B＋ターゲット用52＋89 B）、内部ZP 119 / 256 B。共有work 15,552 Bは固定scratch 64 Bとは別です。基準版のUG04ソース（2,847 B）は終了01まで1,017,714 CPU cycles、現在の同じ例（2,679 B）は994,908 CPU cycles、最深stack 10 / 設計予算64 B（SP=$F5）でした。名前・制御記録の各予約時に両端の使用量と今回の要求を合計したピークは244 B。共有work内で書き込まれた異なる番地数も244ですが、一般にはこの2つは別の指標です。

**ターゲット側**（同一ROM、Mesen Agent v0.1.0 / core 2.1.1、NTSC）:

| 項目 | このサンプルの実配置・観測値 |
|---|---|
| PRG / CHR | RESET 52 B＋runtime 89 B＋両予約ページ内の空き371 B＋利用者558 B（palette表32 Bを含む）＋利用者領域の空き31,692 B＋ベクタ6 B。CHRは3タイル48 B、残りは空白。 |
| RAM / OAM / stack | 通常RAM 8 B、利用者ZP 0 B・runtime ZP 2 B、OAM影256 B。登録NMI込みのstack上界16 B（F=1、N=0）、実測12 B（SP=$F3）。 |
| フレーム更新 | wait復帰から次のwait入口まで75–154 CPU cycles。NMIベクタ先頭命令→RTI完了は、非公開時519、公開時1,088–1,089 cycles（DMAストール込み、割込み受付の前処理は除く）。 |
| 公開期限 | 転送は公開時のみ。NMI先頭から最後のPPU書込みまで1,041–1,042 cycles、そこからpre-render開始までの最小余裕1,221 CPU cycles。初期転送や任意のゲームの予算ではない。 |
| RESET | 古いVBlank flagを読み捨て、別々の2回のVBlankを待つ。独立CPUモデルの起動ページで抑止したNMIは受付からRTIまで57 cycles、busy抑止は26 cycles。**RESET全体の所要時間ではない**。 |

**再現**：`crates/ugk` で上記のツールに加えFFmpegを用意し、以下を実行します（生成先は新規）。UG02/UG03のraw PRG SHA-256は順に `2b575e0e886a84aea0a45e46949aabcfcb0032f624d256234a93e1f5e43b686e`、`0e315c37363d83104a2e9d72e1928e73d07254b970acf027359cbe72a80f8c89`。両ファイルはUG03完了時（`34b46ad6`）の正式CLIでも生成し、各32,768 Bが完全一致しました。CPUプローブはUG03通常経路と、PRG・RAM・共有work・HW stackの境界を含む回帰と組み合わせて確認します。

```sh
out=$(mktemp -d)
cargo fmt --all --check && cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked && cargo test --workspace --locked --release
cargo build --release --locked --target-dir "$out/target"
cli="$out/target/release/ugk6502"
ca65 -I asm asm/compiler.s -o "$out/compiler.o"
ld65 -C asm/product.cfg "$out/compiler.o" -o "$out/compiler.bin" -Ln "$out/compiler.lbl" -m "$out/compiler.map"
for probe in calls storage elements rom words widths mmio ug03 nmi; do
  python3 "tests/probe_$probe.py" "$out/compiler.bin" "$cli" || exit 1
done
python3 tests/probe_reset.py "$cli"
python3 tests/probe_ug04.py "$cli" /path/to/mesen-agent "$out/nes"
for ex in ug02 ug03; do "$cli" compile "examples/$ex.ugk" --format prg -o "$out/$ex.prg"; done
sha256sum "$out/ug02.prg" "$out/ug03.prg" "$out/nes/ug04.nes"
```

**実機での確認手順**

1. 同じSHA-256のROMをNROM-256 / CHR-ROM対応カートリッジ等で起動します。2枚の背景タイルとスプライトが出ることを確認。上記試験の `nes/{initial,held,published}/screen.png` が参照画面です。最初の数フレームは短く、肉眼で保持と公開の境目を判別する必要はありません。
2. 1Pの右を押してスプライトが右に寄り、離して通常位置に戻ることを確認。Aの短い単音、右＋A、無入力も試します。
3. 動作中（NMI有効）に**本体の物理RESET**を押し、再起動して入力・表示・音が再び動くことを確認します。タイミングを変えて数回繰り返します。
4. Startで停止し、Startを離すと自動再開しないことを確認。電源を切らずに本体RESETを押して同様に再確認します。停止画面の色は判定条件ではありません。
5. FamicomのCPU単独RESETとNESのRESETは別欄に、**機種・型番／地域、カートリッジ・実行手段とRESETの行先、入力・映像・音、動作中／停止中それぞれの回数と結果**を記録してください。電源再投入、メニューへの復帰・ROM再選択は代用しません。機材や配線が不明なら「未確認」とします。

Windowsネイティブ、任意の外部割込み／入力、全機種での互換性、ゲーム移植はここでの確認対象ではありません。

## CHRタイルの入力形式（ホスト部品）

PCホストに NES のタイル画像を 8,192 B の CHR-ROM データにする部品があります（[#1251](https://github.com/kkismd/vtlxx/issues/1251)）。正式CLIの `--format nes` で使用します。既成のバイナリはちょうど 8,192 B であれば変換せず読みます。テキスト入力（`.chrtxt`）は、たとえば次のように一つのタイルを指定します。

```text
# 2番目のパターンテーブルの先頭
tile $100
123.....
.......3
1......2
..3.....
....2...
...1....
......3.
........
```

これは次の HEX 表現と同じです。2つを同じファイルに書くと位置の重複になるので、どちらかを使います。

```text
hex 256
A0 01 80 20 00 10 02 00
60 01 01 20 08 00 02 00
```

各位置（十進または `$` 付き十六進、0..511）は順不同で1回だけ指定できます。指定しないタイルはすべてゼロです。`tile` は直後の8行に各8画素（`.123`、順にパレット内の画素index 0..3（実際の色やパレット選択とは別））、`hex` は直後の2行に各8個の2桁16進byteを書きます。位置×16 B から、上の行順に下位面8 B、上位面8 B を格納し、左端の画素が bit 7 です。区切りと行前後の空白はスペースかタブ。改行は LF/CRLF、末尾改行は任意です。空行と `#` で始まるコメント行（日本語UTF-8可）はレコードの間だけに書けます。書式エラーは物理行と原因を報告し、途中結果は返しません。UGK! source・生成PRG・ターゲットRAMは使用しません。下記のツール導入後、`crates/ugk` で `cargo test --locked --lib chr::tests` を実行して入力形式を検証できます。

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

`ugk6502 compile SOURCE --format prg|nes -o OUT [--max-cycles N]`。format は拡張子から推測しません。NES の場合だけ `--mirroring vertical|horizontal` と `--chr-bin PATH` または `--chr-text PATH` を指定できます。CHR を省略すると8 KiB のゼロ **CHR-ROM** です（CHR-RAMではありません）。mirroring の既定は vertical で、横に並んだ nametable を使います。horizontal は縦並びです。これは基板の配線を記述する値であり、基板を切り替えません。

```sh
ugk6502 compile examples/ug03.ugk --format nes -o game.nes
ugk6502 compile examples/ug03.ugk --format nes --chr-text tiles.chrtxt --mirroring horizontal -o game.nes
```

[#1256](https://github.com/kkismd/vtlxx/issues/1256) の NTSC NROM-256 は [NES 2.0](https://www.nesdev.org/wiki/NES_2.0) header `4E 45 53 1A 02 01 M 08 00 00 00 00 00 00 00 00`（M=01 vertical、00 horizontal）、検証済み PRG 32,768 B、CHR 8,192 B の順に合計40,976 Bです。mapper/submapperは0、trainer・battery・外部RAMなし。hostは入力・全import・CHRを検査し、出力がそれらと同一ファイルでないこととcompiler linkを確認してから6502を起動します。`--max-cycles` は6502コンパイルの上限で、指定するなら正の十進整数、省略時は固定上限なし。CHRの生成・包装はターゲットRAMや6502のコードを増やしません。

- ファイル先頭の空行・行頭コメントの間で `#@import "relative/path.ugk"` を使用できます。区切りは半角空白またはタブ。依存先を記載順に先行し、同一 canonical path は一回、循環はエラーです。各通常ファイルを一回読み、ヘッダー以外を字句解析しません。各ファイル冒頭の BOM を拒否。import 行の LF / CRLF を残し、ファイル間に必要な LF のみ補います（末尾の単独 CR を合成 LF で合法な CRLF に変えてしまう場合だけ、結合エラー）。
- 結合結果は最大65,535 byte。それ以降は入力を開き直しません。コンパイラ診断は分類と flat byte offset から元ファイルの1始まりの行・byte列を示します。合成 LF は前ファイルの EOF、全体 EOF は root の EOF に対応します。読み進めた位置ではなく、コンパイラが返した原因位置を使います。
- 明示成功・既定の全通知byte・全ソース消費に続いて、32 KiB の長さ、user終端・entry/NMI範囲、未使用user域のゼロ、3本のvectorとentry/NMI呼出しoperandを組立metadataと照合します。hostは生成内容を修正しません。この検査は言語の意味や全生成命令の証明ではありません。
- Linuxで、検証済みの単一成果物（PRGまたは完成NES ROM）だけを同じディレクトリの排他的tempに全量を書き、closeの成功を確認してから rename で出力先を一括置換します。入力自身・入力のsymlink/hardlink別名は拒否。置換失敗時の先行削除や直接上書きはしません。電源断に対する永続化、他プロセスとの競合、複数成果物の同時置換やコンパイラ状態のrollbackは対象外です。Windowsネイティブは未検証で、安全公開に未対応のOSでは明示エラーです。

### 実製品で手続きをコンパイルする

Linuxで上記ビルド後、`crates/ugk` から:

```sh
d=$(mktemp -d)
printf 'proc main() { return; } entry main;' > "$d/main.ugk"
cargo run --locked --bin ugk6502 -- compile "$d/main.ugk" --format prg -o "$d/game.prg"
wc -c "$d/game.prg"                         # 32768
od -An -tx1 -j 512 -N 4 "$d/game.prg"       # 60 60 00 00
```

通常の手続きを定義順に生成します。空の本文も合法です。各 `return;` と通常末尾にRTSを置きます。早期return後も残りの文を検査します。完成済みの通常手続きひとつを `entry 名前;` で指定します。entry以後もEOFまで検査します。名前重複・予約名・前方参照・entry欠落/重複を拒否し、診断時にPRGを公開しません。

#### 通常手続きのABIと明示call（#1309）

```text
byte result;
proc step(in X; out X) { X++; }
proc main(clobber X) {
  X = 17;
  using X { call step; }
  result = X;
}
entry main;
```

`call step;` は完成済みの先行手続きへ3 Bの絶対JSRを生成し、引数転送・暗黙の退避を行いません。この例はXとresultを18にし、A/Yを保持します。自己参照・前方参照・変数名の呼出しはできません。ABIの分類は `in X,Y; out Y; clobber A,X` の順で各1回以下（空の括弧も可）。I/OはX/Y、CはA/X/Y。入力の宣言順を保持し、同じ分類内の重複・OとCの重なりは不可。IはO/Cと重なって構いません。全経路の初期化は証明しません。entryに指定できるのはI/O空の通常手続きです。

呼出し地点では全出力を `using` に含め（使わない結果も同じ）、calleeがclobberするレジスタは保護しません。入力だけのレジスタに `using` は不要です。callee内にはcallerの保護を引き継ぎません。明示callの費用はJSR 6 + RTS 6 cycles、本体の仕事は別です。NMIなしの通常entryはstartupも含め最大同時128 JSR（256 B）まで。直列の呼出しは加算せず、未選択の深い手続きでは無関係なentryを拒否しません。選択entryの超過は診断09です。

#### 通常手続きの限定呼出し代入（#1311）

```text
byte n;
proc step(in Y; out Y) { Y++; }
proc main(clobber Y) {
  Y = 255;
  n = Y;
  using Y { n = step(n); }
}
entry main;
```

この例では `Y = n; call step; n = Y;` と同じ命令列を生成し、nとYは0、A/Xは保持されます。代入文と手続き本体で11 B・22 cycles（外側の呼出・復帰を除く）。引数は宣言順に0〜2個、0..255の整数・宣言済み整数定数・通常RAM/ZP byte scalar・X/Yに限ります。宛先は書込み可能な非添字の通常RAM/ZP byte scalar、結果はX/Yのどちらか1個です。呼出し前に全引数を準備し、復帰後に結果を1回だけ格納します。calleeによる共有RAMの変更は巻き戻しません。

入力と出力の全レジスタを `using` に含め、各準備・呼出し・格納には通常の変更許可が必要です。X/Y間の転送はAを変更するため、Aの暗黙変更が許されるときだけ使えます。前の転送で後の引数の入口値を変更し得るなら拒否します。例えば `in X,Y` へ `f(X,Y)` は可能ですが、`f(Y,X)` と `f(X,X)` は不可。恒等転送が命令にならなくても、この規則は変わりません。引数・宛先に添字や一般式は書けず、呼出しの連鎖や単独の `step(n);` も不可。準備順を自分で選ぶ場合は通常の転送と明示callを使います。

#### NMI手続きとフレーム待機（#1336）

```text
byte tick;
nmi proc update() { tick++; }
nmi entry vblank() { call update; }
proc step(clobber A) { call wait_frame; }
proc main(clobber A) { call step; }
entry main;
```

通常の `proc` と `nmi proc` は、それぞれ**同じ実行側で先に定義し終えた手続き**だけを呼べます。明示call・限定呼出し代入のどちらにも同じABI・保護規則が適用されます。`nmi entry` は0〜1個の名前付き定義で、入力・出力は空、clobberは宣言可。通常の `entry main;` とは登録順を問いません。NMI entry自体は呼べず、通常entryとしても指定できません。全手続きのlocalは名前が同じでも別々の静的領域で、自動初期化しません。globalやOAMの複数命令更新は原子的ではなく、公開順は利用者が管理します。

`call wait_frame;` は通常側専用で、入力・出力なし、clobberはAのみです。`using X,Y` の中でも使えますが、`using A` の中、式や代入の右辺では使えません。前回の通知をクリアし、次の正常なNMI本体が終了して通知を立てるまで現在の呼出し階層のまま待ちます。上の例はコンパイルできますが、実行を進めるには利用者がPPUのNMIを有効にする必要があります。NMI entryなしでもコンパイル可能ですが、その場合も復帰を保証しません。

通常entry自身とNMI entry自身の内部の最大同時JSR段数をそれぞれ `F` と `N` とします。waitへのJSRは1段です。NMI entryなしは `2 + 2F ≤ 256`、登録時は `14 + 2(F+N) ≤ 256` が必要です。14 Bの内訳はstartupのJSR 2 B、割込みとレジスタ退避6 B、NMI本体へのJSR 2 B、busy中の再入4 Bです。同時に生存しない順次callは加算しません。上限超過は診断09で、完成PRG・NES ROMは公開しません。NMI entry本体はRTSで戻り、wrapperが割込み前のA/X/Yを戻してRTIします。コンパイラ自身のstack予算とは別です。

正式CLIの出力を `tests/probe_nmi.py` で独立実行します。代表例（493 source B）ではcompilerが189,976 cycles・物理stack 10 B、生成したuserコードは47 Bです。通常側からのwaitは3 BのJSRで、12回の空poll・1回の正常NMIを含めてJSRから復帰まで229 cycles（時間は到着位相に依存）。別の試験では `F=60, N=61` の最深部でbusy再入を起こし、ちょうどstack全256 Bを使って両文脈が復帰するのを確認しました。全割込み位相、NES/Famicom実機、PPU描画、Windowsネイティブの実証ではありません。

#### RESET・NMIを命令境界で確かめる（#1337）

`tests/probe_reset.py` は正式CLIのNES ROMからPRGを取り出し、独立したNMOS 6502（py65 1.2.0）で実ベクタから実行します。NMI登録あり・なしを別々にコンパイルし、どちらも同じソースのraw PRGと一致することを確認します。

- 起動時はPPUSTATUSの古い値を読み捨てた後、別々に供給する2回のVBlankを待ちます。観測バスではcold時の初期PPU書込みは無効、CPU単独RESETでは古いPPU/APU状態を保持します。通常・wait・NMI本体・停止の4状態から再起動し、早期disable後にも受付済みと仮定したNMIを注入します。初期化するのは予約2 BとSPで、汚した通常RAM・ZP・OAMは利用者の明示初期化前には変わりません。
- RESET prefixでは14命令位置×旧SP 7値×旧busy 2値を試し、全256 SPについてstacked PCHの復元番地を別途算術照合します。正常NMIは下位加算と上位ADCの間（carry有・無）で通常文脈を復元。通知は本体RTSの後だけ発行し、busy中の再入、停止受付後は発行しません。wait直前・clear直後・空読みと分岐の間・連続待機を分け、単一の通知が複数回のwaitを通さないことも確認します。
- 570 Bの代表ソースはコンパイル220,810 cycles・最低SP=$F5、userコード86 B。コンパイラ6,065 B・ZP 119 B、target RESET 52 B・runtime 89 B、runtime予約ZP 2 Bのままです。独立CPU上でRESETページ抑止は57 cycles / 5 stack B、busy抑止は26 cycles / 4 B。代表NMIは本体・受付・RTI込み113 cycles（再入した場合は別に26）。waitはJSR＋clearまで11、空poll 6、成功poll＋RTS 11 cyclesです。
- probeには、早期／最終disable、古いflag・2度目の待機、PCH位置、busy、X復元、早すぎる／欠落した通知、waitのclear、停止受付を壊した11個の一時ROMを含みます。byte列の相違ではなく、同じ動作検査が意図した理由で失敗することを確かめます。

観測はCPUが実行した命令とデータアクセスの順序・値です。RESET受付後のCPU初期状態と外部edgeは試験側が与えます。RESETピンや割込み受付のサイクル単位の挙動、PPU全内部状態・描画、任意の割込み列、実VBlankの期限、Famicom実機RESETは検証していません。

#### 定数・通常RAM・レジスタ間の転送

```text
const K = 7;
byte result;
proc main(clobber A,X) {
  using A { A = K; result = A; }
  X = result;
  return;
}
entry main;
```

実行後は `result`（$0300）とXが7、Yは呼出し時の値です。上記compileコマンドでこのsourceを渡すと、user先頭は `A9 07 8D 00 03 AE 00 03 60 60`。通常RAMやレジスタを起動時にゼロ初期化する契約はありません。

- `const NAME = V;` のVは0..65535の整数literal（十進または `$` hex）か完成済みconst。RAMもPRGのデータ領域も確保しません。byte転送には0..255だけを受け入れ、幅超過は切り捨てず拒否します。
- global の `rom table = {0,$FF,MASK};` は0..255の整数または先に定義を完了したconstを、宣言順にPRGへ格納します（1..256要素、末尾カンマ不可）。たとえば `rom title = "MAZE WARS";` は同じ読取り専用byte配列のASCII表記です。1物理行の印字可能ASCII $20..$7E（二重引用符は除外）のみ。空白・`#`・`;`・`{}`・バックスラッシュはそのまま各1 byteで、escape・暗黙NUL・長さbyte・タイル変換はありません。
- ROMは手続きと同じuser PRG領域を宣言順に使用し、間に埋め草を入れません。RAMへのコピーや初期化は不要です。固定／X・Y動的添字で読め、動的な範囲保証は呼出側の責任です。下の転送・演算表のM/Iを**入力**として使う場合のみROM要素も含みます。ROMへの代入・増減、配列要素の限定呼出し代入の引数・宛先は使えません。
- globalまたはproc先頭の宣言部では `byte n;`、`word n;`、`byte n[N];`、`word n[N];` を使用できます。Nは整数またはその時点で解決できるconst（1..256）。通常RAMは$0300..$07FF、明示 `zp` prefixは$02..$FF。独立に宣言順で詰め、alignment、領域間の逃避、暗黙初期化はありません。word scalarは下位→上位、word配列は下位N B→上位N B（合計2N B）。`oam name;` はglobalで1個のみ、$0200のmutable byte[256]。OAMを宣言しなくてもこのページとstackページは予約されたままです。
- localはproc内でglobalより優先。各procのコンパイル終了で名前だけを破棄し、物理領域は再利用しません。呼出しが戻っても値は保持されます（初期値は不保証）。実行文の後や内側のblockに宣言は置けません。byte scalar・byte配列/OAMの要素および下記のRAM wordを操作できます。
- byte転送 `dst = src;` の入力と宛先は次表のみ。Rは明示入力reg、Wは明示宛先reg、Cは暗黙変更可能reg。WとC以外のA/X/Yは保持し、フラグは文間で保存しません。GはA/X/Y、Mは通常RAM/ZPのbyte scalarまたは固定添字のbyte要素、IはX/Yを添字とするbyte要素、Kはbyte幅の整数literal/constです。

| 入力 → 宛先 | R | W | C | 生成例 |
| --- | --- | --- | --- | --- |
| K/M → G | なし | 宛先 | なし | LDA/LDX/LDY 即値または絶対 |
| 同じG → G | 入力 | 宛先 | なし | 命令なし（検査は省略しない） |
| A ↔ X/Y | 入力 | 宛先 | なし | TAX / TAY / TXA / TYA |
| X ↔ Y | 入力 | 宛先 | A | TXA;TAY または TYA;TAX |
| G → M | 入力 | なし | なし | STA/STX/STY 絶対 |
| I → A | 添字 | A | なし | LDA indexed |
| I → 添字と異なるX/Y | 添字 | 宛先 | なし | LDX abs,Y / LDY abs,X（ZPならzp,Y / zp,X） |
| I → 添字と同じX/Y | 旧添字 | 宛先 | A | LDA indexed; TAX/TAY |
| A → I | A・添字 | なし | なし | STA indexed |
| X/Y → I | 入力・添字 | なし | A | TXA/TYA; STA indexed |
| K/M/I → M/I | 使用する添字 | なし | A | LDA; STA |

通常RAM・明示ZPのbyte配列とOAMは同じ規則です。添字は0始まり。整数literalと先行constは宣言長との比較で範囲外を拒否し、実番地を生成します。動的添字は物理X/Yのみ。利用者が `0 ≤ i < N` を保証し、コンパイラは暗黙の検査・折返し・clampを生成しません。次の例ではループ条件が範囲を保証します。OAMはRAMへの書込みだけで、DMAは行いません。

```text
zp byte colors[8];
oam sprites;
proc fill(clobber A,X) {
  X = 0;
  while X < 8 { colors[X] = X; sprites[X] = colors[X]; X++; }
}
entry fill;
```

固定番地は合法ならZP非添字命令、動的番地は命令ごとに合法なindexed modeを使用します。例えばZPの `A = colors[X]` は `LDA zp,X` ですが、`A = colors[Y]` は `LDA abs,Y`（上位0）です。通常RAM/OAMはabsolute indexed。固定添字でも元の配列種別が残るため、限定呼出し代入の宛先・引数には使えません。

- 通常文・条件・callで書き換えるWとCは、いずれも現在のprocがoutまたはclobberとして宣言した範囲に収めます。Rだけなら変更の宣言は不要です。
- `using A,X { ... }` は指定regの暗黙変更を禁止（Cとの重複を拒否）し、入れ子では外側の集合との和、終了で元の集合に戻ります。退避/復元命令は生成しません。明示Aは必ずA保護の内側で使用し、Aを新たに保護した先頭文は旧Aを読まない通常のA代入（単純転送、または下記の演算・shift）。同じAを再指定した内側では再初期化不要。X/Yだけの保護には先頭条件なし。
- 例えば `using A { A = A; }` は先頭条件違反、`using A { A = 1; X = Y; }` はA作業を禁止した中での暗黙A変更、`proc p() { X = X; }` はWが宣言外です。M=Mでも規則上CはAです。隠れたspill・stack・自動保存はありません。

#### 一文一演算と構造制御（UG02）

[実行できる例](examples/ug02.ugk) は n=3、acc=0、X=0 から始め、`while X < n { acc = acc + 5; X++; }` と `if acc == 15 { acc++; } else { acc = 0; }` で acc を16にします。終了時は n=$0300=3、acc=$0301=16、X=3、Y保持です。

| 操作 | 合法な入力 → 宛先 | R | W | C |
| --- | --- | --- | --- | --- |
| `+ - & \| ^`（結果は下位8bit） | 左K/M/I/G・右K/M/I → A/M/I。左Aなら宛先Aのみ | 明示入力G・使用する添字 | A宛先ならA | M/I宛先ならA |
| 論理 `<< >>` | 左と宛先は同上。右は1..7の整数literalまたは完成const | 同上 | 同上 | 同上 |
| 独立文 `X++;` 等（++/--） | X/Y/M → 同じ対象 | X/Yならそのreg | X/Yならそのreg | なし |
| 条件 `== != < <= > >=` | 左G・右K/M、または左A・右I。結果値は作らない | 左のG・使用する添字 | なし | なし |
| 同じ条件 | 左K/M/I・右K/M/I。ただし両Kは幅不明で不可 | 使用する添字 | なし | A |

- G=A/X/Y、K=0..255、M=byte scalarまたは固定byte要素、I=動的byte要素。動的要素の独立増減、X/Y左と動的右の比較は不可。演算の右物理reg、X/Yへの算術代入、前置/式内増減、括弧式や連鎖、比較値・複合条件は対象外です。一般の `m = m + 1;` は明示 `m++;` に置換しません。前者はAを使い、後者は使いません。
- `using A { A = X + 3; A = A >> 1; if A < 9 { m++; } }` は合法（procはclobber A）。`using A { A = A + 3; }` は旧Aに依存して初期化不能。`using A { A = 1; if m < 9 {} }` は比較の暗黙A変更を拒否します。分岐・最適化や実際の値に関係なく、未到達文も同じ規則で検査します。
- `if 条件 { ... } [else { ... }]`、`while 条件 { ... }`、`do { ... } while 条件;` を入れ子にできます。`return;` は最内blockだけでなくprocを終了します。whileは前判定、doは後判定。if/whileでは真が直後の本体、偽は絶対JMP、doでは逆条件で元の真が本体へ戻ります。比較はCMP/CPX/CPYのZ/Cを見るので、符号bitや比較前のCに依存しません。加減算はCLC/SECを発行し、RESETのCLD後に動作します。
- 同幅word操作と明示幅操作は下記のUG03の節を参照。byte MMIOは単純転送に限り対応。NMI/wait_frameの言語利用は上記のNMI手続きの節を参照してください。ホストのNES包装はゲーム動作や実機適合を意味しません。

```sh
# crates/ugk から。同一のファイルをコンパイルし独立target CPUで確認する。
cargo run --locked --bin ugk6502 -- compile examples/ug02.ugk --format prg -o /tmp/ug02.prg
cargo test --workspace --locked ug02 -- --nocapture
cargo test --workspace --locked structured
```

現在の例（195 source bytes）は実リンクしたcompiler開始→terminal通知 **89,403 cycles**（py65）、user code **56 B**、32,768 Bの完成PRG、末尾排他$8238。同じPRGを別のNMOS 6502で実行したstartup JSRから対応するRTS完了まで **125 cycles**（RESET・PPU待ち・ホスト処理を含めない）。

#### 同じ幅のword操作（#1315）

`word` の転送、加減算、ビット演算、条件比較は、通常RAM・明示ZPのscalarと配列要素で使えます。たとえば次の処理はX/Yの旧値で要素を選び、下位から上位へ桁を渡して加算します。

```text
word position[256];
zp word delta[4];
proc step(in X,Y;clobber A) {
  position[X] = position[X] + delta[Y];
  if position[X] >= 256 { position[X] = 0; }
}
```

この手続きの呼出側はYを0..3に収めます。添字は整数literal、先に定義した整数const、物理X/Yのいずれかです。全長が1でも配列名だけでは使えません。長さNの配列は、添字iに対し下位byteが `base+i`、上位byteが `base+N+i`。scalarは `base` と `base+1` で、偶数番地への切上げはありません。固定添字はコンパイル時に範囲を検査し、動的添字の保証は利用者の責任です。上限は通常RAMで256要素、ZPだけを使う場合は予約済み2 Bを除いて最大127要素です。

| 文 | オペランドと実行順序 |
| --- | --- |
| 転送 `d = s;` | 宛先はword、入力はwordか0..65535の整数literal/完成const。下位を読み書きし、次に上位を読み書きします。 |
| `d = l + r;`、`-`、`&`、`\|`、`^` | 左右ともwordまたは整数literal/完成const。結果は下位16bit。加減算は下位の前だけCLC/SECを実行し、上位へcarry/borrowを渡します。宛先は左・右・両方と同じ要素でも構いません。 |
| `if` / `while` / `do … while` の6比較 | 左右は同じword幅。少なくとも片側はwordオブジェクトで、整数同士は不可。上位を比較し、同値時だけ下位を比較します。最後のCMPのZ/Cによる符号なし条件で、比較結果を値にはしません。 |

いずれも暗黙にAを使うため、手続きにはAの変更許可が必要で、`using A` の内側では使えません。明示的なレジスタ書換えはなく、X/Yは保持します。転送・演算は2 byte一括の原子的更新ではありません。値stack、添字の倍化、一時的なtarget RAM、暗黙の幅変換はありません。byte/ROM/OAM/物理レジスタとの混在、wordの `++`/`--`・部分書込み・呼出し引数/結果はこの機能の対象外です。

#### 明示幅変換・拡張加算・wordの定数シフト（#1316）

次の例は、カメラ位置に1 byteの移動量を加算し、16で割った列番号の下位byteを取り出します。通常の `+` は異なる幅を暗黙に揃えません。

```text
word camera; word column; byte step; byte tile;
proc advance(clobber A) {
  camera = camera <+> step;
  column = camera >> 4;
  tile = lo(column);
}
entry advance;
```

以下の **Ws** は添字のない通常RAMまたはZPのword scalarです。長さ1のword配列でも `t[0]` はWsではありません。**B** はbyte RAMおよびRAM/OAM/ROMの合法なbyte要素（固定・X/Y添字）、整数にはliteralと先に定義したconstが使えます。

| 文 | 許可する入力と動作 |
| --- | --- |
| `Ws = widen(s);` | sは0..255の整数、BまたはX/Y。sを1回読んで下位へ格納し、上位へ0を格納します。 |
| `d = lo(s);` / `d = hi(s);` | sはWsまたは0..65535の整数。指定byteだけを読み、整数なら該当byteの即値を生成します。dはA/X/Yまたは書込み可能なB。レジスタ宛てでは他のレジスタを保持します。`using A { A = hi(camera); }` は保護開始時の初期化にも使えます。 |
| `Ws = l <+> r;` | 左は0..255の整数/B/X/Y/Ws、右は0..255の整数/B/Ws。少なくとも片側はbyteで、整数同士も可。下位を左→右の順に読んで加算・格納し、上位はWsの上位または0とcarryで加算します。結果はmod 65536。宛先は入力Wsと同じでも構いません。 |
| `Ws = src << n;` / `Ws = src >> n;` | srcはWs、nは1..15の整数literal/const。別のWsなら下位→上位へコピーし、同じWsならコピー不要。左は `ASL low; ROL high`、右は `LSR high; ROR low` をn回展開する論理シフトです。 |

いずれも1文1操作で、`hi(w) + 1` のような式・入れ子・部分wordへの代入・MMIOは対象外です。`<+>` の3文字の間に空白やコメントは置けません。RAM宛てはすべて手続きでAの変更許可が必要で、`using A` 中は不可。X/Yを保持します。wordへの複数回の書込みは非原子的で、割込みから中間値が見えない保証はありません。隠れたword、値stack、実行時のシフトカウンタは使いません。

#### 名前付きbyte MMIO（#1317）

通常のRAMではなく、副作用のあるCPUポートとして宣言します。アドレスは整数literalまたは先行する整数constです。宣言はglobalのみで、読み書きやtargetメモリ割当ては発生しません。

```text
mmio read JOY2 = $4017;
mmio write FRAME = $4017;
mmio write PPUADDR = $2006;
mmio readwrite PPUDATA = $2007;
proc update(clobber A) {
  PPUADDR = $20;
  PPUADDR = 0;
  using A { A = JOY2; A = A & 1; PPUDATA = A; }
}
```

| 方向 | 正規CPUアドレス |
| --- | --- |
| 書込みのみ | $2000、$2001、$2003、$2005、$2006、$4000..$4008、$400A..$400C、$400E..$4014 |
| 読取りのみ | $2002 |
| 両方向 | $2004、$2007、$4015..$4017 |

両方向のポートには `read`、`write`、`readwrite` のいずれも指定できます。同番地のread専用とwrite専用に別々の名前を付けられますが、方向が重なる再宣言、未使用番地、ミラー、mapperは受理しません。readとwriteが同じ値をやり取りするとは限りません。

転送文の片側だけがMMIOです。読出し先はA/X/Yか書込み可能な通常byte（配列・OAMを含む）。書き込む値はA/X/Y、0..255の整数literal/const、通常byteまたはROM列の要素です。MMIO側は非添字の絶対load/store 1命令で、実行した文につき1回だけアクセスします。結果を直後に上書きするreadも省略せず、文の順序を保ちます。直接のレジスタ転送に暗黙clobberはなく、即値・RAM・ROMとの転送だけAを暗黙変更します。既存の `using A` と手続きの変更許可を適用します。MMIO同士、word、算術/比較、幅変換、RMW、限定call代入には使用できません。

動的添字は普通の配列・ROM側だけで、範囲内に保つのは利用者の責任です。合法な添字なら、ページを跨ぐindexed命令でも途中のバスアドレスは元のRAMまたはPRGのページ内です。上記の1回は言語から生成した命令のアクセス数であり、DMC/OAM DMA・IRQ/NMIなど独立したハードウェアイベントを数えた保証ではありません。PPUのラッチ順・描画時刻、DMA設定、音源・controller各bitの扱いも利用者側の契約です。

`tests/probe_mmio.py` は正式CLIの32 KiB PRGを別のNMOS 6502で実行し、JOYへのstrobe、8回のread、PPUADDR上下、PPUDATA連続write、$4017の非対称read/writeを含む全25件を値・順序付きで照合します。上書き・削除や余分なアクセスを見分けるため、read値は実機のbit列ではなく毎回識別できる試験値です。手続き111 B（末尾RTS込み）、startup JSR〜RTSは161〜163 cycles。730 Bのソースのコンパイルは321,656 cycles・最低SP=$F5（10 B）。MMIO追加によるtarget RAM増分は0 B。py65のバス観測は命令上のデータアクセスであり、全dummy cycleや実機タイミングの再現ではありません。

#### UG03の横断実行例

[examples/ug03.ugk](examples/ug03.ugk) は、味方から最も近い相手を3体の中から選びます。[横長MAZE WARSの保存ソース](https://github.com/kkismd/vtlxx/blob/e00b63d4ad04a750013e53315db75dbe249e1e5f/crates/vtlxx/examples/nes/maze-scroll/maze-scroll.vtl#L164-L189) から初期座標だけを借りた例で、ゲームの移植ではありません。X座標をROMの上下byteから組み立ててword配列に格納し、各要素をscalarに読み出して符号なしの距離を求めます。同名のprivate静的localは手続きごとに別で、通常callから限定callを呼ぶ間も配列添字のXを保持します。

味方は (228,196)、相手のYはすべて84です。以下は実装とは別に求めた期待値です。

| actor | X | X差の絶対値 | マンハッタン距離 |
| --- | ---: | ---: | ---: |
| 2 | 148 | 80 | 192 ($00C0) |
| 3 | 356 | 128 | 240 ($00F0) |
| 4 | 660 | 432 | 544 ($0220) |

正解はactor 2です。距離の下位byteしか比較しないとactor 4を選びます。逆に上位へのcarryを落としても勝者は変わらないため、距離3個も検査します。最後に名前付きMMIOへ結果を転送します。独立CPU試験の合成ポートでは、$4016へ1→0の順に書き、同番地を2回読み（$A1、$B2）、$2007へスロット番号・最短距離の下位・上位（2、$C0、0）を順に書きます。これはCPUから見えるアクセス順で、PPUの表示や実コントローラの値ではありません。

```sh
# crates/ugk で、上記の固定ca65/ld65をPATHに設定した状態から
out=$(mktemp -d)
cargo build --release --locked --target-dir "$out/target"
cli="$out/target/release/ugk6502"
"$cli" compile examples/ug03.ugk --format prg -o "$out/ug03.prg"
cargo test --locked --test host_asm ug03_sample_executes
# 独立CPU計測用。py65==1.2.0をインストールしたPythonを使用する。
ca65 -I asm asm/compiler.s -o "$out/compiler.o"
ld65 -C asm/product.cfg "$out/compiler.o" -o "$out/compiler.bin" -m "$out/compiler.map"
python3 tests/probe_ug03.py "$out/compiler.bin" "$cli"
```

**コンパイラ側**（UG03完了時点の記録。指定cc65でリンク、CPU計測はpy65、1,216 Bの例1個に対する観測）:

| 資源 | 配置・予算 | この例で確認した値 |
| --- | --- | --- |
| image / ZP | image 16,384 B / ZP 256 B | image 5,858 B（CODE 5,717 + RESET 52 + runtime 89）、ZP配置112 B。前段から増分なし |
| work | 固定64 B + 名前/制御共有15,552 B | 共有部で書かれた異なる番地は213 B（生存量の合計や全入力の上限ではない） |
| コンパイラ物理stack / 時間 | 内部設計予算64 B | 最低SP=$F5、10 B。コンパイラ入口→正常terminal 552,200 cycles |

**ターゲット側**（同じ32,768 B raw PRG、IRQ/NMIなし。初期RAMを非zeroの2色で別々に実行）:

| 資源 | 利用可能範囲・予算 | この例で確認した値 |
| --- | --- | --- |
| user PRG | $8200..$FFF9、32,250 B | ROMデータ9 B + 手続き367 B = 376 B、排他終端$8378 |
| 通常RAM / ZP / OAM | 通常1,280 B / 利用者ZP 254 B / OAM専用256 B | 通常28 B（global 19 + static local 9）、ZP 2 B、OAM使用0 B。未使用のOAMを通常RAMには回さない |
| CPU stack / 時間 | 物理256 B | startup→main→measure→slot の最大同時JSR 3段 = 6 B、最低SP=$F9。startup JSRからentryのRTS復帰まで両色とも1,244 cycles |

独立CPUでは各JSR/RTSの宛先・復帰PCとSP、保持した配列とlocal、MMIOの順序まで観測します。低位のみの比較・carry欠落・上書きされるreadの省略を後からPRGのコピーへ個別に注入すると、いずれも本来のoracleから外れます。通常のCargoテストでも正式CLIの生成物を実行し、不正なword→MMIO文を末尾近くに入れたときの診断位置と直前の完成PRGの保持を確認します。

[UG03 Tracker #1306](https://github.com/kkismd/vtlxx/issues/1306) の実証範囲は通常の6502コードとraw PRGです。UG04でNES header/CHRの包装を追加しました（独立した固定header、同じsourceのraw PRG全域、CHRを `cargo test --test nes_cli --locked` で照合）。このUG03例はNMIを使用しません。NMIとfresh待機は #1336 の独立CPU試験、PPU/OAMへの表示引渡しは[UG04の小サンプル](#ug04の小サンプル)で確認します。この例ではRESETのPPU待ち、実機、すべての割込み位相、Windowsネイティブ、ゲーム全体のフレーム性能は検証していません。

#1336統合時の比較では、当時の同一ソースに対してUG02は87,754→87,953、UG03は552,200→552,276 compiler cyclesで、前版と同一のPRGを生成しました。現在の表記での実測はUG02（195 B）が89,403、UG03（1,242 B）が555,631 compiler cycles。いずれも最深stackは10 B、生成した各32 KiB PRGは整形前と全バイト一致します。

#### コンパイラと生成物の配置

- build.rs が `asm/compiler.s`（parser/名前表/命令出力および `runtime.s`）を組立て、同一ld65 linkでcompiler image、label、mapを作ります。バイナリにはこのimageとlabelを組で埋め込み、実行時にアセンブラを起動しません。fixtureへの切替CLIはありません。
- templateは実際のNES番地でリンクし、格納はcompiler image内です。6502 compilerが二つのtemplateをcopyし、登録したentryのJSR operand、NMI bodyへのJSR operand（登録なしなら安全RTS stub）、RESET/NMI/IRQの3 vectorを解決し、完備した成功metadataを通知します。hostの言語fixupはありません。NMI指定なしはRTI stub、IRQ/BRKは停止先です。
- RESETページはPPUを早期disableし、SP・APU・予約ZPを初期化して2回のVBlank観測後にPPU設定を再確立、別ページへJMPします。通常startupはentryをJSR、return後はbusyを立てて表示/APUを停止し固定loopへ。NMI wrapperはbusy/RESET-pageで本体を呼ばず、通常受理時は本体のRTS後だけ通知します。ゲームRAM/VRAM/OAMの一括初期化や自動描画開始はありません。
- cc65指定版の実リンク: compiler CODE 5,924 B + RESET 52 B + runtime 89 B = 6,065 / 16,384 B（#1335から+207 B、2つのtarget templateは同一）。target RESETは `$8000..$8033`、runtimeは `$8100..$8158`（各予算256 B、残りzero）。user codeとROMデータは `$8200..$FFF9` 最大32,250 B。最初のreturnだけの例の排他終端は `$8202`、転送例は `$820A`。compiler ZP 119 B（+7 B）、名前/制御共有の残量15,552 B不変。target ZPはbusy/frame_readyの2 B、予約通常RAMは0 B。
- 名前の共有workは長さnごとに4+n B、配列/OAM/ROMは長さの2 B、procはABIと内部最大呼出段数の4 Bを追加、using/if/else/doの制御記録は3 B、whileは条件先頭と偽JMP operandの計6 B。実CLIで5字名×1,280とprocが共存し、$07FFが最後のscalar、次は07（target通常RAM不足）。63字名では232件で15,544 Bになり、233件目は先に05（work不足）。通常RAMとcompiler workは別資源で、target RAM不足時にZPへ逃がしません。6 Bと9 Bの名前記録、using 5,177段、while 1段で共有残量15,552 Bに丁度収まり、同じ名前を1字長くすると05。PRGは最終RTSまで32,250 Bなら成功し、あと1 B必要なら08、既存完成ファイルは不変です。
- compilerの物理stackとtargetのJSR stackは別です。py65で実コンパイラの命令ごとにSPを観測し、右operandの配列と名前付き固定添字を先行recordから探索する経路では最低$F5（10 B、予算64 B）。入れ子の制御状態は共有workに置きます。二重呼出しの静的local試験ではtargetのstartup→main→outer→innerが最低$F9（6 B、割込みなし）。実機、全割込み位相、Windowsネイティブは未検証です。

ROMの計測例: 255 BのASCII列に続く256 Bの数値列を、固定・X/Y添字で読み、ZP・通常RAM・OAMへ転送。ペイロード511 B、手続き32 B（RTS込み）、compiler 534,125 cycles・最低SP=$F5（10 B）。startupのJSRからRTSまで旧X/Y=0/0は55 cycles、1/255は4回の読出しで各1ページを跨ぎ59 cycles。ROM宣言に伴うtarget RAM・stack・runtimeの増分は0です。

wordの計測例: `tests/probe_words.py` のZP 127要素・通常RAM 256要素・奇数番地scalar・静的localの転送/演算は、正式32 KiB PRG中の手続き71 B（RTS込み）。入力168 Bのコンパイルは105,976 cycles・最低SP=$F5（10 B）。targetではstartupのJSRから最終RTSまで、初期X/Y=0/0で114、1/126で120、126/0で116 cycles（実効番地のページ跨ぎ込み）。宣言した配列等の領域に加えたtarget RAMや値stackは0 Bです。

幅操作の計測例（`tests/probe_widths.py`）: ZPの同一wordを右へ4 bitシフトする手続きは17 B・52 cycles、ZPから通常RAMの別wordへ同じシフトは35 B・74 cycles。通常RAMの `w = a[Y] <+> w;` と左右逆は各19 B・36 cyclesです。サイズは手続き末尾のRTS込み、時間はstartup JSRからそのRTSまでを含み、宣言した入力・出力以外のtarget RAM増分は0 Bです。

同一linkのmapとlabelを再現するには:

```sh
out=$(mktemp -d)
ca65 -I asm asm/compiler.s -o "$out/compiler.o"
ld65 -C asm/product.cfg "$out/compiler.o" -o "$out/compiler.bin" -Ln "$out/compiler.lbl" -m "$out/compiler.map"
cat "$out/compiler.lbl" "$out/compiler.map"
cargo test --release --workspace --locked calls
# 任意のcompiler側計測（py65==1.2.0、追加依存はこのprobeのみ）
# 限定呼出し代入の独立例によるcompiler/target計測、対象RAMの書込順と3種類の誤生成を確認
cargo build --release --locked --target-dir "$out/target"
python3 tests/probe_calls.py "$out/compiler.bin" "$out/target/release/ugk6502"
python3 tests/probe_storage.py "$out/compiler.bin" "$out/target/release/ugk6502"
python3 tests/probe_elements.py "$out/compiler.bin" "$out/target/release/ugk6502"
python3 tests/probe_rom.py "$out/compiler.bin" "$out/target/release/ugk6502"
python3 tests/probe_words.py "$out/compiler.bin" "$out/target/release/ugk6502"
python3 tests/probe_widths.py "$out/compiler.bin" "$out/target/release/ugk6502"
python3 tests/probe_mmio.py "$out/compiler.bin" "$out/target/release/ugk6502"
# UG04: NMIあり/なしのmetadata・実JSR・限定呼出し・fresh通知・割込み前文脈の復帰を照合
python3 tests/probe_nmi.py "$out/compiler.bin" "$out/target/release/ugk6502"
python3 tests/probe_reset.py "$out/target/release/ugk6502"
```

### 6502 字句・名前表の実装（#1269）

`asm/adapter.s` が残量（固定長と供給位置）を確認した場合だけ絶対番地 LDA で1 byte読む。2 byte の局所先読み、次の未消費位置、token 開始位置は別。EOF は長さ自身（最大65535）。言語/資源エラーは開始位置の両byteを通知して停止する。コメント中の不正な単独CR/NUL、文字列内の不正byte/閉じ引用符のないEOFは、そのbyte/EOF自身を指す。輸送異常は字句エラーではない。

`asm/lexer.s` の `token` は単字記号ならASCII、名前/正確な16bit整数/予約語/複合演算子なら専用の種別を返す（`front.inc` および `keyword_entry`）。`"` は開始だけを表し、後続の宣言parserが `string_byte` を閉じ引用符まで呼ぶ。文字列の長さ制限はここで宣言成功として検査しない。演算子は途中の空白を飛ばさない。例: `<+>` は1 token、`<+ >` は3 token、`<<=` は2 tokenであり代入演算の追加ではない。名前は全綴りを保持し、63 byteまで。sourceやtoken列を全部保持する経路はない。

`asm/work.s`: 名前は低位から「長さ1、種別1、値2、綴りn」の4+n B（procは綴りの後ろに4 B、配列/OAMは長さ2 B追加）、構造記録は高位から「種別1、値2」の3 B。値は呼出側が与える。各予約前に16bitの残りを引き算で確かめる。公開済みglobal、予約中globalの後ろの完成localだけを探索し、localが優先。local名解放は名前表のカーソル変更でありターゲットRAM allocatorは呼ばない。重複・予約名・宣言検査は宣言parserの責務。構造記録はアドレス等を保持するだけでpatchを発行しない。容量超過05、長すぎる名前0B、不正字句02、内部不変条件異常0Aは別。異常後の表のrollback・実行再開はない。

| 字句・名前表部分の実配置（製品全体は上記） | 用途 |
|---|---|
| ZP `$00..$26`（39 B） | 入力・整数・名前ポインタ等。所要分だけ初期化 |
| work `$0200..$023E`、`$023F` | 現在名63 B、スコープ状態1 B |
| work `$0240..$3EFF`（15,552 B） | 名前/制御の共有残量。制御だけなら5,184記録。固定の言語件数上限ではない |
| image（上限16,384 B） | adapter 115 B、字句処理＋予約語/演算子表715 B、名前・制御406 B、計1,236 B。テストドライバを含む実リンクはmode 0/1/2で1,411/1,350/1,499 B |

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

### UG05：横長 MAZE WARS の地形

[地形ソースと検証手順](examples/maze-scroll/README.md)。地形単独の入口に加え、[正式な場面付きゲーム](examples/maze-scroll/scenes.md)があります。UGK!の通常コードで1P入力、NMIでの列転送、カメラ、効果音を実装しています。[上段BG HUDの性能比較と再現手順](../../docs/validation/issue-1387/README.md)。
