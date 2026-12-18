# #917: 共有値 stack と private wait

基準 d14d9fa6e8a15826c72961f798561ed5476260bf、実験限定 ADR #868。
期待値を先に固定：task0 は wait 1、task1 は wait 255 をそれぞれ 1 Cell で渡し、
消費後 depth=0、scheduler の受領値は 1/255、固定順 0→1→0→1。task0 が
A=$1234 と @7=$5678、task1 が A=$ABCD と @7=$BEEF を書き、相手が
順次これを既存 helper から読み戻す。両通常 return と root 復帰で depth=0。
NMI は #916 同様 task0、task1、root で各1回。

負例 case 1–9 の private reason は、起動時非空、wait 不足、余剰、0、負数、
256、終了時残余、fresh 非空、root 復帰時非空の順。正常 marker 不発・
実 halt・その時点以後の dispatch 不発を確認する。guard は負例でも迂回しない。
fixture injection はビルド時 case 別で、通常 ROM に含めない。

静的 stack：root は RESET→root→scheduler の4 B、負例 fixture の rt_push
で JSR 2 B + 一時 PHA 2 B を加え最大8 B。task は trampoline→entry→inner の
4 B に rt_push の4 B、または read/write helper＋guard の JSR 4 B。
wait JSR の場合は6 B（検査は leaf）、通常終了時の guard は追加 push なし。
各区画とも最大8 + NMI8 + 保守 IRQ/BRK3 =19 B、最小 SP $EC/$CC/$2C。
区画32/160/64 B と $0100 留保は維持。IRQ/DMC禁止、BRKなし、既存 wrapper
の push/JSR 内訳は #916 と同じ。実行前にこれで3区画内に収まると確認。

## 実装と再現

private `coop_wait` が depth と Cell を検査し、不正なら reason を書いて
既存 halt に tail transfer。合法時のみ pending を公開し 1 Cell 消費、
実 task SP を保存して scheduler SP へ戻す。scheduler が pending を
受領・クリア。次段階へ渡す接続はこの scheduler 受領点であり、まだ
待機差分も登録時点も決めない。register/@/値 stack と scratch の複製なし。

Debian 13、cc65 V2.19 (git 5552824、ツール表示 V2.18)、Python 3.12.16、
Mesen Agent v0.1.0。root で MESEN_AGENT を設定し、各 OUT は新規とする。

```sh
out=$(mktemp -d)
for case in 0 1 2 3 4 5 6 7 8 9; do
  python3 experiments/coop-task-868/rom.py run "$out/$case" "$case"
done
```

case 0 は既定。各実行ディレクトリに ROM、map/listing/labels、対応する
digest と vectors / JSR operand、Mesen 生ログが残る。

## 実行結果

正常 ROM SHA-256
`e253afff73a65554ea6f967143f2ca911016aca3b4da09b94e96747a58a7c935`。
[build](evidence/917/build.json)、[正常 trace](evidence/917/trace.txt)、
[9負例の ROM digest と観測](evidence/917/fatal.txt)。
実リンクの fixture BSS は $050F–$0517、runtime BSS $0300–$050E、
ZP/OAM/hardware stack とは非重複。正常ケースの sample 最小 SP は
root=$F5、task0=$D3、task1=$33（静的保守上界内）。
NMI/RTI、#916 の休止中 frame/継続先、root RTS と正常 halt を維持した。
各負例では private reason、halt 到達、残 depth、後続 dispatch と
正常 root 継続・marker の不発により、誤って消費・dispatch・成功に進む実装を
識別。成功例の scheduler 受領値・独立の共有 read 観測で、
値の取り違えや task 別の複製を識別する。
Windows、実機、全割込み境界、#918 の tick 経過/巻戻り・受付時刻、
巡回選択・性能差は未確認または対象外。
