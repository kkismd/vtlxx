# #1032: actor と step の間だけを共有Cellで渡す

同一コンパイラで同じ迷路ゲームを実行し、通常更新 **18,576 → 13,592**、ピーク **37,230 → 32,246 cycles** となった。両方とも actor → step を4回呼ぶ。短縮4,984のうち4,976がその境界、8が別の手続きのコード配置による。ピーク本体はNTSCの約29,780 cycles/frameをなお2,466超える。他の呼出し、描画や音声込みの60 Hz、言語や製品への採用は評価していない。

## 比較と契約

基準は `experiment/tile-byte-expression-1006` の `15e50729636f63cbb1f873f832d0d08ae483c70d`。Aは生の distance.vtl でなく [#1031の変換](../tile-byte-expression-1006/run_tile.py)を適用したB。A/Bのコンパイラを `static.build('inline')` の同じpatch鎖で別々に構築した。[raw / NES cross / sim65 の実リンクイメージ](evidence/images.csv)は全て同一。各量産入力のAのsource/ROM SHAは[#1031 Bの18組](../tile-byte-expression-1006/evidence/roms.csv)と一致し、[B](evidence/roms.csv)はAの指定した一意な箇所しか変わらない。

[変換](run_step.py)で実験用作業コピーだけを変更する。[ゲーム本体](../byte-first-875/distance/distance.vtl)への入口は `game`。その `actors` から `actor=()`、その中の1か所からだけ `step` を呼ぶ。通常/ピークとも実訪問は4回。シミュレータのケース、正式NESの期待/入力、計測ROM、pad/lateもこの同じbodyから構築する。単体でstepを直接呼ぶ旧4例は[coordinates/bounds.py](../byte-first-875/coordinates/bounds.py)のcenter・segment・reverse・no choiceで、[こちら](step_checks.py)でA/Bそれぞれの契約に適合させた。過去のcoords等の別版・旧fixture自体は書き換えない。

- A: actorが7値をpushしstepが7個pop。5値を戻しactorが5個popする。
- B: actorは従来どおり、残量・味方/敵の分岐で目標を準備。nearestで目標なしなら直ちにreturn。それ以外で呼出し直前にAH/BH/CH/HH/IH/JHを0、**全幅**Gを0にし `step=()`。step 単体の入力はzero-extendedなA/B/C/H/I/J/G（Gは0/1）。H!=0での反転判定前にGを消さない。成功はPL/QL/EL/FLの下位byteをAL/BL/CL/HLにコピーしG=1、方向を選べなければ元A/B/C/Hを保ちG=0。I/Jを含め旧契約下の観測可能な状態を維持。Kを含むlive Cellは私有作業Cellと重ならない。
- stepはstorageにアクセスせず、actorだけが成功時に従来どおりXY/向き/残量を書き戻す。変更境界のstack effectは `( -- )`、外部ゲームABI・#997の地形/合法状態・25 Cellの配置・ルールは同じ。choose以下の実stack操作の容量・不足検査は変更していない。消した7引数のoverflow/underflowを新しい内部契約で再現するものではない（#1022）。

## 独立検証

| 対象 | 実行結果 |
|---|---|
| ゲーム全体 | 両版とも[sim65各14ケース22更新＋合成死亡優先](evidence/sim.csv)、[正式NES各18条件](evidence/nes.txt)。同じ25 Cellの独立期待と比較し、実padはstrobeと8 read、RESET/NMI/RTI、完了後の通知clearと新規公開、遅延中に追い付こうとしない動作も既存runnerで確認。 |
| step単体 | 私有sim65 observerで旧4例に加え、(20,20)の壁ではない中心を孤立させた独立試験。正規のchooseを通りG=1入力でも失敗→0。segmentからの反転、0/非0残量、結果全幅とI/J、K、経路別の非対象Cellを比較した。PL/QLなどは上位をpoison。 |
| actor単体 | 通常/中心、正規chooseの移動不可、味方に目標がない早期return、nearestが目標を返す経路を実行。A/B/C/H/I/J/G上位を含め異なる値から開始し、K全幅・座標/方向/残量・storage全512 B（未使用域も）を検査。目標なしの時は早期returnの全26 Cellも照合。別のB専用入口probeではnearestの距離384の下位のみclearする誤り、初期化不足を結果コピーで隠す誤りをstep本体実行前に検出。 |
| stack | 識別できる0/3/8 Cellsのprefixを残し、正常終了直後に深度・順序・全live値を確認。B専用の境界試験はprefix12からstep内のchooseに引数を渡し、5つ目の実pushでstatus 2、深度16、全prefixと先行4引数を確認。古いstepの引数異常の再現は対象外。 |
| NMI | 全36 ROMで固定shellの実命令を照合。A/X/Y退避→通知設定（$0610への1書込みのみ）→レジスタ復元→RTI、P/PCはCPUが復帰。共有A/B/C/H/I/J/Gや値stackをNMIは参照しない。 |

[私有probe](evidence/probes.csv)はA30、B32。期待位置/向き/残量は固定値で、観測出力を期待値に流用しない。試験専用地図・観測adapter・早期return probeを正式計測ROMには入れない。NMIの全位相、実機、Windows、再帰・他のNMI・協調taskの一般的な安全性は未検証。

## 排他計測と資源

[全PC台帳A](evidence/A-attribution.csv) / [B](evidence/B-attribution.csv)は既存の計測器で、生成命令から呼ばれたruntimeの時間をその命令に含める。[リンク後の命令列](evidence/generated.csv)からactor/stepの転送窓を特定し、各PCは一度だけ加算。転送窓を除いた残りは手続きと相対位置で対応付け、opcode/呼出helper/訪問数を照合。[内訳](evidence/windows.csv)と[全体の差](evidence/totals.csv)は両条件で同じ。

| 4回分の排他窓 | A | B | 短縮 cycles |
|---|---:|---:|---:|
| actor入力7 push → 上位6 byteと全幅Gの設定 | 1,536 | 160 | 1,376 |
| actor結果5 pop | 1,100 | 0 | 1,100 |
| step入口7 pop | 1,540 | 0 | 1,540 |
| step成功出口5 push → 下位4コピーとG=1 | 1,096 | 136 | 960 |
| 失敗出口（代表2更新では未訪問、独立fixtureで実行） | 0 | 0 | 0 |

境界だけで **1,244 cycles/呼出し**。他は[hitのBCCのページ跨ぎ](evidence/layout.csv)が8短縮（訪問12、40→32 cycles）。過去の1,236/回はhelper単価による概算であり実測/閾値ではない。choose/option等のABIを変えた効果は含まない。

[生成ゲーム本体](evidence/resources.csv) 3,814→3,699 B（actor −42、step −73 B）。arena 4,991→4,876／24,576 B、shell 191 B、driver 88 B、ROM容器40,976 B。[常駐リンク](evidence/segments.csv) raw CODE 9,820 B、NES HOST_CODE 8,283 / TARGET_CODE 1,656 B、ZP 108、TARGET_BSS 527 Bは不変。追加RAM 0。[compile単独](evidence/compile.csv)はload入力10,663→10,626 Bで7,227,826→7,204,455 cycles。入口SP $FB、最小$CEで同じ。

[壁時計/stack](evidence/timing.csv): 通常wall 18,576→13,592（NMIなし）、ピーク37,290→32,306（両方NMI 1回/60 cycles）。値stack観測最大は通常8→4、ピーク8→6 Cells。cost最小HW SPは通常$EB→$EB、ピーク$E7→$E3、padピーク$E3→$E1。割込み位相による観測値であり物理stackの静的上界ではない。

## 再現

Linux x86-64、履歴付きcheckout。ツールとpatch鎖は[#1031と同一](../tile-byte-expression-1006/README.md#再現)。
```sh
export CC65_HOME=/path/to/cc65 PATH="/path/to/cc65/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/agent.tar.gz
export PYTHONDONTWRITEBYTECODE=1
out=$(mktemp -d)
python3 experiments/actor-step-1014/run_step.py "$out"
diff -ru experiments/actor-step-1014/evidence "$out/evidence"
```
最後に `A`、`B`、`report` を指定して分割も可能。A/Bは空の出力先に各1回、reportはその後。
