# 8bit parser の stack 確認

実装 commit `b20ecac3f44355fdf149cebb996596d7d6449510` と同じソースの確認。
確認対象 `basic.s` SHA-256 は
`268f74c43935f2fabcab54e20e70c583bb9681de025b18ce41b28a8785d745b3`。
ca65 / ld65 V2.18 Ubuntu 2.19-1、割込みなし。#520 と
`docs/ecvtl-6502-stack-guard.md` の K=24、guard 比較 S>=25 を使う。

ソース上、次の guard 以後から次 guard 入口まで JSR 2 B、PHA 1 B、
tail JMP 0 B として数える。先行監査の sim65 `peek` 入口からの 9 B を
使う保守的な計数であり、製品 adapter はこれより浅い。

| 入口 | 候補上界 | 最大候補の経路 |
| --- | ---: | --- |
| byte_block / 次文 loop | 13 B | skip_separators または require_form_boundary → peek |
| byte_stmt | 16 B | byte_expect → PHA → byte_require_input → peek |
| byte_stmt の演算子 loop | 11 B | peek。byte_arg の次 guard への JSR は 2 B |
| byte_arg | 16 B | byte_expect → PHA → byte_require_input → peek |
| byte_number | 13 B | scan_constant_name または byte_require_input → peek |

parse_literal 内の 2 PHA は次の peek より前に回収する。cc_byte_op と
cc_byte_store_cell は各 helper の JSR を直列に使い、guard 内の tail JMP
から最大 2 B。fatal 時は session_abort が保存 S に復元し RTS、guard NG は
push なしで halt へ tail JMP する。生成 byte 本体は JSR/PHA を追加しない。
通常手続64段の runtime 保守上界145 Bの前提は既存監査を参照する。

`cargo test -p vtlxx --test sim65_frontend byte_parser_stack_guard -- --ignored --test-threads=1`
では6箇所の比較入力だけを個別に24/25に置換し、実際の S や戻りアドレスは
変えない。24では exit 132・空 stdout・下端番兵保持、25では exit 0・
stdout `42` を確認した。これは比較と停止の確認であり、物理下端までの
動的高水位測定ではない。

リンク再現例は `python3 docs/research/byte-direct-frontend/product_sizes.py
/tmp/vtlxx-708-stack-audit`、`da65 --start-addr 512 -o
/tmp/vtlxx-708-stack-audit/experiment/raw.dis
/tmp/vtlxx-708-stack-audit/experiment/raw.bin`。途中リンクでは emitter への
2つの呼出しは tail JMP、session_abort は TXS/SEC/RTS、guard NG は halt への
tail JMP であることを逆アセンブルで確認した。

製品リンクの `peek=$02EF` → `fe_next=$13A6` → `serial_in=$2013` →
host `$FFF0` の各 JSR は 2 B、合計6 B。`fe_next` の PHA は serial_in
復帰後に実行されるためその3つの JSR と同時に生存しない。上表の sim65
由来の peek 9 B は製品経路にも保守的に適用できる。serial_in の異常時と
`halt=$202D` は push なしの tail JMP。source reader と mos6502 adapter の
source は基準と byte 単位で一致した。

guard 外の frontend 入口を基準と比較すると、新たな byte 経路は既存
statement guard を経て byte_block guard に入る。top-level 定数名走査に
追加された byte_mode 判定と初期化は push / JSR を追加せず、既存の
定数読取の19 B上界および startup、framing、chunk、driver の既存上界に
影響しない。byte_block 復帰後は従来の owner 完成と公開に戻り、追加
frame は残らない。製品入口 S=$FD と従来の非監視区間の保守的上界19 B
から S>=234。各 entry 間も上表では K=24 内である。

## fixture の CPU S 高水位

`python3 docs/research/byte-direct-frontend/cycles.py /tmp/vtlxx-708-stack-observations`
で、baseline と experiment の製品 raw image を同じ fixture で実行した。
命令境界と host service 復帰時に CPU S を取得し、各 phase の入口と出口を
両側に含めて最小値を集計する。観測用ラベルを追加した image は probe なしの
image と byte 一致する。全 fixture と個別の phase 値は
`evidence/stack-observations.txt` に保存した。

| image / fixture | compile 開始 S | compile 最小 S | runtime 開始 S | runtime 最小 S |
| --- | ---: | ---: | ---: | ---: |
| baseline / 通常16bit | $FD | $E5 | $FB | $F3 |
| experiment / 通常16bit | $FD | $E5 | $FB | $F3 |
| experiment / 8bit | $FD | $E8 | $FB | $F5 |

各最小値はその分類の全 fixture のうち最も小さい S。全 fixture で startup は
$FF 開始・最小 $FD、setup は $FD 開始・最小 $FB、return は $FD 開始・
最小 $FD だった。compile の最小は通常16bit の copy/shadow と 8bit の
copy/shadow で観測した。これらは固定入力・割込みなしの観測であり、物理下端
までの非 wrap や全経路の安全性を示さない。上記の静的上界と guard NG の
試験に代わるものではない。

上記の数え上げは parser のソースを使用し、代表する linked opcode と
adapter を逆アセンブルで照合したもの。全条件分岐を linked opcode から
機械的に列挙した証拠ではない。runtime 145 B は先行監査を引用した
保守上界であり、本実験で runtime 全経路を再測定した値ではない。
