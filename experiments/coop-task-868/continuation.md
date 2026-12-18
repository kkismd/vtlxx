# #916: 物理 stack 継続

実験統合 base `9fa8ec5b0a851ba4af6c8cf7fe4f84569c117157` (#915 / #933)。採用実験 [ADR #868](https://github.com/kkismd/vtlxx/issues/868) / [Tracker #869](https://github.com/kkismd/vtlxx/issues/869)。

## 実装・実行前に定めた期待値と上界

独立期待順序：scheduler入口 → task0 entry → 内側 JSR → 仮中断 → scheduler → task1 entry → 内側 JSR → 仮中断 → scheduler → task0 内側継続 → 外側継続 → trampoline終了 → scheduler → task1 内側継続 → 外側継続 → trampoline終了 → scheduler → root継続 → root marker / RTS → RESET継続 → halt。時間は dispatch の条件にしない。試験ではそれぞれの task 内側で tick 変化を一度待ち、その task の stack で実際の NMI/RTI を観測する。この待ちループは fixture 観測用で、scheduler待機契約ではない。

| stack 区画 / 初期SP | 通常最大 | +NMI 8 B | +IRQ/BRK 保守3 B | 最小SP保守 |
|---|---:|---:|---:|---:|
| root $01E0–$01FF / $FF (32 B) | 4 B | 12 B | 15 B | $F0 |
| task0 $0140–$01DF / $DF (160 B) | 6 B | 14 B | 17 B | $CE |
| task1 $0100–$013F / $3F (64 B, $0100 を留保) | 6 B | 14 B | 17 B | $2E |

RESET→root→scheduler は生存 JSR 2件。rt_init は leaf で root と同時生存しない。scheduler は dispatch 中に追加 JSR/PHA なし。task は trampoline→固定entry→inner→仮中断の JSR 3件、追加一時 push はない。SP 切替直前・直後のどちらもその時の区画で NMI CPU 3 + wrapper PHA 3 + JSR 2 B、body INC/RTS。SEI、DMC無効、APU frame IRQ inhibit、BRKなし。IRQ/BRK 入口3 Bをさらに保守加算しても表のとおり。$0100 は未使用の留保位置。sentinel を設置して安全証明を代替しない。

## 実装と引継ぎ

`continuation.s` の `coop_start` は通常 JSR 入口で実 SP を保存する。
一時 scheduler frame がない場所から固定 entry を各 trampoline で JSR。
`coop_suspend` は引数なしの実験用仮入口であり、実 SP を2 slotに保存、
scheduler SP への復元後に tail transfer。再開は保存 SP を TXS して RTS。
終了は entry の通常 RTS から各 trampoline の finish へ戻り、stage 4 でのみ
root へ RTS。中断を越える CPU registers/flags/scratch は生存としない。
後続はこの private 入口を正式化せず、#917 の wait 契約に置き換える。

## 実行証拠

Debian 13、cc65 release V2.19 (git 5552824、ツール表示 V2.18)、
Python 3.12.16、digest 確認済み Mesen Agent v0.1.0。同じ
[build/run 入口](README.md#build--run) を使用。ROM SHA-256 は
`82061abc513f7c4ae9afb19e152e3f7cfc07ce6be0799a59d3472acae93c5927`。
[build 証拠](evidence/916/build.json) に同じ build の ROM、map/listing/labels
等の digest と vector、実 JSR operand、接続アドレスを保存した。
runtime BSS は $0300–$050E、fixture BSS は $050F–$0514。ZP/OAM/stack と非重複。

[実行 trace](evidence/916/trace.txt) の NMI は task0、task1、root の順で、
tick 0→3、各 RTI で元の PC/CPU/SP に復帰。sample した最小 SP は
root=$F5、task0=$D3、task1=$33（使用 10/12/12 B、静的上界内）。
root の4 live byte と、休止 task ごとに6 live byte を中断時に読み取り、
dispatch、他方の処理イベント、RTI、再開直前に照合した。復帰の RTS operand
相当の stack PC+1 も独立した継続 label と比較した。誤った SP slot、
誤った再開先、休止 frame の破損はそれぞれ SP/PC/byte 照合で、早すぎる
root 復帰は順序・終了両方の観測で失敗する。sentinel は置いていない。
実機・Windows・正式生成 ROM、任意の切替境界への割込み網羅、時間管理、
値 stack 引数、巡回選択、正式 yield は未検証・範囲外。
