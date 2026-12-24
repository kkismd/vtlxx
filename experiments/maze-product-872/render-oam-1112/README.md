# #1112 迷路の7スロットを実OAMへ公開する

**正式NES ROM全18条件・30更新で、ゲームの状態と同じプレイヤー・味方・敵・弾を公開した。** 全員が生きているcostではOAM準備3,552 cycles、DMAのCPU停止513 cycles。通常の公開間隔は29,778 cycles。強制遅延の2更新はそれぞれ8フレーム後に1回だけ公開し、途中の画面は取り戻さない。これは固定迷路＋スプライトだけの測定であり、HUD・音声を含む60 Hzの保証ではない。

## 入力と描画契約

正式製品は `main@2fd6dc69d65581f6a7c0acaae8eff98e6dc92d43`、基準は #1111 統合 `experiment/maze-render-872@0b8e72b2117eda21a4d5093204e9688ed5acb98b`。#1107の[ゲーム本体](../evidence/game.vtl)9,818 B、各tail、全25 Cellの期待値は #1111 の3つのSHA-256を照合して読む。ゲーム本体は1 byteも変えない。[合成](run.py)は #1111 の背景・enable・有限idleを保持し、旧syncを[OAM手続き](oam.vtl)と初回/定常の選択に置換する。[代表tail差分](evidence/cost-tail.diff)。

- 初期背景は16×14（壁131/通路93）を2×2タイルに拡張、HUDの2行は空白。旧CHRの先頭48 Bを保存する。色 `0F 01 21 30` ×8・全960タイル・全64属性を書き、VBlank中にCTRL=0、SCROLL=0,0、MASK=$0A、CTRL=$80。全1,056回の順序・アドレス・各値、VRAMとpalette実値を確認した。BGは以後変更しない。
- `game → done → oamprep → (lateだけ既存遅延) → show`。OAM準備はgameの帰還後にだけCellをscratchとして使い、storage読取り専用、値stackは入口・帰還時とも空。通常手続きで7回反復し、固定8bit手続きで4回のindexed **RAM** store。slot iではposition Cell i+1の上/下がy/x、Cell i+8の上/下がlive/dir。live≠0なら[(y−1) mod 256,tile,0,x]、それ以外は4 BともFF。phaseによる例外はなく、残り57スロットもRESETのFFを維持する。座標・衝突ルールは不変。
- 下表の素材はいずれもpattern table 0の8×8、属性0（palette 0、前景、flipなし）。方向は上→右→下→左、下表の上向きマスクを素材生成時に時計回り90度ずつ回すだけで、ゲーム中のsprite順序は固定。各 # は表の色index、. は透明。8 KiB CHR全体SHA-256 `29e55cf242c42c4439ea5f6c519e15e21916ca715d56e4944c71400a5c181065`。

|スロット|tile番号|色|上向きマスク（上から）|
|---|---|---|---|
|0 player|3..6|2|`...##.../..####../.######./##.##.##/...##.../...##.../..####../........`|
|1 ally|7..10|3|`...##.../..#..#../.#.##.#./#..##..#/.#.##.#./..####../...##.../........`|
|2..4 enemy|11..14|1|`...##.../..####../.#....#./##.##.##/########/.#.##.#./.#....#./........`|
|5..6 bullet|15|3|点 (0,0) のみ（方向不問）|

初回/定常の選択は通常側の専有byte $0613（RESET=0、初回公開帰還後1）で、**待機前**に終わる。初回の固定手続き `firstdma` は $0610をclear→新通知のbit待機→OAMADDR=0→$4014=2→DMA完了→MASK=$1E→$0611=C3→RTS。定常 `present` ではMASK書込みだけなくなる。以後CTRL/SCROLL/MASK変更、PPUSTATUS待機、NMI再enableなし。NMI bodyは従来どおり `LDA #1; STA $0610; RTS` のみ。有限入力は最後の画面を保持してidle、実padのboot/padはゲームを継続する。

## 何を別々に確かめたか

[観測器](oam-check.lua)は [#1107の観測器](../observe.lua)に追加し、正式CLI無patchで生成した各ROMをMesen Agentで150フレーム実行した。17種のROM、18入力条件、30回の期待更新すべてを必須とする。同一ROMの異なる入力も別の条件として数える。正式linkとROMのvector、driver/NMI operand、実JSR・待機命令列・復帰先から観測PCを決める。RESET時の実PPU OAMの値は仮定しない。

1. 独立した旧snapshotの25 Cellと固定のslot/素材表だけから各更新の256 Bを投影（実shadowやROM出力を期待値に使わない）。game完了、OAM準備の実JSR帰還、公開でstorage・値stackを検査。書込み中は28 byteの順・値、帰還・DMA開始・公開でshadow全256 B、さらに本物のDMAが$2004へ書いた256 byteの順・値を全bit照合する。最後に実PPU `nesSpriteRam` 全256 Bを比較（attributeは未実装bitを除く$E3 mask、shadow/DMA busはmaskなし）。
2. costの全7 active・各向き・敵減少・edgesの弾消滅/再出現・death/restartも同じ規則。実padはstrobe 1→0・8 read、期待snapshot、合成死亡優先を保持。VBごとのNMIとRTIのPC/A/X/Y/P/SP復帰、clear後の新通知1回、実待機成立、OAMADDR→DMA→最終byte→必要なMASK→C3まで同じPPU VBlankであることを確認。有限idleは追加DMAも画面変化も不可。無限padで期待区間のあとに正しく続く更新は追加DMAエラーにしない。
3. lateは準備完了後の214,609 cyclesで7回の古い通知を捨てる。最初はsprite OFF。2回目には実shadowのplayer x=22、前回の実PPU OAM x=21で区別でき、7回のNMI時に前のOAMとBGを保つことを検査した。新通知ごと1DMA、catch-upなし。未完成pageは「準備帰還・28順序書込み・全page一致」のいずれか、または開始時点のready検査で検出する。
4. 正式CLIから作り直した負対照：edgesのinactive Yを255→254にしたROMは `unexpected shadow write`、costの初回待機をbit=1から0にしたROMは `OAM not in fresh VBlank` で失敗。いずれもROM差分は1 byte、同じPCの観測器を使用した。

## CPUとVBlankを区別した測定

区間1はBG/NMI **enable→初回公開**、2は前回C3→次回C3（バス書込み基準）。game・OAM準備は外JSRから呼出元復帰までのnet。padはsample入口〜RTS（外JSRはdriver）。遅延、bit待機、NMI entry〜RTI、非待機driverを別計時。DMAは `STA $4014` の手前から後続LDA即値の次命令までの時間差から通常命令4+2 cyclesを引く。CPU命令6 cyclesはdriver側にだけ含め、**8区間の総和=wall** を毎回検査した。

|条件|frame|wall|game|pad|準備|NMI|driver非待機|bit待機|DMA停止|人工遅延|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|cost 1・4 NPC同時選択|14→15|30,342|15,359|0|3,552|60|143|10,715|513|0|
|cost 2・通常|15→16|29,778|11,156|0|3,552|60|306|14,191|513|0|
|pad 1|14→15|30,344|15,359|193|3,552|60|238|10,429|513|0|
|pad 2|15→16|29,772|11,156|193|3,552|60|404|13,894|513|0|
|late 1|14→22|238,804|15,359|0|3,552|480|143|4,148|513|214,609|
|late 2|22→30|238,240|11,156|0|3,552|480|306|7,624|513|214,609|

フレーム全体約29,780 cyclesに対し、costのbit待機以外（NMI/DMA込み）はピーク初回19,627・通常15,587、参考残り10,153・14,193。初回はenable点と公開点の位相が違い、wallがフレーム長を超えても次のVBlankに公開している。実際のbit待機は10,715・14,191（#1111は14,290・18,459）。強制遅延以外の28更新は全て次フレーム、lateの2更新は8フレーム差。起動costはRESET→driver 74,073、driver→bginit 474、BG初期化282,689、終了→enable 27,569。初回enableはframe 14/241.154。初期化は毎更新の費用ではない。

### VBlank内台帳

[代表trace](evidence/representative.log)の `OAMVB` は実CPUのhardware entryからのcycles（割込開始はwrapper先頭−7）、括弧内はPPUのscanline.dot。RTIは完了、waitは成功時TXA直後。frame全体の余りとここでの残りは足し算しない。

|条件|frame|RTI|wait|OAMADDR|DMA開始|最終byte|MASK|C3|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|cost初回|15|60|72|78|84 (241.263)|597 (246.97)|603|609 (246.133)|
|cost定常|16|60|77|83|89 (241.274)|602 (246.108)|—|608 (246.126)|
|late初回|22|60|72|78|84 (241.259)|597 (246.93)|603|609 (246.129)|
|late定常|30|60|75|81|87 (241.265)|600 (246.99)|—|606 (246.117)|

約2,273 cyclesのVBlank開始（241.1）からC3までの使用量は、cost初回約612、定常約610、次のpre-render 261.1まで約1,661/1,663 cycles。30回中最も遅い公開でも残り1,653 cycles（PPU dot差÷3）。hardware entry起点の表とは起点が違う。

**条件付きの保守的な根拠**：この正式ROMで新しいVBlankの前からbit待機に入り、DMCや他の割込みがない場合。edgeから割込受理まで8 cyclesを見込む。hardware entry・wrapper・通知・RTIは実測60。実ROMのpollは `LDA abs; TAX; AND #1; BEQ poll; TXA`。最悪、古い読取りの反復を終えて再読する分も含め26 cycles（不成立1周最大12、成功12以下＋余裕）。待機成立後は割込みや一般JSRを挟まず、各 `LDA #imm; STA abs` 6 cycles ×4（定常3）、DMA停止最大514。計632 cycles（定常626）、概算残り少なくとも1,641（定常1,647）。これは当該経路の見積りであり、notifyが既に古い場合や任意の周辺機器/位相に対する保証ではない。

## 資源・再現・引継ぎ

[cost実map・手続きPC/サイズ](evidence/resources.json)。生成arenaは5,515/24,576 B（#1111比+320 B、残19,061 B）。正式cross実体9,914 B、SHA-256 `67cd31811af4120505b49b7cb0d36019be6f8c2a5bffaabf42614932e7e6fdc9`。製品host/targetのsegmentは不変。既存のCPU OAM 256 B（$0200..02FF）、target BSS 527 B（$0300..050E）、ZP 108 Bのまま。**段階専有は1 B**（$0613、$0610通知・$0611/$0612 markerや実link領域と非重複）。追加のpage・bufferなし。costの実観測最大値stackはBG初期化2・公開区間4/16、hardware SP最小$F3・$EB。任意経路の上界ではない。

Linux x86_64、Rust/Cargo 1.100.1、cc65 Git `555282497c3ecf8b313d87d5973093af19c35bd5`、Mesen Agent v0.1.0 archive SHA-256 `bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2`。ca65/ld65をPATH、MESEN_AGENTを実行ファイルに設定。リポジトリrootから:

```sh
d=experiments/maze-product-872/render-oam-1112
python3 "$d/run.py" ../maze-oam-proof
diff -r "$d/evidence" ../maze-oam-proof/evidence
```

[全条件source/ROM/tail差分SHA](evidence/roms.json)・[費用表](evidence/timing.json)。出力先は新規directoryで、各source、ROM (16+32,768+8,192 B)、tail差分、link map/labels・binary、check.lua・trace、costの実画面screen.pngとCLI digestを保存。cost ROM SHA-256 `1dc1484491e5a0e1217e86c0ae637026e15d82541335f7c3f091d5348d0496bf`、このcheckoutのdebug CLI `87f066fad59c8cbf52fa87ba8034ed4d934e39fe5bb572fb5fa8ba0bc0cf86e9`（ビルドパス依存）。fmt、Clippy全target警告エラー、通常Rustテスト418成功・失敗0。純粋ゲームのRust/raw/sim65は #1107の記録を引き継ぐ。実機・Windowsネイティブ・全IRQ/NMI位相・音声・動的HUD未確認。

後続 #1113 の基準はこのPRの**実験ブランチ統合後のSHA**。OAM準備とDMAの間にHUD転送を無条件に詰め込まず、上のVBlank残りと初回/定常の表示契約を基準に再計測する。
