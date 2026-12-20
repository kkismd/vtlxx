# #1001：固定C3、S4と最終Cの統合再測定

**同じ右入力128・5体・2弾で、通常のゲーム本体は105,423→29,104、4 NPCが同時に中心で方向を選ぶピークは181,167→61,764 cycles。** NTSC 1フレームを約29,780 cyclesと置くと通常本体は676 cycles下回るが、ピーク本体だけで31,984 cycles超過する。60 Hz達成とはしない。描画・音声・入力・同期待ちや未観測の割込みを賄う余裕が676あるという意味でもない。VBlankの転送期限は別。これは [#994](https://github.com/kkismd/vtlxx/issues/994) の実験結果で、ゲーム全入力の上界や製品への採否ではない。

## #875／#862への引渡し

|固定C3上のゲーム本体|通常（更新2）|直前からの削減|ピーク（更新1）|直前からの削減|
|---|---:|---:|---:|---:|
|基準S4：今回の再測定|105,423| |181,167| |
|A：状態・フラグ（[#998証跡](../state/evidence/cost.csv)）|60,400|45,023|132,603|48,564|
|B：移動・区間（[#999証跡](../coordinates/evidence/cost.csv)）|43,989|16,411|81,530|51,073|
|C：距離・衝突（[#1000証跡](../distance/evidence/cost.csv)と今回の再測定）|29,104|14,885|61,764|19,766|
|**S4→C合計削減**| |**76,319**| |**119,403**|

A/Bは同条件の各PRの段階別実測。今回の新規実行は両端のみ。全て同じ正式C3、シェル・入力・オラクルは不変。更新前後の弾Xは40/100→42/102→44/104、4 NPCの残歩数は0→15→14。choose/tile/hit はピーク4/22/4、通常0/6/4。[更新状態・RESET/割込み・実pad・公開の記録](evidence/nes.txt)。

**計測窓**は生成済み `JSR game` の直前から復帰先命令直前まで。CPU時間は壁時計から、その区間に実際に入ったNMIの入口（割込みシーケンス含む）からRTI終了までを引いた値。過去の単価の掛け算ではない。

|cost ROM、wall − NMI = 本体|通常|ピーク|
|---|---:|---:|
|S4|105,603 − 180（3回）= 105,423|181,527 − 360（6回）= 181,167|
|C|29,104 − 0（0回）= 29,104|61,884 − 120（2回）= 61,764|

初期化、引数を積む処理、実パッド採取、通知・同期待ち、ホスト観測は窓外。pad版のsample入口→RTS終了は両版193 cycles、cost/lateは物理padを採取しない。個々の初期化や引数pushには今回独立した単価を付けていない。Cのcostで完了後のclearまで各18、clear→公開の壁時計はピーク6,733／通常551。lateでは完了後clearまでに10回のNMIを観測したが二重更新・途中公開はなかった。回数や待ち時間自体を契約にしない。[pad/lateを含む各窓](evidence/timing.csv)。

### 二通りの費用内訳（横断して足さない）

|排他的な手続き窓（cycles）|S4通常|C通常|S4ピーク|Cピーク|
|---|---:|---:|---:|---:|
|player|11,924|3,991|11,924|3,991|
|actors|27,282|11,646|103,026|44,306|
|sight|3,620|345|3,620|345|
|shots|40,606|9,876|40,606|9,876|
|contacts|20,106|3,030|20,106|3,030|
|game残差|1,885|216|1,885|216|
|合計|105,423|29,104|181,167|61,764|

chooseはactorsに含まれ通常0、ピーク63,579→29,257。次にピークを調べるならactors（44,306）のうち中心時のchoose、通常ならactors（11,646）とshots（9,876）が大きい。これらの手続きを除去した場合の短縮量を示すものではない。

|別の排他的な切り口（cycles）|S4通常|C通常|S4ピーク|Cピーク|
|---|---:|---:|---:|---:|
|条件のoperand評価・比較・消費・分岐|40,934|3,248|70,546|6,002|
|値を作る独立した比較式|0|0|8,590|0|
|その他（下記内訳）|64,489|25,856|102,031|55,762|

各本体のソースから所有手続きと条件を取り直し、各ROMのリンク番地・実バイト・真偽の遷移で確認。stack条件は正式CLIで別生成したoperand列→比較helper（存在すれば）→condition pop→到達先直前、直接条件はload/CMP（真偽のみならCMPなし）→到達先直前。単独の比較値はoperand開始→比較JSRからの復帰先直前。比較helperが条件の子なら**条件**にだけ入る。別の文で予め変数に作った値は条件窓に含まない。S4の4つの単独比較はchoose内で、通常は未到達。Cでは中点等が制御条件に変わり、独立した比較値のsiteは0。各ownerの全比較helper・popの呼出し元を実ROMと突合し、実行時にも復帰アドレスから照合した0である。旧site番号や「全条件にpopがある」という仮定は使わない。

別の有限観測では代表ROMの2更新だけを対象に、生成命令を実行するたび、次の生成命令までの正味cyclesを開始PCへ割当てた。したがって通常helperへのJSRはその内部を含み、ゲーム手続きへのJSRの子は別々の生成PCに割り当たる。条件／値の窓を先に取り、**残りだけ**を次のように分類。siteごとのPC合計が、開始／終了イベントから取った窓長の合計と一致することも検査した。

|「その他」の分類（実行した命令・helper）|C通常|Cピーク|
|---|---:|---:|
|load/store helper|15,325|32,224|
|直接のメモリload/store|1,983|3,015|
|算術／論理helper|2,140|6,225|
|直接の算術／論理|291|421|
|静的表read helper|1,404|5,148|
|stack転送（rt_push）|2,850|5,301|
|帰属させない残差|1,863|3,428|

helperの内部で行うstack転送等はhelper本体に含め、再加算しない。即値準備、owner間JSR/RTS、条件窓外のジャンプなど、ここで個別に根拠を付けていない命令は残差。これらは静的単価を当てた概算ではない。全4条件の[分類集計](evidence/categories.csv)・[その他の内訳](evidence/other.csv)。[Cのsite/実コード](evidence/C-sites.csv)・[実遷移と各部分窓](evidence/C-windows.txt)・[実行PCごとの原集計](evidence/C-pcs.txt)・[分類対応表](evidence/C-attribution.csv)。S4も同名接頭辞で保存。

### コード・メモリ・コンパイル

|単位|S4|C|差 C−S4|
|---|---:|---:|---:|
|ゲームsource、コメント込み bytes|9,319|9,543|+224|
|生成ゲーム本体 bytes（#990定義）|4,914|3,721|−1,193|
|arena使用 / 予約 bytes|6,091 / 24,576|4,898 / 24,576|−1,193 / 0|
|値stackピーク、通常／ピークの各更新|8 Cells|8 Cells|0|
|観測物理SP最小、通常／ピーク（cost, hex）|E7 / E1|EB / E7|+4 / +6|
|正式sim65、load全入力 compile cycles|7,058,473|7,210,786|+152,313|

表480 B・シェル191 B・driver 88 B・残り418 Bはいずれも同じ。正式NES target CODE 1,659 B / RODATA 10 B / BSS 527 B、共通ZP 108 B、予約RAM差0。ゲームの25 Cell、stack ABIは同じ。WL/WH等（添字・転送）、中点・座標の一時値（PL/QL/WLなど）、hit/overlapのRLは既存A–Zのbyteを再利用する。追加の永続Cell、専用作業RAM、spillはない。値の準備・再計算の実行費は含めた。物理SPは測った条件の観測値で全位相上界ではない。
[両版の正式リンク](evidence/segments.csv)／[入力SHA・量・窓・実測](evidence/resources.csv)。compileは印字検査を含む正式load入力全部（10,434→10,658 B）で、`JSR fe_compile_only` 前($023a)→復帰先前($023d)。trace版stdoutは標準sim65で既に照合したload.stdoutとbyte一致。ホスト実時間ではない。

## 正しさと再現

* 各版で正式sim65の14ケース22更新、各 `@(0)..@(24)`・値stack深さ・番兵$1234・復帰後深さ、合成resolve(1,1)の死亡優先を独立期待で照合。#998の上位byte汚し／弾の縦移動・全幅score、#999の地形・移動／先端・中点／同点・弾失敗、#1000の差7/8両向き・距離256超・先着・hit優先・overlapのX先行を既存試験から再利用。通常の合法座標試験は両版。tile呼出しの厳密な計数・option内の中点観測、候補限定の上位byte汚し・Y判定の計数などはCのみ。テスト用stub・書込みは正式NESには入れない。[sim65 stdout](evidence/sim.txt)。
* 正式NESは両版で各18条件：14ケース、boot実pad、代表loadのcost / pad / late。NROM・同じCHR/水平mirroring。入力はbody以外が同じことを全件で検査。各ROMの実link/RESET/NMI/RTI/driver/生成JSRから番地を引き直す。全25 Cell・stackを完了時と公開時で照合し、実padのstrobeと8 reads、NMI復帰状態、clear後の新通知でのみ公開、遅延中の途中公開・追いつき更新なしを確認。画面保持を試したものではない。
* S4の18 ROMと18 NES実入力を#990の保存SHAと全て照合。C代表ROMも#1000と一致。[全入力・ROM指紋](evidence/hashes.txt)、[C3・5パッチ・Mesen指紋](evidence/compiler.txt)、[今回のホスト実行ファイルの指紋](host-observed.txt)。固定基準55d4d2fd33899dec17727fcec0f18bfa318d8b70にfixed→ordinary→read→write→direct。#955は使わない。ホストdebug ELFはビルドパスを含む場合があり、そのSHAは移植用の合否条件ではない。

履歴（上記基準commitを含む）のあるcheckoutから、Linux、Python 3.12.16、Rust/Cargo 1.100.1、cc65 upstream V2.19（Git 5552824）、Mesen Agent v0.1.0で実行。出力は存在しないディレクトリを指定する。

```sh
export CC65_HOME=/path/to/cc65 PATH="/path/to/cc65/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/original.tar.gz
export PYTHONDONTWRITEBYTECODE=1
python3 experiments/byte-first-875/integration/measure_final.py /tmp/byte-final-new
diff -ru experiments/byte-first-875/integration/evidence /tmp/byte-final-new/evidence
```

新規出力先には生のROM・入力・公式リンクmap・標準sim65 stdout・LuaとMesenログ、今回実行したツールのhost.txtも残す。#874向け：#990の正式計測窓・固定shell・独立期待、#998〜#1000の局所試験を再利用。旧92 siteの流用ではなく両ソースで拾い直し、命令別計時との二重照合を追加した。条件窓内のload/storeを「その他」に足さない。実機、Windows、全入力・割込み全位相、描画・音声、ツール準備・再作業の工数、正式採用は未確認・未計測。
