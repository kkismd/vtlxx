# #719 statement 判定の共有

実験 base `9f637bdf15fc3eba1158407288b435428e3d2339`、main 対照
`68615c3ff7c13682e50ddd061ad1aa953ebe70c2`。ca65/ld65 V2.18
(Ubuntu 2.19-1)、mos6502 0.10.1、割込みなし。再現:

```sh
python3 docs/research/byte-direct-size-reduction/measure.py /tmp/vtlxx-719-measure
ca65 -D VTLXX_RAW -l /tmp/vtlxx-719-measure/candidate/basic.lst /tmp/vtlxx-719-measure/candidate/01.s -o /tmp/vtlxx-719-measure/candidate/check.o
```

`measure.py` は `product_sizes.py` と `cycles.py` を利用し、親 commit を git から読み、
候補は作業ツリーから読む。main 対照は同じ判定部分を一時的に置換してリンクし、
main 自体は変更しない。生の map、各 object、画像、計測 fixture は出力先に保存される。
結果全文は [evidence.txt](evidence.txt)。probe はラベルのみで、raw image と byte 一致を確認。

| 対象 | CODE | RODATA | ZP | BSS | arena |
| --- | ---: | ---: | ---: | ---: | ---: |
| main | 6876 | 40 | 108 | 29291 | 24576 |
| main 対照 | 6837 | 40 | 108 | 29291 | 24576 |
| 実験直前 | 7713 | 50 | 108 | 29299 | 24576 |
| 候補 | 7674 | 50 | 108 | 29299 | 24576 |

差は両方 CODE -39、RODATA 0。`basic.s` object の CODE が -39、他 object の
サイズは不変。これは通常版にも適用できる共通改善であり、8bit 固有の削減ではない。
main 比の CODE 差は変更前後とも +837。arena は生成領域であり CODE と別集計。

固定 fixture の compile/runtime cycles は実験直前→候補で通常 13625/1615→
13627/1611、8bit 12326/1085→12329/1081。main→対照は通常
13580/1611→13597/1611。配置変更によるページ境界等の影響を含む。
同 fixture の生成列は長さと命令・call topology が一致し、helper と arena の
アドレスだけが移動した。実行出力は全て 251。compile/runtime の S 最小は
通常 $E7/$F3、8bit $EA/$F5 で変更なし。これらは限定観測であり全経路の上界ではない。

製品 raw link の入口は $0C6D `20 EF 02` (JSR peek)、その直後 $0C70 から
`A5 08 C9 03 D0 03 4C D6 02 C9 02 ...`、末尾 `F0 03 4C DA 02 60`。
アセンブラ listing と linked bytes で、peek 後の直接 fall-through、statement_end
入口の既存 lookahead 判定、長距離分岐の展開、追加 JSR/PHA がないことを確認。
呼出し経路・同時生存 frame は変わらず、既存 [stack 監査](../byte-direct-frontend/stack-audit.md)
の guard 間上界（byte_block 13 B、byte_stmt/byte_arg 16 B、byte_number 13 B）、
guard 外 19 B、runtime 145 B が適用される。peek の sim65 由来 9 B は製品経路にも
保守的。fatal は source/syntax error の既存 tail 経路、guard NG は既存 HALT。
S=24/25 の guard fixture を維持。実機割込みは対象外。
