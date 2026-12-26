# G1b: 横3画面のゲーム更新

実験限定の #1178。G1a（c35adb2198fb8f880b00e549861ed7767f4903c8）の3表と移動核を変更せず利用し、固定版（#1174、caad3d7）のゲーム規則を 768×224 px に移した。**ゲーム更新のみ**。描画・カメラ・HUD・タイトル・結果画面・音声・言語拡張は含まない。

## 利用と再現

~~~sh
cargo build --locked -p vtlxx --bin vtlxx6502
export MESEN_AGENT=/absolute/path/to/mesen-agent
G=experiments/maze-scroll-1156/game
python3 "$G/verify.py" --source > /tmp/maze-game.vtl
python3 "$G/verify.py" --out /tmp/game-1178-results --measure --negative
~~~

出力先は新しいディレクトリ。cc65 の ca65/ld65 を PATH に置く。Windows 未確認。--source は親の world/verify.py --tables の出力・world/kernel.vtl・game.vtl の順に連結する。後続実験はこの**断片だけ**を使う。正式ROMのメタデータ、CHR、padの捕捉、初期入力の引継ぎ、ゲーム終了後の更新停止・再初期化は呼出側の責任。テストでは別途、固定版から capture 手続きだけを使用する。

1. 最初の標準パッドを一度捕捉し、PAD/PREVの双方にその値を置いて restart=()。保持していたAを発射エッジにしない。
2. プレイ中のみ game=捕捉pad。終了したら game を呼ばずに状態を保持する。別シーンから再開する時も、新しいcaptured padで双方を同期してからrestartする。restart自体はPAD/PREVを初期化しない。

## 格納と手続き

Xは全幅Cellで読み書き、Yは初期化時に全幅で高位0にし、その後の位置更新は下位byteだけを書き換える。actorのX/dir+live/rem/Yは **1..5 / 8..12 / 15..19 / 48..52**、shotのX/dir+live/Yは **32..39 / 40..47 / 56..63**。ゲーム本体は20..26のSCORE/PAD/PREV/PHASE/EVENT/TURN/INPUTDIRを所有。64以降のカメラ領域・予約外storageは変更しない。既存storage内でYを13セル（26 B）に分離したが、物理配置・追加RAM・compiler変更はない。テスト専用マーカー $0600 はゲーム本体のRAMではない。

以下で直接は書く可能性のある作業Cell（byteの部分書込みも含む）、呼出は推移的に加わる直接集合を示す。たとえば actor の上限は actor 自身＋nearest＋step＋choose＋option＋tile の和集合。G1aは[手続き契約](../world/kernel.vtl)を参照。storage欄は書込先（明記のない限り読取のみ）。m:n は消費m・生成nで、その下のprefixは値・深さとも保存する。

|手続き|stack|直接 MayWrite|呼出（推移集合を加える）|呼出で保つ値／返す値・storage書込|
|---|---|---|---|---|
|tile|0:0|T|なし|W,Vを保ち T=通路|
|move|3:3|D,Y,X,P,Q,W,V|tile|Z,Cを保ち元X/Y/dir→候補X/Y/成功。失敗は元座標|
|option|0:0|R,N,O|tile|方向候補Mと逆向きDを保つ|
|choose|0:0|D,N,O,W,V,P,R,M|option|X,Y,I,Jを保ちNを返す。Dは逆向きに変わる|
|step|0:0|X,Y,D,E,F,P,Q,A,B,C,H,G|choose|A,B,C,H,Gに結果。K,I,J保存。途中歩は地形・chooseを呼ばない|
|nearest|0:0|E,U,L,W,P,Q,R,S,G,I,J|なし|A,B,C,H,Kを保ちE=先勝ちID、I/J=目標（E=7なら未定）|
|actor|0:0|W,A,B,C,H,I,J,G|nearest, step|K=NPCを保存。成功だけX/Y/dir/remを書込|
|hit|0:0|L,W,P,Q,R,G|なし|X/Y,K,D,Nと外側のE/Fを保ちG=最初の生存命中ID、なし7|
|impact|0:0|W|なし|Gの敵liveを落としSCORE+100、EVENTに4|
|fire|0:0|W,X,Y,V|tile,hit,impact|K,J,U,E,Fを保つ。中心が壁またはowner inactiveは何もしない。開始位置/方向を記録し、命中時は同一要求で次枠を探さない|
|advance|0:0|W,X,Y,D,N,V|tile,hit,impact|K保存。各1pxの有効位置だけ更新、壁/境界/命中でliveを消す。射手の生死は見ない|
|tryfire|0:0|W,K|fire|J/U/E/Fを保ち、指定4枠内の最小空IDだけ使用|
|shots|2:0|F,K,E,J,U|tryfire,advance|自機要求、味方要求の順に処理し、全8枠をID順に進める。F=味方要求は自機要求処理中に保存|
|restart|0:0|K,W|なし|全actor/shotおよび20,23..26を再初期化。PAD/PREVは呼出側|
|decide|0:1|P,D,X,Y,W|なし|捕捉pad/現在の向きから方向または4|
|player|0:0|Z,W,V,T,C,G,B,A|decide,move,tile|方向予約/入力、成功後の自機X/Y/dirだけを公開。Z,Cとstack上の発射要求がtile/moveを越えて生存|
|actors|0:0|K,W|actor|生存NPCを味方→敵昇順。Kはactor前後で同じ|
|sight|0:1|W,A,B,D,L,P,Q|なし|味方の向く軸の厳密前方。他軸は全座標一致、壁遮蔽は追加しない|
|overlap|1:1|J,W,A,B,R|なし|K,P,Q,F,Gを保ち、両軸とも差8未満なら真|
|resolve|2:0|E,W|なし|自機死亡が全滅勝利より優先。PHASE/EVENT、自機live|
|contacts|0:0|K,F,G,W,P,Q|overlap,resolve|各敵liveを再読取り、味方live/EVENT・resolveの結果を反映|
|game|1:0|P,W,E|player,actors,sight,shots,contacts|PAD/EVENT/PREV設定→スタックにA押下エッジ保護→左記順。A–Zに永続値なし|

nearest/overlap は全幅の非負差を取る。hit はXが敵左辺以上であることを確認してから全幅差を比較する。Yは有効な左上が0..216なので負差のbyte折返しは40以上：8未満と混同しない。sight は同一Yで厳密前後、縦は**全幅X**の一致を要求する。壁で消えるのは飛翔中で、射線判定そのものではない。

## 実行確認と計測

正式CLIで生成した縦ミラーNROM（40,976 B、blank CHR 8,192 B）を既存nes_runner経由でMesen Agent実行。起動後、初回同期→自然padで方向予約と射撃→再同期・再開。各入力で $4016 を1回strobeしてD0を8回読んだことを観測し、行正本からPythonの矩形/距離モデルが予測した全所有storage（全幅）と実値を逐一比較する。自機 (20,196) から上へ16px、右移動中に上を予約、閉じた交差点 (36,180) は通過し、(84,180) で離したキーの予約が成立して (84,179) へ曲がった。各8方向集合の全探索ではない。

別の**限定状態注入**では、行11で自機更新のみ720px往復（敵を消して勝利したゲームを続けた扱いにはしない）、両境界で自機/NPC/弾の双方向移動、X=260/516、差7/8、nearest同点、射線方向・壁の先、全8弾・空枠再利用・死んだ射手の弾継続、即時/進行中二重命中、接触・同時勝敗・端点・汚した全所有storageの再初期化を検証。既存prefix 2値を全手続きで、外部storageは番兵・write hookで検証。RESETのゼロは成功ではない。全ケース終了後の明示マーカーが必要。外側120秒、最大500フレーム。負対照はnearest/hitの差を下位byte化、4+4を混ぜる誤実装を**それぞれ区別する特定の不一致**で拒否する。

同一CLI・同一ハーネス・両地形の共通通路での game 1回（CPU cycles）。固定版は固定地形/8bit格納、新版は3面地形/全幅X。それぞれ合法な同じ位置・向き・残距離・弾状態を注入し、一致した意味上の状態を比較した。表は手続き入口→呼出後最初の命令、末尾RTS込み・外側JSRなし。親の時間には内部JSR/RTSと子が含まれる。足し合わせない。fixtureのpad捕捉・待ち・マーカー・Luaは計測区間外。

|局所負荷|固定版 game|横長 game|横長 actors / shots / contacts（内訳）|
|---|---:|---:|---:|
|通常：4 NPC が区間途中、8枠中空きあり|9,783|23,762|4,023 / 8,179 / 8,279|
|4 NPC が同時に中心で判断|13,903|40,510|20,771 / 8,179 / 8,279|
|4 NPC は区間途中、8弾すべて有効|16,549|57,504|4,023 / 41,921 / 8,279|

通常途中の step 4回は合計1,592（各398）、move 1回は1,399。中心stepには配置と選択肢が影響するので、G1aの特定入力3,217を一律に代入しない。桁跨ぎを含むゲーム全体の4代表経路や呼出回数と全内訳は [results.json](results.json)。ゲームのみで既に約29,780 cycles/NTSCフレームを超える条件がある。60Hz保証ではなく、後続G2/G3で組み合わせを評価する基準である。

|成果物|固定：断片 / fixtureあり|横長：断片 / fixtureあり|
|---|---:|---:|
|生成 arena (24,576 B中)|4,456 / 5,033 B|5,737 / 6,314 B|
|正式host compile cycles|3,636,996 / 4,028,464|3,772,389 / 4,166,287|
|断片の整数名 / 静的列 / 手続き|46 / 2 / 22|50 / 3 / 22|
|fixtureの値stack最高（prefix 2込）/ CPU stack最深書込|6段 / $01EC|6段 / $01EA|

実コンパイル費用は最小成功 --cycle-limit の1少ない値。既定値はNES制限なし。正式compiler・ZP/BSSレイアウト変更なし。SHA-256は断片/driver込みsourceおよびROM/CHRごとにresults.jsonへ記録。Rust/Cargo 1.101.0、cc65 V2.19 (Git 5552824)、Mesen Agent v0.1.0、Python 3.12.16。fmt、locked workspace build、Clippy全target警告エラー、workspace回帰と正式NES 10件を実行。実機・Windows、全入力/任意割込み位相、描画を含む同時負荷は未検証。

横長の自然連続104更新の game は15,948〜43,707 cycles（初期化、再初期化後の単発確認、注入区間を除外）。全1,623ケースのうち1,440は行11往復の各1px確認であり、1,623種類の異なる自然入力ではない。負対照の実際の診断：nearestが敵ID 2でなく3、別bankでhitが7でなく2、混合pool時にEVENTが2でなく3。
