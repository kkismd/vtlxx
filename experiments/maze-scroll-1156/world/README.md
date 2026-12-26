# G1a: 横長迷路の地形と1px移動核

対象 [#1177](https://github.com/kkismd/vtlxx/issues/1177)、採用 [#1176](https://github.com/kkismd/vtlxx/issues/1176)。固定版・実験の出発点は `caad3d7d8d4c28bfa2215e613f5587b0f17682f8`。これは移動核のみの実験で、固定版の置換でも遊べる横スクロールゲームでもない。

## 後続からの使用

`terrain.txt` が48×14の行データ（1=通路）。`verify.py --tables` の標準出力の直後に `kernel.vtl` を連結して使う。3列名 WEST/MIDDLE/EAST と通常手続き5個、整数名は追加しない。カメラ・表示面・storage・PPU・APU・NMIに依存しない。pixel は0始まり。world Xは全幅、Yは高位0。方向0/1/2/3は上/右/下/左。byteの方向・残距離・フラグも呼出側で零拡張する。W/Vは点、X/YとP/Qは物体の左上で同一視しない。

| 手続き | 契約・呼出先で生存する値 | 直接 MayWrite（Cell単位） | 呼出を含む追加 MayWrite |
|---|---|---|---|
| tile | ( -- )、W,Vを保存し全幅T=0/1。WH>2/VH!=0/VL>=224はstatic read前に返る。 | T | なし |
| move | (x y dir -- x′ y′ success)。合法な8×8 actor左上(0..760,0..216)と方向を受取る。2角のtileを呼ぶ間もD、元X/Y、候補P/Qと使用中のW/Vは生存。2角目は必要な時のみ。失敗なら元の2値と0。 | D,Y,X,P,Q,W,V | T |
| option | ( -- )。候補W/V、方向M、近づくflag R、逆方向D。tileを呼ぶ間はW/V/M/R/D/N/Oと選択元X/Y/I/Jが生存。通路なら非反転2+R、反転1。前回より高順位の場合だけN/O更新。 | R,N,O | T |
| choose | ( -- )。合法中心X/Yと目標I/J、現在DからNを返す。Dは逆方向に変わる。optionを呼ぶ間はD/X/Y/I/Jを保ち、N/Oのみ候補間で累積。上→右→下→左、同点先勝ち、なし4。 | D,N,O,W,V,P,R,M | T |
| step | ( -- )。A/B左上、C方向、H残距離、I/J目標、G途中反転の指示。A/B/C/H/Gが結果、I/J,K保存。H=0でchoose中もA/B/C/Hは生存、I/Jは入力。P/Qはchooseから戻ってから定義。選択不能時G=0、元状態のまま。途中はtile/chooseを呼ばず1px、反転時C^2 / H′=15−H。 | X,Y,D,E,F,P,Q,A,B,C,H,G | N,O,W,V,R,M,T |

すべて既存の値stack prefixを保存、storage読み書きなし。表添字は下位Xの上4bitを列・Yの上4bitを行に合成。3×256 B中、96 Bの行14/15 paddingは0で、範囲外座標の代用には使わない。幅をまたぐX/Iの演算と比較は合法な0..767上の全幅演算。moveは上下左右の端を加減算前に検査する。stepの途中入力は、すでに通行可能と認証された16px区間にいることが前提。

## 再現

repository rootで、固定のcc65 V2.19 (5552824)、Rust/Cargo 1.101.0、Python 3、`MESEN_AGENT` にMesen Agent v0.1.0実行ファイルを指定する。ピン・配布archive照合手順は [正式NESテスト](../../../crates/vtlxx/tests/fixtures/nes/README.md)の通り。Pythonの追加packageなし。

```sh
cargo build --locked -p vtlxx --bin vtlxx6502
D=experiments/maze-scroll-1156/world
python3 "$D/verify.py" --measure --negative
# 再利用する場合
python3 "$D/verify.py" --tables > /tmp/world.vtl
cat "$D/kernel.vtl" >> /tmp/world.vtl
```

runnerは一時ディレクトリのゼロCHRとsourceを正式 `vtlxx6502 world.vtl -o world.nes` からNROM-256（垂直ミラー）へコンパイルする。MD5などの簡略値ではなくSHA-256は [results.json](results.json) に保存。ランダム入力なし。各ROMの期限360フレーム、外部90秒、Luaエラー/完了マーカー欠如を拒否。compile既定上限は設けず、`--measure` だけ明示上限を二分探索し、成功する最小設定の1手前を実消費cyclesとする。

- 行データを#1176の正規化SHAで照合。全672セル＋96 paddingを**実ROMの表**から行/列に逆変換して検査。独立4近傍グラフは318通路・単一連結、外周閉鎖、両境界の通路行がそれぞれ1/5/11。ROM照会は代表点（全672点の実行ではない）。範囲外での表read 0回、有効tileでは正確に1回を観測。
- `oracle.py` は行列から計算し、moveは先端の**8点全部**、chooseは各候補と元位置のManhattan距離で選ぶ。左右両境界の開口/壁、全幅ゴール、厳密中点、同点、途中・反転・選択不能を比較。例えば (29,24) から下は左端が通路でも右端が壁なので失敗。(4,4) は候補なし専用の合成入力であり合法spawnではない。
- `fixture.vtl` は有限の検査入力と連続歩行を駆動する。測定用ポート $0600/0601 は**fixtureのみ**。observerが各独立ケースの入力Cellをセットし、それ以外は非零値で初期化する。戻り値、保存Cell、2段の異なるprefix、kernel呼出の深さ/生存値、storageへのwriteなしを実行時に検査。連続歩行ではobserverは座標を**注入しない**。16回上→720回右→720回左の各戻り値とordinalを全1,456点で照合、tile 2,912回。行11往復は全地形・自然ゲームの証明ではない。
- 負対照は正常版とは別の正式CLI生成ROM。中域を西表で読むと (260,20) のTが1→0、右へ進む候補で上位carryを捨てると (255,20) の戻りXが256→255、失敗時に候補を公開すると境界の壁でXが255→256。すべて該当ケースで期待どおり拒否する。

## 費用と適用範囲

固定版は同じcommitの公式 `maze.vtl` のMAZE/XCOLおよびtile〜stepを改変せず抽出し、同じ有限driverで比較。固定版・横長版の地形が一致する中央寄りの局所入力を使用。計測は関数の実入口から呼び出し元の次命令直前まで（自身のJSRを除きRTSと内部呼出を含む）。親子の時間は重複するため足さない。

| 同じ入力の費用 (CPU cycles) | 固定 | 横長 |
|---|---:|---:|
| tile (20,20) | 48 | 99 |
| move (20,20)→右、tile 2回 | 552 | 1,399 |
| choose (84,20), 現在右, goal(84,60)、option 4回 | 738 | 3,015 |
| step 同条件・中心 (choose 1回) | 1,180 | 3,217 |
| step (85,20) で右へ継続 (choose/tile 0回) | 643 | 398 |

固定optionは地形参照を重複して内包するのでchooseのtile呼出0回。横長は4回。新しい行1の左右横断: X255→256 **1,417**、256→255 **1,159**、511→512 **1,421**、512→511 **1,177** cycles（各2 probes）。全幅化・範囲検査・共通tile呼出により代表中心選択の費用は増加、途中stepは低下。値はこの配置・コードの測定でゲーム全体の時間ではない。

| 構成 | 固定 | 横長 |
|---|---:|---:|
| 核だけの完成arena / 同compile cycles | 1,599 B / 1,127,823 | 2,077 B / 1,018,992 |
| fixture込みarena / 同compile cycles | 1,994 B / 1,313,553 | 2,472 B / 1,204,687 |
| 核の静的列 / 核手続き | 2 / 5 | 3 / 5 |
| fixture込み静的列 / 手続き | 2 / 12 | 3 / 12 |
| fixture実行中の値stack peak（prefix 2込み） | 5 / 16 | 5 / 16 |
| fixture実行中のhardware stack最深**書込番地** | $01F2 | $01F0 |

両者のarena差+478 B、追加予約RAMなし。新しい永続バッファ/Cell/spillはなく、既存のCellと値/CPU stackを使う。compile cyclesはコメント・表の文字列表現も含むためコンパイラ自体の速度比較ではない。全呼出回数・min/max・生成物/ソース識別子はresults.json。Linuxでworkspaceと既存正式NESテストを確認。実機、任意IRQ/NMI、Windows、全ゲーム状態、描画/音声/全負荷60Hzは未検証。次段に引き継ぐのは核APIと費用でありゲームの採用判断ではない。
