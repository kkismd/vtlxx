# #999 段階B：座標演算・地形判定を固定C3で8bit化

同じ5体・2弾を更新する代表NESで、段階Aから通常 **60,400→43,989 cycles**、4 NPCが同時に方向を選ぶピーク **132,603→81,530 cycles**。生成ゲーム本体は241 B小さい。どちらもNTSC約29,780 cyclesの1フレームには収まらない。#994の実験限定ADR #997に従った段階別の比較であり、製品への採用判断ではない。

後続の入力は [coords.vtl](coords.vtl) または `measure_coords.game()`。Aは変更していない [state/state.vtl](../state/state.vtl)。[差分](coords.diff)を `patch -o /tmp/coords.vtl experiments/byte-first-875/state/state.vtl experiments/byte-first-875/coordinates/coords.diff` で適用してもBと一致する。

## 座標の所有者と有効範囲

内部tileの入力は整数Cell 2個、X=0..255、Y=0..223、結果は通路1／壁0。従来の任意signed引数を拒否する責任はcallerに移し、外周に壁があることには依存しない。tileの全幅pop V=Y, W=X、T=(V&240)+.XCOL(W)、.MAZE(T) は不変。返った後のW/V/Tは保持できない。ゲームの25 Cell配置、stack ABI、処理順は不変。

|経路|wrap前の保証・一時値・保存値|
|---|---|
|player→move→tile|元の合法8px box左上X≤248、Y≤216。上Y≥1、右X≤247、下Y≤215、左X≥1のみ候補PL/QLに1px反映。他軸+7は元のboxの中。2先端の順は、上は左→右、右は上→下、下は左→右、左は上→下。probe用WL/VLはtileごとに作り直す。第1点が壁なら第2点なし。拒否時は元のXL,YL,0、成功時は候補PL,QL,1。X/Y/P/Q/Dはtileをまたいで生存。|
|actors→actor→step→choose→option→tile|候補中心の±16は、上Y≥16、右X≤239、下Y≤207、左X≥16のときだけ作る。範囲外はその方向だけskip。WL=移動軸の候補、PL=中点、QL=目標が中点を厳密に越えた0/1。上下左右の**評価順は上→右→下→左**。selectorからzero-extendし、optionはR/Mを全幅でpopして残るXYをtileへ渡す。X/Y/D/I/Jは保存、N/Oだけ意図して更新。逆方向ペナルティ、同priority先着、候補なし4を維持。|
|stepの移動|中心はchooseで選んだ合法な隣接中心との区間、途中は既に認証された同一区間。正順でも反転でも両端間の1pxであり8bit端を越えない。A/B/C/Hをchooseの外に保ち、戻ってからPL/QLを定義。7引数→5戻りの位置・方向・残歩・成功をselectorからzero-extend。停止時も元の値。H/E/Fの制御は従来どおり。途中にmoveもtileも呼ばない。|
|shots→fire→tile|空き弾slot、発射元liveの順に判定。合法boxの+4はX=4..252、Y=4..220。JH=0を残し、添字はWL、XL/YLをtileと既存hitの両方へzero-extendする。tileが壁なら座標非公開。通路ならevent・座標・方向を置いてhit、該当時だけimpact。J/X/Y/Kは必要な呼出しをまたいで生存。|
|shots→advance→tile|1歩ごとに左X=0／上Y=0、右X=255／下Y=223を増減前に拒否。範囲外または壁ならliveだけ解除し、その歩の座標を公開しない。同更新で既に成功した歩は残す。X/Y/D/N/KをW/V/Tと分離。tile後に偶奇maskを再計算し、成功した軸だけを書き戻してhit→必要ならimpact。hit後の早期終了、scoreの全幅加算も維持。|

追加の永続Cellやspillはない。P/Qの上位はBのmove・choose・stepでは成果として観測せず、selectorで必要な値を渡す。hitは従来の全幅popにzero-extended座標を受け、敵矩形端を全幅で計算する。hit/overlap/nearestの距離・衝突式は変更なし。新しい準備（moveの先端再計算、chooseの範囲・中点・bool、advanceの境界判定）は実測に含む。

## 独立検証

A/Bとも、正式native frontend＋sim65で既存14ケース22更新の全25 Cell、stack深さ2→番兵4660→深さ1、合成死亡優先（phase=2、event=16）を既存独立oracleで検査。#998の上位byteを汚したally／fire／down-shot、score 255→355およびevent累積も両版で回帰。[実stdout](evidence/sim.txt)、[追加の試験](bounds.py)。

* 製品と同じ地図のtile端点、#942の固定16移動、chooseの同点先着・逆方向・候補なし、stepの中心・区間・反転、advanceの四端と壁を確認。弾(30,35)の1歩目(31,35)は成功し、2歩目(32,35)が壁のため(31,35)が残る。
* 計測とは別のB専用sim65ではtileだけを記録stubにして、座標Cellと呼出し順・回数を読む。合法数値域内の合成boxで四方向の移動上限を両側から判別し、255/223の先端、1点目拒否と2点目拒否を区別。Y=224相当を含む範囲外は呼出し0回。W/Vを呼出しごとに汚すため、生存を仮定した2点目は検出できる。chooseでは±16の切替えを確認し、各方向の中点の前・等しい・後（全12ケース）について、optionに渡る4方向のboolを独立の全幅マンハッタン距離で検査。fireの上限+4も実引数で確認。ゲームから到達不能な端は範囲側の単体試験であり、不正引数を受ける新仕様ではない。
* NESは両版を同一shell・固定右128で正式にビルドし、2更新の全状態・stackを既存の地図／ゲーム期待と照合。実機padの再試験ではない。リンクとROM実コードから各版ごとに特定した `JSR game` 直前→復帰先直前だけを比較（入力採取・同期待ちは外）。重なったNMIだけを差し引いた。計数stub・測定命令をROMに含めない。本条件では範囲外候補はなく、choose/tile/hitの実回数も一致した。

|指標|段階A|段階B|B−A|
|---|---:|---:|---:|
|通常（更新2）、choose/tile/hit=0/6/4|60,400|43,989|−16,411 cycles|
|ピーク（更新1）、choose/tile/hit=4/22/4|132,603|81,530|−51,073 cycles|
|ゲーム本体source（コメント込み）|9,567|9,504|−63 B|
|生成ゲーム本体|4,173|3,932|−241 B|
|arena 使用／予約|5,350／24,576|5,109／24,576|−241／0 B|
|値stackピーク、通常／ピーク|8／8|8／8|0 Cells|
|物理SP最小、通常／ピーク（hex）|E9／E1|E7／E7|−2／+6|

通常の壁時計−NMIは60,520−120(2回)→44,049−60(1回)、ピークは132,903−300(5回)→81,710−180(3回)。STA等の個別命令へ全体差を割り振らない。shell 191 B、driver 88 B、表480 B、固定予約は同じ。[測定CSV](evidence/cost.csv)・[観測窓と回数](evidence/trace.txt)・[Aのリンク](evidence/state-addresses.json)・[Bのリンク](evidence/coords-addresses.json)。通常14,209／ピーク51,750 cyclesの予算超過で、60Hz、実機、Windows、全割込み位相、描画・音声を示さない。正式NESの全18条件は #1001 へ残す。

## 再現

#1002統合済みの基点 `9cf49e6518b9734ff2b83195f89ff9e939e369d1`。隔離ビルドは `55d4d2fd33899dec17727fcec0f18bfa318d8b70` に fixed→ordinary→read→write→direct を適用。Rust/Cargo 1.100.1、Python 3.12.16、cc65 upstream V2.19（Git 5552824）、Linux x64 Mesen Agent v0.1.0。リポジトリ履歴、初回Cargo依存、未使用の出力先を用意する。

```sh
export CC65_HOME=/path/to/cc65 PATH="/path/to/cc65/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/original.tar.gz
export PYTHONDONTWRITEBYTECODE=1
python3 experiments/byte-first-875/coordinates/measure_coords.py /tmp/byte-coords-new
diff -ru experiments/byte-first-875/coordinates/evidence /tmp/byte-coords-new/evidence
```

[identity.txt](evidence/identity.txt) に各入力・ROM・5パッチ・固定C3とエミュレータの指紋を記録した。代表ROMのSHA-256は A `463b0e2fd20f8e2d173fd53c9b16268e7300d111a621e28d8d8f4c6d86c67b90`、B `f96b82d320381d423af7ebdd2d0c78b35cdcd859f6a47c0e2d9fa5888224a834`。#874向け：過去の正式入口・供給・oracle・観測を再利用。局所試験ではpacked Cellの負数表示をsigned16に合わせ、16進リテラルは正式文法の大文字を使用。実工数は未計測。
