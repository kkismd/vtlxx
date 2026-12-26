# G2：横3画面の迷路をスクロール表示する

[#1179](https://github.com/kkismd/vtlxx/issues/1179)・採用済みの実験契約 [#1176](https://github.com/kkismd/vtlxx/issues/1176)。**実験ブランチ専用**。G1b の全ゲームを画面外も更新し、自機を追うカメラで 768×224 px の世界から 256×240 px を表示する。下端16pxは空白。終了時は最後の画面を一度公開して止まる。音声、HUD、タイトル・結果画面はまだない。固定画面完成版や main は差し替えない。

## 使い方

repository rootで実行。Rust/Cargo 1.101.0、cc65 V2.19 (Git 5552824)、Python 3、Mesen Agent v0.1.0。正式CLIのNES設定・通常の無制限コンパイルでNROM-256・縦ミラーのROMを作る。

```sh
cargo build --locked -p vtlxx --bin vtlxx6502
R=experiments/maze-scroll-1156/render
D=$(mktemp -d)
python3 "$R/source.py" play > "$D/render.vtl"
cp crates/vtlxx/examples/nes/maze/maze.chr "$D/"
target/debug/vtlxx6502 "$D/render.vtl" -o "$D/render.nes"

# --outは新しい出力先。MESEN_AGENTは実行ファイルの絶対パス。
python3 "$R/check.py" --out "$D/check" --measure --negative
```

固定版 `archive/nes-maze-fixed-v1@caad3d7` の CHR をそのまま使用（0..44、8 KiB）。色は同版と同じ $0F,$01,$21,$30 × 8。G1b 統合 `3c56e82152c98b4fc3a7f6b422102d4f2703f42e` の `game/verify.py --source`（G1aの3表・核＋G1bゲーム）をそのまま連結する。PAD取得も正式固定版の `sample`。有限試験の計測用呼出表・意図的遅延・座標設定を通常版にリンクしない。

## G3への接続

`source.py` の `compose("play")` で実際の手続き・ドライバの全sourceを出力できる。G3が手続きを再利用する場合は、`game/verify.py --source` に `render/source.py fragment` を連結する。後者はmetadata・ドライバ・fixtureを含まない。起動は `enable=() scene=()`。各フレームで無条件に進めるのでなく、**一回の `tick=()` に一回だけ**、標準コントローラの捕捉→`game=P`→`stage=()`→`publish=()`。その後にPHASEを読み、非0ならすでに終局画面が公開済み。再初期化入口は `scene=()` で、最新入力をPAD/PREVに同期し、freshなVBlankで表示を切ってから `restart`。この順序は、再開時に押したままのAを新たな発射入力に変えない。

| storage |所有者と意味|
|---|---|
|1..63 のG1b規定範囲|ゲームが所有。世界Xは全幅、Yは別Cellの下位byte、actor/shotの有効flagはstate上位byte。[G1b仕様](../game/README.md)。|
|64,65|公開が終わったcamera（0..512 px）とresident開始世界列L（0..16）。最後のscroll（初回はmask onも）の後にだけcommit。|
|66,67|次回camera=clamp(playerX−124,0,512)、L'=clamp((camera>>4)−7,0,16)。A–Zを自由に作業に使う区間をまたぐので必ずstorage。|
|68|上位=valid（0/1）、下位=交換する世界列。右移動はL'+31、左移動はL'、変化なしは両byte 0。cameraの256px bank切替とLの変化は別の判定。|

常時residentは [L,L+31]。物理列 `p=c&31` の左は `$2000 + (p>>4)*$400 + 2*(p&15)`、右はその次のbyte。背景タイルは1=壁・2=通路、16pxのメタタイルは同じタイルを2×2個。14行の後ろにtile 0を2タイル行追加。初期/再初期だけ、表示OFF中に2面すべてのタイル1,920 B＋属性128 Bを明示的に0にしてから、paletteと32resident列を構築。通常は属性を書かない。幅1pxの合法な全遷移（0、±1の計1,537件）で、交換する32遷移の新旧2列はいずれも新旧viewportの外。後戻り時にも同じことが成り立つ。

固定頻度のNMIは通知 $0610=1 だけ。main側でcamera・交換時の左右各30 B・OAM shadowを完成させた後、溜まっていた通知を**捨て、次の通知**を待つ。OAMADDR=0/page2 DMAの後、交換時のみ CTRL=$84・latch整理・縦方向の30 B×2回、最終CTRL=$80 または $81、scroll=(camera低,0)、初回のみMASK=$1E、最後にcommit。待機中に何回NMIが来ても旧CIRAM/実OAM/scroll/commitは保持し、取り逃した更新の追いつき再生はしない。OAMはactor 5枠→shot 8枠の順で、残り51枠は非表示。activeだけ全幅の世界X−**候補**cameraを検査、0..255ならY−1・tile・attr=0・差の下位byteを出力する。左端の負数は部分表示せず、右端はNESの自然なclip。非表示枠はshadow全4 Bを$FFにする（実OAMのattrはhwが未実装bitを返さない）。

### 手続き・所有範囲

表は直接書く可能性のある作業Cell。呼出しを含む場合は各行に示す呼出先の集合を加える。全render手続きは **0:0** で既存の値stack prefixを変更しない。`game` のみ渡すpadを消費（1:0）。`sample` とG1b全体のMayWriteはそれぞれ実装と[G1bの表](../game/README.md)を参照。

|処理|直接の作業Cell／呼出|生存する値・書込|
|---|---|---|
|project / camera|K,N / L,C＋project|@66,67,68を生成。@64,65は変更しない。|
|prepare / tilepair|A,B,I / なし|CL=世界列を保持。左右30 Bを $0660..067D, $0680..069D に、共通上位番地と左下位番地を $06D0/D1 に置く。右下位=左+1。|
|oamprep / oamwrite|I,J,K,D,B,F,G,X,Y,T,A / なし|K=候補camera・J=slot・I=OAM offsetは固定書込みを越えて生存。slot0..12のshadowのみ。|
|stage|C＋camera/prepare/oamprep|実OAM・PPU・確定状態は変更しない。候補・stage・shadowはその後次の公開まで不変。|
|clearnts / resident|J / C,J,I,Y,T,A,X ＋prepare|clearntsはntaddr/zeroline/palstart/palgroupで2面とpaletteを初期化。residentはstripes/prepare/transfer/oamwriteによる全列・全64 OAM枠の初期化。通常tickからは呼ばない。|
|fresh / blank / notify|なし|freshはmainが$0610を消去し新NMIまで待機、blankはさらにMASK=0。notifyはPPU/Cell/storageに触れない。|
|dma / stripes / transfer / scroll / maskon|なし|PPU/OAMへの公開のみ。transferは準備済みデータを使用、scrollはKを読む。|
|publish / first / commit|K,C / K / N|K全幅をfresh以降保持。commitで64,65を確定。初回は背景構築済みのため転送不要。|
|scene|sample/blank/restart/project/clearnts/resident/oamprep/first|最新の入力を最初に保存し、restart後の自機X=20からcamera=0/L=0を実算。前シーンのcameraを初期化中に上書きしない。|
|tick|sample/game/stage/publish|padはgame入口までのみ、stage〜publish間は候補storage・stage・OAM shadowのみが必要。|
|probe / delay（試験のみ）|K / I＋stage/publish|ZLは往路/復路の区別。往路camera128でのみ、準備完了・clear前を意図的に遅らせる。|

新たに使用する通常RAMは単一の通知1 B、列stage60 B、header2 Bの計63 B。OAM shadow $0200..02FF は共通既存予約。camera の5 Cell（10 B）は既存のstorage plane $0300/$0400の割当てで、新しい物理BSSではない。旧Eの属性shadow 128 B・属性転送表は持たない。実リンクはZP 108 B、hardware stack $0100..01FF、TARGET_BSS $0300..050E。これら・OAM・通知・stage/headerは相互非重複で、RAM配置・製品runtime変更なし。

### 実資源とG3の予算

| 正式NESビルド | source B | 整数名＋静的列 | 手続き | arena B・空き | compile cycles |
|---|---:|---:|---:|---:|---:|
| 通常プレイ | 17,072 | 55＋3 | 51 | 8,089・16,487 | 5,400,528 |
| 自然入力の有限試験 | 17,540 | 55＋3 | 54 | 8,298・16,278 | 5,581,197 |
| 座標を明示した往復試験 | 18,018 | 55＋3 | 54 | 9,139・15,437 | 5,760,367 |

各ROMは40,976 B。通常版はG1b核単体の5,737 Bから+2,352 B。整数名・表は合計128中58、手続きは64中51、source最大65,535 B。G3が通常版に加えられる枠はそれぞれ70エントリ、13手続き、48,463 source B。実験用fixtureでは手続きの空きが10であることにも注意。compile cyclesは明示上限を隣接値まで探索し、この値では失敗、+1では通常と同一の全ROMが出ることを確認。wall timeではない。

- 通常source SHA-256: `4d9c57a2e0768372e00c272890e6af52ea595292c287a93af55b40066100d1fa`
- 通常ROM SHA-256: `c0cedb06c998dd4e02870c1d02f1bb6dd11bf424b70b4b12882ea287c4f24f10`
- 固定版CHR SHA-256: `7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5`

## 何を比べたか

- **通常入力**：動かしているのはG1bの全ゲーム。1Pコントローラの `$4016` へのstrobeと8回の読取りを検査し、実行前に作った独立ゲームモデルと各tickの全所有storageを比較する。東を押し続ける経路は開始位置の壁で自機X=24に止まり、カメラ0のまま敗北する。別経路は最初16更新だけ上、その後右、更新番号（0始まり）が31の倍数のときAも押す。これは重要な対照で、**ゲーム・弾・カメラ・実際の背景列交換を一緒に**通る。両経路ともRAM上の初期値/座標を注入しない。
- **限定往復**：同じrendererに全13枠有効の決められた世界座標を与え、自機Xを1ずつ前後する。自然プレイではない。0/±1、両端のclamp、camera 255/256 と 511/512、画面外Xの下位byte alias、相対X=−1/0/255/256、13枠同時表示、再初期化を扱う。上記2本で検証する本物のgameを「敵なしゲーム」に置き換えた主張はしない。
- **独立の表示期待**は世界の行文字列から計算する。各公開でCIRAM 2 KiB（両属性面0込み）、入れ替え世界列、候補と確定state、実CTRL/scroll、OAM shadow・DMA bus 全256 B・PPU実OAM（実装bitマスク）とPPU register busの番地・値・順を照合。更新0 BならDMAとscrollのみで、`$2006/$2007` の書込みは0回。32↔0と47↔15だけで行1/5/11のタイルが異なり、残り14組は交換前後の内容が同じ。最後のVRAM一致だけを以て転送成功とはしない。
- **画素の識別**：実CHRの2平面・paletteに基づき、camera=257/497の右端x=255、帰路255/15の左端x=0で、row 1/5/11の境界を観測する。これらは交換時に隠れていた列が後で可視になる地点で、交換直後の見た目の変化ではない。NMI受理、表示切替とpre-renderで実t/v/fineXの代表値を確認。真のVBlankを待つまでの旧画面と、公開後の画面を取り違えない。
- **比較の範囲**：旧E [#1130](https://github.com/kkismd/vtlxx/issues/1130) は別地形・1 sprite、8属性転送・属性shadow・周期通知を含む試作。Eの60 B＋8属性はmin余裕878 cyclesだったが、今回は13枠・ゲーム全体・属性転送なし・通知のみで同一workloadではない。G1bの4 NPC中心40,510や8弾57,504 cyclesは描画なし限定配置の値で、G2自然経路の最大と単純加算しない。いずれも実機、Windowsネイティブ、全入力・任意位相・全負荷60 Hzの保証ではない。

## 正式ROMでの結果（NTSC、CPU cycles）

**プレイ勝利経路では全ゲームを539回更新し、開始を含め540回公開。** カメラは0→419、列交換16回、最終score=300/WIN。背景列転送・DMA・scrollは同一VBlankで完了した。ゲームが1フレームに収まったという意味ではない。公開間隔は1/2/3/4フレームが29/435/72/3回、最も重いゲーム更新は87,343 cycles。この入力では切れ目なく60 Hzでゲームを進められない。

| 実測経路（初期化を除く） | 更新数 | game | camera | 列準備 | OAM準備 | 待ち | 公開手続きRTS後のVBlank残り |
|---|---:|---:|---:|---:|---:|---:|---:|
| 東固定・0 B・敗北 | 233 | 12,387–58,450 | 3,000 | 0 | 5,200–10,470 | 1,113–29,449 | 1,084–1,096 |
| 勝利経路・0 B | 523 | 16,434–87,343 | 2,993–3,005 | 0 | 7,048–14,194 | 57–29,647 | 1,084–1,096 |
| 勝利経路・60 B | 16 | 22,201–40,473 | 2,730–2,735 | 6,135–6,136 | 7,872–12,216 | 1,586–26,006 | 539–546 |
| 往復fixture・0 B | 996 | 0 | 2,993–3,022 | 0 | 13,820–14,270 | 4,193–10,265 | 1,084–1,096 |
| 往復fixture・60 B（遅延なし） | 31 | 0 | 2,730–3,003 | 6,020–6,136 | 13,884–14,210 | 3,797–4,292 | 537–547 |
| 往路の強制遅延・60 B | 1 | 0 | 2,735 | 6,135 | 14,270 | 9,671 | 537 |

各行はイベント別の最小/最大で、別々の更新の最大を合算しない。NMIはCPU受理7 cyclesからRTI終了まで**60 cycles**、DMAは513/514 stall＋OAMADDR/起動/RTSで531/532、60 Bの転送はCTRL・latch整理を含む538（0 Bなら0）、scroll 30、commit 505。各区間は手続き入口から戻り先の最初の命令までで末尾RTSを含む。外側JSR・呼出選択・padなど表外の命令はdriver、割込み時間はNMIへ分離。VBlank残りはpre-render先頭までのPPU実位置から計り、公開手続きRTSまでを差し引いた値。

- 勝利経路のゲーム最大はtick193、camera73、列交換なし：game87,343＋camera2,999＋OAM14,174＋wait12,773＋NMI240＋DMA532＋scroll30＋commit505＋driver498 = **119,094 wall cycles**。表示期限の残りは1,090。勝利経路の荷重によりclear前NMIを588回観測（510更新）。これは公開間隔が2 frame以上だった510回と同じ起点・単位ではない。別途フレーム番号の差で数えた。
- 遅延は往路camera127→128（世界32列を交換）で発生。意図的な負荷321,135 cycles、11 NMIの旧画面を保ち、clear以降の1 fresh NMIでDMAと60 Bを一度だけ公開。wall 356,991（うちNMI720、その他driver720）。余分なgame呼出なし、commit後残り537。再初期化込みの往復は1,028更新/1,030公開、往復の交換32件のうち28件は内容が等しく、4件だけ見た目が変わる。
- 初回scene wall 328,747（別に再初期化327,162）。これはblank・2面の初期化・最初の公開を含むsceneの時間で、定常tickに足さない。自然経路の値stack最大4/16・CPU stack最深書込 $01E4、往復fixtureは2/16・$01EA。スタック参照数の机上上界ではなくこの入力での実測。
- 3経路とも終端4フレームで全ゲーム状態・確定camera/L・CIRAM・実OAM・scroll・paletteの凍結を確認。通知は継続するが、ゲームの再呼出しやPPU/ゲームstorageの変更を認めない。

[機械可読の結果](results.json) には各代表更新の同時内訳、ハッシュ、別経路の観測数・freeze・公開間隔を収録。全公開の生CSVは `check.py` が出力する。`python3 "$R/report.py" "$D/check"` で同じ要約を作る。

負対照は、見た目が同じcamera256の転送省略（dirty publication missing transfer）、相対Xを先に下位byteへ切り捨て（OAM shadow）、古い通知を読んでからclearする順序（not fresh NMI）の3件を別々に構築し、いずれも意図した診断で棄却した。timeoutは成功扱いしない。workspaceのfmt / locked build / 全target Clippy（警告をerror扱い）/ 通常テスト424件成功表示、既存の正式NESテスト10/10成功。3経路合わせた1,804回の公開のうち初期/再初期は4回。通常プレイROMでも実入力で分岐してcamera78の画面を確認。音量・音質・実機タイミングをこの結果から推定しない。
