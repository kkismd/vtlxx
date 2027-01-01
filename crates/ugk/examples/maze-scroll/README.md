# UG05：横スクロール MAZE WARS

[Tracker #1356](https://github.com/kkismd/vtlxx/issues/1356) の [地形 #1358](https://github.com/kkismd/vtlxx/issues/1358)、[移動 #1359](https://github.com/kkismd/vtlxx/issues/1359)、[ゲーム更新 #1360](https://github.com/kkismd/vtlxx/issues/1360)。正式CLIで生成するPRGで地形・自機と4体のNPC・カメラ・発射・命中・勝敗を試せる。正式版は[場面付き入口 `maze.ugk`](maze.ugk)。[現行の上段BG HUD版の計測と再現手順](../../../../docs/validation/issue-1387/README.md)。タイトルからStartで遊び、勝利・敗北後はタイトルへ戻って再プレイできる。

- [正式NES ROMの作り方・操作・画面・実測 (#1362)](scenes.md)
- [即プレイの描画回帰入口 (#1361)](display.md)
- [ゲーム更新を呼ぶ、勝利・敗北まで検証する](game.md)
- [移動の書き方、呼出し順と実測](movement.md)
- 以下は独立した地形モジュールの使い方と検証。

## マップを編集・参照する

[terrain.ugk](terrain.ugk) の `row00`〜`row13` に **46列×14行**をそのまま書く。1文字=16×16 px。ASCII の `0` は壁、`1` は床（数字以外はデータの契約外）。幅736・高さ224 px。外壁は閉じ、隣り合う面が共有する1ブロック幅の壁（0始まりの列15・30）には両方とも行1・5・11に開口がある。たとえば行4の列2を `0` から `1` にすれば、左面の1セルだけが開く。

呼出し元のファイル先頭に `#@import "terrain.ugk"` を置く。呼出しの例：

```ugk
world_x = 256;
world_y = 16;
using X { call tile; }
```

`world_x`・`world_y` は呼出し元がセットする符号なし16 bitで、`tile` は変更しない。結果は物理X（床1・壁0）。A/Yは破壊可。通常側のみ。外界（x≥736 または y≥224）は壁。両軸を **word のまま先に**検査するため、端外や負相当値が下位byteと同じ別地点に化けない。合法時、xを4 bit右にずらした列番号は0..45なのでXに収まり、yの行番号は0..13。よって `rowNN[X]` の動的添字は各行の長さ46未満。地形判定・表引きは通常のUGKコード内にあり、ホストがゲーム用の表やコードを生成することはない。

## 保存版の比較条件（UGK の実績ではない）

正本は [VTLXX保存版のソース・CHR](https://github.com/kkismd/vtlxx/tree/e00b63d4ad04a750013e53315db75dbe249e1e5f/crates/vtlxx/examples/nes/maze-scroll) と[同じ版の受入れ記録](https://github.com/kkismd/vtlxx/blob/e00b63d4ad04a750013e53315db75dbe249e1e5f/docs/validation/issue-1307/README.md)。SHA-256:

| 対象 | 保存版 |
|---|---|
| ソース | `18f0b4c8d66915ff04534432b3c5474ddf544df203831c631eadedab807fbbed` |
| CHR | `7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5` |
| 正式NES ROM | `1e6d4b61fe2e64c6893e7a3459660c6c4461897b4401c349acca9969b16da1a9` |

後続の移動・入力・描画で比較するのは保存版の[公開ごとの記録と画面](https://github.com/kkismd/vtlxx/tree/e00b63d4ad04a750013e53315db75dbe249e1e5f/docs/validation/issue-1305)。初回公開を除いた自然勝利は上16更新→右（0始まり399まで）→左、右・左期間は31更新ごとにA。427更新・300点、自然敗北は右保持で233更新・0点（いずれも各更新1 frame）。タイトル・終局・再プレイ、上下8 pxクロップでも7文字が残るHUD、カメラ0→480→0の961公開・28列交換・6 NMIの旧画面保持を区別する。人工の同時負荷36,842 cycles/2 framesは自然経路の最大値ではない。固定版や旧48列を期待値に使わない。

## 生成した PRG を確かめる

[ハンドブックの環境準備](../../handbook/README.md#準備する)と同じ Linux・Rust 1.101.0、cc65 `555282497c3ecf8b313d87d5973093af19c35bd5`、Python 3 + py65 1.2.0。以下は `crates/ugk` から、py65 を入れた環境で実行する。

```sh
d=$(mktemp -d)
ref=e00b63d4ad04a750013e53315db75dbe249e1e5f
# shallow clone にこの版がない場合: git fetch --depth=1 origin "$ref"
git show "$ref:crates/vtlxx/examples/nes/maze-scroll/maze-scroll.vtl" > "$d/reference.vtl"
cargo build --locked
target/debug/ugk6502 compile examples/maze-scroll/terrain-probe.ugk --format prg -o "$d/map.prg"
image=$(find target/debug/build -name compiler.bin -print -quit)
python3 tests/probe_ug05_terrain.py target/debug/ugk6502 "$image" "$d/reference.vtl"
```

[検証器](../../tests/probe_ug05_terrain.py)は SHA を照合した保存版のASCII列から期待値を採り、上の[入口](terrain-probe.ugk)から正式CLIで生成し直す。32 KiBのPRGを独立NMOS 6502の `$8000..$FFFF` に置き、ターゲットRAMの入力4 Bだけに各x,yを与え、SP=`$FF`、10進補正なしで `$8100` の起動JSRから走らせる。`main` (`$85A6`) が本物の `tile` (`$8484`) を呼んで戻った `$8103` でXを読む。タイル値・分岐先・幾何計算の注入、RESET/NMI/PPUの模倣はない。CPUからの書込みは手続きのlocal 2 Bと実stack 4 Bだけに限定し、入力の保持も検査する。

644セル全ての四隅と中央（3,220点）、x=255/256・511/512・735/736、y=223/224や両軸の端外・高byteを含む154点を照合。312床全連結、共有壁の開口6か所、外壁をCPU結果からも検査する。別ソースで(2,4)を開いて再コンパイルすると644セル中心のうち1個だけが床に変わる。さらにxガード欠落相当で(4112,16)、yガード欠落相当で(16,272)が床に化ける例、および共有壁(30,5)の閉塞をそれぞれ実コンパイルして識別する。

| このカーネルで測ったもの | 値・条件 |
|---|---|
| 生成PRG | コンテナ32,768 B。ユーザー生成範囲 `$8200..$85A9` は938 B（地形644＋手続き294）。別に固定RESET 52 B・runtime 89 B・vectors 6 B。予約領域の隙間は実使用量に含めない。CHRなし。 |
| ターゲット記憶 | ユーザー通常RAM 6 B（座標4＋非再入手続きのlocal word 2）、ユーザーZP 0 B、OAM 0 B。NMIなし。通常入口内の最大同時JSR段数 F=1、スタック上界2+2F=4 B、観測最深SP=`$FB`。 |
| ターゲット時間 | 上記3,374点で38..245 cycles。起動JSR、mainのJSR、tileとmainのRTSを含む。外部RESET・終了処理は除外。ゲーム更新時間や60 Hzの根拠にはしない。 |
| コンパイラ | 製品イメージ6,065 B、内部ZP 119 B。平坦ソース2,407 B、コンパイラ入口から成功通知storeまで768,683 cycles・実stack最深10 B・共有作業域の書込み先206 distinct B（最大同時生存ではない）。独立実行した同じコンパイラの32 KiB出力と正式CLIの出力が全バイト一致。 |

この段階では統合ゲーム・映像・音・勝敗・実機RESET・Windowsネイティブは未検証。[次工程のTracker](https://github.com/kkismd/vtlxx/issues/1356)では本モジュールをimportし、保存版のゲームの参照条件とは別に、UGK版で実際に観測した範囲を記録する。
