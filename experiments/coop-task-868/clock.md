# #918: scheduler の待機表と単一時刻読取り
基準 cc46c6fc74e899082fc11b6aca73539fd83378c6。継続の保存先は既存 task_sp のみ。stage は固定シナリオの手順であり待機状態ではない。selected は今回の slot。各 task の SP 保存と scheduler SP 復元の後、coop_next が scheduler_update を呼ぶ。pending=0 の呼出しでは既存待機だけを更新し、選択・dispatch はしない。received は #917 の観測用であり実行可否の判定には使わない。#917 の固定4回の dispatch は時間による選択ではなく、継続試験用に slot を強制再開する。READY に基づく巡回と全待機 idle は #919 の範囲。

CASE 0–9 は NMI 有効。CASE 10 のみ NMI 無効で clock.lua が入力を注入し、scheduler_update から updated の RTS まで同じ機械語を実行する。実行前の独立期待表は clock.lua の rows。列は入力、状態0/残0、状態1/残1、最終時刻。最大観測差253（256以上の経過は識別できない）。最初の254→1で既存残2は0に飽和、新規255は減らない。その読取り直後に2を注入し、次回にだけ差1を適用。末尾2行は DONE/FRESH の残値に番兵を置く。dispatch 入口に入れば失敗。

再現: cc65 release V2.19 と Mesen Agent v0.1.0 を用意し、MESEN_AGENT を実行ファイルに設定。空の出力先に対しリポジトリ直下から:
```bash
for n in {0..10}; do python3 experiments/coop-task-868/rom.py run "/tmp/clock-check/$n" "$n" || break; done
```
ケース別の ROM SHA と Mesen 観測は [trace](evidence/918/trace.txt)。正常・境界用の build JSON は同ディレクトリ。再現時に map, listing, labels と実 vector・JSR operand を出力する。RAM は +8 B、fixture $050F–$051F。scheduler SP=$FB からの追加 JSR は2 B、通常深さ6 Bで従来上界8 B以内。task での追加呼出しなし。最大19 B（通常8+NMI8+保守IRQ/BRK3）、区画余裕13/141/45 B。実機、Windows、全位相の割込み、長時間gap、性能は未検証。
