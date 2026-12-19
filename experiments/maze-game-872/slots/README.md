# #944: 固定7枠と1回の更新

#940 の第4工程。独立Cellとpackedの両方式で、player→味方→敵3枠の1更新を正式6502上で実行した。**次工程にはpackedを推奨する。** 14 Cell（28 B）を空けられ、今回の2経路では速度の悪化も生成手続きの増大もない。速度差自体は小さく、通常更新の大幅な高速化にはならない。

## 何を比較したか

ゲーム正本は名前付き `@` storageのみ。0=player、1=味方、2..4=敵、5/6=弾（初期化・保持のみ）。テストで前後に番兵を置くため先頭添字は1。各行のn番目は同一slot nの属性である。

|属性（許される値）|独立Cell: base, view|packed: base, view|
|---|---|---|
|POSX 0..255|1, @|1, @L|
|POSY 0..223|8, @|1, @H|
|DIR 0..3|15, @|8, @L|
|LIVE 0/1|22, @|8, @H|
|REM 0..15（0..4のみ、playerは0固定）|29, @|15, @|

4属性は28対14 Cell、残を含むと **33対19 Cell（66対38 B）**。物理 `@` はどちらも512 B予約済み。追加ゲームRAMなし。A–Zは一時作業のみ（既存52 B）。入力Zも1呼出の寿命しか持たない。初期化は [source.py](source.py) の initialize で各slotの全属性を明示的に正式VTLXX文へ展開。弾には異なる有効範囲内の属性を置く。raw RAMや二重バッファなし。

[owner.vtl](owner.vtl) は対照の正式な手続き本体。packedは名前付きbaseと属性アクセスのsigilだけを変え、初期化・更新手順を共有する。terrain C → [move](../move/move.vtl)、[choose/option](../npc/choose.vtl)、[step](../npc/step.vtl) の手続き本体を含め、過去工程の単体fixture ownerは含めない。playerは合法な方向要求のみを受け取り、moveが通った場合だけXY/方向を保存。moveはsigned 16bit候補の前縁を検査してから返す。NPCは中心で通行可能な隣接区間を確認し、内側は #943 の合法な初期位置・静的壁・既に確認済みの区間を前提にsigned 16bitで1pxだけ進む。従って範囲外を切り詰めて合法扱いするbyte書込みはない。敵は移動済みplayerを目標にし、味方は敵が移動する前にACTIVEな敵だけを距離で走査（同距離は先勝ち）。区間中の目標引数は未使用の0,0。通常更新はACTIVE/弾枠に書かず、失敗・inactiveは書戻しなし。入力解釈・旋回規則・反転要求は追加していない。

## 呼出しと一時値

|手続き|入力→結果／呼出後にも必要な値|
|---|---|
|update|方向→空。moveの間はslot Kと要求Z。moveのtransitive MayWriteは X/Y/D/P/Q/S/W/V/T なので非重複。actorの間はKのみ。|
|actor|空→空、KはactiveなNPC。nearestの間はK・A/B/C/H。nearestは L/U/E/P/Q/R/S/G/I/J を変更するが非重複。E=7なら目標なし、書かず復帰。|
|nearest|空→空。固定枠owner内の作業値A/B→EとI/J（目標slotとXY）。手続き呼出なし、storage読取のみ。距離最大478に対して初期値512。|
|step|x,y,dir,rem,gx,gy,reverse→x',y',dir',rem',moved。Kだけが呼出後にも必要。MayWriteは A/B/C/H/I/J/G/E/F/P/Q/X/Y/D/N/O/M/R/W/V/T。目標を積んだ後に探索作業値は不要。出力を取り出し、moved時のみ同じKにコミットする。|
|move|x,y,dir→x',y',success。候補と地形の判定点を区別し、下位手続きはstorageを書かない。|

直接変更は各source内に示した。actorの推移的変更はstepとnearestと自分の代入の和でK/Zを含まず、updateはK/Zも使う。既存下位辺（step→choose→option→tile、move→tile）の生存値確認は[#943](../npc/README.md)と[#942](../move/README.md)と同一。caller退避は全辺で0。初期化にはcalleeなし。

**値stackの静的上界はprefix 1込み8/16 Cell。** 最大はstepへ積む7引数＋prefix。chooseは5引数＋prefix=6、optionの末尾比較の式中間込み7、stepの戻り5個＋prefix=6。moveへのstorage式はprefix・先に積んだX・次のselectorのbase/添字の計4以下。ownerの他のselector/距離計算・戻り値を全てpopした後のstoreはprefix込み3以下。実行でも各更新後にprefix値と深さを検査。物理6502 SPは別で未測定。

## 独立検証

基準 `7a650b9bbe0b21e3d5f2b90c34c425acaec38cb3`。実装前の[固定期待](expected.py)は `c6250b91c540`。検証したソースは `516dcaf94faa70b002c0bde08ea68afa812945f8`（tree `920c8872cc0a3ef8426ee017f796dc1926e7e132`）。最終コミットは記録のみ。

- 固定地図の各8×8の全画素と5体の非重複を直接確認。最初に物理Cell 0..34を番兵にしてから全枠を初期化、各更新前後に0..34を属性getterでなく数値添字の通常@として独立に照合する。弾・未使用域・番兵も対象。
- 全5体activeで同時中心から2更新を連続実行。味方85→86、敵147→146・227→226・Y51→50、残15→14。途中では目標探索も方向選択もしない。
- 味方から等距離64のslot2/3と、近いがinactiveなslot4。別観測版の実走査0..4、目標ID/XY=2,20,20、敵の目標37,20を照合し、移動後のslot2 X=21とは区別。もう1ケースでplayer Y=60→61が敵の選択を上から下に変える。
- 壁拒否時に座標だけでなく古いDIRを保存。敵なしの味方は中心なら停止、区間中なら残15→14で継続。全inactive時はACTIVEしか読まず、壁拒否＋中心の目標なし＋敵skipでは書込みゼロ。fixtureのNPC追跡はactive player前提で、inactive playerを追う仕様は導入していない。
- 同じpacked CellのXのみ、Yのみ、DIRのみ、ACTIVEのみを変更し、毎回16bitの期待wordで反対byteの保持を確認。

## 1更新の費用

|実測、全5体active|独立Cell cycles|packed cycles|差|
|---|---:|---:|---:|
|4 NPCが区間途中|51,478|51,290|−188 (0.37%)|
|4 NPCが同時に中心|150,017|149,799|−218 (0.15%)|

同じ初期状態・方向入力。共通の計測callerが方向1をpushし、updateにJSR、復帰するまで（ACTIVE検査・目標・storage全て込み）。[driver](driver.s)は正式frontendで生成した末尾callerと、その直前の初期化chunkを分離。毎回初期化するrun/skipの差から、空callerでも要する差16 cyclesを引く。コンパイル・arena dump・初期化・結果出力・計数・NMI待ちは含まない。同じバイナリの確認用dispatchで戻り時の深さ0と物理35 Cellも照合する。生値・生成番地/サイズ・SHAは[cost.csv](cost.csv)、map抜粋と生成callerは[evidence.txt](evidence.txt)。

[別計数版](counts.py)は実際に通る分岐、各アクセス文の前、および下位手続き入口で記号を出力し、無計数版とは別に実行する（論理属性回数でありCPUバス回数ではない）。[全行](counts.csv)。通常/同時中心のread **X/Y/DIR/ACTIVE/REM** は (5,5,4,5,4)/(11,11,4,8,4)、writeは両方(5,5,5,0,4)。5体成功でslot skipなし。move=1、step=4は共通、choose=0/4、tile=2/18、味方探索=0/1。壁拒否＋停止では書込み0、敵3枠skip、全inactiveは5枠skip。旧mask/merge比較とは異なる。

生成手続きCODEは両者同じ。共通のterrain/NPC/単体移動 = 194+495+116+287+449=1,541 B、固定枠 = nearest 356 + actor 393 + update 272 = **1,021 B**（方式差0 B）。方式差は既存の通常/上下byte helperを呼ぶ先と添字の値。地図224 B＋XCOL 256 Bは共通、固定枠由来の静的配列は0 B。測定用に生成した初期化chunk 892 B（RTS込み、33属性書込み）、方向caller 11 B、空chunk・driver等を含む全arena 3,986 B。試験用の初期設定を定常更新の費用に足さない。packedは書くbyteと相方の区別、X/Y/DIR/ACTIVEの範囲維持が必要。論理占有を減らす利点はあるが物理予約は減らず、表現変更だけでフレーム予算は解決しない。

## 再現

Debian 13 x86-64、Python 3.12.16、cc65 release V2.19（ca65/ld65/sim65 V2.18 Git 5552824）。cc65ツール・sim6502.libを使えるようにしてrepo rootで:

```sh
export PYTHONDONTWRITEBYTECODE=1
p=experiments/maze-game-872/slots
out=$(mktemp -d)
python3 "$p/cost.py" "$out"
diff -u "$p/cost.csv" "$out/cost.csv"
diff -u "$p/counts.csv" "$out/check/counts.csv"
```

正しさのみは `python3 "$p/verify.py" "$out/check"`。読める正式source（全枠初期化→1更新）は `python3 "$p/source.py" packed` または `cell`。出力先に測定に使った正式source、arena、実行バイナリ・完全map/labels、各検証source・stdoutが残る。厳密なcycle一致は対象環境での再現目安で、意味論上の合否ではない。

#874: 着手時にtieの指定の矛盾を発見。(20,20)では右・下が合法なので、slot2が左向きなら逆の右より下が優先される。右移動を観測する目的を保ち、既存規則を変えず初期DIRのみ右1へ訂正してから期待値を固定。初回の必須状態検証は両方式合格。最初の計測器linkでprivateなrt_storageをimportできず、検証dispatchを正式読出しhelperに変更し、製品変更なしで解決。計数・再現検証を含む最終版を空の出力先で再測定し、生値と計数表が一致。独立PRレビューは別工程。正式NES、実機・Windows、全経路最大値、物理SP、実ゲーム全体・60Hzは未確認。弾更新・射撃・得点・接触・勝敗・入力実装・描画/NMIは対象外。
