# #921：同じ92 NMIを進めたときの費用

判断案（正式採否ではない）：この2系列だけなら通常の状態機械を維持する。協調版は入れ子の途中をそのまま再開できるが、着地→戦闘程度の順序は対照でも状態2個・期限2個で表せる。正式化の前に、複数の呼出し階層に待機を含む迷路の演出を現行ソースで記述し、状態の分割数と実コード増分を比較する。

実験base ebc45274f06da9dd0b8b0dcd2d399a0ea3e46bd3。cc65 V2.19 (5552824), Mesen Agent v0.1.0（archive SHA-256 bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2）。再現：rootから、空のOUTを選び両方を実行。

    MESEN_AGENT=/path/to/mesen-agent python3 experiments/coop-task-868/rom.py run /tmp/coop921-14 14
    MESEN_AGENT=/path/to/mesen-agent python3 experiments/coop-task-868/rom.py run /tmp/coop921-15 15

[協調](evidence/921/14/)・[通常](evidence/921/15/)のbuild.jsonにROM・入力・map/listing等のSHA、vectorとJSR実operand。trace.txtのeventは実PC。対照は入口で一度だけ二系列を開始し、次回tickを待って期限と状態をチェックする。締切差をsigned byteで見るのは最大60tick、128未満で再確認できるこの負荷だけの設計。NMIはtickのみ更新。実時間を示す固定表はLuaでのみ使用。双方で2/58 tickの処理停滞、4回の共有storage更新、共有Cell読戻し、92回目の終了を確認。待機1はNMI1で満了しても処理中の演出を中断せずNMI2でdispatchする。対照では待機専用入口・SP切替は存在せず、期限への実writeと実PCが対応観測点。

## 静的な資源

同じstartup/割込み/runtime/fixtureを除くmapのCODEは協調565 B、通常306 B、差259 B。両者の追加RODATAは0。協調の入口から最初のtaskまで353 B（エラー経路を含む）、task body等212 B。その中の5 wait siteは各10 B（引数準備7、JSR 3）、合計50 B。通常の期限設定・状態進行は各12 B ×5。追加BSSは協調15 B（scheduler_sp,task_sp[2],stage,reason,slot_state[2],remaining[2],selected,last_tickの11 Bとpending,received,snapshot,elapsedの作業4 B。stageは初期化のみ）、通常4 B（2状態・2期限、一時BSSなし）。共通tickと観測markerは各1 B。共有Cell等のruntime BSSは共通で、SP区画は新規RAM確保ではない。

協調は32/160/64 Bに分割して動作。各区画の静的な保守上界19 B（通常8+NMI8+IRQ/BRK3）、観測SP F1/D3/33。対照の実測SP F3、単一stack。静的保守値はRESET→driver→coop_start→helper→内部検査の4 JSR対 + helper一時push最大2 + NMI8 + IRQ/BRK3 =21 B以内（同時の実現を主張しない）。#864の9 Bは割当て候補の部分概算、31cyは固定slotの退避復元とJSRだけ。実費には検査、残時間の更新、走査、終了、異常処理、呼出し側の引数生成がある。

## 実測cycles

実ROMを変更せずLuaの命令入口でcpu.cycleCountの差を集計。PROFILE行は「NMI番号、共通有効処理、管理、idle、処理落ち待ち、NMI、root終了観測」。NMI境界はvectorの7cy前、終了はRTI入口の6cy後。NMIのみ60cy/回（ハードウェア遷移込み）。最後の22cyはroot marker等で管理に含めない。runtime helperはcall siteの分類を継承。idleは単なる空転と区別し、協調側では誰もREADYでないdispatchから次の非idle dispatchまで（満了を発見する最後のscan/updateも含む）、通常側ではtick待ち入口からframe入口まで。両方とも描画・音声・実ゲームCPU処理量の測定ではない。

|NMI|有効処理（両方）|協調管理|通常管理|差の理由|
|---:|---:|---:|---:|---|
|0|941|397|34|開始・初回引渡し|
|2|221|557|103|処理落ち後の再開と再待機|
|3|225|67|40|ゲーム更新、58 NMI停滞開始|
|61|0|252|48|ゲーム待機再登録|
|62|225|478|130|着地とゲームの同時満了・終了|
|92|0|246|32|戦闘開始・全終了|

全93行はtraceに収録。例えばNMI1は両方とも有効0・管理0・停滞29722・NMI60。フレーム境界でそれまでの経過時間を切り分けており、スピンを有効処理に数えない。完全なidleでの協調1巡183cy、ready走査dispatch→restore_task 40または61cy。coop_wait入口→次の異なるtask本体入口は同じNMI内で217/238/212cy（呼出し側引数設定を含まない）。複数フレームにまたがるSLICE waitは**経過時間**であって管理費ではない。開始→初回入口101/13cy、battle→root_continue 200/6cy（協調/通常）。測定用ログはホスト側で、ROMに計測命令の追加なし。

## 記述性

通常方式の現行VTLXXソース断片（T=単調な経過フレーム、S=演出状態、D=次期限。期限比較の簡潔化のため92フレーム内の例）：

    %=S==1 [
      %=T>=D [
        S=2
        D=T+30
      ]
    ]
    %=S==2 [
      %=T>=D [ S=3 ]
    ]

対して候補の擬似コード（未実装）：`appear(); wait(60); land(); wait(30); battle()`。前者では復帰位置がSと分岐に現れ、後者では呼出しstackが担う。この例はcounter/dispatchのみの説明で、正式compiler出力の性能や構文への採用を示さない。現行VTLXXでの正式コンパイラ増分、実機、異なる負荷・割込み位相の全網羅は未確認。
