# 1体の1px移動 (#942)

[#940](https://github.com/kkismd/vtlxx/issues/940) 第2工程。合法な8×8矩形の左上を、指定された方向に1pxだけ動かす。地形は [#941 の候補C](../terrain/README.md)。地図や手続きはコピーせず、`python3 ../terrain/terrain.py --source C` の出力に [move.vtl](move.vtl) を続ける。基準は実験branch `b2cf7b3ebc93dd1def358e4215a6a23796f4271e`、[独立期待値](expected.txt)を固定したcommitは `a6a6eb3d0f7a209fce1cc68b031558ed3e2db9aa`、実行した実装は `117fc2e947449b77d2fee5d1c114b288bfba426a`（tree `aef5e21aaf93f99376b0c5d56c995813dcec9632`）。

## 手続きと正本

1pxだけ軸方向に平行移動すると、元の矩形と重ならない部分は進行側の幅1pxの辺だけ。辺の端から端は7pxなので、16px周期のタイル境界を2本横切れない。したがって合法な開始矩形、静止地形、1px軸移動という前提の下なら、辺の両端が通路であることが必要十分。斜め移動や壁の中からの脱出には一般化しない。

|呼出|値stack・状態の契約|作業Cell|
|---|---|---|
|caller → move|`(x y dir -- x' y' success)`。callerが方向0上/1右/2下/3左を保証。storage非参照・非更新。成功なら候補左上、拒否なら元位置。端点は返さない。|direct X/Y/D/P/Q/S、transitive に W/V/T。X/Y は元の座標、P/Q は16bitの候補。|
|move → tile|`(px py -- pass)`。上は左端→右端、右は上端→下端、下は左端→右端、左は上端→下端。最初の壁で打切り。|W/V/T と、生存する X/Y/P/Q は非重複。Dも退避しない。|
|caller → accept|`(x' y' success --)`。caller側の [accept](owner.vtl) が R/C/B の順に取り出す。唯一の書戻しは `%=R [ @=.POSX,B @=.POSY,C ]`。拒否で同値を再度storeする経路もない。|B/C/R。座標・方向の唯一の正本は .POSX/.POSY/.DIR の3 storage Cell。I/J と .OTHER は検証用non-owner。|

callerは呼出時に正本を読み、入力方向の変更は次の要求を与えるときだけ。`move` の後は D やその他の作業Cellから状態を復元しない。caller LiveOut (I/J、番兵、prefix) と MayWrite に交差なし。結果受領先B/C/Rとcalleeの作業Cellも非重複。全Cell退避、private scratch storage、RAM上の地図は不要。

**値stack（静的）:** prefix 1を置くfixtureでは3引数生成/3値返却とも深さ4。D/Y/X消費後は1、比較の2項は最大3。端点の呼出で第1座標を置いた状態から第2座標 `Q+7` を計算すると4、tileへ入る時点で3。tileは座標を両方消費してからCの式を計算し、prefix込みで3以下（[#941](../terrain/README.md)）。1点目の返値はIFで消費してから次へ進む。正常/早期拒否でいずれも深さ4に戻り、acceptによる結果消費後は1。書戻しはindex/valueを加えて3以下。主要経路のpeakは4/16 Cell（検証出力のPEEKは別にアドレスを一時push、return直後を観測すると5）。6502の物理return stackとは別で、今回の物理SPは未測定。

## 正しさ

[check.py](check.py) は固定地図の文字から通路ピクセル集合を作り、すべての開始位置と候補について**全64ピクセル**を直接調べて、先に固定した期待値と照合する。実装の2点判定や地形添字を期待値生成に流用しない。その後、正式6502 frontend/runtime のsim65 CLIで11単体ケースと同一正本による連続5歩を実行し、各歩の書戻し前後を全フィールド照合した。

- (24,20)から右: 判定辺のxは32だが、返す左上は(25,20)。拒否2種は(24,25)で下端(32,32)のみ壁、(24,41)で上端(32,41)のみ壁。
- 連続方向1,1,2,0,3は正本(25,20)→(26,20)→(26,21)→(26,20)→(25,20)。途中の再初期化なし。要求方向を変えるだけで、直角転換の許可やAIによる選択はしない。
- 1歩あたりstdoutは2行。[生出力](evidence.txt)の1行目は `depth+1,oldX,oldY,dir,I,J,other`、2行目は `returnedX,returnedY,success,ownerX,ownerY,dir,I,J,other,depth+1,poppedPrefix,depthAfterPop+1`。残り深さ4→1→0、prefix=$1234、I=7/J=9/.OTHER=$2345。move自体にstorage read/writeなし、acceptの書込みは上記の共通分岐内の2文だけであることをソースでも確認した。
- 呼出回数は別ビルドで、同一tile本体を `inner` と呼び直し、同じABIの `tile` がKを加算してからinnerを呼ぶ。3結果と回数を同時照合。周期測定用sourceにはcounterなし。

## 単位費用

|同一条件の右移動|地形呼出|cycles|
|---|---:|---:|
|境界横断成功 (24,20)|2|8682|
|最初の点が壁 (24,41)|1|5455|
|2点目が壁 (24,25)|2|8819|

[生カウンタ・生成番地](cost.csv)。対象はリテラルの3引数、moveへのJSR/復帰、3結果のR/C/Bへの消費。sourceコンパイル・arena dump・rt_initはrunとskipに共通。空callerのrun−skip=16をさらに引き、dispatchと外側のreturnを除外した（例: 2423965−2415267−16=8682）。方向や正本の読出し/永続反映、検証出力、NMI待ち・描画なし。同一バイナリでrun/skip/検証modeの生成arenaが同じことを確認した。比較した3例は呼出側のリテラルだけが異なる。最初で拒否できればこの実例で2点目拒否より3364 cycles少ない。1回のmove全体の費用であり、地形単体費用の2倍やゲーム更新費用とは同一視しない。

生成arenaのmoveは **495 B**（$34EE..$36DC、末尾RTS含む）、計測callerは40 B。候補Cの再利用分はtile 194 B、地図224 B＋XCOL 256 B、表2個を飛ばすJMP計6 B。$34EDは定義間の空トップレベルchunkのRTSでtileにもmoveにも含めない。手続き境界は生成driverの実際の各JSR、callerからmoveへのJSR、各範囲末尾のRTSで照合。move自身の新規静的データ・追加物理RAMは各0 B。A–Zは既存Cellの一時利用。callerのゲーム状態は既存@内3 Cell=6 B、番兵は観測専用にもう1 Cell。測定器のRAM/コードはゲームの要求ではない。[map抜粋・実行イメージSHA-256](evidence.txt)。

## 再現

Debian 13 x86_64、Python 3.12.16、cc65 release V2.19（ca65/ld65/sim65は V2.18 Git 5552824）。ca65, ld65, sim65 と sim6502.lib を使える状態でrepository rootから実行する。Python `-O` は不可。

```sh
export PYTHONDONTWRITEBYTECODE=1
p=experiments/maze-game-872/move
out=$(mktemp -d)
python3 "$p/cost.py" "$out" &&
diff -u "$p/cost.csv" "$out/cost.csv"
```

cost.pyは毎回独立期待・正式6502 `check` を先に行う。正しさだけなら `python3 "$p/check.py" "$out/check"`。生成したsource、実行image、map、labels、正しさのstdoutと測定用arenaはoutに残る。厳密なcycle一致は計測の再現目安で、ゲームの受入条件ではない。

#874向け記録: 正しさ試験は初回通過。測定は初回、#941の1定義専用runnerが2定義driverを拒否し、値を採用しなかった。2定義用の観測側のみを修正し、空caller較正、3値・深さ・生成範囲確認後に測定し直した。別出力先でもCSV再現。4隅版との速度比較、#942のNES起動、実機・Windows、全ゲーム/60Hzは未確認。#941の[候補Cの正式NES RESET証拠](../terrain/nes-evidence.md)は地形だけの既存結果で、今回の移動をNESで実行した根拠にはしない。
