# P2-C1：通常16 bit IF の純粋比較だけを直接生成する（実験 #1190）

**539更新の自然勝利で、最も重いゲーム更新は 87,343 → 60,293 cycles。全入力で60 Hzになったわけではない。** [#1189](https://github.com/kkismd/vtlxx/issues/1189) の実験契約だけを評価した。#1187 のbaseline は実験枝 `3906f1184cd48b233b9de989343425a75c2e3847`、G3 の固定source/CHR/観測器は `265b5b052dbb539a760a485df20619bf0ebfcd5a` 由来。ゲーム・main・固定版・旧証跡・UGK!には変更なし。正式採否、While や他の最適化は別判断。

## どのコードを変えたか

- 通常の `%=A<B` や `%=X>=-1` で、全条件がこの形のときのみ。左は裸の全幅Cell。右は裸Cellまたは既存の十進/hex/解決済み名前付き整数。**先頭の隣接H/Lは従来のbyte専用判断を先に行う**。括弧先頭・While・比較値を返す代入・固定byte手続には入口なし。
- 単一lookaheadを前にだけ進める。左を読んだ後 `<` / `>` のみ既存operatorに渡す。shiftなら判別時点で左をemitし、元のcount処理へ。右値は既存valueのwhole register/整数3経路を共有し、型判定済みの右だけ一時保留する。byte selector、表、raw・I/O・括弧などと判った時点で左を元順にemitし、保留解除して通常評価する。識別に必要な右atomの解析を複製しない。終端でない場合は左→右→元比較→通常operand続行。例えば `A<B+1` は `(A<B)+1` を検査する。bare `$` は入力、`$FF` は整数。名前は既存通り2文字以上（`.KK`可、`.K`不可）。
- 完全一致なら emitter が左/右Cell番号と種別・ownerを検査し17 B全予約。生成は `LDA lhsLo; CMP rhsLo; LDA lhsHi; SBC rhsHi; BVC +2; EOR #$80; BMI/BPL +3; JMP false`。桁借りをLDAが保持、補正後Nはsigned差の N xor V。JMPのlow operand（+15）は既存のpatch登録/消費・長いblock/elseにも共用する。通常の比較値helper・JZは削除しない。
- 保留フラグは既存100 B共有ZPの空きoffset14をコンパイル中だけ使用。byte_target/byte_address/byte_target_indexはordinary IFとbyte文で時間的に排他、右値は既存cc_byte_operand。色々な式を溜めるIRでも巻き戻しでもない。計測ではcompiler常駐CODE **+422 B**、RODATA/ZP/BSS/TARGET・runtime一時領域は増えない。構文の新規追加はないが分岐と保留状態は従来より複雑になる。

## 正式NESの同一入力A/B

新旧とも通常ROMで自然勝利539更新/540公開、敗北233更新/234公開。固定した限定同時ケースは注入準備1＋ゲーム更新1、3公開で、自然入力とは別。入力・位置・5体/8弾・当たり/スコア・イベント・OAM・CIRAM・PPUバス/表示画素は既存独立oracleに一致。勝利は両ROMとも300点。以下はMesenの各命令間隔の**実測**で、tick全壁時間と割込みを除いた比較部を混同しない。

| 更新 | 該当IF回数 | IF cycles 旧→新 | 全ゲーム処理 旧→新 | tick壁時間 旧→新 | NMI回数 | wait cycles | DMA手続 cycles | VBlank残 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 勝利193 |121|33,417→2,202|87,343→60,293|119,100→89,316|4→3|10,914→12,432|532→532|1,052→1,055|
| 勝利229 |44|12,149→812|34,142→25,659|59,534→59,526|2→2|8,703→20,022|531→531|1,057→1,058|
| 勝利360 |30|8,285→540|26,623→21,221|60,086→60,082|2→2|10,672→18,405|532→531|501→509|
| 限定2 |102|28,189→1,908|80,927→58,537|119,666→89,874|4→3|11,563→8,131|531→531|502→509|
| 発射32 |31|8,579→584|24,492→18,827|59,536→59,542|2→2|20,616→28,613|532→531|1,055→1,051|
| 命中195 |81|22,382→1,488|57,021→39,769|89,310→59,538|3→2|12,817→4,028|532→531|1,054→1,050|

193の短縮31,215は#1187の純粋IFだけの静的見積30,746〜31,351内。全列にあるeligible IFを集計しており、ゲーム更新以外のoamprep・camera等も含む。対象外のWhile 4回/1,106 cyclesは両版同じ。他の候補の短縮量は加算しない。wallはfresh NMIとの位相で量子化され、演算時間の差と一致しない。DMAはOAMADDR・RTS込み、実stallは513/514。NMIは98 cyclesのまま。

| 経路 | 旧の公開間隔（frames:件） | 新の公開間隔 | 全公開の最小VBlank残 | ゲーム更新最大 |
|---|---|---|---:|---:|
| 勝利 | 2:414 / 3:107 / 4:18 | 1:57 / 2:450 / 3:32 | 499→499 |87,343→60,293|
| 敗北 | 1:117 / 2:112 / 3:4 | 1:162 / 2:71 |1,039→1,039|58,450→41,206|
| 限定 |1:1 / 4:1|1:1 / 3:1|502→509|80,927→58,537|

## 資源・正当性

- 生の製品link（entropy未指定の再現設定）：raw実体 9,957→10,379 B、sim6502実体10,487→10,909 B、NES cross host CODE 8,440→8,862 B。全構成CODE+422、RODATA不変。NES target CODE/RODATA 1,536/10 B、host BSS 4,227、target BSS 527、ZP 108 B、arena容量24,576 B。完成arena 8,907→8,787 B（−120）。3製品のsegment内訳とSHAはevidence。
- NESコンパイル 5,868,093→5,855,517 cycles（入力は同一、ここでの結果であり一般保証ではない）。正式CLIの明示limit二分探索で同値は未公開失敗・+1で基準/候補の正規ROMと全バイト一致。別ビルドのホスト側read-only CPU観測でも同cycle、および入口S=$ffから最低S=$d5→$d5を記録。ゲーム更新中の実HW stack最深書込みは勝利 $01e4→$01e6、敗北 $01e4→$01e8、限定 $01e8 不変。各経路の最大値stack depth=4。
- 実linked guard: statement→signed_if はJSR 2 Bですぐ再検査。次のvalue/operand入口で再検査する。operatorの比較候補はJSR 2＋PHA 2＋peek（呼出込11）=15 B以下。shift disqualifyは保存A/Xを先にPLAし、flush→cc_load_regはtail JMP、readerとは同時でない。byte selectorで残るCell番号PHA 1 Bとflush/writeのJSRも既存24 B未満。直接emitter→owner/reserve/write/markとpatch→trackは逐次、生成runtimeにJSRなし。K=24/S>=25は変えない。実guard 24で停止・25で通過、共通session abortの入口S復帰・未公開/arena終端sentinel、既存49 patch枠（数値32＋構造16＋else切替1）をfixtureで確認。
- signed i16の15境界、両方向・low borrow・符号overflow、全high対×借り=131,072通りの数学期待。製品CLI/Rustの独立期待、実出力テンプレートに対するNMOS CPUのBVC/真branch page跨ぎと偽JMP。EORを無効化またはCMP carryを無視する負対照は各々期待と不一致。suffix `+1`を消費してしまう試験用変異は正答tをfに変える。16個全prefixと両Cell不変、本物のpush overflow・pop underflowは従来どおり。別owner、引数不正、残15/16 B・17ちょうど・RTS込み18 B、長いblock、後続演算、混合幅、表/入力/raw/While、確定済みエラーとtrue EOF/transportを確認。
- 複合失敗の差（#649/#1189）：8 Bの `A=0` を3072回置き空き0にすると `%=A<-32769 [ ]` は旧132（左push予約）→新131（整数範囲）、`%=A<.QQ(0) [ ]` は既知整数.QQなら132→130（整数名を呼べない）。旧7 Bを仮予約せず、純粋候補の確定に必要な有限右atomを既存readerで読むため。単独の範囲/構文失敗分類は同じ。非候補と確定した `A<<0` / `A<%` は両版132、完結した `A<B` も両版132。すべて未実行・無出力。容量失敗後にparserを続けるものではない。

## 再現

Linux x86-64、Rust/Cargo 1.101.0、Python 3.12.16、cc65 V2.19 (git 5552824)、Mesen Agent v0.1.0（binary SHA-256 `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`、core `fa0e7af858dce0171f5857837f8cad92090078c354631ce74f8279185df97bd1`）。[元G3のoracle](../../maze-scroll-1156/integrated/README.md) と [#1187のPC対応付け](../profile/README.md) を再利用する。通常ROMはmarkerなし。記号表用の別ROMは一度も実行しない。各公開の意味順は旧台帳と照合、旧版はタイミングも全行一致。命令PCの7-cycle NMI entryを二重に算入しない。巨大traceは作業先のみ。mapだけ#1188規定でcheckout prefixを正規化。source `66786576…`、CHR `7c04a93f…`、通常ROM `0a79ca19…`→`1b6fdbaa…`、全SHA・site別頻度/費用は [旧](evidence/baseline.json) / [新](evidence/candidate.json)。

```sh
# このcheckoutで実行。cc65はPATH、MESEN_AGENTは既定版実行ファイルの絶対path。
D=$(mktemp -d)
git worktree add --detach "$D/old" 3906f1184cd48b233b9de989343425a75c2e3847
cargo build --locked --manifest-path "$D/old/Cargo.toml" --bin vtlxx6502
cargo build --locked --bin vtlxx6502
P=experiments/maze-scroll-perf-875/if-compare
python3 -B "$P/measure.py" "$D/base" "$D/old/target/debug/vtlxx6502" "$D/old" --baseline
python3 -B "$P/measure.py" "$D/new" target/debug/vtlxx6502 .
python3 -B "$P/resources.py" "$D/old" "$D/old/target/debug/vtlxx6502" "$D/base/play" "$D/base-res"
python3 -B "$P/resources.py" . target/debug/vtlxx6502 "$D/new/play" "$D/new-res"
cmp "$P/evidence/baseline.json" "$D/base/summary.json"
cmp "$P/evidence/candidate.json" "$D/new/summary.json"
cmp "$P/evidence/baseline-resources.json" "$D/base-res/resources.json"
cmp "$P/evidence/candidate-resources.json" "$D/new-res/resources.json"
```

通常workspace、製品native CLI・sim65 frontend/backend/runtime/negative、既存正式NESの非録音9件で回帰検証した。Windows native・実機・任意入力・全IRQ/NMI位相は未検証。録音検査1件は対象外。描画余裕と全更新60 Hzを混同せず、現行製品への採用判断はしない。
