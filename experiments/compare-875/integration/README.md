# #990: ゲーム全体における明示8bit条件の効果

正式NESで固定した5体・2弾を更新したところ、#975のC2/S3に比べて通常は **129,672 → 105,423 cycles（18.70%減）**、4 NPCが同時に中央で進路を選ぶピークは **217,714 → 181,167（16.79%減）**。これはソースの移行とコンパイラの直接生成を**合わせた**効果。どちらもNTSC約29,780 cycles/frameを超え、60 Hzには届かない。実験限定ADR #987の候補であり、正式採用・mainへの導入ではない。

| 同条件での比較 | 通常: 更新2 | ピーク: 更新1 |
|---|---:|---:|
| C2/S3（#975を実行し直した基準） | 129,672 | 217,714 |
| C2/S4（同じC2、読み幅を表記） | 128,125 | 215,283 |
| C3/S4（同じS4、直接生成を追加） | 105,423 | 181,167 |
| ソース変更だけの削減 | 1,547 (1.193%) | 2,431 (1.117%) |
| コンパイラ変更だけの削減 | 22,702 (17.719%) | 34,116 (15.847%) |
| 合計削減／それでも残る1フレーム予算超過 | 24,249／75,643 | 36,547／151,387 |

各率の分母はその段階の変更前。VBlank約2,273 cyclesは別の転送期限。負対照C3/S3は元のソースを受理し、sim65の独立期待に合格。代表NES ROMはC2/S3と同じSHA-256（`89be6790b090ac3622001741e9e00b554d145a13684243096c9202be89ba9981`）、両更新の実行時間、生成本体・driverも同一。移行しないS3に直接生成の高速化は生じなかった。

## 正しさ・計測範囲

* #946の既存 `game_cases.py`・`verify.py`・`nes_game.py`・`run.py` の独立期待を使用。4組とも正式sim65で14ケース22更新の全状態 `@0..24` と既存stack番兵・深さ、追加の合成死亡優先（phase 2/event 16）を検証。単に候補同士を比べた結果ではない。
* 主比較3組それぞれ正式NESで14ケース、boot実pad、同じloadのcost/pad/late（各18 ROM実行）。公開と完了のスナップショット、RESET、NMI→RTI、実padのstrobe／8 reads、clear後の新しい通知と引渡しを既存oracleで判定。lateは完了からclearまで遅延させ、途中公開・追いつき更新がないことを確認。NMI回数そのものは仕様でない。画像の保持は試験しない。
* 代表costは右入力128を固定。弾Xは40/100→42/102→44/104、NPC残歩数0→15→14。ピークと通常で順にchoose=4/0、tile=22/6、hit=4/4。ROMごとにlink・vector・machine codeからPCを再取得。物理padのサンプル取得（193 cycles）、初期化、引数push、同期待ち、観測器はゲーム本体の外。観測値と公開時刻は [trace.txt](evidence/trace.txt)・[timing.csv](evidence/timing.csv)。
* 本体は `JSR game` の直前から復帰先命令の直前まで。実際に重なったNMI入口費用からRTIまでを引く。例: C3/S4通常105,603−180=105,423、ピーク181,527−360=181,167。C3/S4通常の排他的内訳はplayer 11,924＋actors 27,282＋sight 3,620＋shots 40,606＋contacts 20,106＋残差1,885。ピークではactorsのみ103,026、そのうちchoose 63,579。chooseをもう一度は足さない。全組の内訳は [timing.csv](evidence/timing.csv)。

## 42条件の効果と残存分

#984 inventoryの88条件＋4値生成比較を各ROMの実PCに対応付け、#988の42候補を同じS3 site IDで追跡した。[sites.csv](evidence/sites.csv) は各更新の実コード、真偽先、回数、排他的なoperand・比較・条件消費・分岐の費用。0は対応できたが未到達の意味。旧経路はoperandからhelperの復帰、条件pop・分岐まで。直接列は7/9 B、LDA・必要に応じCMP・相対真分岐／偽JMPであり、Cell結果やpopは作らない。真偽は実際のフラグ・遷移先および偽JMP通過で照合。ROMに計測命令は入れず、静的・動的な区間の非重複を検査した。

| 区間 | 通常 | ピーク |
|---|---:|---:|
| 選択42条件の訪問（真／偽） | 76 (37/39) | 106 (50/56) |
| 同42箇所の実費 C2/S3 → C2/S4 → C3/S4 | 24,918 → 23,371 → 669 | 37,520 → 35,089 → 973 |
| 上記外のゲーム本体の**差**（C2/S3対C3/S4） | 0 | 0 |
| 残存46条件: operand＋比較＋pop＋分岐 | 24,919＋9,530＋5,400＋416 | 36,693＋21,684＋10,368＋828 |
| 残存条件の訪問／そのうち比較 | 100／57 | 192／130 |
| chooseの値生成比較（分岐ではない） | 0回、0 cycles | 16回、8,590 cycles |
| 92箇所のいずれにも属さない残差 | 64,489 | 102,031 |

#984の静的削減幅は通常24,212〜24,249、ピーク36,497〜36,547。今回は真分岐実行時のpage crossingがなく、上端に一致した。42条件の外に**集計上**の差がないことは、任意の配置・入力で外側の命令費用が不変という主張ではない。#989の断片単価を加算していない。残存条件のoperandには入れ子の式評価を含み、比較helper内や上位ownerを再加算しない。この全額が削減可能という意味でもない。[種別合計](evidence/condition_totals.csv)・[実行イベント](evidence/windows.txt)・[実PC対応](evidence/addresses.json)

## サイズ・コンパイル費用・stack

* ゲームソースは9,266→9,319 B（42条件の読み幅明示による+53 B、追加の事前準備・一時値なし）。C2/S3、C2/S4、C3/S4の順に**生成本体**は5,424／5,424／4,914 B。arena実使用は6,601／6,601／6,091 B、予約24,576 Bは不変。表480 B、shell191 B、driver88 B、その他418 Bは各組同じ。
* 同じ順で正式sim65のload全入力をcompileすると7,054,372／7,084,317／7,058,473 cycles。C3/S3は7,051,312。stdoutを照合し `JSR fe_compile_only` 直前→復帰先直前を測定。S4同士は25,844減、S3基準からは4,101増。ホストの経過時間とは別。[入力SHA・窓・サイズ](evidence/resources.csv)
* C2→C3の正式native CODE 8,795→9,108、RODATA 50→62、ZP 108・BSS 29,323 B不変。正式NES host CODE 7,255→7,568、RODATA 40→52、host BSS 4,227 B不変。NES target CODE 1,659／RODATA 10／BSS 527 Bと共通ZP 108 Bは不変。コンパイラの増分とゲーム生成コードの削減は別会計。[実link mapのsegment](evidence/segments.csv)
* 代表costの値stackピークは各8 Cells、物理SP最小（通常／ピーク）はC2/S3 E3/E0、C2/S4 E6/E1、C3/S4 E7/E1。pad/lateも [timing.csv](evidence/timing.csv) に別記。全割込み位相の安全証明ではない。#987で記録済みの旧selector先頭一般式と一時push由来overflowの非互換は解消していない。実機、Windows、他の入力・割込み位相、描画／音声、製品への採否は未確認。

## 再現

repo rootから。git（基準commitが取得済み）、Python 3.12.16、Rust/Cargo 1.100.1、cc65 upstream V2.19（5552824）、Linux x64 Mesen Agent v0.1.0。固定基準 `55d4d2fd33899dec17727fcec0f18bfa318d8b70` にfixed→ordinary→read→write（C2）、最後にdirectだけ（C3）。S3・S4ともNESでは本体以降の同一shell、sim65でもsetup/oracleが不変であることを全入力で検査。source・5パッチ・compiler SHAと版は [compiler.txt](evidence/compiler.txt)、各入力・ROM SHAは [hashes.txt](evidence/hashes.txt)。公式CLIを再buildするため初回Cargo依存取得が必要な場合がある。

```sh
export CC65_HOME=/path/to/cc65
export PATH="$CC65_HOME/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/original.tar.gz
export PYTHONDONTWRITEBYTECODE=1
python3 experiments/compare-875/integration/measure_conditions_game.py /tmp/compare-990-new
diff -ru experiments/compare-875/integration/evidence /tmp/compare-990-new/evidence
```

出力先は存在しないディレクトリを指定する。Mesen archive `bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2` と実行時のexe `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`、同じ場所のcore `fa0e7af858dce0171f5857837f8cad92090078c354631ce74f8279185df97bd1` を照合。出力先には元の正式link map・ROM・独立oracle stdout・各ROMのLua／Mesen JSONLログも残る。

#874向け：#946の独立期待、#975のload shell・タイミング窓、#984の既存列観測器、#988の固定S4、#989のコンパイラ構築を再利用。新規観測は既存のpop前提を持たない直接列に限った。作業中に上流計測moduleと同名になる問題を避けるため入口を改名。工数は計測していない。
