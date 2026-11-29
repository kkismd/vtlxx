# #720 raw16 読取の共有

比較元 `2df0226333ab0174c5650df01961e9895c8db6ce`、候補は作業ツリー。
ca65/ld65 V2.18 (Ubuntu 2.19-1)、mos6502 0.10.1、割込みなし。再現:

```sh
python3 docs/research/byte-direct-size-reduction/measure-720.py /tmp/vtlxx-720-measure > docs/research/byte-direct-size-reduction/evidence-720.txt 2>&1
ca65 -D VTLXX_RAW -l /tmp/vtlxx-720-measure/candidate/basic.lst /tmp/vtlxx-720-measure/candidate/01.s -o /tmp/vtlxx-720-measure/candidate/check.o
```

製品 raw link とラベルのみの観測 link が byte 一致することをスクリプトが確認する。
map、object、イメージ、fixture は出力先に保存する。詳細は [evidence-720.txt](evidence-720.txt)。
比較元のソースは指定 SHA の `git show` から取得する。追加した 2 テストは
同 SHA の `git archive` 展開先にもテストファイルだけを移して実行し、両方成功した。
同 SHA の clean checkout と `git show` の製品リンク用 13 ソースおよび設定は
byte 一致した。観測用の変更はラベル挿入のみで、製品リンクとの差はない。

| 対象 | CODE | RODATA | ZP | BSS | arena |
| --- | ---: | ---: | ---: | ---: | ---: |
| 直前 | 7674 | 50 | 108 | 29299 | 24576 |
| 候補 | 7606 | 50 | 108 | 29299 | 24576 |

CODE -68 B は `basic.s` object のみ。他 object、arena は不変。この共有は
8bit 経路の重複を通常ラベル経路と統合するため、8bit のない旧 main に同じ
共有を適用できない。#719 の通常版共通改善 -39 B は変わらず、同等基準上の
実験固有増分は +837 から +769 B となる。

| fixture | compile cycles 直前→候補 | runtime cycles 直前→候補 | compile 最小 S 直前→候補 |
| --- | ---: | ---: | ---: |
| 通常 16bit | 13627→13631 | 1611→1611 | $E7→$E7 |
| 8bit | 12329→12328 | 1081→1081 | $EA→$E9 |
| label・名前付き整数・固定 read/STORE | 36519→36567 | 1384→1384 | $E8→$E8 |

出力は順に 251、251、173 で両者一致。各 fixture の生成列は長さ・命令・
call topology が一致し、helper と arena の relocation のみ異なる。計測値は
配置変更の page crossing を含む固定入力の観測であり、全経路の上界ではない。

## stack 再監査

[先行監査](../byte-direct-frontend/stack-audit.md) と同じく、guard 後から次 guard
まで JSR=2 B、PHA=1 B、tail JMP=0 B、peek 入口以降は sim65 の保守上界 9 B
とする。byte_number の guard 後は reader に tail JMP し、reader →
scan_constant_name / parse_literal / parse_hex → peek の最大は 2+2+9=13 B。
parse_literal の 2 PHA は peek より前に回収される。通常 label は statement
guard 後、fe_label → resolve_label_operand → reader → scanner → peek の最大が
2+2+2+2+9=17 B で K=24 内。定数 lookup / load の helper 呼出しは peek と
直列でより浅い。名前付き整数値は literal に保存後に返り、decimal の negative
は読取直後に A に取り出す。hex と名前付き整数は A=0 を返す。

linked raw image の `resolve_label_operand=$0B23` は `20 31 0B`、reader `$0B31`
は `20 EF 02` で始まり、byte_number `$0EAD` は guard の後 `4C 31 0B` で
reader へ tail JMP する。listing と raw bytes で scanner、decimal、hex の各
JSR と return を照合した。guard 外の top-level 定数読取は変更せず先行の
19 B 上界を維持する。fatal は既存 tail 経路、guard NG は既存 HALT。
S=24/25 fixture `byte_parser_stack_guard_checks_each_entry_at_boundary` は成功した。
