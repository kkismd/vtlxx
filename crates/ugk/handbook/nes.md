# NESで入力を読み、次の画面を公開する

[目次・環境の準備](README.md) ｜ [型・操作表・呼出規約](language.md)

**最初の目標は、右ボタンを押すとスプライトの行き先が変わるROMを作ることです。** [プログラム](../examples/ug04.ugk)と[絵柄](../examples/ug04.chrtxt)がそのまま使える完全例です。この章のコードの抜粋だけではビルドできません。入力を変えて観察し、次にソースの `boot`（準備）と `show`（表示）を追ってみてください。

## ROMを作って動かす

[第1章の準備](README.md#準備する)の後、Linuxの同じシェルで **`crates/ugk` から**実行します。以下の生成物は作業用ディレクトリにだけ置きます。

```sh
neswork=$(mktemp -d)
cargo build --release --locked
cli=target/release/ugk6502
"$cli" compile examples/ug04.ugk --format nes --chr-text examples/ug04.chrtxt \
  --mirroring vertical -o "$neswork/ug04.nes"
"$cli" compile examples/ug04.ugk --format prg -o "$neswork/ug04.prg"
wc -c "$neswork/ug04.nes" "$neswork/ug04.prg"
sha256sum "$neswork/ug04.nes"
```

期待する長さは順に **40,976 B、32,768 B**。本章の基準版のROM SHA-256は `2b867c2a5a9837c47873d3f4bce4ec1e4f30401da9c564f846c61bb1894ba232` です。`.nes` をNTSC対応のNESエミュレータで開き、コントローラ1を使います。

| 操作 | 観察すること |
| --- | --- |
| 起動 | 背景タイル2枚とスプライト1個。スプライト左上は (96,112)。 |
| 入力なし | 最初の公開で背景の2枚が左右入れ替わり、スプライトが (120,120) に移る。以後、同じデータを繰り返し公開するので、初期配置と交互に点滅するわけではない。 |
| 右を数更新押す → 離す | 次の公開位置が (144,120) になり、離すと以降の公開で x=120 に戻る。押した瞬間ではなく、通常処理が入力を採った更新に注目する。 |
| A / Aと右を一緒に押す | Aで短い確認音を設定する。右の判定は独立なので、同時押しなら x=144 にもなる。 |
| Start → RESET | 正常終了して描画と音が止まる。Startを離してリセットすると初期配置から始まる。終了はゲームの再起動でもホストへの復帰でもない。 |

## 絵をROMに入れる

`--format` は必須で、拡張子から推測されません。NESのときだけ `--chr-text`（変換する）または `--chr-bin`（正確に8,192 Bをそのまま使う）を一つ指定できます。省略は全ゼロの**CHR-ROM**であって、書き換え可能なCHR-RAMではありません。`--max-cycles` はコンパイラの実行上限で、ゲームの1フレーム予算ではありません。

| NES 2.0ファイルの位置 | 内容と読み手 |
| --- | --- |
| 0..15 | ヘッダ。NTSC NROM-256、mapper 0/submapper 0。`--mirroring vertical`（既定）は左右に並ぶネームテーブル、`horizontal` は上下。基板配線の記述であって実行中の切替ではない。 |
| 16..32,783 | CPU用PRG。raw出力と同じ全32 KiB。CPUの `$8000` ページはRESET、`$8100` ページはランタイム、`$8200..$FFF9` はユーザーコードと定数、最後の6 Bはベクタ。 |
| 32,784..40,975 | PPU用の固定8 KiB。2組のパターンテーブル各256タイル。ネームテーブルの1 byteは**選択した組内**の絵柄の番号。これだけで表示位置や色は決まらない。 |

`.chrtxt` の `tile 1` は位置1（0..511）の指定で、直後の8行が各8画素です。`.123` はパレット内のインデックス0〜3で、RGB値ではありません。例の先頭行 `123.....` では、下位bitの列は `10100000`、上位bitの列は `01100000`。左端がbit 7なので下位面の先頭が `A0`、上位面の先頭が `60` です。タイル先頭は `16×位置`、上位面はその8 B先。次を実行すると、文字の並びが実ROMのバイトになったことを確認できます。

```sh
python3 - "$neswork" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1])
rom = (p / "ug04.nes").read_bytes()
assert rom[:16] == bytes.fromhex("4e45531a020101080000000000000000")
assert rom[16:32784] == (p / "ug04.prg").read_bytes()
chrrom = rom[32784:]
assert len(chrrom) == 8192 and chrrom[:16] == bytes(16)
assert (chrrom[16], chrrom[24]) == (0xa0, 0x60)
assert chrrom[64:] == bytes(8192-64)  # 定義は1,2,3だけ
PY
```

バイトで作る場合は `hex 1` の下に下位面8 B、上位面8 Bを各1行（1 Bは16進2桁）で書きます。同じ位置を二重に定義できません。空行・`#` コメントはレコード**間**に置きます。[CHR入力書式](../README.md#chrタイルの入力形式ホスト部品)に完全なASCII/HEX対比例があります。

## 起動時に誰が何を初期化するか

1. [ランタイム](../asm/runtime.s)がRESETページでPPUCTRL/PPUMASKをまず0にし、SEI/CLD、SP=$FF、APUフレームIRQ・DMCの停止と予約ZP 2 Bの初期化を行います。古いPPUSTATUSを読み捨て、それとは別のVBlankを2回待って、もう一度描画・NMIを止めてからstartupへ移ります。RESETページで受理済みのNMIが来てもユーザー本体を呼ばないための処理があります。
2. startupから通常entryにJSRします。`entry boot;` の `boot` は入出力レジスタなしです。**RAMの宣言は初期化ではありません。** この例では状態変数、パレットRAMに書く32バイト（ミラー番地と同じ色の指定を含み、独立32色ではない）、1ネームテーブルの1,024 B（属性込み）、OAM影ページ全256 Bをソースで準備します。未使用スプライトのYは `$FF`。スプライト0を設定し、描画停止中に最初のDMAを実行します。
3. `addr = $20; addr = 0;` はPPUADDRに上位→下位の2書込み、`scroll = 0; scroll = 0;` は横→縦です。最後にVBlankを待ち、MASKを設定、STATUSを読んで古いフラグと書込みラッチをクリアした直後にCTRL=$80でNMIを有効にします。通常動作中に有効・無効を交互に切り替えません。
4. 通常entryがRTSで戻るとランタイムはまずbusyを立てて以後の本体呼出しを抑止し、PPUとAPUを停止、固定ループに留まります。そこからもう一度始めるにはRESETが必要です。

## 1回の更新を追う：入力 → 準備 → 公開

CPU側のOAM影ページ (`sprites`) は下書きで、PPUが描画に使う実OAMとは別物です。**`ready = 0` の間は通常側が下書きを変更し、`ready = 1` の間はNMI側がそれを読むだけ**と決めます。例の `ready` は利用者のRAMであり、ランタイムの通知フラグではありません。

| 時点 | 通常側 `boot` | NMI側 `show` と画面 |
| --- | --- | --- |
| 初期表示 | 起動時に背景タイル1,2、スプライトのY=111、X=96を設定済み。 | NMIでは入力を読む。実画面は従来どおり。 |
| phase 0 → 1 | 新しいNMIを待って `card = $0102; sprites[0] = 119;`。Xはまだ古くてもよい。`ready` は0のまま。 | 次のNMIは背景も実OAMも転送しない。**下書きは変わり、画面は変わらない。** |
| phase 1 → 2 | 新しい入力でX=120/144を決め、必要なら確認音を設定する。全データが揃ってから最後に `ready = 1;`。 | 次のNMIだけが2タイル転送、全OAM DMA、スクロール復元を行い、最後に `ready = 0;`。 |
| phase 2 → 0 | 次の待機復帰で音を止め、消費済みなら次の準備に進む。 | スプライトY値119は画面の上端y=120。受渡し以降に初めて新しい絵になる。 |

**コントローラ。** `show` が `$4016` に1→0を書いた後、同じ番地から8回直列に読みます。読み書きはそれぞれ `mmio read serial` / `mmio write latch` として宣言されています。MMIOの値は通常byteへ一度転送してからbit 0だけを取り出します。読み順は A, B, Select, Start, 上, 下, 左, 右。各回に既読値を左シフトして足し込む（ORする）ので、この例の `buttons` では順に `$80,$40,$20,$10,$08,$04,$02,$01`。例ではA＋右は129です。これは例が決めた並びで、レジスタからいきなり129が返るわけではありません。

**背景とスプライト。** 以下は `show` の**抜粋**です。宣言は[完全例](../examples/ug04.ugk)を参照してください。描画中はNMIだけがこれらのPPUレジスタとDMAを使います。

```text
if ready == 1 {
  addr = $21;
  addr = $8c;
  using A { A = lo(card); data = A; A = hi(card); data = A; }
  oaddr = 0;
  dma = 2;
  scroll = 0;
  scroll = 0;
  ready = 0;
}
```

PPUADDRに `$218C`、PPUDATAに下位byte 2→上位byte 1を書き、背景2タイルの順を交換します。`$2003=0` の後に `$4014=2` を書くと、CPUの `$0200..$02FF` が実OAMへコピーされます。描画中に毎NMI無条件でDMAすると、Xだけ古いスプライトが見えてしまいます。wordの2 byteが原子的に変わる保証も、コンパイラの自動二重バッファもありません。

**単音。** 通常側が公開準備時にAを検出すると、順に `$4015=01, $4000=BA, $4001=00, $4002=FD, $4003=08`（値は16進）を設定し、次の更新で `$4015=00` に戻します。DMC・IRQは使用しません。ここで検証するのは一つのパルス音に対するレジスタ設定と停止です。聴感・実機の音質の保証ではありません。

## NMIから戻ることと、新しいフレームを待つこと

- 通常の `proc` と `nmi proc` は呼出し先の領域が別です。どちらも同じ側で先に定義済みの手続きだけを呼べます。`nmi entry show(clobber A,X) { … }` は0〜1個、入力・出力は空でclobber宣言は可。通常entryとは別の登録で、`call show;` はできません。本体はRTSで戻り、その外のラッパーが割込み前のA/X/YとP/PC/SPを復元して通常処理に戻ります（RTI）。busy中の再入は4 Bのスタックを使って本体も通知も実行せず戻ります。
- `call wait_frame;` は**通常側だけ**の手続き呼出しです。入力・出力なし、Aを変更します。`using A` 内で呼ぶ、代入右辺にする、同名で定義することはできません。古い通知を消し、次に正常なNMI本体が終了して発行する通知を待ちます。NMI未登録・無効で待てば進行を期待できません。通知は合流するのでフレーム数のカウンタには使えません。
- F=通常entry内、N=NMI entry内の最大**同時に生きる**JSR段数。waitのJSRも1段、順に呼んで戻った段数は足しません。物理スタック256 Bに対し、NMI登録なしは `2+2F ≤ 256`、登録ありは `14+2(F+N) ≤ 256`。後者の14 BにはstartupのJSR、割込み・レジスタ退避、本体JSR、busy時再入が含まれます。[NMIと呼出しの規約](../README.md#nmi手続きとフレーム待機1336)と[言語編](language.md)も参照してください。

## 自動で表示を確かめる

Linux x64 の [Mesen Agent v0.1.0](https://github.com/atonamy/mesen-agent/releases/tag/v0.1.0) の `mesen-agent-linux-x64.tar.gz` を取得して、同じシェルで次を実行します。FFmpegとPython 3を使用します。展開した実行ファイルと同梱のライブラリは分けません。

```sh
curl -fL -o "$neswork/agent.tar.gz" https://github.com/atonamy/mesen-agent/releases/download/v0.1.0/mesen-agent-linux-x64.tar.gz
echo "bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2  $neswork/agent.tar.gz" | sha256sum -c -
mkdir "$neswork/release"
tar -xzf "$neswork/agent.tar.gz" -C "$neswork/release"
python3 tests/probe_ug04.py "$cli" "$neswork/release/mesen-agent" "$neswork/observed"
```

[検証スクリプト](../tests/probe_ug04.py)は新規ディレクトリにROMを再生成し、切り取ったRAMだけでなく実際のフレームバッファ全256×240画素を期待値と照合します。`observed/initial/screen.png` と `held/screen.png` は同一、`published/screen.png` では2枚の背景と右下のスプライトが変わります（3ディレクトリとも `observed/` の下）。他の4入力経路と停止・エミュレータ再起動を含め正経路8、画面7枚を検査し、準備途中の公開・未公開DMA・パッド7回読みの誤実装3件は各専用の理由で失敗することを確かめます。

| 切り分けたい症状 | 確かめる箇所 |
| --- | --- |
| ROMはできたが絵が全く出ない | CHRを省略していないか。背景とスプライトのパターンテーブル選択は合っているか。MASKで描画を有効にしたか。 |
| 絵が左右逆、色だけ違う | 左端はbit 7。絵の上下位面は8 B離れる。パレット内インデックスと実際のパレット設定を別々に見る。 |
| 更新しない | 通常側でNMIを有効にする前にwaitしていないか。ユーザーの `ready` と予約ZPの通知を取り違えていないか。 |
| レジスタ/ポートに関する意味エラー | 暗黙のA変更が必要な文なら手続きのclobber宣言を確認する。Aを保持するブロックでは [usingと明示転送](language.md#regs) を確認する。例：`sample = serial & 1;`（MMIO直接演算）は意味エラー `04 (semantic)`。`sample = serial; sample = sample & 1;` に分ける。 |
| スプライトだけ一瞬ずれる | 書込みの最後にreadyを立てること、readyが0ならNMIからDMAしないこと、消費完了時だけreadyを降ろすことを追う。 |

## 自分で変えてみる：右入力の行き先を16画素遠くする

完全例をコピーし、**公開前にXを決める一文だけ**を変えます。NMI側やタイルデータはそのままです。前節の試験は元の仕様 x=144 を検査するので、ここでは別ROM・別の画面出力にします。

```sh
sed 's/sprites\[3\] = 144;/sprites[3] = 160;/' examples/ug04.ugk > "$neswork/far.ugk"
"$cli" compile "$neswork/far.ugk" --format nes --chr-text examples/ug04.chrtxt -o "$neswork/far.nes"
mkdir "$neswork/far-home"
"$neswork/release/mesen-agent" "$neswork/far.nes" --home "$neswork/far-home" \
  --input '0:right@4-7' --frames 7 --screenshot "$neswork/far.png"
```

期待する変化は、右入力で公開されたときのスプライト左上が (144,120) でなく **(160,120)** になることだけです。背景タイルの位置も画面を切り替えるタイミングも変わりません。修正の考え方は、入力読取りやPPU書込みを増やすのではなく、すでに通常側が所有している下書きに別の値を書くことです。

## 予算と、どこまで確かめたか

[基準main `31393de`](https://github.com/kkismd/vtlxx/commit/31393deacbf31e45ee7006c03f4d632ce1d43f27) の正式サンプルでの値です。[#1351](https://github.com/kkismd/vtlxx/pull/1351) の[横断検証・実機試験手順](../README.md#ug04横断検証と実機での確認)に同じROMの詳しい配置・再現・観測結果があります。

| 資源 | 使える量 | このサンプル |
| --- | ---: | ---: |
| 通常RAM / ユーザーZP | 1,280 B / 254 B | 8 B / 0 B（ランタイムが別にZP 2 B予約） |
| OAM影ページ / CPU物理スタック | 各256 B、通常RAMとは別 | 影256 B / スタック実測12 B、静的上界16 B |
| ユーザーPRG / CHR | 32,250 B / 8,192 B固定 | コード・定数558 B / タイル3枚定義、残りゼロ |

固定NTSC ROMをMesenで測ると、NMIベクタが指す先頭命令からRTI終了まで未公開519、公開1,088〜1,089 CPU cycles。公開時の最後の期限付きPPU操作までは1,041〜1,042 cycles（DMA待ちを含む）で、観測したVBlank残りは最小1,221 cyclesです。通常側でwaitから戻ってから次のwaitに入るまでの75〜154 cyclesや、**6502コンパイラ自身**の実行時間は別の測定です。後者はこの基準版のソース（2,847 B）で1,017,714 cycles、現在の表記（2,679 B）で994,908 cyclesです。ROMの全バイトは同じです。約29,780 cycles/frame、約2,273 cycles/VBlankはNTSCの目安で、この例の実測や全入力の最悪時間ではありません。

| 検証の場 | 確かめたこと | 混同しないこと |
| --- | --- | --- |
| 独立NMOS 6502 | [#1336](https://github.com/kkismd/vtlxx/issues/1336)・[#1337](https://github.com/kkismd/vtlxx/issues/1337)：NMI復帰・通知、通常/待機/NMI/停止中に旧PPU状態を残すCPU単独RESETモデルと命令位置。 | 観測バスは実際の画面や物理RESETピンではない。 |
| 固定NESエミュレータ | [#1338](https://github.com/kkismd/vtlxx/issues/1338)：入力、画面、DMA、単音レジスタ、終了、エミュレータのRESET後の再起動。 | 別のエミュレータ・全割込み位相・実機聴感は保証しない。 |
| Famicom / NES実機 | 両機種の物理RESETは未確認。ソフトウェア横断検証 [#1339](https://github.com/kkismd/vtlxx/issues/1339) 完了時の利用者の明示判断で、実機試験を後工程 [#1353](https://github.com/kkismd/vtlxx/issues/1353) に持ち越した。 | エミュレータで成功しても、[FamicomのCPU単独RESET要件](https://github.com/kkismd/vtlxx/issues/1234)の実機確認済みにはならない。 |

これは初期のNTSC NROM-256に限った章です。Windowsネイティブでの出力公開、別mapper、任意の入力・割込み位相、ゲーム一般のフレーム予算は対象外です。根拠：[初期化とRAM](https://github.com/kkismd/vtlxx/issues/1204)、[MMIO](https://github.com/kkismd/vtlxx/issues/1212)、[NMIと共有](https://github.com/kkismd/vtlxx/issues/1230)、[手続きの構文](https://github.com/kkismd/vtlxx/issues/1237)、[CHR](https://github.com/kkismd/vtlxx/issues/1251)、[ROM配置](https://github.com/kkismd/vtlxx/issues/1256)、[出力の公開](https://github.com/kkismd/vtlxx/issues/1265)。
