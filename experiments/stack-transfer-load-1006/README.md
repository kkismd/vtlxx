# #1009 固定Cellのloadだけを直接生成する

**両方版では通常25,786→24,674 cycles（4.31%減）、ピーク55,085→52,407 cycles（4.86%減）。** 生成ゲーム本体は158 B増加する。[#1006](https://github.com/kkismd/vtlxx/issues/1006) 候補Bの一部として測定した。通常の更新本体はNTSC約29,780 cyclesを5,106下回るが、ピーク本体は22,627超過する。描画・音声込み60 Hzや正式採用の根拠にはならない。

## 比較条件と責務

[#1007 / #1008の統合](../stack-transfer-1006/README.md) `8a19a6d1d214b8eab0add1c627ab16c08b0dd764` 固定。基底 `55d4d2fd33899dec17727fcec0f18bfa318d8b70` を各構成に展開し、fixed→ordinary→read→write→directの既存5 patchと#1007 push・storeの両patchを毎回適用する。ゲームは[最終distance.vtl](../byte-first-875/distance/distance.vtl)。シェル・実行順・全評価入力・oracleも同じ。実験ベースとmainとの差は既存実験のみ。本変更はこのディレクトリから製品へ適用しない。

[追加patch](compiler.patch)の選択だけが異なる。通常式のfrontendが解決済みXを渡し、全幅はCell番号0..25を2倍、byteはoffset 0..51を使用。ターゲットの実リンク `rt_regs` と `rt_push` をoperandに組む。全幅は `LDA zp(lo); LDX zp(hi); JSR rt_push`、byteは `LDA zp; LDX #0; JSR rt_push`。基準はどちらも `LDX #index; JSR helper`。前者2つは7 B、基準は5 B。旧helperは常駐したままで、通常storeや直接代入、#955、引数ABI等は変更しない。

全幅はindexを退避してactive ownerを確認。byteは既存のowner→範囲チェック順。共有する小さな生成部は既存scratchだけを用い、7 Bを一括予約後にraw writeする。既存ZP link assertionが最終Cellのhighまで保証する。呼出順・guard・freeze・公開・NMIには変更なし。`cc_complete_owner` はRTS予約・生成→freeze→completedの順、`cc_publish` はcompletedでなければ公開しない。容量fatalはsessionから非局所復帰し、失敗後のコンパイラ状態の全面巻戻しは契約ではない。

## 実測：更新本体と資源

|構成|通常（更新2）|ピーク（更新1）|通常/ピーク最小SP|生成本体 / 使用arena (B)|load入力のcompile cycles|
|---|---:|---:|---|---:|---:|
|基準|25,786|55,085|EB / E0|3,721 / 4,898|7,210,796|
|全幅だけ|25,062|53,239|EB / E1|3,747 / 4,924|7,211,973|
|byteだけ|25,400|54,266|EB / E3|3,853 / 5,030|7,214,432|
|両方|24,674|52,407|EB / E1|3,879 / 5,056|7,215,626|

[更新本体](evidence/timing.csv)は生成JSR game直前→復帰先直前。代表ピークは全構成で2 NMI=120 cyclesを控除（両方52,527−120）、通常は0。スタック最大8 Cellsで同じ。SPはこの割込み配置の観測値であって全位相の限界ではない。[compile](evidence/compile.csv)は同じ10,658 Bのload入力で実リンクJSR fe_compile_only ($023a)→復帰先 ($023d) を正式sim65で別計時。両方は+4,830 cycles、stdout SHAは不変。

[資源](evidence/resources.csv)・[リンクmap](evidence/segments.csv)：raw CODEは基準／全幅／byte／両方で9,105／9,164／9,156／9,169 B、NES HOST_CODEは7,568／7,627／7,619／7,632 B。全構成でNES TARGET_CODE 1,656、raw RODATA/BSS 62/29,323、NES host RODATA/BSS 52/4,227、target RODATA/BSS 10/527 B、ZP 108 B。追加RAMなし。ゲーム本体の増加は全幅13箇所×2 B、byte 66箇所×2 B。シェル191 B・driver 88 B（既存集計と同じ単位）、予約arena 24,576 B、iNES物理サイズ40,976 Bは不変。両方版の使用arenaは5,056 B。ターゲット常駐CODE+RODATA+使用arenaは6,564→6,722 B。生成arenaは命令以外も含む。

|排他的に集計した両方版の節約|通常 回数 / 短縮cycles|ピーク 回数 / 短縮cycles|
|---|---:|---:|
|条件外：全幅load|29 / 638|74 / 1,628|
|条件外：byte load|64 / 384|138 / 828|
|条件内：全幅load|4 / 88|10 / 220|
|条件内：byte load|0 / 0|0 / 0|
|load以外の配置差|2 cycles|2 cycles|
|**合計**|**1,112**|**2,678**|

[load命令・各PC・回数・実測窓](evidence/loads.csv)、[条件内外の内訳](evidence/savings.csv)、[配置差の全PC](evidence/layout.csv)。単価は旧全幅78→56、byte 61→55 cycles。旧はselectorのLDX #（2 cycles）からhelper復帰まで。#1007表の76／59はこの2 cyclesを含まない。新はLDAからJSR rt_pushの復帰まで。旧helperのtail JMP、内包されたpushは二重に足さない。条件内の同形命令や直接pushをloadと決め付けず、基準でselectorからload helperへの呼出しを同定して各構成の実行命令群と照合する。各ROMを別に調べ、owner・条件site・命令境界・opcode・helper名・訪問数を突合する。以前の「PCや長さが同じ」という前提は使わない。全PC合計はNMI控除後の測定窓と一致する。

静的予想は短縮1,110／2,676（24,676／52,409 cycles）だった。両方版は `fire` と `decide` のtaken branchが各1回ページを跨がなくなり、両更新ともさらに2 cycles短い。全幅単独ではこれに対し `actor` の4回は逆に跨ぐため単価からの予想より2 cycles遅い。byte単独は通常2 cycles速く、ピークは `option` の11回が新たに跨ぎ9 cycles遅い。単独効果の単純加算はしない。固定2更新の差に未説明の残差はない。未分類費用の全用途や他入力の上界を解明したという意味ではない。

## 検証と再現

- 正式sim65：各構成14ケース22更新＋合成の死亡優先。全25 Cell・深さ・番兵を独立期待に照合。[実行出力](evidence/sim.txt)。
- 正式NES：基準と両方は各18条件、単独は各cost、計38 ROM実行（計時observerの繰り返しは除く）。基準全18 ROM SHAは#1007両方版と一致。全対象の入力SHAも比較。[入力/ROM](evidence/inputs-rom.csv)、[RESET・実pad strobe/8 reads・NMI/RTI・完了→clear→新通知→公開](evidence/nes.txt)。固定ゲーム・実験用入力に限った再現である。
- 生成器・実行を通した[境界ケース](evidence/source-probes.csv)：全幅A/Z、AL/AHとZL/ZH。異なる非zeroの上下byteを使い、実リンク命令すべてと終端RTSを取得。各構成でdepth 15→16時の全prefix、52物理byteをraw読出し（load誤実装で観測も相殺しない）。満杯はstatus 2。両方版では既存RT_TEST_PROBEを有効にした追加の6実行で、[HALT直前の深さ・全16 Cell・全26レジスタ](evidence/overflow-probes.csv)が不変であることも確認した。probe buildを性能数値に使用していない。
- [owner・容量](evidence/tail-probes.csv)：実オブジェクトを再リンクし、ownerなしとbyte範囲外を拒否、6 Bしかないときは何も書かない、7 Bは全命令のみ書けるがRTSが入らず未公開、8 BではRTSまで書いて公開。満杯value stackのruntime 2とは異なるbackend fatal（CLI 132）。orphanが実行されない根拠は完成後公開とWholeProgramCompileRunの失敗時runtime非開始であって、破棄済み状態の巻戻しではない。
- Mesen Agent v0.1.0 (Linux x64、固定archive SHA bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2)、cc65 upstream V2.19 (5552824、表示V2.18)、Rust/Cargo 1.100.1、Python 3.12.16。[成果SHA](evidence/artifacts.txt)。実機、Windows、割込み全位相、全入力、描画・音声込み60 Hz、製品採用は未確認。

履歴込みcheckoutにて[#1007と同じツール環境](../stack-transfer-1006/README.md#正しさと再現)（CC65_HOME・PATH・MESEN_ARCHIVE・MESEN_AGENT）を設定後：

```sh
export PYTHONDONTWRITEBYTECODE=1
d=$(mktemp -d)/load
python3 experiments/stack-transfer-load-1006/run_load.py "$d"
for f in experiments/stack-transfer-load-1006/evidence/*; do cmp "$f" "$d/evidence/${f##*/}" || exit 1; done
```

全構成のROM・sim65・map・labels・Luaログ、基準を含む全PC/窓、ホスト版・patch SHAは新規出力先に残る。コミットには重複する基準トレースとPCの生データを重ねて保存せず、単独・両方の新しいPC帰属と条件site/窓を含めた。親#1006/#875・Tracker #862への測定結果で、次候補は別タスク。
