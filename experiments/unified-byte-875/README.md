# #961: 通常ゲームの25箇所を、同じ値になるbyte代入に限定する

#959 / 実験限定ADR #960。#940 の最終commit `32cf35adbca32630ea82fa139eb9e8e8d8265bc0` の正式6502処理系（C0）を変更せず、2本のゲームで独立期待値を満たした。これは**性能やC1の検証ではない**。S0は断片や見本ではなく [既存のgame()](../maze-game-872/game/build_game.py) の実出力。地形C → move → option/choose/step → packed nearest/actor → イベント挿入後のshots → restart → 統合ownerを含む。#944単体版のupdateは含まれない。

## 棚卸し

[全137箇所](inventory.tsv)の行・桁は生成S0の1始まり（コメント・定数・@左辺を除く）。表の新文が `-` の行はそのまま。21 owner中11 ownerの25箇所を変更し、112箇所を保存した。候補は値域・支配する全Cell書込みとcallの変更集合で選定し、cycleを測って選び直していない。証明対象を明示した保守的な集合であり、書換え可能な数学的最大集合ではない。

|まとまり|owner別の変更数/全数|
|---|---|
|地形・移動|tile 0/3、move 0/11|
|方向・区間|option 4/6、choose 1/8、step 2/19|
|固定枠|nearest 4/15、actor 0/13|
|弾|hit 1/6、impact 0/0、fire 0/5、advance 1/11、shots 3/5|
|ゲーム|restart 0/0、decide 4/8、player 0/4、actors 1/2、sight 1/7、overlap 0/3、resolve 0/1、contacts 3/8、game 0/2|

[adapter](adapt.py)はS0全体のSHAを先に照合し、行・旧token・桁位置（同じ行の同一tokenの再出現は禁止）から明示した箇所だけを置換する。#940を編集しない。[S0](evidence/S0.vtl) / [S1](evidence/S1.vtl) は生成結果そのもの。新文はすべてbyte selectorを宛先とし、右辺は0..255の即値・Cell.lowと `+ - ^` のみ。C0の16bit通常RHSでも最終lowは同じで、選ばなかったhighも元と同じ0。選択箇所に「highは後で捨てるはず」という理由は使わない。

### 採用した根拠（inventoryのキー）

|キー|到達する値、他byteおよび呼出しの根拠|
|---|---|
|opt / dir|chooseに渡す方向は0..3、Dは全Cell pop直後なので `D^2` でもhigh=0。chooseは必ずN=4,O=0を全書込みしてから4回optionを呼ぶ。各callのMは方向即値0..3、RはC0の符号付き比較結果0/1（全Cell pop）。tileはW/V/Tだけ変更し、R+2は2..3、逆向きのR=1を含めpriorityは1..3。N/Oの書込みは選択されたoptionだけ。次のoption・同点・非通路・返値Nの全読出しでも帰納的にhigh=0。比較式と隣接タイル座標は変更しない。|
|reverse|stepの区間中はC=0..3,H=1..15。全Cellの `E=C F=H-1` の直後にだけ反転分岐。そこでC^2は0..3、15-Hは0..14でE/Fともhigh=0。center経路は通らず、条件・JSR・stack返値は元のまま。ゲーム本体が渡すreverseは0で、この2文を通常負荷の改善回数とは数えない。|
|nearest / goal|nearestのE=7,L=2は全書込み。改善時だけE=L（2..4）。このprivate呼出しの直前にactorがI=0,J=0を必ず全書込みし、間に他callはない。P/Qはpacked XYのzero-extended読出し、0..255。以後nearestは直接IL/JLを更新するだけで呼出しなし。同点・非active・loop backでもhigh=0。呼出し前にI=400でも同じ。U=512、符号付差・距離和は独立した16bitのまま。|
|scan|nearest/hit/sightはL=2を全書込みした後、判定するslot 2..4を1ずつ進め、最終値5。loopにcallはなく、早期returnでは増分なし。全Lでstorage添字・比較・hit返値を読む前もhigh=0。|
|steps|advanceのN=2を全書込みしてから、通過した場合だけ2→1→0。tile、hit、impactはNを触らない。早期returnと2周目を含め、Nの全Cellテストに古いhighが混ざらない。|
|slots|shotsの最初のK=5は全書込み、残る3文だけlowにする。fire/advanceとその下位tile/hit/impactはKを読むが書かない。条件でfireを呼ばない経路でもKは5/6、各全Cell添字と呼出しABIは同じ。|
|pad|decideの初期X=4,Y=4は全書込み。以後はcallなし、水平X=1/3、垂直Y=0/2のときだけ該当lowを書き、条件不成立でもhighは0。全CellのD==Y、X<4、方向返値の前に値は一致する。|
|actors|K=1全書込み。各slot 1..4のactor（下位nearest/step/choose/option/tileを含む）はKを書かない。inactive skip・loop末尾でもK+1は2..5。|
|contact|K=2,F=1,G=0を全書込み。生存敵がいればF=0、player重複でG=1。overlapはJ/A/Bのみ変更、K/F/Gはloop中保持される。Kは2..5、F/Gは0/1、resolve=G,Fの2つの全Cell値も不変。|

### 除外・境界

- `pop`：`=~` は通常stackの引数・結果消費。選択byte文に言い換えない。`storage/general`：@/@H/@Lの読書き、named static、括弧・比較等の一般式は#960の共通RHSではない。永続配置・得点も不変。
- `xy`：move/advanceの次座標やtileに渡す候補は−1/256を判別する16bit値。区間中のstepでも移動座標系列を部分的に作り替えない。判定式のP+8等も16bit。byte-sized storageであることだけでは、計算途中の切捨てを許せない。
- `distance`：U=512、符号付き座標差の絶対値とその和・比較。最終値が偶然小さい入力だけを根拠にしない。`first-write`：そのowner・分岐・loopで必要な全Cell初期化はそのまま。宛先の入口highを一般に0と仮定しない。例：moveのS=0にはtile失敗でSのpopを通らない経路があり、fireのJ=K-5は全Cell添字を作る。別ownerの第一書込みまで一律にlow化しない。
- 更新の入口やrestartからの次回更新でも scratch が0とは仮定しない。実shellのsampleはA〜G/Pに旧固定8bit全書込み、turnはPを引数stackへ渡し、遅延版はI=400を残しうる。restartは@のみ、NMIのnotifyは専用byteのみ。これらは既存 [nes.vtl](../maze-game-872/game/nes.vtl) / [shell生成器](../maze-game-872/game/nes_game.py) にあるまま、置換対象外。S0/S1のgame()はshellを含まず、後でC0に結合する場合も全く同じ旧shellを付ける。通常callの順序・stack prefix・LiveOutを変えず、high clear追加、位置再配分・キャッシュ・#955最適化もない。

## 実行と証拠

Linux、Python 3.12.16、cc65 upstream V2.19（Git `555282497c3ecf8b313d87d5973093af19c35bd5`、ca65/ld65/sim65の版表示V2.18）。cc65のbinをPATH、同ツリーをCC65_HOMEに指定し、repo rootで以下を実行する。空でない出力先を再利用しない。

```sh
p=experiments/unified-byte-875
PYTHONDONTWRITEBYTECODE=1 python3 "$p/verify_sources.py" /tmp/unified-961-new
cmp /tmp/unified-961-new/report.txt "$p/evidence/report.txt"
cmp /tmp/unified-961-new/S0/game.vtl "$p/evidence/S0.vtl"
cmp /tmp/unified-961-new/S1/game.vtl "$p/evidence/S1.vtl"
```

既存の [verify.py](../maze-game-872/game/verify.py) をそのまま読み、game供給関数だけ各variantに差し替える。独立期待は [game_cases.py](../maze-game-872/game/game_cases.py) の14ケース22更新、両方で各更新の@0..24と深さ2・番兵4660・深さ1、合成resolve(1,1)のphase=2,event=16をassertした。last-hitのscore=137/phase=1/event=36、loadの弾Xは42/102→44/104、restart後の次入力まで含む。4つの追加期待はゲーム出力から作らず、元のexecuteで両方確認した。

- high-decide: X/Yに非zero highのある呼出元でも右方向の返値1、全X=1、全Y=4、prefix保持。
- high-goal: 遅延shell由来になりうるI=400とpoison Jから、最寄り敵(148,20)、味方X=85、右向き。S1のactor入口を意図的に `IL=0` に変えた使い捨て負対照は **404,20,85,1,4660** を返し、期待の **148,20,85,1,4660** と不一致。移動方向と終了座標だけならこの破損を見逃す。
- reverse-step: 右向き(21,20)、区間残15から反転し、moved=1、残0、方向3、(20,20)、prefix保持。
- high-advance: N=$1200から始めても2歩で全N=0・弾(42,24)・prefix保持。

[実観測全行・SHA-256](evidence/report.txt)。生成S0 `b4b239d3d67d83b38132a445c842c6fd24969610a95046ca29f897495ba3dae1`、S1 `1d01c3253b43cc3e1e31503e03b2c78cbce12eb6a0fb3e2a5d22f33f21563d86`。正式C0 sim65 CLIは両方 `5835c5f419b22f70334236c087d26a1a6ebd60857dba43b5960bfd31e20e10b6`。個々の実行入力・stdout・C0本体とlink mapは再現コマンドの出力先に残る。

NES統合実走、全体cycles/60Hz、C1、実機、Windows、全入力・割込み位相はこの工程で検証していない。製品・正式CI・過去の実験には変更なし。
