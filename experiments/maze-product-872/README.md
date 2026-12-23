# #1107 正式 VTLXX での迷路ゲーム再測定

**保存版のゲームは一文字も移行せず、正式製品で同じ更新を実行できた。** 通常更新は **11,156 cycles**、4 NPC が同時に進路を選ぶ代表ピークは **15,359 cycles**。どちらも描画・音声のない更新本体の値。ゲームの頻度変更、コンパイラ改造、実験版の採用はない。

| cost、game の呼出～復帰 | 保存 #1049 B 本体 / wall | 正式 本体 / wall | 本体差 | 約29,780から本体だけを引いた上限 |
|---|---:|---:|---:|---:|
| 通常（更新2） | 9,780 / 9,780 | 11,156 / 11,156 | +1,376 | 18,624 |
| 代表ピーク（更新1） | 14,914 / 14,974 | 15,359 / 15,419 | +445 | 14,421 |

## 何を比較したか

- 製品は `main@2fd6dc69d65581f6a7c0acaae8eff98e6dc92d43` の通常の Rust CLI、6502 raw CLI・sim6502用frontend/runtime、NES crossコンパイラ/packager。観測のためにリンク時のラベル・mapを保存するが、入力objectや生成バイナリにはパッチしない。
- 保存側は [#1049 B](https://github.com/kkismd/vtlxx/tree/e30ead99d686054280171e61600006298451f454/experiments/split-value-stack-1048)。別checkoutから `run_split.base.game('B')` と `old.supplier(3)` のソース生成・独立ゲーム期待値のみを使用。実験用build・実行・累積パッチは呼ばない。旧ROMの再リンクも行わない。旧Bの数値・PC観測は固定treeの記録からであり、今回の製品測定とは別。
- 旧Bの各ファイルの実入力を [game.vtl](evidence/game.vtl)＋[条件別tail](evidence/tails.json) として格納（ASCII・LF、そのまま連結、改行を加えない）。15 sim / 18 NES の全名前・SHA-256を同じ固定treeの `evidence/sim.csv`・`roms.csv` のvariant Bへ照合。生成した単一ファイルは作業出力の `sim/*.vtl`・`nes/*.vtl`。**旧→新の差分は全33条件で空**。条件によっては同じ入力を別観測に使う。無変更で通ったので、8bit RHSや分岐条件、storage添字、固定bodyの書換え、手続き再配置等は行わない。
- 7枠（プレイヤー、味方、敵3、弾2）、2表の地形、点弾・死亡優先、固定された入力とゲーム更新順、永続storage・手続きscratch Cellの分担、tile限定展開・callerの生存値は保存ソースのまま。共有Cellはゲーム内の規約で公開ABIではない。NMIは通知のみでゲームを更新しない。

## 独立した正しさの確認

- 保存ROMの出力を正解にせず、事前定義の `game_cases.CASES/snapshots/boot_snapshots` から生成した[期待値](evidence/oracle.json)を照合。Rust + 正式raw CLI + sim65（独立sim6502リンク）で14ケース22更新と合成死亡優先の別入力1件。25 Cell、sentinel `$1234`、出力とexitを確認。合成例は同時判定でもphase=2、event=16。
- 旧simソースにある `:(8)` は公開stack命令でなくrawメモリ観測。sim/rawでは実リンクの深さを読み、観測中の末尾3項は `2,4660,1`。Rustではraw RAMの同番地は0なので `0,4660,0` が正しい。同じ入力を使い、物理差を隠すために出力を削除したり書き換えたりしない。別に未変更のRust `Machine::stack()` で22個の更新直後（表示前）の25 Cellとstack全体 `[4660]`、完了後15入力すべてで空を検査。詳細：[ケース別digest](evidence/sim.json)。
- 正式NES 18条件、30更新。RESET→driver、各更新完了と公開の両地点で25 Cell＋深さ0、合成死亡優先、実NMI→RTIと復帰先・A/X/Y/P・SP、clear後の新通知1回、IRQなしを観測。実パッド2条件は実際の `$4016` strobe 1→0 と8読取りを経て `$80`、右移動。padのsampleは2回とも193 cycles（手続きentry～RTS含む、外側JSR除外）。遅延時はdone→clear 215,447 cycles内の7 NMIをためず、古い通知を捨て新通知1回で1回だけ公開。ゲーム規約ではフレームをまたいでもcatch-upしない。[ROM/source SHA](evidence/nes.json)、[イベント・呼出回数](evidence/nes.log)、[同期と費用](evidence/timing.json)。
- 負対照（ROM無変更）：costの更新1でscore期待値37→38のみ変更すると `update 1 cell 20 got 37 expected 38`、padで右入力を与えないと `pad transaction or snapshot mismatch`。通常ROMではどちらも通過。全実機や全入力を検証したという意味ではない。

## 費用差の読み方

MesenのCPUカウンタを、実ROM内で確認したturnからgameへのJSR（cost `$b0db`）開始と次のPCへの復帰で読む。外側JSR/RTSを含む。NMIは実ハンドラentryの7 cycles前からRTIの6 cycles後までを都度加算。ピークは1回・計60、通常は0回・計0。pad/lateでもJSR窓は同じ値だが、待機やsampleは別。例えばcost更新2のclear→公開は18,514 cyclesで、更新本体には算入しない。

| net区間 | 通常：旧→正式 | ピーク：旧→正式 |
|---|---:|---:|
| player | 1,157→1,262 | 1,157→1,262 |
| actors | 2,745→3,701 | 7,879→7,904 |
| sight | 197→197 | 197→197 |
| shots | 3,477→3,672 | 3,477→3,672 |
| contacts | 2,044→2,149 | 2,044→2,149 |

いずれもactor4、step4、tile6、advance2。chooseは通常0・ピーク4。**同じ処理回数でも正式コンパイラの命令列は保存実験と同じではない。** 代表例はstepの `F=H-1`。旧Bの [PC別計測](https://github.com/kkismd/vtlxx/blob/e30ead99d686054280171e61600006298451f454/experiments/split-value-stack-1048/evidence/B-attribution.csv) では `$a591..$a59e` に直接16bit減算（4回・計80 cycles）。正式製品は採用されていないこの短縮を持ち込まず、同じ開始位置から2 push・rt_sub・rt_store_regを使う22 B。実ROM上で通常4回・計1,044 cycles、ピーク0回。これだけで通常差の+964 cyclesを説明し、残りは+412。ページ配置も変わり得る。他の差をすべて単純減算又はページ跨ぎとみなす根拠はなく、網羅的帰属はしていない。

## メモリと次工程

| 同一cost条件 | 保存B | 正式製品 |
|---|---:|---:|
| game手続き群 / 入出力・同期等shell / driver | 3,618 / 191 / 88 B | 3,626 / 191 / 88 B |
| 静的2表（224+256）/ 初期化、chunk等その他 | 480 / 418 B | 480 / 418 B |
| 使用arena / 上限 | 4,795 / 24,576 B | 4,803 / 24,576 B（残19,773 B） |
| HOST ENTRY / CODE / RODATA / BSS | 78 / 8,525 / 52 / 4,227 B | 78 / 8,221 / 69 / 4,227 B |
| TARGET CODE / RODATA / BSS、共有配置のZP全使用 | 1,582 / 10 / 527、108 B | 1,536 / 10 / 527、108 B |

NROM-256のROMは40,976 B（16 Bヘッダ、32 KiB PRG、8 KiB CHR）。HOSTはROMに入らない。NES側RAM割当は ZP `$0000..00ff`、HW stack `$0100..01ff`、OAM shadow `$0200..02ff` 予約。TARGET BSS `$0300..050e` 内のstorageは256 Cell/512 B、比較窓0..24の25 Cell/50 B（0番を含む）。通知・観測専有 `$0610..0612` はBSS外。NES値stackは深さ `$00`、low/high `$01/$11`、容量16のうちcost peak4（余裕12）。HW stackのcost窓内の最小SP `$eb` は観測値で全割込み位相の保証ではない。[実リンクの詳細・digest](evidence/resources.json)。

[#872](https://github.com/kkismd/vtlxx/issues/872) / [#1047](https://github.com/kkismd/vtlxx/issues/1047) へ：この負荷には正式構文・製品機能の不足は見つからない。約29,780 cyclesはNTSCの全フレーム、約2,273はその中のVBlankで、2つを足さない。本体以外の上限は通常18,624・代表ピーク14,421（実際のNMIを引いたピークwall残りは14,361）。入力・同期・次の描画/音声・VBlank転送を同じフレームで別々に計測し、#862のC/Dを別Taskで判断する。今は60 Hzの達成保証でも、不足を理由に新最適化に進む結果でもない。未確認：実機、Windows、任意IRQ/NMI位相、描画・音声込みの最悪ケース。

## 再現

Linux x86_64、Rust/Cargo 1.100.1、cc65 V2.19（Git `555282497c3ecf8b313d87d5973093af19c35bd5`）、Python 3.12、Mesen Agent v0.1.0（release archive SHA-256 `bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2`）。ca65/ld65/sim65・sim6502.lib を利用できるようにし、MESEN_AGENTに実行ファイルの絶対pathを指定する。PRのcheckoutのrootで：

```sh
git worktree add --detach ../maze-old e30ead99d686054280171e61600006298451f454
# 履歴の浅いcheckoutでは先に該当SHAをfetch。outは未作成の絶対または相対path。
d=experiments/maze-product-872
python3 "$d/run.py" ../maze-old ../maze-out
python3 "$d/controls.py" ../maze-out
python3 "$d/subsite.py" ../maze-out
diff -r "$d/evidence" ../maze-out/evidence
```

[run.py](run.py) は `cargo build --workspace --locked`、独立sim6502用のca65/ld65、実際のRust CLI・raw CLIと `vtlxx6502 --target nes-nrom --mirroring horizontal --nmi notify`、製品テストと同じnes_runnerによる90フレーム観測を行う。rawリンクのみseed=1を明示。入力が同じcost/padでも実行条件は別。生のmap/labels、全ROM・完成source、stdout.jsonl・Luaは各runの出力に残る。固定checkoutの別directoryから再生成し、記録8ファイルの全byteが一致。Linuxでfmt・Clippy（全target・警告エラー）・locked workspace testも実行した（418成功、失敗0、既定ignored 261件はこの数に含まない）。`local-cli-digests.json` は実行したdebug binaryの参考値（ビルドパスに依存し、再現ゲートにはしない）。実装側最初の実行では vtlxx `bc2829a0237cee9fda4128f832204320f45286b8c8bbdffa877831cdfae61638`、vtlxx6502 `3e858008956650cee41b6d3854a10bda1f33f20af05617ace261f386dabd0aa3`。本体へ変更はなく、保存ROMと新ROMのdigestや固定cycleの一致は合否条件にしていない。
