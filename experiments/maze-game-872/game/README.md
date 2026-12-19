# #946: 通常ゲーム更新を正式NESで測る

全5キャラ・2弾が2更新とも生きている条件で、区間中の更新は **146,469 cycles**、4 NPCが同時に進路を選ぶ更新は **244,954 cycles**。いずれも実際のNROM上の通常CPU費用で、NMI・新規通知待ち・入力MMIO・観測・初期化を含めない。ゲーム規則は成立したが、1更新をNTSCの1 frameに収めることはできなかった。

## 何を動かしたか（#872 / #862）

[#940](https://github.com/kkismd/vtlxx/issues/940) の第6工程。製品・正式テスト・CI・mainは変更しない。[生成器](build_game.py) は #941 の地形C、#942 の move、#943 の step/choose、#944 の packed枠・actor、#945 の shots を組み合わせる。[通常更新](owner.vtl) は正式6502、正式NESの実入力、決定的入力、遅延ありで同じもの。発射・撃破を記録する2箇所は、既存shotsで合法な発射点と命中が確定する位置に限り書込みを足す。要求だけ・満杯・壁への発射は発射イベントではない。発射直後の命中も報告する。

- スナップショット→player→味方→敵2〜4→A新規押下・味方照準からの発射要求→shots→生存敵との接触→勝敗確定→引渡し。Aのedgeは入力時に計算して値stackに残し、射手・敵位置はキャラ更新後の値。味方は左上座標が同じ行／列かつ前方の生存敵にだけ要求を出す。死亡は全滅より優先。
- 正本は既存512 Bの @。1–7=X/Yのlow/high、8–14=方向/activeのlow/high、15–19=5キャラの区間残、20=score、21/22=pad現在/前回、23=phase（0進行/1勝利/2死亡）、24=イベント。**24 Cell=48 B**（0番は検査用、ゲームでは使わない）。終了中も入力を採取し、再開時はstepを行わない。PREVにそのsnapshotを保存済み。ターンをまたぐA–Zの正本、全状態の複製、新しいキューはない。
- Cへは確定した7枠の座標・向き・active、score・phase。Dへはその更新のmask（1 player発射、2 味方発射、4 撃破、8 味方被弾、16 player死亡、32 勝利）。同種の複数撃破はmaskの1bitに集約、得点は敵ごとに加算。描画・音・HUD・失ったイベントの再生は行わない。

### 呼出しと資源

以下は直接変更する一時Cell、入れ子の変更、callerから見た生存値。名前のないscratch保存規約はない。値stack以外の引数は既存owner内または狭いprivate手続きで明記する。

|呼出し（stack引数→結果）|direct MayWrite / 下位呼出しとLiveOut|
|---|---|
|game (pad→空)|P,E。再開はrestart（A–Z変更なし）。通常はplayer・actors・sight・shots・contactsの和。A–ZのLiveOutなし。playerの発射edge 1 Cellだけをstackに保持。sightはその上に味方要求を返し、shotsは2個とも消費。|
|player (空→空) / decide (空→方向または4)|player: Z,G,B,A。decide: P,D,X,Y。現在の向きは正本から再読し、返値だけを採用。moveのdirect D,Y,X,P,Q,S＋tileのW,V,Tに対し、唯一のLiveOut Zは非重複。直角時のみ格子中心を検査し、移動成功時のみ方向も書く。|
|actors (空→空) / actor (空→空、K=対象)|actors: Kのみ。actorのdirect A,B,C,H,I,J,G。nearestは L,U,E,P,Q,R,S,G,I,J、stepは A,B,C,H,I,J,G,E,F,P,Q＋choose/option/tileの X,Y,D,N,O,M,R,W,V,T。Kに重なりなし。actor内では最寄り探索がA/B/C/H、chooseがstepのA/B/C/Hを保持。stage 3/4の契約を再利用。|
|sight (空→bool)、shots (player要求,味方要求→空)|sight: A,B,D,L,P,Q、呼出しなし。shots: K,F。fire: J,X,Y,G、advance: X,Y,D,N,G。tile: W,V,T、hit: A,B,L,P,Q、impactは @ のみ。K/F、またはadvanceの座標・向き・残歩は各下位の変更対象と非重複。追加イベント書込みはA–Zを変更しない。|
|contacts (空→空) / overlap (対象→bool) / resolve (dead,empty→空)|contacts: K,F,G,P,Q。overlapは敵P/Qを読むが変更はJ,A,Bだけ。次の接触判定・loopに必要なK/F/G/P/Qに重なりなし。resolveはEだけ変更、保持不要。合成試験以外で同時にdead/emptyを立てる経路はない。|
|sample, notify, sync（固定8bit、空→空）|sampleは一時A–GとP。Pを通常引数に移した後は不要。notifyは専用物理RAM 1 byteのみ。syncは専用byteのclear・待機と引渡しmarkerのみ。値stack・通常scratchはNMIから不使用。|

値stack上界は、gameの発射edge 1＋actor→stepの最大7引数=**8 Cell**。choose→optionは4引数（最後の比較式の中間を含めても7以下）、move・shotsの座標/候補・接触の比較もこの範囲。sightは空からboolを1つ生成、shotsは両引数を消費しadvanceに入る。早期復帰は結果数を保つ。代表負荷は両更新とも実測8、sim65ではcaller prefix 1を加えて全22回復帰時に値と深さを照合。16 Cellの予約は増やさない。

物理SPは別。計測ROMは初期FF、ピーク中の最小 **DF**、通常区間 **E3**（NMI位相により実入力版の通常はE5）。保守的静的上界は36 B：RESET→driver→最終chunk→turn→game→actors→actor→step→choose→option→tileの10 JSR=20 B、runtime呼出し（比較→compare_cells→rt_need_twoなど）最大3 JSR=6 B、rt_push等の一時PHA最大2 Bを安全側で足し、NMIの自動3＋A/X/Y保存3＋body JSR2=8 B。観測32 Bは全命令境界での割込み試験ではない。非入れ子NMI、IRQ/DMCなし、通常復帰が対象。

## 正しさと同期

[固定期待](game_cases.py)はゲーム実装の出力を写さず、合法区間・地図・半開矩形から先に決めた。通常sim65 CLIで14ケース22更新の全25 Cell（番兵含む）とprefixを照合。同じ22更新を正式NES ROMのRESETから走らせ、更新完了時と新規通知後の引渡し時の双方で全25 Cellを照合。[実ログ](evidence.txt)にsim65全行、各ROMのSHAとNESの実観測を載せた。

- 左右同時、両軸時の現在方向優先・水平既定、中心外の直角停止と反転を区別。発射・保持・解放・再押下では壁で弾が空いた後の保持でも再発射しない。味方が向きの合う敵へ撃つ場合と、自分だけ被弾して消える場合を区別。
- 最後の敵は更新前 (41,20) から (40,20) へ。弾の (38,24)→39→40 で敵が消え、重なっているplayerは死なず、score 37→137、勝利。弾なしの別ケースは死亡、辺だけなら非接触。死亡優先の両flagは通常の更新順では到達しないため、sim65およびdeath ROMの初期化前に resolve(1,1) を**合成**で試した。
- 終了時のSTART保持・解放では正本の座標・弾・得点は凍結。START+Aで全枠・区間・得点・phaseを初期化、次回のA保持でplayerは撃たない。
- 実入力はcontroller例と同じstrobe 1,0・8回のD0読取。Mesenの標準padに右を保持させ、ゲーム内storageへのpad注入を行わず、毎回8 read→snapshot 128→player X=21,22を確認。通常初期配置のboot ROMと5キャラ＋2弾のpad ROMはmainループを回す。決定的入力版も同じgameを呼ぶ。
- [同期コード](nes.vtl) は更新・イベント準備完了後、同一固定手続きで通知を0にし、同一byteのbit 0を待って即markerを書く。実ROM命令列は `STA $0610; LDA $0610; TAX; AND #1; BEQ (LDAへ); TXA; LDA #$C3; STA $0611`。clearと初回readの間に通知が来ても再clearはない（この狭い位相は静的確認）。PPUSTATUSは同期通知ではない。
- 実vector、RESET→driver、別frameのNMI→set→RTI→保存されたPC/SP/A/X/Y/statusへ復帰、更新・clear・新規set・引渡しをLuaで照合。遅延版は400回の固定反復を更新完了後に入れ、**各回で10 NMI**が通っても追加更新／引渡しなし。clear後に新規set 1回だけを消費。通常2回目の引渡し間隔は5 frame (148,905 cycles)、遅延版15 frame (446,704 cycles)。保証したのは**遅延中に新しい状態を公開しないこと**。画面の維持や描画転送を実証したのではない。

## CPU費用と #875 への引渡し

正しさ確認後、決定的load ROMを再実行して、実ゲームの `JSR game` 開始から復帰先PCまでを測った。被割込み区間はvector入口−7からRTI入口＋6までを実測して差引く（ここでは毎回60 cycles）。入力snapshotは既にstackにあり、引数を積むshell・初期化・marker・待機・遅延・PPU描画は範囲外。実パッド採取とpackは別に263 cycles（入口からRTS完了、callerのJSR 6を除く）。Luaの監視にguest命令の追加なし。

|NES上の実測 cycles（内訳は重複しない）|4 NPC同時中心・更新1|全NPC区間中・更新2|
|---|---:|---:|
|入力edge・phase・gameの呼出しと復帰等（残差）|1,885|1,885|
|playerの入力解釈・1px移動|14,870|14,870|
|4 NPCの選択・区間移動・属性書戻し|138,285|39,800|
|味方の射線確認|4,756|4,756|
|shots（要求処理、2発×2歩の地形・命中検査）|62,378|62,378|
|生存敵接触・勝敗|22,780|22,780|
|**合計**|**244,954**|**146,469**|

5体・2弾は前後ともactive。両更新でmove 1、actor/step 4、advance 2、hit 4、味方の要求1（弾枠満杯）。地形照会22→6、choose 4→0、nearest 1→0。中心選択の4回だけで **79,841 cycles**（NPC行の内数）。初期値がactiveというだけで測定負荷とせず、各更新後の区間残15→14、弾X=42/102→44/104も検査。4 NPCの中心が同期するとピークが集中し、合法区間中は方向再選択不要。全員が16回連続で無停止移動して次の中心へ行く場合の周期は16**更新**であり、16表示frameではない。

1 frame約29,780 cyclesに対し更新本体だけで通常116,689、ピーク215,174 cycles超過。NMI・パッド・将来の周期作業を足す前でもそれぞれ約4.92/8.23 frame分で、60 Hzの更新は不可。VBlank約2,273 cyclesは将来のPPU転送の**別の期限**。転送可能バイト数や前回画面の保持は未確認。旧#873の不完全な更新との倍率比較なし。

通常負荷では弾の処理が最大（約43%）、次が4体の区間移動（約27%）。#875で先に調べるなら、通過が多い2発×2歩×最大3敵のactive/矩形読取・添字helper、および確定区間の属性更新。中心時は4候補×4体と最寄り判定が集中的に乗る。既に内側の再探索は除いてある。ゲーム規則を変える間引き、chooser再設計、固定8bitへの構文追加をこの結果だけで採用しない。

## ROM・追試

基準 `d9971b371e062e038306e598a61af9c5f9eba0ad`。期待を先に固定した2コミットの最終 `2ab0f1b3e2b77f41f23f81ec04f823555294f341`、検証source `41aaa967750b7b665054ccb341625a7609ead85b`（tree `529c8f385eedd4fc501315d02522154fdd586bf4`）。[実測ROMのmap・アドレス](cost-addresses.json)。RESET=$8641、NMI=$8696→JSR $BB47、RTI=$86A3、IRQ=$86A5。driver operand $868F→$C02C、turn内 $BC3A: JSR $BAA7。地形・移動など全通常手続き本体 **6,481 B**（restart 926 Bを含む）、2表480 B。計測版全arena使用8,330 B（空chunk・driver、固定8bit・turn・fixture初期化を含む。arena予約24 KiBではない）。リンクmapはTARGET_BSS $0300..$050E、ZP $00..$6B、CPU stack $0100台・OAM $0200台と非重複。実験専用物理RAMはNMI通知 $0610 が1 B、別に検査marker $0611（deathの合成確認のみ $0612）。固定PRG 32 KiB、既存CHR 8 KiB。不使用の余白を転送／利用可能RAM量とは扱わない。

Linux、Python 3.12.16、Rust 1.100.1、cc65 release V2.19（ca65/ld65/sim65表示 V2.18 Git 5552824）、Mesen Agent v0.1.0（core 2.1.1、配布archive SHA-256 `bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2`）。cc65をPATH、MESEN_AGENTを実行ファイルに設定しrepo rootから:

```sh
export PYTHONDONTWRITEBYTECODE=1
cargo build --locked -p vtlxx --bin vtlxx6502
p=experiments/maze-game-872/game
out=$(mktemp -d)
python3 "$p/verify.py" "$out/sim"
python3 "$p/run.py" "${CARGO_TARGET_DIR:-target}/debug/vtlxx6502" "$out/nes"
```

各出力に正式source、ROM・CHR同一性検査、同じCLIの実link map/labels、script、実JSONL・traceを残す。raw cyclesの完全一致は同条件の再現用で意味論の合否基準ではない。実機・Windows、全入力組合せ、全割込み位相、長期得点のoverflow、映像・音声、60Hz向け製品最適化は未検証／対象外。

**#874 工程記録。** 期待固定時に発射テストの射手が外周壁にはみ出すことを自己発見し、実装前に合法なx=232と保持中の空き枠に訂正。sim65初回は同名Pythonモジュールの衝突、正式ソースの手続き名長・空白・引数受取りで停止し修正。状態検証は入力モデルの期待を緩めることなく通過。NESの初回は未exportのstorageラベル仮定とNMIサイクルの誤った54固定を発見。既存rngラベル直前の配置をruntimeとmapで確認し、割込み時間はRTIまで実測して除外する方式に修正。新規処理を完了扱いする前に、実入力・全正本・再開始・遅延版・通常およびピークを再検証。独立PRレビューは別工程、実工数は未計測。
