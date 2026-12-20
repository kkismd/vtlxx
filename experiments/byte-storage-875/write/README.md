# #974：通常・固定8bitの部分storage write（#977実験限定）

通常文と固定8bit手続きの `@L=添字,値` / `@H=添字,値` を直接生成する。**動的添字＋selector値は、通常の同じ文で13 B / 229 cycles → 7 B / 11 cycles。** 削れるのは値stack経由の部分writeであり、全Cellの `@=`、通常式の16bit部分read、#973のbyte read seedは維持する。固定手続きでは書いた値が次の `~` になる。製品仕様の採用・ゲーム全体の速度はこの結果に含まない。

## 比較条件と実測

#979統合 `9378720c7db0c779bde9081d24eddbd79148fd38` をPRの親とし、測定用ツリーは両版とも #959固定 `55d4d2fd33899dec17727fcec0f18bfa318d8b70`。fixed → ordinary → #973 read の3 patchを適用したものを対照（C1+read）、さらに当ディレクトリの `compiler.patch` を加えたものを候補とする。

| 添字／値 | 通常の対照（B / cycles） | 候補（通常・固定とも、B / cycles） | 候補の機械語 |
|---|---:|---:|---|
| 定数／即値 | 17 / 215 | 5 / 6 | LDA #imm; STA abs |
| 定数／selector | 15 / 222 | 5 / 7 | LDA zp; STA abs |
| selector／即値 | 15 / 222 | 7 / 10 | LDY zp; LDA #imm; STA abs,Y |
| selector／selector | 13 / 229 | 7 / 11 | LDY zp; LDA zp; STA abs,Y |

正式frontend/compiler/runtimeを使う独立sim65 fixtureで、生成した本体を実行。run−skipから同形の空ownerのrun−skipを引き、準備・出力・外側JSR/RTSを除く。通常旧文内のoperand準備・helperは含む。添字0と255を別々に実行し、候補sim65 high plane $98FCのページ横断の有無で **store** 費用が変わらないことも確認。通常の対照はstack空きのある成功時のみ同じ格納結果。対照の同一文は満杯でoverflow、固定手続きでは構文拒否なので「従来の固定write費用」は測れない。NESでの経過cyclesは未計測。

| 正式リンク（単位 B） | C1+read | write候補 | 差 |
|---|---:|---:|---:|
| raw native CODE | 8690 | 8795 | +105 |
| raw RODATA / ZP / BSS | 50 / 108 / 29323 | 50 / 108 / 29323 | 0 |
| NES host CODE | 7120 | 7255 | +135 |
| NES host RODATA / BSS | 40 / 4227 | 40 / 4227 | 0 |
| NES target CODE | 1689 | 1659 | −30 |
| NES target RODATA / BSS | 10 / 527 | 10 / 527 | 0 |
| NES shared ZP / 生成arena容量 | 108 / 24576 | 108 / 24576 | 0 |

raw module mapの差はfrontend +10 B（旧dispatch削除を含むnet）、emitter +125 B、runtime state −30 B（15 Bの旧helperを2個削除）。他module不変。NESでは前二者がhost、runtimeのみがtarget。storage物理512 BはNES **TARGET_BSS $0300..$050E** の $0300..$04FF。host BSSをtarget RAMには算入しない。raw/nativeの固定 low +255は $951A+$FF=$9619 で、実生成のabs operandにcarryを確認した。

## 責務、資源、安全性

* `byte_storage_write` が通常文と固定bodyに共通。planeを選び、ちょうど2operandを #973 readとも共通のreaderで解決する。既存byte selector（隣接A..ZとL/H）、0..255のliteral・名前付き数値定数のみ。1個目の種別と値は既存 `byte_address` に保持。2個目・文末を検証した後だけemitterに渡す。旧stack入力へのfallbackはない。readerの既存の途中transport診断を通常文でも選ぶため、解析中だけbyte modeを非zeroにし、正常経路でowner操作前に戻す。固定の呼出元だけが成功時に初期化済みを設定。通常文を跨ぐ作業値の新契約はない。
* emitterが両operandを実アドレスに変換。動的は最初に添字をYへ取り、値をAへ読み、その後1 byteだけを書き込む。同一selector・同じCellの別halfを含め、その時点で破壊する入力はない。全形でX、固定添字でYが不変。格納後Aは値。値stackと物理RAM予約不変。実行時のJSR/PHAもない。生成長の5/7 Bを一度に予約し、先行LDAだけを片出力しない。
* #424の非割込みcompile条件：新write入口／operand入口に既存guard。write→byte_expectの最深はJSR 2＋PHA 1＋require_input 2＋peek 2＋peek内部最大9 = 16 B。plane→takeはleafへtail JMP、operand→byte_cellはtail、immediate→byte_numberは次guardまで計4 B。emitterへtail JMPし、address解決・owner確認・予約・個別writeは別leaf呼出で入れ子を増やさない。K=24、S>=25。probeの24/25はguard比較値の注入で、本物のSPを動かす試験ではない。
* `guard.py` は計測用コピーだけで、完成**成功後**のC・公開**成功後**のPを記録する。正常はCP→先行文の42、未完成は印・実行出力ともなし。途中transport 129／不正文法130／値域131／backend容量132を区別。末尾poisonを通常・固定で検査し、残4/6 Bは無変更、5/7 Bはちょうど全発行し次のowner RTSで失敗（非公開）。外側sentinelも不変。不正文末は空きに関わらず最初の1 Bも出ない。失敗後rollbackや全割込み位相は対象外。

## 期待値と回帰

* 正式native CLIは対照87、候補164件。格納4形、上下plane、index 0/255、名前付き添字・値、H/L両selector、同一selector、同Cell別halfを固定期待値と比較。例：$1234→low $56→$1256→high $AB→$AB56。両側の隣接Cell（境界をまたぐ254/255/0/1）、非対象half、A/B/Z、異なる16値を満杯から全回収。固定body最初のwrite、および直前作業値9から実格納86への変更を `ZH=~` とraw storeで確認。
* #973保存済み70入力を各版に再実行。元の入力・期待値を変更せず列挙し、旧stack write 1件だけを候補で意図した拒否に差替えた。通常全Cellの動的maskと16bit部分readのzero extend、#973の境界・合法seed・ALUは維持。値・添字それぞれのbare Cell、一般式、空、stack、余分comma、未定義名、配列、負数、256以上等を検査。
* 適用treeで旧helperの製品参照はfrontendの旧dispatchのみ。削除後に両正式linkのラベルで `rt_store_storage_low/high` の消滅、`rt_load_storage_low/high`、全Cell load/store、`rt_storage` の残存を検査。専用frontend `byte_write` alias・分岐・STORE macroのみ撤去。全Cell/算術でも使う `rt_need_two` と `rt_lhs/rt_rhs` は残した。共有ZP割当は縮まない。正式fixture `runtime_storage_byte.s` / `runtime_storage_byte_write_underflow.s` と `sim65_frontend.rs` の旧helper直結・JSR列の期待は製品用で、候補ABIにはそのまま適用しない。旧形式失敗・新形式stack不変・実生成の明示観測で区別した。正式fixtureやCI自体は変更なし。
* 正式NES単位ROMを2本生成しMesenでRESETから正常haltまで実行。4 ownerの実ROM命令列、順序付き4出力＋完了値、両planeの最終実RAMを照合。候補ROMは通常2・固定2で4形式。ROM/ソース/patch/正式map・labels・image・測定imageのSHAは `evidence/report.txt`。unitのバイト列・レジスタ・stack・校正生値は `cycles.csv`。

## 再現と範囲

Linux x64、Python 3.12.16、Cargo 1.100.1、cc65 upstream V2.19（ca65/ld65/sim65表示V2.18、Git 5552824）。cc65のbinをPATH、CC65_HOMEを同checkoutに設定。正式テストと同じ[検証済みMesen Agent v0.1.0](../../../crates/vtlxx/tests/fixtures/nes/README.md)を展開し、MESEN_AGENTに実行ファイルの絶対パスを指定する（未設定時は実走を成功扱いしない）。

```sh
PYTHONDONTWRITEBYTECODE=1 python3 experiments/byte-storage-875/write/evaluate.py /tmp/new-974
diff -r experiments/byte-storage-875/write/evidence /tmp/new-974/evidence
```

出力先は新規ディレクトリ。隔離treeと全リンクmap・probe・ROMを保持。#874工程観測：#973のケースと正式リンク観測、#883のcycle runnerを再利用した。emitter増加で旧短分岐が届かなくなる点をca65で検出し近い診断入口へ修正。容量probeでは、owner完成への**呼出し前**に印を付けると終端RTS予約失敗も完成と誤記するため、完了して戻った後のみ観測するよう修正した。工数は未計測。#972のS2やread証跡、正式実装・main・旧実験は変更しない。S3 source移行・ゲーム統合/60Hz・実機・Windows・全割込み位相は未確認。

