# #995 固定C3の8bit優先記述調査

基準 8fb5106d2f32b3d9f52f62c8f78b1bb1d6342075、S4、#960/#977/#987。#994/#875/#862。静的調査のみ。#990 integration/evidence/sites.csv の C3/S4 update2=通常、update1=ピークを使用。mainや実行コード変更なし。以下の断片は文法契約に照らした案でありコンパイル未確認。

## 値域・所有・転送の棚卸し
座標は画面内 x0..255,y0..223、方向0..3、残歩0..15、slot0..6、live/成功0..1、入力0..255、event0..63、phase0..2。scoreはCellのまま。距離合計最大478、初期best512。byte書込みは上位を保存する。全幅popは維持（AL=~不可）、byte引数はzero extend。全幅参照が残る値は全幅初期化/popで上位0を保証するか参照をselectorへ移す。呼出し先の破壊集合は下記の推移閉包。stack effectは現行維持。

|owner|stack effect|直接書込み・値域と方針|呼出し|
|---|---|---|---|
|tile|2--1|W/V signed候補→byte座標（契約変更は後述）、T0..223|なし|
|move|3--3|D方向,X/Y元座標,P/Q候補,S成功; 候補は現状signed|tile|
|option|4--0|M方向,R0..3,N0..4,O0..3; D読取|tile|
|choose|5--1|X/Y座標,D逆方向,I/J目標,N/O選択; midpoint/隣接は現状signed|option|
|step|7--5|A/B座標,C方向,H残歩,I/J目標,G reverse,E方向,F残歩,P/Q候補|choose（moveは現行本体では呼ばない）|
|nearest|0--0|L2..5,U0..512,E2..4/7,P/Q座標,R/S差,G距離,I/J目標; A/B読取|なし|
|actor|0--0|A/B/C/H snapshot,I/J目標,G成功,WL scratch; K caller所有|nearest,step|
|hit|2--1|A/B点,L2..5,P/Q角; byte|なし|
|impact|0--0|WL添字,G読取; score Cell|なし|
|fire|0--0|J0..1,X/Y点,G hit,WL/WH scratch; K読取|tile,hit,impact|
|advance|0--0|X/Y点,D方向,N0..2,G hit,WL scratch; K読取|tile,hit,impact|
|shots|2--0|K5/6,F要求|fire,advance|
|restart|0--0|Cell0..24のうち既存初期化対象のみ、レジスタ書込みなし|なし|
|decide|0--1|P pad,D方向,X/Y0..4|なし|
|player|0--0|Z方向,G成功,B/A座標|decide,move|
|actors|0--0|K1..5|actor|
|sight|0--1|A/B/P/Q座標,D方向,L2..5|なし|
|overlap|1--1|J slot,A/B座標; P/Q/K caller所有|なし|
|resolve|2--0|E flag|なし|
|contacts|0--0|K2..5,F/G flag,P/Q座標|overlap,resolve|
|game|1--0|P pad,E edge; fire edge stack prefix|restart,player,actors,sight,shots,contacts|

永続正本は@。actor→stepでKのみlive、nearestはA/B/C/H/K保持、step→chooseでA/B/C/H保持、choose→optionでX/Y/D/I/J保持、N/Oのみ意図した更新。advance→hit/impactでX/Y/D/N/K保持。shotsのFはfireの推移書込みに含まれない。contacts→overlapでK/F/G/P/Q保持。WL scratchは呼出しをまたがない。追加scratchは以下に限定、他の値の生存と衝突しないことを各段階で再確認。

## 段階A: 状態転送とフラグ
actor: WL=KL+1 AL=@L(WL) BL=@H(WL) WL=KL+8 CL=@L(WL) WL=KL+15 HL=@L(WL)。I/Jは IL=0 JL=0、nearestはA/Bをselector参照へ移す（距離案と同時に行うか、当面AH=0 BH=0を明示）。%=HL==0、step=AL,BL,CL,HL,IL,JL,0。戻りpopは既存 G=~ H=~ C=~ B=~ A=~。REM writeは WL=KL+15 @L=WL,HL。restartとsetupの全幅REM初期化は維持し、上位0を全25 Cell oracleで確認。物理配置変更不要。stepのH判定はHL、E=C→EL=CL、F=H-1→FL=HL-1、F=15→FL=15、戻りは ~=PL,QL,EL,FL,1 / ~=AL,BL,CL,HL,0（P/Qのbyte化は段階Bまで保留、現行P/Qが合法ならselectorでも同値）。K全幅初期化は残してもよい。nearestのI/Jはselector出力、他の利用者なし。
live判定は WL=LL+8 WH=@H(WL) %=WH、K版も同様。固定添字は WH=@H(9)。advanceのD&1は WL=DL&1 %=WL、decideは WL=PL&192 / %=WL==128 / %=WL==64、縦もWL=PL&48。WLはdecideの新規scratch、playerにliveなし。fireのJ=K-5→JL=KL-5、全幅参照を残さないかJH=0。sight/contacts/hitの座標・方向readは同じ添字のbyte readを共用、後続全幅参照がある段階では上位0を明示。gameのpad/prev/phase/eventはlow planeで保持可能だが既存全幅setupとscoreは維持。edgeは EL=PL^... の前にprevをbyte scratchに読み、EL=PL^WL&PL（左結合）。fire edgeは WL=EL&1 ~=WL。eventのread-modify-writeはbyte scratchで既存bitを保持し、scoreは全幅加算。resolveのstack条件はそのまま、pop追加で高速化を強制しない。

## 段階B: 座標と地形
重要判断: tileの任意signed入力契約を残す案と、内部呼出しだけbyteに限定する案を比較。後者を推奨するが、既存の範囲外入力を扱う単体契約を変更するので承認後に実装。外周壁のみでwrapを正当化しない。moveは左/上の減算前に0、右/下は先端+7を含め元座標247/215以下（右/下1pxで先端が範囲内となる条件は x<=247,y<=215）、他軸の+7も x<=248,y<=216。候補が範囲外なら既存失敗戻り。advanceはX=0/255,Y=0/223で方向に応じて弾消滅、座標を更新しない。fireの+4は合法8px box内で安全、spawn失敗のevent/slot順維持。chooseは候補中心±16の前に x>=16/x<=239,y>=16/y<=207、範囲外optionは壁扱いでN/O不変。midpoint±8は候補が範囲内なら安全、厳密不等号を維持。optionの4引数と順序は維持、R=0/1をbyte条件で準備して ~= 等の既存値stack転送を使用。chooseのscratchは例えば P/Q（stepではchoose後に定義、option/tileは破壊しない）を候補/中点/booleanに使う、X/Y/D/I/J/N/O保持。stepの認証済みsegment内1px移動は合法状態不変条件でbyte化、reverseのFL=15-HL維持。
tileは V/Wを全幅pop後、byte入力契約なら %=VL>=224 のみ必要（全callerでy保証なら省略可能、任意入力契約は別）。TL=VL&240; XCOLのbyte indexed static readがC3で利用できるかは未確認、現状 T=(V&240)+.XCOL(W) と ~=.MAZE(T) を第一段階では維持し上位0保証。静的表readを新機構で置換しない。座標の範囲外拒否をcallerに移した場合の追加費用を測る。

## 段階C: 距離・衝突
nearest: %=PL>=AL [ RL=PL-AL ] [ RL=AL-PL ]、Yも同様SL。G=RL+SL、%=G<U [ U=G EL=LL IL=PL JL=QL ]。E=7/U=512/L=2は初期化、tieはstrict <。R/S上位不要。P/Qはbyte readへ移行。hit: %=AL>=PL [ RL=AL-PL %=RL<8 [ %=BL>=QL [ RL=BL-QL %=RL<8 [ ~=LL #=() ] ] ] ]。Rはhitの新規scratch、fire/advanceのlive集合と非衝突。overlap: %=AL>=PL [ RL=AL-PL ] [ RL=PL-AL ] %=RL<8 [ Y同様 RLを再利用、%=RL<8 [ ~=1 #=() ] ]。Rはcontacts live集合と非衝突。X先行・早期終了、敵slot昇順、半開区間を維持。P/Qの上位は新条件では不要。A/Bはoverlap内でbyte read、Jはpop全幅。距離合計だけ16bit。

## 静的費用（非重複の部分見積）
#990 C3/S4 105423/181167、残存条件40265/69573、値比較0/8590、その他64489/102031。直接比較8..11cy、truth6..8、byte減算11、即値mask8、動的read10..11、添字加算10、固定read7。分岐ページ等の小差は未計上。以下は旧siteの実費から新準備・条件費用を引く局所見積、手続き全体の見積ではない。
- actor/step H==0 8訪問、旧2984/2952、新約64..80、削減約2900両方。状態read/writeの削減は旧個別文実費未取得のため別途計測。
- live: hit12、actors4、contacts3動的+3固定、fire1、advance2、sight/nearestは別。hit旧4860→約336、actors1620→112、contacts動的1215+固定1143→約126、fire405→28、advance1272→約62。合計旧10515→664程度、約9850削減両方。sight/nearestは未加算。scratch追加は上記に含む。
- advance D&1 8訪問旧2624→約112..128、約2500削減。decide4比較旧2232→約50..70、約2160削減。上記liveと重複なし。
- hit A<P+8 4訪問旧2388→約84、約2300削減。既存AL>=PLは維持し費用を再計上しない。
- overlap旧7733、6 X比較と減算、1 Y比較と減算（旧の両方向条件を置換）、7×(比較9..11+減算11+条件8..10+else JMP最大3)=217..245程度、約7480削減。既存実行負荷のX重なり1件に基づく。
- nearest signed差の負数条件2×3、旧約2230、byte比較約60。差の算術/絶対値の旧費用は別未計測。距離比較は維持。
- tile範囲検査旧8922/32714。callerへ移す検査の回数・省略可能範囲が未確定なので純削減未確定。仮に各probeに4 byte比較を要しても約240/880＋caller分岐費用だが、呼出し元の構造変更と重複を避けるため合計に含めない。
- choose値比較旧8590、16回の中点計算/比較/boolean生成をbyte化する候補。新準備・stack転送の正確な費用は未確定、合計に含めない。
上記の確度が比較的高い条件部分のみ約27200/29400削減（概算、実測でない）。tile/choose/状態転送を含む全体予測は保留。前回27k..41k/48k..76kは未検証仮説で合否条件ではない。

## 検証・後続分割
既存 game_cases.py は14ケース22更新、verify.py は全25 Cell、stack prefix/depth、死亡優先を独立期待で確認。edgesは弾壁衝突と再発射、edge-touchは差8、death/ally-hitは重なり、loadは4NPC中心/通常、restartは状態初期化。追加は変更契約を識別する代表例に限定: 差7/8両方向と0/255、Y223/224、候補±16の範囲外、同距離/同priority、非zero上位byteの局所入力（全幅pop契約を壊さない）、REM上位0、失敗時の座標不変。合法状態から到達不能なケースは内部契約の変更を明示し、ゲーム全体の不正状態保証を新設しない。独立期待を旧実装の出力から生成しない。
後続1: 状態転送・flag（A、nearestの参照整合を含むが距離演算はCまで維持）。後続2: 地形/座標（B、tile契約の判断後）。後続3: 距離/衝突（C）。後続4: 固定C3統合NES、各段階のsim65と代表NES費用、最終既存18条件、生成bytes/stack/残存費用。各段階1PR、既存oracle維持、shell固定。段階ごとの費用測定で重複を排除。正式採用・compiler変更なし。
未決: tileの内部契約縮小を承認するか、静的表readの現行byte文法可否、全幅転送の個別費用。実行・コンパイルは未実施。調査PRの独立レビュー後に後続issueを確定する。
