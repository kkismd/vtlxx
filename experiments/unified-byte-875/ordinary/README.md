# #963 通常の固定Cell部分代入：正式6502実験

親 [#959](https://github.com/kkismd/vtlxx/issues/959)、実験限定契約 [#960](https://github.com/kkismd/vtlxx/issues/960)。通常の `AL=AL+1` は直接7 B・10 cyclesとなった。通常の `B=AH` は従来どおり10 B・142 cycles。**旧通常文の透過最適化ではない**。例えば `AL=(AL+1)/2` は compile 時に拒否する。#964の全ゲーム比較・60 Hz・正式採用は未評価。

## 何を変えたか

C0＝#940終了時の製品（baseで `crates`・Cargo.lockの差がないことを検査）、途中＝C0＋[#962](../fixed/)のみ、C1＝途中＋本ディレクトリの`compiler.patch`。統合base `8c632b2b3d01589c92782e00ba4be7482263ae9a`、#961のS1、#962のpatch/shellを上書きしない。次工程は**固定→本差分の順に両方を適用**する。#955は含まない。

- 通常statementはA〜Z直後のH/Lを認識し、等号を検証。解決した宛先を既存のcompile用 `byte_target`・`byte_target_index` に保存（RHSの `cc_byte_operand` と別）。通常operandに進まず、入力を確認してA=0で `byte_rhs` を呼び、確定した文だけ `byte_store_half` から既存emitterへ渡す。固定bodyの初期化フラグは参照・更新しない。ABI・IR・後戻り・runtime scratchを追加しない。
- 通常の16bit readとwhole Cell write、`@H/@L`のstorage helper・operand/group/stack処理はそのまま。Cellのstack writeに限り利用経路がなくなったので、旧 `cc_store_reg_byte` と `rt_store_reg_byte` を除去。3段階のnative/NESのlinked symbols、C1のproduction assembly全体の参照なしを検査。
- parserは文末まで検査、確定したseed/各ALU/STOREのopcodeと全template予約はemitter担当。式途中にemit済みでも失敗ownerは公開せず、実行しない。破棄後rollbackは要求しない。入出力peek/expectは固定文と同じ非再帰部分、byte_rhs/arg/cell/numberとoperatorループは既存guard。末尾STOREはJMPで新しいframeを増やさない。通常文をNMI内で安全にする変更ではない。

## 正式native単位測定（同じ#883の文・初期値）

| 文 | 生成B C0→C1 | 本体cycles C0→C1 | compile cycles C0→C1 | 値stack peak C0→C1（開始/終了1）|
|---|---:|---:|---:|---:|
| B=AL | 10→10 | 142→142 | 5781→5719 | 2→2 |
| B=AH | 10→10 | 142→142 | 5780→5718 | 2→2 |
| AL=1 | 12→4 | 117→5 | 6007→5881 | 2→1 |
| AH=1 | 12→4 | 117→5 | 6007→5879 | 2→1 |
| AL=BL | 10→4 | 124→6 | 6411→6253 | 2→1 |
| AH=AL | 10→4 | 124→6 | 6411→6251 | 2→1 |
| AL=AL+1 | 20→7 | 324→10 | 8280→8010 | 3→1 |

[evidence/cycles.csv](evidence/cycles.csv) は今回の実測。#883保存表の転記ではない。元のmeasure.pyを両版でそのまま実行し、旧16bit書換え7本も対照として検査する。開始A/Bと全24個の他Cell・sentinel・文後値は元fixtureの独立期待。正しさのためのprintは別実行。本体は同一image・同一source・初期化・生成dumpのrun−skipから毎回取得したempty校正（両版28）を引く。末尾RTS・driver/chunkの間接呼出し・初期化・観測は除外、生成文内のhelper呼出しは含む。CSVに末尾60を含む生成列、各totalと校正を保存。

compileは上記の総cyclesから推定しない。標準sim65と同じバイナリに対し、V2.19 sim65ホストだけに読取専用の `trace.c` を挿入して別実行。リンクした `_main` の `JSR fe_compile_only` の直前から、戻り先 `_main+3` の命令直前まで。JSR/RTS・frame読取・owner/driver作成を含む**入力全体**で、選択文parserだけの値ではない。target命令注入なし・補正0。標準版とstdout（生成列＋総cycles）の完全一致、同じprobeで実行文先頭から末尾RTS直前までを測った値と校正後の差分法の一致を要求する。リンク配置で費用は変わりうる。

物理SPはhost observerが同じ区間で実測。文先頭は両版とも $F9。C0は全7文、C1のread2文は最低$F5。C1のwrite5文は$F9のまま（生成列にJSR/PHAなし）。呼出側のframeは先頭SPに含む。compileは開始$FD、最低はC0 $E8、C1 $E6。値stackとは別。これは単位fixtureで観測した最小値で、全sourceや割込み位相の上限証明ではない。

## 正式リンク（バイト）

| resident区間 | C0 | #962のみ | C1 | #963単独差 |
|---|---:|---:|---:|---:|
| raw native CODE | 8533 | 8524 | 8510 | −14 |
| NES HOST_CODE | 6945 | 6936 | 6940 | +4 |
| NES TARGET_CODE | 1707 | 1707 | 1689 | −18 |

前段でfrontend +52 / emitter −61 B。今回のfrontend +14、emitter −10、target runtime −18 B。raw native RODATA/BSS/ZPは50/29323/108 Bのまま。NES host RODATA/BSSは40/4227、target RODATA/BSSは10/527、共通ZP 108、生成arena 24576 Bのまま。[実mapのmodule・segment部分](evidence/segments.txt)。生成文・host compiler・resident runtimeは足し合わせない。

## 正しさと回帰

- 独立した5個の入力/結果を通常/固定body各々で実行。空・満杯16の異なる値を使い、満杯では先に `?=~` でpopしてから区切りを出し、16値すべて逆順に回収。空では結果を読んだ後の別実行で `?=~` がunderflow。非zero反対half・他Cell・隣接Y/Zを検査。$12FF→$1200（上位にcarryしない）、$FE+$03→$01、違うCellやhalfへの誤storeを区別する。通常のbyte readは満杯で従来通りoverflowする。
- 通常blockの真/偽・反復、別の通常/固定呼出し後の明示seed、固定の初期化済み~、左結合・整数定数を検査。C0で成功する256 / group除算 / comma / 裸Cell / 空括弧 / ~ はC1では先行出力なしのcompile拒否。通常~は固定bodyの前回値にも依存しない。storage部分writeの `=()`、stack/groupと反対half、rawの通常経路を区別する。
- NESは固定CHRを使い同じ正式CLIでcross link、RESET→実driverで3版の `A=$12FF AL=AL+1 B=AH` をMesen実行。C1の別ROMでは通常/固定の同じindexed seedと2回の固定readの生成列を実ROMで比較。メモリcallbackで各々順に $611,$610,$610 のreadを確認し、同じ和でも省略/並び替えを検出。2回目の前にZを再poisonし、各owner後にZ=$0245（B=$4501）の保持を確認。callbackはbus値を注入しない。
- #962の既存sample・入力shellもそのままC1で再実行し、無入力/A/右の各条件で実padのstrobe・8 reads、normal turnへの16bit引数を検査（ゲーム性能測定ではない）。#962のsim65 guard、raw/indexed/waitのアクセス、残り1/2 Bの予約・fatal先着・失敗owner fixtureを再実行。追加probeでは通常/固定各ownerの完成・公開は正常時のみ、失敗時は先行runtime出力もない。通常文のguardは選んだ実入口に比較値24/25を注入して拒否/正常復帰を検査。
- 単位fixture以外の全入力・全ゲームS0/S1×C0/C1の実行費用・実機・Windows・全割込み位相・製品Rustとの全面互換は検証していない。#964へ渡すC1は候補であり、速度のみで契約の採用は決まらない。

## 再現

Linux、Python 3.12.16、Rust/Cargo stable 1.100.1、cc65 V2.19（ca65 V2.18 Git 5552824）、固定Mesen Agent v0.1.0。[NES fixtureの取得・digest手順](../../../crates/vtlxx/tests/fixtures/nes/README.md)。`CC65_HOME` は `V2.19` のtag付きcc65 source checkout（ビルド済み `bin/`, `lib/`）、`MESEN_AGENT` は実行ファイルの絶対パス。Cコンパイラとmakeも必要。出力先は未作成ディレクトリにする。

```sh
export PATH="$CC65_HOME/bin:$PATH"
PYTHONDONTWRITEBYTECODE=1 python3 experiments/unified-byte-875/ordinary/verify.py /tmp/vtlxx-963-new
for f in results.txt cycles.csv segments.txt; do
  diff "experiments/unified-byte-875/ordinary/evidence/$f" "/tmp/vtlxx-963-new/$f" || exit 1
done
```

`results.txt` にsource/ROM・計測imageのSHA、診断・runtime結果。出力先に実map/lbl/ROM、生成dump、run/skip別のstdout/stderr/status、各treeの元fixtureが残る。sim用probeやtestパッチは本番imageへリンクしない。
