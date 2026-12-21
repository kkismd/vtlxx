# #1036: stepからchooseへの入力と選択方向を共有Cellで渡す

迷路ゲームのNPCが中心で進行方向を選ぶ場合だけ、5個の引数と1個の結果のスタック転送をやめた。同じコンパイラで、通常更新の本体は **12,390→12,386 cycles**、ピーク更新は **24,661→22,192 cycles**。通常はchooseを呼ばないため4 cyclesの差はすべて配置差。ピークでは4呼出しの転送で2,464、配置で5、合計2,469 cyclesを短縮した。描画・音声込みの60 Hzは測っていない。

## 対照と対象

基準は `experiment/shared-tile-input-1014` の `2ad48bfa5b7c35fdfe439d419b1c113f61ef917a`。[A](run_choose.py)は未加工のdistance.vtlではなく、[#1035のrunner](../shared-tile-input-1014/run_shared.py)の `game('B')`。全18条件で[AのsourceとROM](evidence/roms.csv)が#1035 Bに一致する。BはAの隔離コピーのstep・chooseと契約コメントのみ変更した。

- ゲームでchooseを呼ぶのはstepの `H==0` の1箇所。AではAL/BL/CL/IL/JLをpush、chooseがJ/I/D/Y/Xにpop、Nをpushしてstepが全幅Eにpopする。
- Bでは `XL=AL YL=BL DL=CL XH=0 YH=0 DH=0 choose=() E=N`。I/Jはstepの合法入力として既にzero-extendedであり、choose以下は読むだけ。chooseは `( -- )`、出力Nは全幅で0..3または選択不可4。Dは従来どおりreverseに変換される。N/O初期化・候補順・逆向き／距離優先と同点先勝ち、失敗のE=N=4とG=0を維持する。
- H非0はchooseを呼ばず、E/Fによる継続・反転を行う旧経路だけ。共有入力を設定する命令はここでは実行しない。既存のactor→step、choose→option→tile、storage・外部ゲームABI・compiler・runtime・shell・正式CIに変更なし。以前の専用fixture（[coordinates/bounds.py](../byte-first-875/coordinates/bounds.py)、[step_checks.py](../actor-step-1014/step_checks.py)、[tile_input_checks.py](../shared-tile-input-1014/tile_input_checks.py)）は以前の契約を測るものなので書き換えない。新しい[直接呼出しfixture](choose_checks.py)でA/Bそれぞれのchoose契約を使用し、stepは両版とも共有Cellで呼ぶ。

## 独立期待値と実行結果

- [sim65](evidence/sim.csv)はA/B各14ケース・22更新＋死亡優先。[正式NES](evidence/nes.txt)は各18条件。既存独立25 Cell期待値、padのstrobe/8回read、通知clear後の新規公開、遅延とRESET/NMI/RTIを検査。36 ROMの固定NMIはA/X/Y保存→notifyが通知だけを書込み→復元→RTIで、ゲームの共有Cellと値stackに触れない。
- [私有sim65試験](evidence/probes.csv)はA63/B64。固定地図とManhattan距離から独立に採点し、各方向・tie/reverse・厳密midpoint・候補skip・縦方向の壁を含む選択、合法中心を孤立させた失敗を確認した。画面端の壁上の試験はゲームでの到達性でなくskipと座標範囲の検査。個々の試験で全26 Cell、storage全512 B、prefixの深度・順序・値と実際の戻りを検査した。H=0ではX/Y/D/N/Eを異なる高位値から開始する。H非0の継続と反転ではX/Y/D/N/Oが全幅不変であることも確認。負の対照としてXHの初期化を落とした場合、Eを低byteだけコピーした場合、XH初期化をH分岐の外にも置いた場合をそれぞれ別に実行し、いずれも試験が誤りを検出した。私有observer・試験用地図・変異は測定ROMに入れない。
- Aではprefix12から5個目の旧引数pushでstatus 2、先行4入力と全prefixを保存。Bはこの旧異常を再現しない。直接chooseを呼んでprefix15では正常に戻り、prefix16では最初のtileの実W index pushでstatus 2。先に設定したW/V/M/R等と未変更Tを照合した。tile結果のflagと実popは残り、最終flagでoverflowしたとはみなさない。tile結果を単にCell化しても静的列読出しがstack上に返すflagを格納する必要がある。これは静的な観察であり別の最適化は実装・計測していない。

## 排他台帳と資源

[生成機械語](evidence/generated.csv)からcall前入力・choose入口・choose戻り・step結果受取を特定し、外側のJSR/RTSやNMIを窓に含めない。[台帳A](evidence/A-attribution.csv)は#1035 Bと一致。[台帳B](evidence/B-attribution.csv)とは窓外の全PCをownerと変換後の相対位置で対応付け、opcode・helper・訪問数を照合した。

| 更新 | choose回数 | 旧窓 | 新窓 | 転送短縮 | 配置短縮 | 本体の正味短縮 |
|---|---:|---:|---:|---:|---:|---:|
| 通常 | 0 | 0 | 0 | 0 | 4 | 4 |
| ピーク | 4 | 2,644 | 180 | 2,464 | 5 | 2,469 |

[ピーク旧窓](evidence/windows.csv)は1,100+1,100+224+220。2,472はそのうちpush/store helper分で、旧operand設定も新setupも含まない。新窓は4回分の入力コピー・高位設定132＋全幅N→Eコピー48。[配置差](evidence/layout.csv)は両条件でadvanceのBEQのpage crossingが4回なくなり、ピークのみnearestのBNEがさらに1回分短縮。代表ピーク本体はNTSC目安29,780より7,588 cycles少ないが、入力・描画・音声・VBlank内転送を含むフレーム期限の検証ではない。

- [生成サイズ](evidence/resources.csv): choose 347→315 B、step 239→231 B、ゲーム全体3,675→3,635 B (−40)、arena 4,852→4,812／24,576 B。shell 191 B・driver 88 B・ROM容器40,976 Bは不変。
- [実リンク](evidence/images.csv)と[segment](evidence/segments.csv): raw・sim65・NES crossはA/Bでバイト一致。raw CODE 9,820 B、NES HOST/TARGET 8,283/1,656 B、ZP 108 B・TARGET_BSS 527 B、追加RAM 0。
- [compile単独](evidence/compile.csv): コメントを含むload入力10,836→10,865 B、7,362,707→7,379,164 cycles（+16,457）。入口／最小HW SPは両版FB/CE。
- [時間と深度](evidence/timing.csv): cost通常wall 12,390→12,386（NMIなし）、ピークwall 24,721→22,252（各1 NMI、60 cycles）。値stack観測最大は通常4→4／ピーク6→4。cost最小HW SPは通常EB不変、ピークE7→E3、padのピークE3→E5。物理stackの静的上界ではない。実機、Windows、全割込み位相、正式採用は未確認。

## 再現

Linux x86-64、履歴付きcheckout、[前実験と同じツール](../shared-tile-input-1014/README.md#再現)。cc65 upstream V2.19/Git 5552824、Mesen Agent v0.1.0（正式fixtureのSHA-256）、Rust/Cargo 1.100.1、Python 3.12.16。

```sh
export CC65_HOME=/path/to/cc65 PATH="/path/to/cc65/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/agent.tar.gz
export PYTHONDONTWRITEBYTECODE=1
out=$(mktemp -d)
python3 experiments/shared-choose-1014/run_choose.py "$out"
diff -ru experiments/shared-choose-1014/evidence "$out/evidence"
```

最後に `A` / `B` / `report` を渡すと分割できる。各版を一度ずつ生成してから集計する。
