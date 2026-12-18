# #919 巡回と待機

基準 a9b7b6c3b16f813b0dae2d73129025c7ea11a328。独立期待は scheduler.lua。実PPUのNMIだけが有効化後のtickを進める。開始値254。選択の期待列と、各dispatchまでの累積NMI数：

* 11: 0/1/0/1 @ 0/1/2/257。待機1と255、DONEのskip、wrap。
* 12: 0/1/0/1 @ 0/1/4/4。task1の実作業中2フレーム経過。新wait=1から過去差分を引かず次のNMIで同時READY、前回1なので0優先。
* 13: 0/1/0/1/0 @ 0/1/2/4/4。task0の再wait後に同時READY、前回0なので1優先。常に0優先する誤実装と区別できる。

idle中は選択せず同じ更新へ戻る。LDA tickの直後がsampled。以降の割込みはsnapshotまたはpendingを変更せず、登録途中で発生しても次の更新で精算する。隣接sampled間のNMI数を独立に数えて256未満を確認。任意の命令への割込み注入は行わない。CASE 10の制御入力はclock.md参照。

mapではZP $0000–0063、stack $0100–01ff（$0100留保）、BSS $0300–051f。通常深さの上界8 B（既存entry→inner→runtime helperと一時push、またはwait）。新たなidle→scheduler_updateのJSRはrootで深さ6 B、巡回自体はpushなし。切替はscheduler_spまたは対象task_spをTXS後に実行。各区画とも保守19 B（8+NMI 8+IRQ/BRK 3）、32/160/64 B以内。NMI entry/RTI間のPC・SP・AXYPと保存中の戻りフレームを照合。IRQ実発生・全位相・実機・Windows・性能は未検証。

cc65 V2.19、Mesen Agent v0.1.0。リポジトリ直下からMESEN_AGENTを設定し、各ケースに新規OUTを指定：
```bash
for n in 11 12 13; do python3 experiments/coop-task-868/rom.py run "/tmp/coop919/$n" "$n" || break; done
```
map/listing/labels・ROMはOUT、観測・ROM SHA・vector・JSR実オペランドは evidence/919/。0–10の先行経路は固定継続・異常系・時計境界の試験専用。
