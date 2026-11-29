# #722 8bit 経路の局所削減

比較元 `96bbbd66f35ae9c847e802c85a9a7977f31ead38`、候補は作業ツリー。
ca65/ld65 V2.18 (Ubuntu 2.19-1)、mos6502 0.10.1、割込みなし。
製品 raw link を使い、ラベルのみの観測 link が製品 image と byte 一致する。
比較元は `git archive` に展開した clean tree の製品用 13 source と設定を
`git show` の入力と byte 照合した。再現:

```sh
mkdir -p /tmp/vtlxx-722-parent-clean
git archive 96bbbd66f35ae9c847e802c85a9a7977f31ead38 | tar -x -C /tmp/vtlxx-722-parent-clean
python3 docs/research/byte-direct-size-reduction/measure-722.py /tmp/vtlxx-722-measure > docs/research/byte-direct-size-reduction/evidence-722.txt 2>&1
python3 docs/research/byte-direct-size-reduction/verify-722.py /tmp/vtlxx-722-parent-clean docs/research/byte-direct-size-reduction/evidence-722.txt
ca65 -D VTLXX_RAW -l /tmp/vtlxx-722-measure/candidate/basic.lst /tmp/vtlxx-722-measure/candidate/01.s -o /tmp/vtlxx-722-measure/candidate/check.o
ca65 -D VTLXX_RAW -l /tmp/vtlxx-722-measure/candidate/emitter.lst /tmp/vtlxx-722-measure/candidate/05.s -o /tmp/vtlxx-722-measure/candidate/check-emitter.o
```

map、object、出力、生成列、cycles、phase S の詳細は [evidence-722.txt](evidence-722.txt)。

| 対象 | CODE | RODATA | ZP | BSS | arena |
| --- | ---: | ---: | ---: | ---: | ---: |
| 直前 | 7569 | 50 | 108 | 29299 | 24576 |
| 候補 | 7557 | 50 | 108 | 29299 | 24576 |

CODE -12 B の内訳は basic.s -11 B、emitter.s -1 B。他 object は不変。
元 PoC より累計 -156 B（通常版共通 -39 B、8bit 固有 -117 B）。
今回の変更は 8bit 専用なので通常版の同等な削減はなく、同等基準 6837 B から
+732→+720 B。生成 arena と compiler CODE は別集計する。

| fixture | compile cycles 直前→候補 | runtime cycles 直前→候補 | compile 最小 S 直前→候補 |
| --- | ---: | ---: | ---: |
| 通常 IF/While 入れ子 | 15359→15384 | 1074→1074 | $E1→$E1 |
| 8bit 空 | 7788→7788 | 836→836 | $EB→$EB |
| 8bit 複数文・read/store | 20845→20825 | 1123→1122 | $E8→$E8 |
| 通常 16bit | 13698→13702 | 1613→1611 | $E7→$E7 |
| 8bit | 12298→12281 | 1081→1081 | $E9→$E9 |
| 名前付き整数 | 36530→36538 | 1385→1384 | $E8→$E8 |
| 固定 read・Cell H・即値混在 | 22879→22845 | 1792→1791 | $E8→$E8 |

全 fixture の出力、生成命令と call topology は一致。検証スクリプトは生成列の
長さ、opcode、JSR/JMP 以外の全 operand の一致と JSR/JMP の relocation -12 B を
確認する。全 fixture で phase S の入口と最小値が一致する。cycles は page crossing を
含む固定入力の観測であり全経路の上界ではない。

## linked stack と失敗時制御

先行監査と同じく JSR=2 B、PHA=1 B、tail JMP=0 B、peek 入口以降の保守上界を
9 B とする。変更した operator loop は guard 後 peek へ JSR（最大 11 B）、復帰後
statement_end へ JSR（2 B）し、呼出しは直列。異常状態は statement_end から
source_error を経由して session_abort に tail JMP、保存 S に復元するため余分な
statement_end の return frame も破棄される。正常な frame end は従来どおり許可し、
不正 boundary は syntax error。STORE/Cell 格納は statement_end 成功後のみ。

byte_arg の即値経路は push/JSR を増やさず、他入口の先行上界（最大 17 B）、
guard 外の 19 B、runtime の先行上界を変えない。emitter の変更は branch のみで
既存の helper JSR は直列。全て K=24 B 内で、guard 判定 S>=25 は維持する。
linked image の byte_stmt `$0D41`、operator loop `$0DA9`、byte_arg `$0E06`、
byte_number `$0E7D` はいずれも `BA E0 19 B0 03 4C CD 02`。
operator loop `$0DB1` の `JSR $02EF` 復帰後は state=1 以外が `$0DC6` の
`JSR $0C73` に進む。`$0C73` は state=3 で `$02D6` へ、同所から `$1334` の
`LDX saved_s; TXS; SEC; RTS` に至る。guard NG `$02CD` は `$1F91` へ tail JMP、
そこから host halt へ tail JMP する。listing と raw bytes を照合した。

即値 high は emitter 入口で scratch にコピーされるが kind=0 では address/Cell の
検査と high の生成は通らず、low のみを生成する。kind=1/2 は引き続き high を
設定・検査する。emitter の carry prefix は `CMP #5` 後の `LDA #$18` が N/Z を
更新するため、その比較結果を後の等値分岐へ直接使えない。命令順の変更を伴う候補の
削減効果は確認できておらず、既存の明示的な選択を維持した。実測した変更では scratch ownership、全 template の事前予約、生成列を
変更しない。静的上界は先行監査の保守的な peek 上界を引き継ぎ、全分岐を機械的に
列挙したものではない。
