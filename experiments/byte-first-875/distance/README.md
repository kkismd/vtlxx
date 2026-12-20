# #1000 段階C：距離・衝突で負の差を作らない

5体・2弾、同じ右入力のNESで、段階B→Cのゲーム本体は通常 **43,989→29,104 cycles**、4 NPCが同時に方向を選ぶピークは **81,530→61,764 cycles**。通常の本体だけならNTSC約29,780 cyclesに676 cyclesの余裕、ピークだけで31,984 cycles超過する。入力、同期、描画等を含む60 Hz動作を確認したものではない。#994／実験限定ADR #997の段階比較で、製品には適用していない。

#1001が使う本体は [distance.vtl](distance.vtl)、または `measure_distance.game()`。段階Bは [coords.vtl](../coordinates/coords.vtl) と同じ供給・初期化・観測のまま。B→Cの[本体差分](coords-to-distance.diff)は、リポジトリ直下で以下のように復元できる。

```sh
d=experiments/byte-first-875/distance
patch -o /tmp/distance.vtl "$d/../coordinates/coords.vtl" "$d/coords-to-distance.diff"
cmp /tmp/distance.vtl "$d/distance.vtl"
```

## 座標・レジスタ・処理順

* **nearest** はliveな敵slot 2→3→4だけを対象とする。PLとAL、QLとBLをそれぞれ無符号比較し、大きい方から小さい方を引いてRL、SLへ。各差は0..255、0..223。**G=RL+SL は全幅**で最大478、Uを512に初期化し、Gが厳密に小さい時だけ更新する。等距離は先着、全非liveでE=7（I/Jは結果でない）。actorのA/B/C/H/Kは保存し、目標のIL/JLをstepへ渡す。actorで読んだ座標と候補の上位はnearestでもstepの引数でも読まないため、actorのAH/BH、nearestのPH/QHのゼロ化は不要。
* **hit** は既存の全幅pop B=~ A=~ を保つ。liveな敵ごとに角のPL/QLを読み、AL≥PLのときだけRL=AL−PL、RL<8のときだけYを判定する。BL≥QLかつBL−QL<8なら最初のslotを返し、それ以降は評価しない。これは絶対差ではなく点と半開矩形の判定。敵の上位PH/QHは全幅で読まない。hit自身は永続状態を書かず、fire/advanceが返ったslotをGで受け直す。impactは該当slotとevent、全幅scoreだけを更新する。
* **overlap** はslotを全幅popし、選択byteでpacked XYを取得する。相手のPL/QLはcontactsの所有で上書きしない。Xの絶対差をRLに作り、差8以上なら偽。Xが通った場合だけYの絶対差をRLに作り、7以下なら真を1つ返す。これは8×8矩形同士の重なりで、反対方向の7も真。contacts内でPH/QHを0にする必要はなく、P/Qをプレイヤー・味方の2回の判定で使い回せる。敵slot順、死亡等のeventの累積、resolveの死亡優先は不変。
* **新たな一時値**はhit/overlapのRL（nearestは既存R/Sの下位）のみ。X/Y/D/N/Kはfire/advance側、Fはshots側の生存値であり、いずれもRLと別。contactsのP/Q/K/F/Gもoverlapで破壊しない。差を作る大小分岐、slotからのWL添字準備と再計算はすべて本体に含む。新しいspill、stack引数、永続Cell、物理RAM予約はない。固定25 Cell、stack ABI、fireのJH=0、永続状態の初期化・相手byte・16bit scoreは変更していない。

## 独立検証と実測

同じ固定C3の正式sim65でB/Cそれぞれ既存14ケース22更新の全25 Cellを固定期待と照合。番兵の前後は深さ2→値4660→深さ1、合成resolve(1,1)でphase=2・event=16。#998の上位を汚したactor/fire/advance、score 255→355、event累積と、#999の固定地図・移動限界・弾の検証も両版で合格。

[局所試験](distance_cases.py)では、前版の出力ではなく無制限整数で距離の最小（同点時はslot）を選び、点と矩形／矩形同士は座標区間から期待を作った。256と254の逆転、全候補256以上、478、同距離先着、非live・候補なしを区別する。hit・overlapは各軸±7/±8、他方だけ内側、0/255・0/223付近、hitが複数候補のときの優先・非liveを判別。ここでの端は内部の合法数値域の試験で、ゲーム中の配置を主張しない。Cでは作業レジスタの未使用上位を非zeroにしても結果とstackを保つ（永続Cellの上位は汚さない）。計測とは別のsim65で、overlapのXでの打ち切り、hitのXが範囲外ならY比較0回、最初の命中で残りの候補判定なし、を計数した。[実stdout](evidence/sim.txt)。

正式な代表NESは同一shell・右入力128の2更新。両ROMで25 Cellとstackを既存独立NES oracleに照合し、自身のリンクとROMから特定した `JSR game` 直前から復帰先直前までを計測した。入力採取・同期待ちは範囲外。計数用の書込み・stubは含めない。区間内の実測NMIのみを控除した。

|指標|段階B|段階C|C−B|
|---|---:|---:|---:|
|通常（更新2）、choose/tile/hit=0/6/4|43,989|29,104|−14,885 cycles|
|ピーク（更新1）、choose/tile/hit=4/22/4|81,530|61,764|−19,766 cycles|
|source（コメント込み）|9,504|9,543|+39 B|
|生成ゲーム本体|3,932|3,721|−211 B|
|arena 使用／予約|5,109／24,576|4,898／24,576|−211／0 B|
|値stackピーク 通常／ピーク|8／8|8／8|0 Cells|
|物理SP最小 通常／ピーク（hex）|E7／E7|EB／E7|+4／0|

通常の壁時計−NMIは44,049−60（1回）→29,104−0、ピークは81,710−180（3回）→61,884−120（2回）。各段階のshell 191 B、driver 88 B、table 480 B。値は同条件のゲーム本体の実測差で、個々の式の局所推定値ではない。[測定CSV](evidence/cost.csv)・[トレース](evidence/trace.txt)・[Bリンク](evidence/coords-addresses.json)・[Cリンク](evidence/distance-addresses.json)。全18条件は#1001、実機・Windows・全割込み位相・描画／音声・正式採用は対象外。

## 再現手順・指紋

統合基点4e56bc68a16f7965948e7ad36c42fc5321d04df3、隔離コンパイラは55d4d2fd33899dec17727fcec0f18bfa318d8b70に fixed→ordinary→read→write→direct。Linux x64、Python 3.12.16、Rust/Cargo 1.100.1、cc65 upstream V2.19（5552824）、Mesen Agent v0.1.0。履歴つきcheckoutで、空の新規出力先を渡す。

```sh
export CC65_HOME=/path/to/cc65 PATH="/path/to/cc65/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/original.tar.gz
export PYTHONDONTWRITEBYTECODE=1
python3 experiments/byte-first-875/distance/measure_distance.py /tmp/byte-distance-new
diff -ru experiments/byte-first-875/distance/evidence /tmp/byte-distance-new/evidence
```

|SHA-256|B|C|
|---|---|---|
|ゲーム本体|f3b24161769ce75f9971fbebabd19b8f35da90e9c7331beada8600f552a95a2b|eff892f9797f70c5145f88b6941a588eff8d0457a5cb9c4b6877bd715baea1eb|
|代表ROM|f96b82d320381d423af7ebdd2d0c78b35cdcd859f6a47c0e2d9fa5888224a834|266a097728cd080f70d31ec2dec8f87d9582f730a4a281be4fdaf3902f4a1d01|

[全SHAとツール識別](evidence/identity.txt)。#874向け：既存の正式入口・供給、oracle、計測窓・高位汚染試験に、距離専用の独立期待と条件順の局所観測を追加した。実工数は未計測。
