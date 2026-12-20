# #964: 迷路ゲーム更新での byte 代入統一の実測

5キャラ＋2弾を維持した正式NES ROMで、統一案は元のゲームより**通常8,932 cycles（6.10%）、4 NPC同時中心で18,138 cycles（7.40%）少ない**。ただし更新本体だけで通常137,537、ピーク226,816 cycles。60 Hzには足りない。#959 / 実験限定ADR #960 の採否材料であり、製品・main・正式test/CI・#940/#955への変更ではない。

## 何を固定したか

- C0 は #940/#946 最終 `32cf35adbca32630ea82fa139eb9e8e8d8265bc0` の正式6502 compiler。C1 は同じarchiveに [#962](../fixed/) → [#963](../ordinary/) の compiler.patch のみを適用し、各treeの正式native/NES CLIをビルドした。#955の算術最適化なし。実験baseは #963/#967 統合 `8c4159a2721c47e44d3766a70e98fd6084e38f2d`。
- S0は既存packed `game()` の実出力、S1は [#961の棚卸し](../inventory.tsv) に従う25箇所だけの変更。再生成して保存済みsourceと照合した。入力shellはC0で元のまま、C1では#962の `PH=0` 付き。S0/C1もこのshellだけを移して受理された。試験途中に座標、式や期待値を調整していない。
- 実験adapterは#946のsource供給と使用compilerを選ぶ。既存の `verify.py`・`nes_game.py`・`run.py`・`observe.lua`・独立oracleは未編集。NES各ROMの実リンク、vector、driverが呼ぶchunk、個別のJSR命令をたどって手続き・分岐・測定位置を取得する。旧固定PCを転用しない。

## 時間をどこで測ったか

決定的pad=128からの2更新。**JSR game 直前→復帰先命令の直前**、各実割込みのNMI入口−7→RTI入口＋6を差引く。確認用書込み・入力採取・引数push・通知待ち・初期化は範囲外。通常=更新2（全NPC区間中）、ピーク=更新1（同時中心）。値は同一ROMの交互比較ではなく、入力・条件・観測境界が同じ各variantの実ROMで測ったもの。

|比較|通常 cycles|ピーク cycles|通常の29,780超過|ピークの超過|
|---|---:|---:|---:|---:|
|S0/C0 基準|146,469|244,954|116,689|215,174|
|S1/C0 sourceだけ|145,538|242,744|115,758|212,964|
|S1/C1 統一|137,537|226,816|107,757|197,036|
|S0/C1 負の対照|146,474|244,978|116,694|215,198|

S1/C0−S0/C0は **−931 / −2,210**（通常 / ピーク、0.64% / 0.90%減）。S1/C1−S1/C0は **−8,001 / −15,928**（5.50% / 6.56%減）。両効果を%の足し算にしない。[4比較のdelta](evidence/deltas.csv)。基準のROM SHA・実測は#946と一致。S0/C1は−70 cyclesの入力shellをゲームに加算していないため、ゲーム本体はむしろ **+5 / +24**。通常約4.62 frame／ピーク約7.62 frame分で、VBlank約2,273 cyclesの将来の転送期限とは別。

|排他的な実測内訳|S0/C0 通常 / ピーク|S1/C0 通常 / ピーク|S1/C1 通常 / ピーク|
|---|---:|---:|---:|
|player|14,870 / 14,870|14,852 / 14,852|14,740 / 14,740|
|actors|39,800 / 138,285|39,660 / 136,866|38,404 / 127,683|
|sight|4,756 / 4,756|4,756 / 4,756|4,757 / 4,757|
|shots|62,378 / 62,378|61,764 / 61,764|56,408 / 56,408|
|contacts|22,780 / 22,780|22,621 / 22,621|21,343 / 21,343|
|game呼出し・入力edge・phase等の残差|1,885 / 1,885|1,885 / 1,885|1,885 / 1,885|

chooseはactors内数：ピーク79,841 → 78,772 → 72,141、通常は0。合計には再加算しない。[負の対照・物理入力・遅延を含む全内訳](evidence/timing.csv) は、壁時計、割込み時間・回数、sample、更新完了→clearとclear→引渡しの壁時計を別々に載せた。S1/C1はピーク227,236−420（7 NMI）、通常137,777−240（4 NMI）。各コストROMの通知は実測60 cycles/回。遅延版では各更新の完了後に10 NMIが来たが、その間の途中公開や追いつき更新はなく、clear後の新規set 1回で引渡した。この10回や特定位相は契約ではない。

## 25変更箇所を何回通ったか

S1/C0とS1/C1それぞれで25文を別の正式NES ROMに独立手続きとして生成し、その実命令列を該当するゲーム手続き内だけで照合（同じ文の繰返しは箇所数と順序も検査）。実ゲームROMに命令を足さず、JSRを含む文先頭→次命令までをNMI抜きで観測する。[各箇所のPC・機械語・動的回数・総cycles](evidence/sites.csv)。S1のままcompilerだけ変えたとき全25箇所の動的回数は一致した。

- 通常は30回、ピークは68回。25文内の合計は通常8,271→265（−8,006）、ピーク16,506→554（−15,952）。実ゲーム全体との差5 / 24 cyclesは文外。たとえばactorsの `KL=KL+1` は正式NESでC0 `$B60D: A2 14 20 B6 80 A9 01 A2 00 20 1E 80 20 1C 84 A2 14 20 BD 80`、C1 `$B552: A5 35 18 69 01 85 35`（LDA $35 / CLC / ADC #1 / STA $35）。#963の対応単位324→10 cycles × 実測4回で1,256 cycles節約。区間中actors行の39,660→38,404と一致する。一方sightの走査増分やstepのreverse 2文はこのloadでは0回。
- コード配置を固定した仮想的な倍率を使わない。たとえば比較helperの `rt_gt` はC0の$8602からC1の$85F0へ移り、同じ結果へのtaken branchでも、次命令と行先のpageが変わる。[<=, >, >= の実分岐PC・taken回数・page費用](evidence/branch.csv)。3手続きのtakenによるpage加算はC0では通常/ピークとも0、C1は通常5（gt 1＋ge 4）／ピーク24（gt 20＋ge 4）。文外の実測差と一致し、S0の負の対照でも再現した。全ROMの全分岐統計ではない。

## 正しさと資源

4比較すべて正式sim65: 各14ケース22更新の @0…24、深さ2・prefix 4660・深さ1、合成resolve(1,1)→phase 2/event 16を照合。[標準出力](evidence/sim.txt)。必須3比較では各18回の#946正式NES実行（14ケース＋boot実pad＋load再計測/実pad/遅延）。負の対照では同じloadの3本を実行。更新完了・引渡しの全25 Cellとstack depth、RESET→driver、実NMI→通知→RTIと保存PC/SP/A/X/Y/statusへの復帰を検査。実padはstrobe 1→0、8 readsで右=128、player X=21,22。合成死亡優先は必須3比較のdeath ROMでも検査した。

loadでは更新前後の5体2弾が全てactive。弾X 40/100→42/102→44/104、4 NPC残0→15→14。move=1、actor/step=4、advance=2、hit=4、満杯で受理されない味方のfire要求=1、choose=4→0、tile=22→6、nearest=1→0。通常/ピークとも値stack実測8 Cells。決定的ROMの物理SP最小はS0/C0とS1/C0が通常E3/ピークDF、S1/C1がE7/E5。SP改善を全位相保証にしない。#946の保守的36 Bは非入れ子NMI、IRQ/DMCなしの静的な上界で、今回の直接命令列は新たなJSR/PHAなし。物理入力ROMのSPは位相で変わる。

|バイト|C0|#962だけ|C1|
|---|---:|---:|---:|
|native CODE|8,533|8,524|8,510|
|NES HOST_CODE|6,945|6,936|6,940|
|NES TARGET_CODE|1,707|1,707|1,689|

#962はfrontend +52／emitter −61 B、#963はfrontend +14／emitter −10／target runtime −18 B。途中段階だけは[既存3段階の正式map](../ordinary/evidence/segments.txt)、端点は[今回の正式map](evidence/maps.txt)。native RODATA/BSS/ZP=50/29,323/108、NES host RODATA/BSS=40/4,227、target=10/527、ZP=108で増分なし。#962は固定の旧whole writeを部分STOREに置換し、共通RHSを切出し、#963は通常部分代入をそこへ接続し、旧stack store用emitter/runtimeを除去。resident CODEが減っても旧構文が互換になったわけではない。

通常ゲーム全21手続き本体（RTS含む、表/空chunk/shell/生成driverを除く）は S0/C0 **6,481 B**、S1/C0 **6,481 B**、S1/C1 **6,239 B**、S0/C1 **6,481 B**。計測ROMの実arena使用は順に **8,330 / 8,330 / 8,032 / 8,274 B**（予約24,576 B）。別に固定2表480 B。sampleだけは190→134 B、実pad入口→RTS完了は263→193 cycles（caller JSR 6は別）。固定PRG 32 KiB＋CHR 8 KiB、RAMの予約量は変わらない。

compileは今回の**sim65用load.vtl全体**（game定義＋初期化＋2更新＋25 Cellとprefixの出力code）、正式sim65 CLIの `fe_compile_run: JSR fe_compile_only` 直前→戻り先。#963のhost読取専用observerで別実行、標準版とのstdout一致を要求。ゲーム実行費用は含まない。S0/C0 7,285,107、S1/C0 7,309,372、S1/C1 7,294,534、負の対照S0/C1 7,272,982 cycles。sourceだけ+24,265、同一S1でcompilerだけ−14,838、元より+9,427。全variantのsource SHA・bytes、実PC、測定ログは[resources](evidence/resources.txt)。これはNES host上のwall timeや文単位compile費用ではない。

## 採否材料・引渡し

- **#959 / #957**: S0/S1はともに358行、9,328→9,368 ASCII bytes。固定137箇所のうち25（18.2%、11/21手続き）で意味を保てた。残る112はstack-pop 40、storage読出し27、先にhighを消す必要等21、座標16、距離7、一般式1。上byte不要を十分示せないsigned座標差・距離・初回全Cell writeはそのまま。旧固定の裸 `A=` を移す場合はlow/highと全Cell読者の初期化を吟味する。通常 `AL=` は広い16bit RHS・stack-pop・group等を受理していたがC1では契約自体が狭くなる。見た目だけ置換できない。速度・記述量・compiler規模を別々に判断する。
- **#875 / #955**: 5体2弾の同一条件で通常/ピークを局所推定から実測へ更新できた。#955との組合せを測っておらず、差分を足さない。今回のsourceだけ、compilerだけ、shellだけの値を混同しない。
- **#958**: 通常側の25文の共通化を測ったのであって、固定8bitに分岐・反復を足す利益や必要性は測っていない。**#862 / M07**: 既存同期で更新・引渡しは成立するが60 Hz未達。描画や音声の時間は未加算。正式採用、限定制御追加、別最適化・製品mergeは決めない。
- **#874**: #946本体をコピー改変せず同じ観測器を接続。試行中に更新直前の独立初期値を渡す前のadapterで停止したため、初期値を明示し、4比較を新規ディレクトリで通し直した。期待値やゲーム・compilerは修正していない。実工数は測っていない。

## 再現

Linux、Python 3.12.16、Rust/Cargo 1.100.1、cc65 V2.19（Git 5552824、ツール表示V2.18）、Mesen Agent v0.1.0（配布archive SHA-256 `bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2`）。`CC65_HOME` はrelease tagとビルド済みツール・ライブラリを持つcheckout。`MESEN_AGENT` は実行ファイルの絶対パス。repo root、未作成の出力先で:

```sh
export PATH="$CC65_HOME/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1
p=experiments/unified-byte-875/integration
python3 "$p/evaluate.py" /tmp/unified-game-new
diff -ru "$p/evidence" /tmp/unified-game-new/evidence
```

[compiler・パッチ・固定sourceのSHA](evidence/compiler.txt)、[各ROM・source・計測実体のSHA](evidence/hashes.txt)、[リンク由来の実アドレス](evidence/addresses.json)、[観測ログ](evidence/trace.txt)。出力先には全map/lbl、CLI実link、ROM、Lua、JSONL、sim65 stdout、各fixture sourceも残る。実機、Windows、全入力・全割込み位相、長時間の得点overflow、描画・音声・画面保持・VBlank転送量は未検証。
