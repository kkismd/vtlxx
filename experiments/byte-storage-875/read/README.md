# #973: byte RHS の storage read（#977 実験限定）

通常の部分代入と固定8bit手続きで、storage の選択 byte を値stackに載せずに読める。実生成・実測は固定添字 **5 B / 7 cycles**、selector添字 **7 B / 10 cycles（ページ横断時11）**。既存の部分 `STA zp` を含み、添字準備や呼出しを含まない。ゲーム全体の速度や製品採用の結果ではない。

基準 `55d4d2fd33899dec17727fcec0f18bfa318d8b70` を両版で展開し、#959 fixed → ordinary の2パッチ適用をC1、さらに本ディレクトリの `compiler.patch` を適用したものをreadとする。PRの親は#976統合 `5de6b69d607287c0a9cabcc4255e130c92d5a28b`。中断時の未公開selectorパッチ（SHA256 `d102caaa5da09e51d4685da0ffbcb55a11cc1b0a386837810c1681c3eef9576d`）のparser・動的emit・独立期待を継続使用。#971を置換した#977に沿って固定添字とその計測を追加し、旧「1を拒否」は破棄。#972のS2・棚卸しと旧write経路は変更しない。#974/#978/#975・正式CIへの組込みは対象外。

## 責務・安全性

* 共通 `byte_rhs` の先頭だけで `@` を認識する。frontend は plane、Cell/half または raw16 数値・整数定数を既存規則で解決し、0..255に収まる値だけを渡す。演算子右の `byte_arg` には追加しない。括弧・文境界は既存の入力確認、作業値と生存中の宛先は従来の別領域を使用。裸Cell、一般式、余分なcomma、空、stack、未定義名や配列定数にfallbackしない。
* emitterは既存 `rt_storage` のリンク非公開用途のsymbolを参照（256 low＋256 highの配置は変更なし）。選択plane + 定数を下位からcarry付きで計算し `LDA abs` の3 Bを予約。動的は解決済みCell/halfからZPアドレスを求め、既存のindexed発行部分で `LDY zp; LDA abs,Y` の5 Bを予約。いずれも既存の別予約の `STA zp` を使用。値stack/実行時JSR/PHA/新規RAMなし。動的は先に添字を取得するのでalias可。固定はYを変えず、両経路ともXを変えない。
* `byte_rhs → byte_storage_seed`、seed → `byte_cell` は次の入口guardまで各JSR 2 B、定数側 `seed → byte_immediate → byte_number` は4 Bで既存guardに到達。新seedの読取最深は `byte_expect`呼出2 B＋PHA 1 B＋`byte_require_input` 2 B＋`peek` 2 B＋その既存内部最大9 B = 16 B。selector・数値reader自体は従来のguard以下。emitterへtail JMP後のowner確認、予約、各writeは別々のleafへのJSR 2 Bで同時に積まない。frontend/emitterのcompile時X clobberを runtime X の保証と混同しない。#424の同じadapter・非割込み条件でK=24/S>=25を維持。比較値24/25のprobeは実SPを動かさない。
* `probes.py` のみが一時コピーに完成・公開の印を追加。正常時だけCP＋runtime「42」、未完成は出力なし。途中transport切れは129、文法130、数値範囲131、予約枯渇132（backend 1）。末尾をpoisonし残り2/4 Bでは部分発行なし、3/5 Bはseedだけ一致し続くSTOREで失敗、外側sentinelは不変。後続の不正sourceや先行出力が先着fatalを上書きしない。失敗後のrollbackは保証しない。

## 結果

| 生成単位（計測用sim65、添字0 / 255） | bytes | cycles |
|---|---:|---:|
| C1通常16bit等価対照 `A=(A&$FF00)\|@L(BL)` | 31 | 601 / 602 |
| read、通常/固定 `AL=@L(BL)` | 7 | 10 / 11 |
| read、通常/固定 `AL=@L(0)` / `AL=@L(255)` | 5 | 7 / 7 |

C1の通常16bit対照が意味的に同じなのは、演算用stack空きのある正常な入力。生成列の内部helperは費用に含む。利用可能なstack空きや内部レジスタの契約まで同一ではない。C1による `IL=@L(WL)` や固定添字の**同一source拒否は時間対照ではない**。C1の固定手続きでの16bit同形対照もない。

`measure.py` は #883 の正式frontend・compiler・runtimeを同じsim65実行imageにつなぎ、生成した対象owner本体の前後だけを比較する。run/skip総cyclesの差から、同形の空ownerのrun/skip差を引く。準備・コンパイル・ダンプ・結果観測は同一、外側JSR/RTSと呼出し選択は空ownerで相殺。計測用リンクのlow baseは $979F：添字0はページ内、255は $989E。従って10/11はこの配置での実測。固定は常にabsでcarry反映。正式raw CLIではlow $94B1、+255→$95B0を出力したarenaのコードで検証。NESのlow/highは $0300/$0400（TARGET_BSS内）、255でも横断しない。NESのcyclesは実測していない。

| 正式リンク（B） | C1 → read |
|---|---:|
| native CODE / RODATA / ZP / BSS | 8510→8690 / 50 / 108 / 29323 |
| NES HOST_CODE / RODATA / BSS | 6940→7120 / 40 / 4227 |
| NES TARGET_CODE / RODATA / BSS | 1689 / 10 / 527（全て不変） |
| NES共有ZP / 生成arena容量 | 108 / 24576（共に不変） |

**+180 Bはcompiler側のみ。** NES ROM実走は正式CLI→Mesenで2本。RESET、生成driver、順序付き出力、正常haltを観測。候補は通常/固定×動的/固定添字の4 ownerの実ROM命令・実行結果、特に $04FF operand、nonzeroのCL/QH、上下の別planeを確認。正式native casesはC1 8、候補70（stdout/status、失敗なら先行出力なし）。$12A6/$FF39、無関係Cell、16個の異値stack prefixを固定して、添字H/L、planeの混同、同一・別half alias、後続+1のwrap、左結合、固定~、非選択half破壊を検出。範囲外の数値/定数・非数値名、seedを右辺項にした構文、既存16bit zero extend・動的mask・旧部分write/stackも区別。測定時のX/Yと深さ・prefixはCSVに保存。

## 再現

Linux x64、Python 3.12.16、Cargo 1.100.1、cc65 upstream V2.19（ca65/ld65/sim65の表示はV2.18 / Git 5552824）、Mesen Agent v0.1.0。cc65のbinをPATHに置き、CC65_HOMEを該当ソース/ライブラリのルートにする。`MESEN_AGENT` は [指定の検証済みバイナリ](../../../crates/vtlxx/tests/fixtures/nes/README.md) の絶対パス。未指定の場合はROMを生成・検査するが実走はskipと記録する。

```sh
PYTHONDONTWRITEBYTECODE=1 python3 experiments/byte-storage-875/read/verify.py /tmp/new-973
diff -r experiments/byte-storage-875/read/evidence /tmp/new-973/evidence
```

出力先は新規。evidenceにsource/image/patch・リンクmap/labelsのSHA（map内のsource絶対pathだけ相対化）、診断、実生成列、cycle校正、segmentがある。実map・ROM・runnerは出力先に残る。#874工程注記：#883・#963 runner/観測を流用。試験側でASCII末尾数字とsim65時間表示を分離し、hex fixtureの表記を既存の大文字規則に修正。比較対象の意味の違いとpage配置を報告し、工数は推計しない。全ゲーム/60Hz・全割込み位相・実機・Windows・正式採用は未確認。
