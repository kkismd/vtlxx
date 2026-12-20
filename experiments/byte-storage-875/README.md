# #972：packed ゲームの最小 byte storage 転送への移行

**source 移行ゲート：成立。** ゲーム本体の旧部分 write は **45/45**（うち restart 28）、テスト初期化も **各28/28**、補助 high-advance の直書き **4/4** を置換。正式 C0 の一般式でゲームの状態と返値は一致した。C1 は新しい read を拒否する。これは [#970](https://github.com/kkismd/vtlxx/issues/970) の source 工程だけの判断で、C2 が動く・速くなる・正式採用するという判断ではない。

## 正本・突合せ

固定 #959/#964 merge `55d4d2fd33899dec17727fcec0f18bfa318d8b70` から分岐。#969 の候補 A、#971 は実験限定。旧 [adapt.py](../unified-byte-875/adapt.py) の実出力と保存 [S1](../unified-byte-875/evidence/S1.vtl) の SHA-256 が一致すること、旧 inventory.tsv は通常代入 **137** 件であることを毎回確認する。その137を storage の母数にはしない。

- [sites.tsv](evidence/sites.tsv)：入力部品名、owner、1始まりの行と **@ 自体の桁**、元の文、read/write、L/H/全Cell、置換後の文列、判断。コメントを除き、同じ文内の左辺と右辺も別site（fire等）。本体に加え、setup各ケース、補助、各更新直後の観測式も収録。組立済み入力の繰り返し部分は部品単位で索引化。旧本体：byte **read 40 / write 45**、全Cell **read 10 / write 19**。
- [S2.vtl](evidence/S2.vtl)・[S1→S2](evidence/S1-S2.diff)・[生成器](migrate.py)。read 40のうち **3** を seed にした（actor 2、fire 1）。残り37の通常16bit readと全Cellアクセスの順序・意味は変えない。新writeはすべて `@[LH]=selector,selector`。全文の旧・新のread/write別件数と組立後の各writeの完全一致パターンを別に検査。全Cell storeへの移し替え、hostからの状態注入、spill、状態配置の変更はない。
- [inputs.tsv](evidence/inputs.tsv)：全生成物のSHA、長さ、storage別件数。実際の source も再現時に inputs/ に出力。本体 **9,368→9,686 ASCII bytes、358→358行**（4コメントのclobber説明補正を含む）。各旧文の位置で準備文も横に並べる。47元文、39実行行、純粋な添字／値準備82文＋明示転送48文。fire の内側のreadが独立文になったため元の47文から **+83文**。これを速度・ROM容量に換算しない。

|本体owner|旧byte write|新seed read|追加文（旧文との差）|実行変更行|
|---|---:|---:|---:|---:|
|actor|3|2|5|2|
|impact|1|0|2|1|
|fire|4|1|7|2|
|advance|4|0|6|3|
|restart|28|0|56|28|
|player|3|0|3|1|
|resolve|1|0|2|1|
|contacts|1|0|2|1|

## 添字・生存期間・全Cell値

packed の .POSX/.POSY は1、.DIR/.LIVEは8。slot 0..6 なので XY は1..7、DIR/LIVEは8..14。POSX/DIRはlow、POSY/LIVEは同じCellのhigh。REMは15..19全Cell、20..24はSCORE/PAD/PREV/PHASE/EVENT全Cell（@0はguard）。field定数を実宣言と照合し、slotが定数なら和を0..255の即値へ、可変なら `WL=KL+1` 等へ変換。各siteの準備・selector・元の式は表の同じ行にある。演算後に添字がwrapする経路はない。

**借りるのは既存 W の WL（index）、WH（即値またはfireのsource byte）の2個だけ**。新しいRAM/永続Cellなし。ゲームの元のW使用を機械列挙すると tile 内の全Cell引数pop、2範囲判定、XCOL添字だけ。tileが入口で必ずW全体を上書きし、すべての呼出元はその結果をWから読まない。追加したuse/defはすべて既存のcall・分岐・ラベル・loop edgeを跨がない。最初の準備以前のWは未規定でよい。WHを使わない文ではWLだけ初期化しWHを読まない。両方使う文ではそれぞれ定義してから読む。再使用前の保存なし。shell（遅延Iを含む）もWを読まない。tile外から任意のWを観測できる汎用ABIの主張ではなく、このゲームとfixturesのlive契約である。

- **actor**：actorsのK=1..4、inactiveは呼ばない。最初のA/B/C/Hは全Cell初期化のまま。I=0,J=0の全書込み後、中心・非味方(K=2..4)の枝だけで定数1からIL/JLへread。分岐の間にcallなし。両highは既知の0で、次のstepへ渡す**全I/J**も元のzero-extensionと一致する。味方のnearest、非中心、敵なし早期returnは同じ。stepからはG,H,C,B,Aを元の順にpopし、成功時だけX/Y/dirをAL/BL/CLから書く。成功座標は有効位置、方向0..3。Kはstep/choose/tileを通じ不変。通常のREM書込みはその後。actor自身に追加されるMayWriteはWL。
- **player**：Z=方向0..3/4、4やturn禁止の早期returnでは書かない。moveはX/Y/D/P/Q/SとtileのW/V/Tを変更するがZは保持。成功時のみA/Bの有効位置とZLをslot0に書く。move内部の−1/256や右端点は16bitのまま、返値popの前には切り詰めない。
- **impact / fire**：hitのGは2..4または7。G<5のときだけ当該敵のLIVE.high=0（DIR.lowを保持）。fireのK=5/6、J=K−5=0/1。元と同じlive・tile判定後にのみ、座標(X,Y)と発射元方向を格納。X/Yは16bitの+4を保ち、tile通過後にのみ選択byteを使う。コピーは `WL=JL+8 WH=@L(WL) WL=KL+8 @L=WL,WH`。source indexを読む前に確定、WHが同じWのWLを保存。destination indexを再準備しても取得済の値がWHに残る。最後の転送時に両operandが確定。添字計算はpureでK/J不変、storageの読書き順は元のread→write。hit/impactへWは持ち越さず、非命中枝だけ弾のLIVE=1。G/J/Kや他byteは退避不要。
- **advance**：K=5/6。弾の候補X/Y・繰り返しNと方向Dは全Cell。tileで拒否ならLIVEを0にするだけ、通過時は選ばれた軸だけ書く。hitの後はG<5だけLIVE=0とimpact。N,X/Y,D,Kは転送用に借りず、次のloopで元と同じ。tile/hit後のWの値は一度も引き継がない。
- **restart / setup**：固定7 slot×4フィールド。個々の旧即値を読み直して各byteを0..255と検査、WL=具体添字、WH=そのフィールド値、転送の3文（元1文から+2）。順に書く他byteは書込直前の値を保ち、前のwriteに依存して構築するpacked値も同じ。restartはgameの終了枝・bootから呼ばれ、次回gameへ生きるのはstorage。fixtureも観測するレジスタ値をWに置かない。REM/score等をbyte化しない。
- **resolve / contacts**：resolveは旧E=pop・死亡条件popを保持してplayer slot0のLIVE.highのみ解除、死亡優先。contactsのKは2..4、F/GとP/Q、overlapへのslot0/1は保持。overlapはJ/A/Bを変更、Wを読まない。味方hit時のみ固定slot1のLIVE.highを解除。loop終端のresolve=G,Fまで影響しない。
- **残したread**：nearest/hit/sight/contacts/overlapのP/Qその他の入口highを0と仮定しない。座標を使う16bit差・P+8・距離和・U=512も変更しない。decideの全D、fire/advanceの途中座標、条件式・move引数・観測式ではzero-extended全Cell/一般式が必要。添字はL=2..4（増分後5をguardで除外）、K=1..4または2..4/5..6、overlapのJ=0/1。定数slotも含め表のfieldと合わせて全経路で同じ。退避・high clear・結果の再コピーを要するreadを最大化しない。

各追加文は明示seedまたは即値/byte ALUのみ。旧writeのstack契約はこのゲームでは添字・値をこの順に用意して消費し、純増0。prefixもcallの順や引数・結果のpop順も不変。C0では元の16bit helperが選択byteをzero extendしてpushしてから消費するため、内部の一時的な深さまでC2の直接転送と同じとはいえない。もともと両方の評価値をstackに積んでいた書込みをC0で確認したのは到達するゲーム経路の前後の深さ・prefixであって、満杯stackや全割込み位相の保証ではない。#971の読出しは先にindexを取得し、書込みはindex/valueを取得して選択byteのみ更新する契約。特にWL/WHは同一物理Cellの別byteであり、一方の初期化で他方を破壊してはならない。

## 入力の組立と独立した期待

[check_sources.py](check_sources.py) は旧game/build_game.pyのpacked restartが slots/source.py の initialize('packed',SPAWN) 由来なのと、14ケース個別の setup(*initial) を区別する。14ケース×28=392個の旧writeを**各ケース自身の初期値で**変換（複数ケースが同じ初期値を共有する）。sim65のverifyとNESのnes_sourceの**供給関数**に同じ変換を適用する。bootはsetupでなく移行したrestartを呼ぶ。C0 NESのsampleはA〜G/Pへの固定全Cell書込み、C1用はPH=0と各lowへの代入。両shellともstorage read/writeは0件。標準14・boot・cost・pad・lateを両shellで計36個の実入力sourceとして組み立て、旧writeゼロを検査するが、NESコンパイル/実行はしない。

C0では元のgame/verify.py と game_cases.py の期待・assertを変更せず利用。14ケース22更新の各 @0..24 + 深さ2・prefix 4660・深さ1 と合成 resolve(1,1)→phase=2,event=16 を[実観測と照合](evidence/verification.txt)。#961の追加4件（high-goalのsetupも供給側で変換、high-advanceの直書き4個も置換）。追加2件は (1) actor敵中心枝でI/Jのhighをpoison、異なる目標(36,20)・K=2・prefixを全Cellで検査、(2) 実fireと同じコピー断片でK=5,J=0、source $A503→不変、dest $7B01→$7B03、WL=13,WH=3、prefix保持。後者の全Cell初期化は新しい識別試験の初期条件のみで、移行前writeを隠すものではない。

C1用には固定SHAのcratesを隔離treeへ展開し、既存fixed/compiler.patch → ordinary/compiler.patchだけを適用して正式native sim65用imageを再構築。S1本体＋印字は受理、S2本体はstatus 130・印字なし。代表 `IL=@L(WL)` はC0で成功、C1で130、通常の `I=@L(WL)` なら同じC1で元の出力。従ってC1/S2同一source比較は成立しない。C0でもこの形式は旧一般式の評価であって#971の新しい直接命令を発行した検証ではない。C2、cycles、正式NES実行、実機、Windows、全入力・全割込み位相は未検証。main、製品、旧実験、正式CI、#955の変更なし。

## 再現

Linux / Python 3.12.16 / cc65 V2.19 (555282497c3ecf8b313d87d5973093af19c35bd5、実行ファイルの版表示V2.18)。cc65のbinをPATH、cc65ルートをCC65_HOMEへ設定してrepo rootで実行。新しい出力dirを使用する。

```sh
p=experiments/byte-storage-875
PYTHONDONTWRITEBYTECODE=1 python3 "$p/check_sources.py" /tmp/byte-storage-972-new
diff -ru "$p/evidence" /tmp/byte-storage-972-new/evidence
```

C0/C1イメージ、個別の入力とstdoutは再現先に保存。ビルドしたC0/C1 SHAは verification.txt、S1/S2・setup・組立済みfixtureのSHAは inputs.tsv。代表 sim/load は `127302aed968e50f000c047edbb4317b6c2ce20c7962b6ce30f605031cd2f682`。#874：最初にinventory対象外の左辺・fixture・nested readと独立oracleを固定した。代表失敗（全Cell上書き、index/value入替、stale high、同じWの相手側破壊）をpacked全体と追加2件で区別する。作業時間や性能は測っていない。
