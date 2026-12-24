# #1111 固定迷路BGを表示した状態でのフレーム同期

**固定背景を表示した正式NES ROMで、強制遅延を除く17条件は各更新を次のPPUフレームに公開できた。** 全18条件・30更新（17種のROM）で #1107 と同じゲーム結果。4体同時選択の更新本体は15,359 cycles、通常は11,156 cycles。背景は起動時に一度だけ描く。スプライト、動的HUD、音声を加えたゲーム全体の60 Hz達成を示す測定ではない。

## 何を変えたか

- 製品は `main@2fd6dc69d65581f6a7c0acaae8eff98e6dc92d43`。実験の基準は [#1107 統合成果](https://github.com/kkismd/vtlxx/tree/680943644ab37748bee499849395cf50c9dae88c/experiments/maze-product-872)。この段階ディレクトリ以外は変更しない。固定した [game.vtl](../evidence/game.vtl)（9,818 B、SHA-256 `85f4bcc9f744527841a119c32ae81b6cc2a0628ff113d629c155833717ff54ae`）、[各tail](../evidence/tails.json)、[ゲーム期待値](../evidence/oracle.json) のdigestを照合して直接読む。旧コンパイラ、ゲーム再生成、後処理パッチは使わない。
- [background.vtl](background.vtl) の描画手続きを定義し、既存tailのゲーム初期化の**前**に `bginit=()` を実行。I/X/Y/Aは初期化のみの作業Cell。ゲームstorageは読み書きせず、入口・出口の値stack深さは0。従来の初期値・実pad/固定入力・死亡優先の事前検査をそのまま実行し、その後にだけNMIを許可する。ゲーム本体・turn・通知・待機順は不変。有限tailだけ最終公開後に bit 1 が立たない通知byteを待つ専用idleへ入る（正常帰還時のhaltによる描画OFFを回避）。boot/padは元の無限loop。[costのtail差分](evidence/cost-tail.diff)。他全条件の差分も再現時に出力する。
- NROM-256、水平mirroring、nametable 0、スクロール(0,0)、BG pattern table 0。唯一の `.MAZE`（16×14、0=壁131、1=通路93）から各論理セルを同一タイル2×2に拡大。固定BGのタイル対応と実CHR-ROMの先頭48 Bは下表。残部は0、全長8,192 B、SHA-256 `8dc04c0435fc641f3e633631d35ee53d531b5433c334eb1c350886d205b46d34`。パレットは `0F 01 21 30` の8組（$3F10/14/18/1Cのaliasも同値）。属性64 Bは全0、全象限BGパレット0。

|タイル|意味・枚数|下位plane 8 B|上位plane 8 B|
|---|---|---|---|
|0|HUD空白 64|すべて00|すべて00|
|1|壁 524|FF 88 88 88 FF 22 22 22|FF 00 00 00 FF 00 00 00|
|2|通路 372|00 00 00 10 00 00 00 00|すべて00|

## 検証

[run.py](run.py) は毎回、正式CLIでソース→ROMを生成し、実linkのラベル・vector・2個のpatch済みoperand・実際の2表へのJMPとdriverのJSRから各手続きのPCを求める。製品の正式runnerで各150フレーム実行、0件/skipや完了markerの不在では成功しない。実PPUの結果を期待に転記せず、固定した元の `.MAZE` から座標で期待値を算出する。

1. RESETの2 VBlank待ちとRAM初期化の後、NMI/描画OFF・VRAM増分1でpalette 32 B、$2000..$23BFのタイル960 B、$23C0..$23FFの属性64 Bを順番に書いた。独立観測器 [bg-check.lua](bg-check.lua) はPPUADDR/PPUDATAで**全1,056回**の番地・値・回数を確認。既定0と偶然同じHUD/属性の初期化漏れも区別する。左上は論理座標(x,y)なら $2000+64y+2x、例えば壁(3,2)は$2086、通路(2,3)は$20C4。2×2の全4箇所、下2行$2380..$23BFを含むVRAMとpaletteを実際に照合。CHRは実ROM末尾8 KiBと照合する。
2. 古いPPUSTATUSを読み捨て、新たなVBlankの成立を専用bit待機で読み取り、そのフラグ消費後に再度latch reset。VBlank中にCTRL=0→SCROLL=0,0→MASK=$0A（左端含む背景のみ）→CTRL=$80。costでは有効化はframe 14、scanline 241、dot 142。最初のNMIは**同じframeではなく15**で、続いて各frameに1回。初期化以後はPPU書込み・status読取り・DMAなし。CPUの$0200..$02FFはRESETの$FFを維持、実PPU OAMの初期値は仮定しない。
3. #1107の [元のLua観測器](../observe.lua) と独立ゲーム期待値を再利用。更新完了と公開時にstorageの全25 Cell・深さ0を検査、padのstrobe 1→0・8読取り・$80 snapshot、合成死亡優先（phase=2、event=16）、通知→RTI→正しい復帰先・A/X/Y/P/SPを維持。強制遅延中と公開時のPPU背景も不変。7回の古いNMIを蓄積せずclearし、新通知1回で1回だけ公開。有限条件では2フレーム先にも背景・専用idleを確認。背景とゲームは通常側に属し、NMIは$0610への通知だけ。$0611/$0612は従来のmarker用。
4. 実装時の負対照はcostソースの静的列読出し後の `+1` を `+2` にしたものと、末尾の明示0書込みを128→127回にしたもの。同じ正式CLIでそれぞれ作成し、各ROMは即値1 byteだけ変化（観測PCは同じ）。前者は `BG write 32 $2000 got 2 want 1`、後者は `bginit` 終端で1056回を満たさず失敗する。ゲーム規則や画像の画素完全一致に依存した負対照ではない。

## 区間別のCPU実測

下表の更新1は **NMI enableのバス書込み→最初の公開**（通常の公開間隔ではない）。更新2は**前回の公開書込み→次の公開書込み**。フレーム番号はPPU、wallと内訳はCPU。gameはJSR開始から呼出元復帰まで、padはsample入口〜RTS（外側JSRはdriver）、NMIは割込進入7 cycles〜RTI完了。待機はsyncのbit待機命令列だけ、lateはdoneからの復帰後〜sync呼出前の挿入ループ。いずれも割込時間を除き、driver/syncの残りの実行区間を別に計時し、6成分の和がwallと一致することを各回で検査した。

|条件・更新|PPU frame|wall|game|pad|NMI|driver・sync非待機|bit待機|挿入遅延|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|cost 1（4 NPC同時選択）|14→15|29,813|15,359|0|60|104|14,290|0|
|cost 2（通常）|15→16|29,785|11,156|0|60|110|18,459|0|
|pad 1（実入力）|14→15|29,815|15,359|193|60|199|14,004|0|
|pad 2|15→16|29,779|11,156|193|60|208|18,162|0|
|late 1|14→22|238,286|15,359|0|480|104|7,734|214,609|
|late 2|22→30|238,236|11,156|0|480|110|11,881|214,609|

- costのゲーム本体は #1107 の通常11,156/ピーク15,359と同値。#1107のピークwall 15,419には割込60が含まれたが、今回は同じピークの**本体中**には割込なし。#1111のCPU待機は有効仕事でもVBlank余りでもない。約29,780 cyclesのNTSC全フレームに約2,273 cyclesのVBlankが含まれる。描画ONの奇偶フレームとCPUポーリング位置により公開間のcycle数は厳密定数ではない。
- 起動時cost: RESET入口→driver入口74,073、driver→bginit入口426、BG初期化282,689（入口からRTS完了）、初期化後→enable 27,613 cycles（旧初期状態準備とVBlank待ち等）。これらは上表のwallに含まれない。画像は起動後も固定であり、毎フレーム同じVRAMを再転送していない。
- [全条件のsource/ROM/diff SHA](evidence/roms.json)、[代表ログ](evidence/representative.log)、[時間内訳](evidence/timing.json)。遅延を除く17条件28更新は1 PPUフレーム差（最初はenable基準）。強制遅延2更新は各8フレーム差で、仕様通り更新を取り戻さない。

## ROM/RAM・再現

[costの実map集計・PC・手続サイズ](evidence/resources.json)。生成arenaは5,195 / 24,576 B（残19,381 B、#1107比+392 B）。従来ゲーム手続3,626 B、新旧ドライバ用手続553 B、手続を呼ぶトップのdriver 106 B、静的データ480 B、その他430 B（チャンク・初期値・呼出等）。正式cross実体は9,914 B、host ENTRY/CODE/RODATA/BSS = 78/8,221/69/4,227 B、target CODE/RODATA/BSS = 1,536/10/527 B、共有を含むZEROPAGE 108 Bで #1107から不変。target BSS $0300..$050E、$0610..$0612は非重複。追加RAMなし。costの値stack最大は初期化2・公開区間4 / 16、HW SP観測最小はそれぞれ$F3と$EB。全経路や任意割込位相の上界ではない。

Linux x86_64、Rust/Cargo 1.100.1、cc65 V2.19 Git `555282497c3ecf8b313d87d5973093af19c35bd5`、Python 3.12.16、Mesen Agent v0.1.0（release archive SHA-256 `bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2`）。ca65/ld65をPATHへ、MESEN_AGENTに実行ファイルの絶対パスを設定。checkout rootから：

```sh
d=experiments/maze-product-872/render-bg-1111
python3 "$d/run.py" ../maze-bg-proof
diff -r "$d/evidence" ../maze-bg-proof/evidence
```

出力先は新規directory。各条件の合成source、tail差分、実ROM、link map/labels、check.lua、trace.txt、costの実画面 `screen.png` とCLI digestも作業出力に残る。costのROM SHA-256 `b4ac3f38908dc4a6df6457dfddb54180333c09e10525b936baa7de32e52e17e8`、実装側debug CLI `57fa63e368634b5b84ef2b78916f6ca10c95f4cb206cb4f7ce2c774ad992d780`（後者はビルドパス依存）。workspaceのfmt・Clippy全target警告エラー・locked通常テスト418成功/失敗0。純粋ゲームのRust/raw/sim65は本体・正式製品とも不変なので [#1107の検証記録](../README.md) を再利用した。実機、Windowsネイティブ、全IRQ/NMI位相、動的描画と音声を含む期限は未検証。
