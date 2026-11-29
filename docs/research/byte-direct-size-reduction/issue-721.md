# #721 ブロック入力判定の共有

比較元 `7754655a13443f08b77999b0ef6a4cf769aad5c5`、候補は作業ツリー。
ca65/ld65 V2.18 (Ubuntu 2.19-1)、mos6502 0.10.1、割込みなし。

```sh
python3 docs/research/byte-direct-size-reduction/measure-721.py /tmp/vtlxx-721-measure3 > docs/research/byte-direct-size-reduction/evidence-721.txt 2>&1
ca65 -D VTLXX_RAW -l /tmp/vtlxx-721-measure3/candidate/basic.lst /tmp/vtlxx-721-measure3/candidate/01.s -o /tmp/vtlxx-721-measure3/candidate/check.o
```

製品 raw link とラベルのみの観測 link の byte 一致を確認。比較元の `git show`
による製品用13 source と設定を同 SHA の clean archive と照合し一致した。追加した
コメント終端の fixture は同 archive にテストだけを移しても成功した。
map、object、生成列、cycles の詳細は [evidence-721.txt](evidence-721.txt)。

| 対象 | CODE | RODATA | ZP | BSS | arena |
| --- | ---: | ---: | ---: | ---: | ---: |
| 直前 | 7606 | 50 | 108 | 29299 | 24576 |
| 候補 | 7569 | 50 | 108 | 29299 | 24576 |

CODE -37 B は basic.s object のみ。通常ブロックと byte ブロックの重複、および
byte 入力判定の共有による削減であり、通常版単独の同等な重複はない。#719 の
通常版共通削減 -39 B はそのまま、同等基準 6837 B からの 8bit 固有増分は
+769→+732 B。生成 arena と compiler CODE は別集計。

| fixture | compile cycles 直前→候補 | runtime cycles 直前→候補 | compile 最小 S 直前→候補 |
| --- | ---: | ---: | ---: |
| 通常 IF/While 入れ子 | 15206→15359 | 1074→1074 | $E1→$E1 |
| 8bit 空 | 7807→7788 | 836→836 | $EF→$EB |
| 8bit 複数文・read/store | 20913→20845 | 1122→1123 | $E8→$E8 |
| 通常 16bit | 13631→13698 | 1611→1613 | $E7→$E7 |
| 8bit | 12328→12298 | 1081→1081 | $E9→$E9 |
| 名前付き整数 | 36567→36530 | 1384→1385 | $E8→$E8 |

全 fixture の出力、生成列の長さ・命令・call topology は一致し、helper と arena
address の relocation のみ異なる。cycles は配置による page crossing を含む固定入力の
観測で、全経路の上界ではない。通常側の compile 増加は helper 呼出し等の費用を含む。

## stack と順序

linked listing の `required_block` / `byte_block` は guard 後に `block_opener` を
JSR、同 helper は `block_input` を JSR、同 helper は `skip_separators` を JSR、
その先は `peek` を JSR する。peek 入口以降の保守上界 9 B と JSR 各 2 B で
最大 17 B、K=24 B 以内。loop の `block_input` 経由は 15 B。boundary 呼出しは
各 helper の return 後で直列、byte loop の次 guard より前に完了する。PHA は追加せず、
state 判定は tail JMP。guard 外 19 B と runtime の先行上界は不変。
raw image の `$0C9A` と `$0CD8` の guard 後はともに `20 0B 0D`、
`$0D0B` は `20 18 0D`、`$0D18` は `20 4C 03 4C 21 0D`。
listing の対応する呼出しと linked bytes を照合した。

通常側の depth 検査・増減と byte 側の初期化・guard・直線 loop は独立。opener の
EOF 診断と次 guard の順序、closer 後の boundary 処理は元のまま。既存 depth 16/17、
transport、境界、S=24/25 の fixture を維持する。
