# #1007：固定C3の値stack転送を実測する

**ゲーム・生成方式・ABIを変えず、`rt_push` と `rt_store_reg` の局所変更だけで通常29,104→25,786 cycles（11.4%減）、ピーク61,764→55,085 cycles（10.8%減）。** [#1006の候補A](https://github.com/kkismd/vtlxx/issues/1006#issuecomment-7897761044) の実験であり、採用判断ではない。NTSC 1フレーム約29,780に対して通常の更新本体だけなら3,994 cycles下回るが、ピーク本体だけで25,305 cycles超える。描画・音声・入力処理を含む60 Hz動作は示していない。

## 固定したもの

起点は [#1001](https://github.com/kkismd/vtlxx/issues/1001) 完了時 `c0671d35a414651c1264308370c6f15ada7c3279`。このcommitと着手時main `2514e9f2389db20c8207c06dca3af49133dfa35c` の差は `experiments/` のみ。各構成とも実際のC3は `55d4d2fd33899dec17727fcec0f18bfa318d8b70` を展開し、既存fixed→ordinary→read→write→directの順で再構築する。その上で[push](push.patch)／[store](store.patch)を選んで適用する。runtimeファイルを直接製品に反映しない。#955算術、候補B以降、生成器・ソース・引数規約の変更は含まない。

最終ゲームは [distance.vtl](../byte-first-875/distance/distance.vtl)。シェル、入力、呼出し順、公開、oracleは[#1001の統合検証](../byte-first-875/integration/README.md)から再利用。基準でNES全18 ROMのSHA、全構成で実行対象のVTL入力SHAを#1001と照合。代表ROMで4,898 Bの生成arenaを全byte比較し、変化は同名runtimeへのJSR/JMPアドレスoperandだけと確認した。実行PCのowner・命令・呼出先・回数も4構成で一致する。物理ROMのSHAは同一である必要はない。

## 4構成の結果

|構成|通常（更新2）|ピーク（更新1）|通常の観測最小SP|ピークの観測最小SP|load全入力のcompile cycles|
|---|---:|---:|---:|---:|---:|
|基準|29,104|61,764|EB|E7|7,210,786|
|pushのみ|28,047|59,531|EB|E3|7,210,784|
|storeのみ|26,843|57,318|EB|E0|7,210,785|
|両方|25,786|55,085|EB|E0|7,210,796|

同じloadの通常は0回、ピークは2回のNMIを本体内に観測した。[測定窓](evidence/timing.csv)は生成 `JSR game` 直前から復帰先直前。壁時計から、実際の割込みシーケンス開始〜RTI完了を引く。両方ピークは55,205−120=55,085。初期化・引数生成・pad採取・待機・公開は加算しない。[コンパイル](evidence/compile.csv)は別の正式sim65測定で、全25 Cellの表示検査を含む同じ10,658 Bのload入力を用い、実リンク `JSR fe_compile_only` 前（$023a）→復帰先前（$023d）を観測。計測時stdoutは各構成の非計測版とbyte一致。両方の+10 cyclesをコンパイラ高速化・劣化の一般則にしない。

### どこが短くなったか

|排他的な窓・操作|通常：基準→両方|ピーク：基準→両方|
|---|---:|---:|
|条件窓全体|3,248→3,192（−56）|6,002→5,904（−98）|
|独立した比較値|0→0|0→0|
|条件外：直接 `rt_push`|2,850→2,500|5,301→4,650|
|条件外：全幅load|2,407→2,204|6,142→5,624|
|条件外：byte load|4,224→3,776|9,108→8,142|
|条件外：全幅store|8,568→6,307|16,848→12,402|
|条件外：これら以外|7,807→7,807|18,363→18,363|
|**条件外合計**|**25,856→22,594（−3,262）**|**55,762→49,181（−6,581）**|

#1006の静的見積は**条件外だけ**の差として一致。条件内にある全幅load（通常4／ピーク10回）と直接push（4／4回）にも1回7 cyclesの短縮が及び、全体差は3,318／6,679。全幅loadは83→76、byte loadは66→59 cycles（各JSR込み）。内部の `JMP rt_push` を別件として足していない。固定された代表2更新の差に未説明の余りはない。未帰属の絶対費用をすべて説明したという意味ではない。たとえばこの集計の「条件外：これら以外」には静的表・算術・直接メモリ・未分類費用が残る。

既存の有限observerで構成ごとにROMから条件siteと生成PCを取り直し、実際の分岐で得た各窓長と、その窓内PCの計時を照合。実行回数に静的単価を単に掛けた表ではない。[全4構成の重複しない差](evidence/savings.csv)、[各実行PCの差](evidence/pc-deltas.csv)、[両方版の全PC帰属](evidence/both-attribution.csv)、[条件定義](evidence/both-sites.csv)、[実遷移](evidence/both-windows.txt)。同名のbase/push/storeの証跡もある。

### 6502の命令・資源

* [実リンク命令・guard・単価](evidence/helpers.csv)。正常pushは26→24 B、57→50 cycles。guardはdepth<16で空き側へ、満杯は従来のoverflow。Xに残るhighをそのまま使いlowだけをPHA/PLAする。storeは29→28 B、72→53 cycles。既存は `rt_need_one` 経由、新版ではdepth=0のunderflowをinline確認後にだけ2 byteとdepthを書く。rt_index予約は維持。どの正常guardのtaken branchも当該リンクでページを跨がない。両表とも呼出元JSRの6 cyclesを含み、入力レジスタを用意する命令は含まない。
* helper入口からの一時HW stackはpushで2→1 B、storeで2→0 B（旧版の `JSR rt_need_one` のreturn）。これとは別に呼出元JSRのreturnが常に2 Bある。**ゲーム全体の観測最小SPは改善していない。** cost通常はEBのまま、ピークはE7→E0。割込み時点も変わるため、単独helperの節約量を全体最大の削減や全位相の安全性に読み替えない。値stackの観測ピークはどれも8 Cells（容量16）。
* [リンクmap別の全segment](evidence/segments.csv)。基準→pushのみ→storeのみ→両方：raw CODE 9,108→9,106→9,107→9,105 B、NES TARGET_CODE 1,659→1,657→1,658→1,656 B。全構成でraw RODATA 62／BSS 29,323 B、NES HOST_CODE 7,568／HOST_RODATA 52／HOST_BSS 4,227 B、TARGET_RODATA 10／TARGET_BSS 527 B、ZP 108 B。追加RAM 0。
* [代表ROM資源とSHA](evidence/resources.csv)。生成ゲーム本体は3,721 B、使用arenaは4,898／予約24,576 B。両方版ではターゲット常駐CODE 1,656＋RODATA 10＋使用arena 4,898 = 6,564 B（arena内の表等を含み、命令だけのサイズではない）。ベクタ6 B・CHR 8,192 B、PRGの埋め草は別。4構成とも物理iNESは40,976 B。

## 正しさと再現

* 全4構成で正式sim65を使い、同じ14ケース22更新の `@(0)..@(24)`、深さ・番兵$1234・復帰深さ、合成resolveの死亡優先を独立期待と照合。[標準出力](evidence/sim.txt)。
* 各構成で既存 `runtime_stack_16`、`runtime_overflow`、`runtime_probe`（2と6）をそのまま再使用。追加[fixture](full.s)はdepth 0→1、非zero上下byte、A/Z全幅読み書き、15→16→15、全prefix・非対象レジスタ、byteロードのzero extension、空stackで全幅storeを拒否したときの全レジスタ保持を検査。[fixture結果](evidence/probes.txt)。エラー後scratch巻戻しを要求しない。プローブは計測ROM外。
* 基準・両方はNES各18条件（14ケース、boot実pad、代表loadのcost/pad/late）；単独は各cost ROMの2更新のみ。合計38 ROM実行（計時observerの再実行を除く）。RESETからのNMI/RTI復帰、実パッドstrobe＋8 reads、完了→clear→新通知後の公開を既存oracleで実行。両方のlateで完了→clear間に9／10回の割込みがあっても途中公開・追いつき二重更新はない。[検証ログ](evidence/nes.txt)、[ケース別の入力/ROM指紋](evidence/inputs-rom.csv)。
* Linux x86-64、Python 3.12.16、Rust/Cargo 1.100.1、cc65 upstream V2.19（5552824、表示V2.18）、正式Mesen Agent v0.1.0。固定commitの履歴を含むcheckoutで以下を実行。外部ツールをスクリプトが自動取得することはない。`CC65_HOME` はV2.19タグを含むcc65のソースcheckout、実行ファイル/ライブラリを当該ツリーでビルドしておく。[Mesenの取得手順](../../crates/vtlxx/tests/fixtures/nes/README.md#linux-x64-の導入)。

```sh
export CC65_HOME=/path/to/cc65
export PATH="$CC65_HOME/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/original.tar.gz
export PYTHONDONTWRITEBYTECODE=1
python3 experiments/stack-transfer-1006/run_transfer.py /tmp/new-stack-transfer-run
diff -ru experiments/stack-transfer-1006/evidence /tmp/new-stack-transfer-run/evidence
```

新規出力先に生のROM・map・labels・sim65 stdout・Lua・Mesenログ・実際のtoolchain情報 `host.txt` も残す。[再構成したstate.s／正式sim65／NES cross imageの指紋](evidence/artifacts.txt)。今回の対象は固定C3と定めた入力に限る。実機、Windows、他の配置・割込全位相、ゲーム全入力での上界、描画・音声を含むフレーム性能、製品採用は未確認。#1006/#875/#862へ実測を引き渡し、候補B以降の検討は別タスクにする。
