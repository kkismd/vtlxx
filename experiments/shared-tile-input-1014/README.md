# #1034: 地形判定の入力を共有Cellで渡す

迷路ゲームで `tile` に渡す座標と `option` に渡す候補を共有Cellにした。同じ6502コンパイラで、通常更新の本体は **13,592 → 12,390 cycles**、NPC 4体が中心で方向を選ぶピークは **32,246 → 24,661 cycles**。ピーク本体がNTSCの約29,780 cyclesを **5,119 cycles** 下回る。これは更新本体の差で、描画・音声・入出力を含む60 Hzの達成を示さない。

## 比較と手続き契約

対照Aは `experiment/actor-step-1014` の `abc3a330cfe252944ecd52b388bac6fc4d98827d` で [#1033のrunner](../actor-step-1014/run_step.py) が作る **B**。未変換のdistance.vtlではない。Aの[全18条件の入力とROMのSHA](evidence/roms.csv)を#1033 Bと照合する。Bは[変換](run_shared.py)をAの隔離コピーにだけ適用する。#997の合法座標、既存のコンパイラ・言語・ゲームの外部ABI・storage・固定shellは変更しない。

| 場所（ソース上の呼出し数） | Bでの入力・結果 |
|---|---|
| choose → option (4) | 範囲内の候補だけW/Vに次の座標、Mに方向、Rに「近付く」0/1を用意。上下は **VL=WLの後にWL=XL**、左右は既に候補XがあるWLを保ちVL=YL。WH/VH/RH=0、M全幅設定。従来の境界skip・reverse・厳密なmidpoint・同点先勝ちを維持。 |
| option → tile (1) | optionは引数をpopせず共有Cellを使う（stack effect `--`）。従来の `tile=()` がW/Vを入力として地形flagをstackに返し、optionは従来どおりこれを消費。 |
| move → tile (8) | 上の2箇所ではPL,QL/WL,QL、右ではWL,QL/WL,VL、下ではPL,VL/WL,VL、左ではPL,QL/PL,VLが元の入力。新たに必要な低byteだけを転送し、各呼出しでWH/VHを0にする。拒否後に余分な座標設定をしない。moveの戻り3値は従来どおり。 |
| fire / advance → tile (各1) | XL/YLをWL/VLへコピー、WH/VHを0にして呼出し。G=~で結果を受ける。場外拒否、射撃・移動規則は不変。 |
| tile | 合法なW=x (0..255), V=y (0..223)を全幅で受ける。`V=~ W=~`はなくすが、`T=.XCOL(W) TL=VL&240\|TL ~=.MAZE(T)` の処理とstack effect `-- flag`は維持。 |

actor→step、step→choose、tileの結果、hit等の契約は変更しない。#1022に従い、消えた入力push/popを再現する検査は置かない。残るstack操作の容量、順序、prefixを保つ。#1031のTの一時状態は固定NMIから参照されない。全36 ROMでNMIの実バイト（A/X/Y保存、通知1 byte書込み、復元、RTI）を照合した。これは他の割込み、再帰、協調taskに一般化する保証ではない。

## 検証

- [sim65](evidence/sim.csv) はA/B各14ケース22更新＋死亡優先、[正式NES](evidence/nes.txt) はA/B各18条件。既存の独立25 Cell期待値・pad・RESET/NMI/RTI・通知clear後の新規公開・遅延時動作を検査する。
- [専用sim65検証](tile_input_checks.py)は初期Cellの上下を異なる値にし、prefixの内容・順序・戻り値・結果の深度、各呼出しのlive Cellとstorage全512 Bを機械照合した（[A 53・B 54ケース](evidence/probes.csv)）。tileを境界・壁・通路に対して実行し、Bは深度15から実flagを残せること、深度16では最初の本物のW index pushでstatus 2となりTとprefixが変わらないことを区別する。最終pushで失敗したとはみなさない。
- chooseの期待は固定地図と候補ごとのManhattan距離で求め、Bの出力から生成しない。(52,20)、右向き、目標(52,0)/(52,100)では上下とも壁・左はreverseのため、どちらも右を選ぶ。縦のコピーが逆だと開いた(52,52)を調べてしまう。各試験でW/V/T/M/R/N/O等の全幅を確認する。moveは4方向それぞれ通過・第1壁・第2壁・画面端を検査し、8×8 footprintによる独立期待と全Cellを照合。fireとadvanceは通路、壁、境界拒否で発射・座標公開・停止のstorageも照合する。私有観測adapterは計測用ROMに含めない。

## 排他cycleとコスト

[生成機械語](evidence/generated.csv)から各呼出しの直前とcallee入口を識別し、実operand setup、元の引数push/pop、新しいコピーを含む窓を数えた。[A](evidence/A-attribution.csv) / [B](evidence/B-attribution.csv)の全訪問PC（runtime込み）を一度ずつ帰属し、窓外はowner・移動後の相対offset・命令・helper・訪問数を対応付けた。

| 更新 | tile / option呼出し | 旧helperのみ | 旧入力の総費用 | 新入力の総費用 | 入力の短縮 | 配置による追加 | 本体の正味短縮 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 通常 | 6 / 0 | 1,236 | 1,320 | 114 | 1,206 | 4 | **1,202** |
| ピーク | 22 / 16 | 7,828 | 8,344 | 754 | 7,590 | 5 | **7,585** |

[配置差](evidence/layout.csv)はadvanceのBEQのpage跨ぎが4回（両更新）とnearestのBNEのtaken時1回（ピーク）。[窓別一覧](evidence/windows.csv)の新入力は通常move 26・advance 88、ピークではさらにchoose 640。代表2更新ではfire内のtile呼出しに訪問しない。結果push/popや本物のJSRは入力窓に含めない。

- [生成サイズ](evidence/resources.csv): ゲーム本体3,699→3,675 B（−24）、arena 4,876→4,852 / 24,576 B。choose +8・fire/advance各+2に対し、move −16・tile/option各−10。shell 191 B、driver 88 B、ROM容器40,976 B不変。
- [実リンク像](evidence/images.csv)と[segment](evidence/segments.csv)はraw/sim65/NES crossの双方で同一。常駐raw CODE 9,820 B、NES HOST_CODE/TARGET_CODE 8,283/1,656 B、ZP 108 B、TARGET_BSS 527 B、追加RAM 0。
- [compile単独](evidence/compile.csv): load入力10,626→10,836 B、7,204,455→7,362,707 cycles（+158,252）。compile経路の入口SP $FB／最小$CE不変。
- [時間とstack](evidence/timing.csv): cost通常wall 13,592→12,390（NMI 0）。ピークwall 32,306→24,721（両方ともNMI 1回60 cycles）。観測最大値stackは通常4・ピーク6 Cellsで不変。costの最小HW SPは通常 $EB→$EB、ピーク $E3→$E7、padピーク $E1→$E3。物理stackの静的上界でなく固定条件の観測値。実機、Windows、全割込み位相、描画・音声・ゲーム全体の継続60 Hz、製品への採用は未確認。

## 再現

Linux x86-64、履歴のあるcheckout、[#1033と同じセットアップ](../actor-step-1014/README.md#再現)。Rust/Cargo 1.100.1、Python 3.12.16、cc65 upstream V2.19 (Git 5552824)、Mesen Agent v0.1.0（公式fixtureのSHA-256固定）。ディレクトリはA/B・集計で共通の空の出力先から開始する。

```sh
export CC65_HOME=/path/to/cc65 PATH="/path/to/cc65/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/agent.tar.gz
export PYTHONDONTWRITEBYTECODE=1
out=$(mktemp -d)
python3 experiments/shared-tile-input-1014/run_shared.py "$out"
diff -ru experiments/shared-tile-input-1014/evidence "$out/evidence"
```

最後に `A` / `B` / `report` を渡すと分割できる。A/Bを各一度新規生成してから集計する。
