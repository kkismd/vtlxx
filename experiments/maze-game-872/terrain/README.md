# 地形参照の単位実験 (#941)

[実験Tracker #940](https://github.com/kkismd/vtlxx/issues/940) の第1工程。[#941](https://github.com/kkismd/vtlxx/issues/941) の固定地図を正式 VTLXX の通常手続きで読む。製品、正式テスト・CI、ゲームの状態、main は変更しない。前提製品は main `2514e9f2389db20c8207c06dca3af49133dfa35c`。同じ基準から地図と期待値を候補より先に固定した commit は `d250e6f1f8fd10c4eeea95912553f4ba9bae913c`。

## 何を照合したか

[maze.txt](maze.txt) は上から14行、各行左から16タイル。1タイル16×16 px、1=通路、0=壁。独立期待値 [expected.txt](expected.txt) の順序は、指定18点、追加6点、8配置×4隅（左上、右上、左下、右下）。各値を地図に重ねた矩形から直接再照合し、表生成や候補の添字式から期待値を作らない。合法5配置はすべて1111、(36,36)は0000、(28,36)は1010、(28,28)は1110。X/Yの15→16・31→32、上位byteを落とすと通路になる (272,16) と (16,-240) も区別する。

正式sourceの生成入口は `python3 terrain.py --source A`（B/Cも同様）。出力は静的列と `tile` のみで呼出側から独立している。`tile=(x),(y)` 相当の呼出で先にx、次にyを積み、手続きでV、Wの順に取り出す。signed 16bit の4つの検査から不正時は共通の0返却へ分岐する。したがって、不正時には添字計算も静的列の読み出しも行わない。有効時のみ次を評価し、.MAZE の1 byteを1 Cellで返す。

|方式|有効時の添字|静的payload|
|---|---|---:|
|A|((V/16)*16)+(W/16)|224 B|
|B|.YROW(V)+.XCOL(W)|704 B|
|C|(V&240)+.XCOL(W)|480 B|

tile から他のユーザー手続きの呼出はなく、ソース上の直接・間接書込集合は W/V/T のみ。ゲームstorage、I/J、結果観測用Rには書かない。値stackの静的見積りは prefix 1 Cell を含め、call 入口3、V/W取り出し後1、各比較の2オペランドを積んで3。Aの添字では行オフセットを残しつつ W と 16 を積むため4。Bは第1表の値と第2表の添字、Cはmask演算または行オフセットと表の添字で最大3。byte読出しは添字を結果に置換し、正常・範囲外とも返却は prefix+1。全候補で16 Cell以下（6502の物理return stackとは別）。

正式6502 frontend/runtime をリンクした sim65 CLI で、各方式とも固定56呼出と正常/範囲外の保持2呼出を確認した。結果をRで取り出し、prefix=$1234をpopする前後の深さ1/0、I=7,J=9,storage[0]=$2345の不変を独立照合。深さを読むPEEK中はアドレスが1 Cellあり、観測値自体は2/1となる。

## 費用と次工程への推奨

|方式|通路(20,20) cycles|壁(36,36) cycles|範囲外(-1,20) cycles|tile CODE|静的payload|表を飛び越すJMP|3項合計|
|---|---:|---:|---:|---:|---:|---:|---:|
|A|6001|6001|784|195 B|224 B|3 B|422 B|
|B|2727|2727|784|203 B|704 B|9 B|916 B|
|C|2771|2771|784|194 B|480 B|6 B|680 B|

**次工程にはCを推奨する。** Aより有効経路は3230 cycles短く、ROM使用は258 B増える。最速のBと比べると44 cycles（1.6%）遅いが236 B小さい。この比較の範囲外ケースはX負の早期returnのみ。他の不正値の全経路が784 cyclesという意味ではない。採用決定は #942 の着手前レビューに委ねる。

[measure.csv](measure.csv) は9条件の生カウンタ・生成hex・番地、[measure_map.txt](measure_map.txt) は計測用linkの根拠。#928の方式をこの呼出に限定し、公式6502 frontendの出力を無変更で用いた。検証modeで同じcallerの結果Rと最終深さを先に照合。計測対象は定数x,yを積む処理、生成tileへのJSR・復帰、Rへの結果消費。コンパイル・dump・ランタイム初期化は同一imageのrun/skipに共通で相殺し、空callerの差16 cycles（346170−346154）を引いて計測用dispatchとcaller復帰を除く。表を飛び越す初期化、NES待機、marker・結果出力の費用は含まない。各入力は同じバイナリ・同じsourceのrun/skip対で測定し、候補間の生成番地は異なる。CODEはtile本体（末尾RTS含む）で、呼出側や全候補共通の実行系・driverは含まない。payloadは生成arena内の実際の表の開始/終了から照合。表ごとのJMP 3 Bは別計上した。これは固定サイズのNROMファイルが236 B縮むという主張ではない。

## 正式NES ROM

方式Cのみ。製品CLI `vtlxx6502 --target nes-nrom`、既存formal.chr、Mesen Agent v0.1.0を使用した。実際のlink mapでターゲットBSSは $0300..$050E。$0610..$0612 はZP・物理stack・OAM・runtime BSSと非重複。RESET $8641 → driver $A337 → tile $A1E1 を2回通った。書込順は A5/C3/69 の事前初期化、通路01、壁00、完了5A。最後に通常halt $8635・A=00。初期RAMの0は根拠としていない。ROM SHA-256: `a8ebe7b13887acd4f96903d475f34540d8b1c5a8fc2e70d3914158a7e6898350`。

## 再現（repository root、Python の -O は使わない）

Debian 13 x86_64、Python 3.12.16、Rust/Cargo 1.100.1、cc65 release V2.19 (5552824、ca65/ld65/sim65 の表示は V2.18)、既存の [NES fixture](../../../crates/vtlxx/tests/fixtures/nes/README.md) 指定のMesen Agent v0.1.0。ca65/ld65/sim65 とsim6502.lib が利用できるようにする。MESEN_AGENT は固定版実行ファイルの絶対パス。NESのmap取得用ld65 wrapperはPOSIX用。次の3工程を順に実行する。

```sh
export PYTHONDONTWRITEBYTECODE=1
p=experiments/maze-game-872/terrain
out=$(mktemp -d)
python3 "$p/terrain.py" --check "$out/correctness" &&
python3 "$p/measure.py" "$out/measure" &&
diff -u "$p/measure.csv" "$out/measure/measure.csv" &&
CARGO_TARGET_DIR="$out/target" cargo build -p vtlxx --locked --bin vtlxx6502 &&
python3 "$p/nes.py" "$out/target/debug/vtlxx6502" "$out/nes"
```

各工程のsource、実行image、map、labels、生の測定・観測出力は指定先に残る。適合の要約は [correctness-evidence.txt](correctness-evidence.txt)。全座標・全入力の実行、全候補のNES起動、実機、Windows、割込み・描画同期、ゲーム全体のC/D方式や60 Hz成立性は未検証。移動・AI等の後続工程は含まない。

実行対象の実装commit: `59547bd2529ada6fbe37111652d78c7f899d7305`（tree `a32f7ee5db458dc5e2310586a05fa1ba9d23a5e7`）。[NESのmap・実行traceと壁書込み省略の負例](nes-evidence.md)。
