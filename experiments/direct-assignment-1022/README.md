# #1024 定数代入と全幅Cell間コピーの再実験

#1022 で認められた「実際に使う資源だけを検査する」契約を、#1011 の固定ゲームで調べた。
#1020統合 `87b1a6e05dc69d8663ed9bbc75db6b880ca5af61` の C3＋#1007両方＋#1009両方＋#1019 を A とし、
B は同じツリーに [追加パッチ](compiler.patch) だけを適用する。ゲームは両方とも固定
[`distance.vtl`](../byte-first-875/distance/distance.vtl)。正式実装、構文、ゲーム、CIには変更なし。

## 何を生成するか

|単独の通常全幅代入|A（実測）|B（実測）|
|---|---:|---:|
|符号付き十進・raw hex・早期解決した名前付き整数 → A–Z|12 B / 31 cycles|8 B / 10 cycles|
|全幅 A–Z → 全幅 A–Z（自己代入を含む）|12 B / 111 cycles|8 B / 12 cycles|

定数は `LDA #lo; STA zp(dstLo); LDA #hi; STA zp(dstHi)`。コピーは
`LDA zp(srcLo); LDX zp(srcHi); STA zp(dstLo); STX zp(dstHi)`。自己代入も書き込む。
#1023の中間案（旧12 BのJSRだけを除く）は **静的に** 9 B / 11 cycles。旧成功経路のguard呼出20 cyclesと
高位のabs→zpによる1 cycleを区別する。中間版のROM・計測結果はない。

frontend は通常全幅代入の最初のatomでのみ、既存の全幅Cellまたは整数読取りが確定した点で、
キャッシュ済みの終端（frame EOF、SP/TAB/LF/CR/`;`）を調べる。新規peek・巻き戻し・汎用バッファはない。
隣接 `]` は終端としない。byte selector を取った後の `A=BL/A=AH/A=AL` は既存のzero-extension load＋storeのまま。
`AL=B` は不合法、`AL=BL/AH=AL` は #960。演算・comma・group・入力・実pop・storage・条件・MMIO・call等は従来経路。
状態0/3やoperatorでは直ちに元のpush/loadへ戻る。未解決名やreader内でのtransport失敗も従来の診断順を維持する。

emitter がactive ownerを確認し、ターゲット実リンクのCell ZPに対する **実際の8 Bすべて** を予約してからraw writeする。
旧共有guardの唯一の利用者だった定数生成から参照を外し、Bの実リンクから定義と絶対storeのpaddingを除いた。
一般の実push/overflow、store/pop、#1009 load・既存guardは残す。RTS→freeze→publish、compile時HW stack guardと既存NMIの
所有は変えない。新しい割込み原子性は主張しない。

## 測定結果

|固定入力、本体の実CPU cycles|A|B|定数で節約|コピーで節約|その他の差|
|---|---:|---:|---:|---:|---:|
|通常（update 2）|23,738|23,090|252（12回）|396（4回）|0|
|ピーク（update 1）|50,301|49,635|567（27回）|99（1回）|0|

[全16 siteのPC・生成byte・回数・実費](evidence/sites.csv)を両方のROMで照合。定数14箇所、コピー2箇所は
`step:131 E=C`（$a60c→$a600）、`nearest:159 U=G`（$a784→$a768）。
[各PC（A）](evidence/base-attribution.csv)／[各PC（B）](evidence/direct-attribution.csv)をownerと命令位置で突合し、
削減を二重計上せずに[総計](evidence/totals.csv)と一致させた。変化したsiteはすべて条件計測窓外。
条件/値/その他は通常 3,102/0/20,636→3,102/0/19,988、ピーク 5,682/0/44,619→5,682/0/43,953。
helper移動・page-cross等による[残余の実費差](evidence/other-differences.csv)は今回はなかった。
[計時](evidence/timing.csv)はJSR game直前→復帰先直前。ピークのwall 50,421→49,755から双方ともNMI 2回120 cyclesを控除。
ピーク本体はNTSC目安29,780 cyclesをなお19,855超える。通常の本体が収まることは60 Hzの達成を意味しない。

|資源|A|B|
|---|---:|---:|
|生成ゲーム本体 / arena使用量（容量24,576 B）|3,879 / 5,056 B|3,815 / 4,992 B|
|native CODE|9,360 B|9,436 B|
|NES HOST_CODE / TARGET_CODE|7,813 / 1,666 B|7,899 / 1,656 B|
|同一10,658 Bのcompile窓|7,224,833 cycles|7,222,058 cycles|

本体−64 Bは定数−56 B・コピー−8 B。shell 191 B、driver 88 B、iNES 40,976 B、raw/NES ZP 108 B、
raw BSS 29,323 B、HOST_BSS 4,227 B、TARGET_BSS 527 B、全RODATA長は不変。追加RAM 0。
[資源](evidence/resources.csv)・[実リンク](evidence/segments.csv)・[compileと出力SHA](evidence/compile.csv)。
値stackピークは8 Cells。costの物理SP最小は通常 $eb→$eb、ピーク $e3→$e7、実padピーク $df→$e1。
生成文ローカルの一時HW stackは定数2→0 B、コピー3→0 B（helperへ入るJSR含む）。コンパイル側の
キャッシュ判定はinline、emitter入口から共通宛先準備→owner検査はJSR 2段、reserveへtail jumpする。
全割込み位相の上界ではない。

## 合否と再現

* [正式sim65](evidence/sim.txt)はA/B各14ケース22更新＋死亡優先。[正式NES](evidence/nes.txt)は各18条件で
  独立25 Cell oracle・値stack、RESET/NMI/RTI、実padのstrobe＋8 reads、clear後の新通知→公開を検査。
  [両版の全入力とROM SHA](evidence/roms.csv)を保存し、Aの18 ROMは #1020 の保存値と全数一致した。
* [独立期待値](evidence/value-probes.csv)：上下byteの異なる値、A/Z・自己/他Cell・符号/hex/名前、初期depth 0/15/16、
  全prefixと非対象Cellの番兵。満杯ではAがstatus 2で全状態不変、Bは**対象の単独代入だけ**成功する。
  `A=B+1/A=1,2/A=BL` の実pushはBでも全状態不変のまま失敗、空での `A=~` はstatus 1、`A=()` は構文失敗。
  [実生成fallback](evidence/fallback-templates.csv)は全幅/部分Cell・comma・group・名前付き複合・`$` 入力・実popを照合。
  [無変更のRust CLI](evidence/rust.csv)でも両6502版と共通の独立期待値で定数・コピー・自己代入・演算・prefix・空popを確認。
  Rustに6502固有の一時容量16を要求しない。
* [実owner](evidence/tails.csv)：Bの残7 Bはtemplate全体拒否、8 Bは末尾RTS不足で非公開、9 BはRTS込み完成公開。
  ownerなしの失敗、Aの旧長と部分書込みも照合。private rollbackは要求しない。
  [負例](evidence/diagnostics.csv)：両側とも4 Bの `AL=1` を6,144回使って同残量を作り、先行する本物の
  push容量不足（33）と名前のcached transport、十進/hex/Cell readerのtransport（65）、構文（66）を区別。
  逆に旧12 Bの `A=1` を2,048回置くと、Bだけは残容量が増え後続の構文診断まで到達する。これは#1022で意図した差。

[前提ツール](../stack-transfer-1006/README.md)と上記commitの履歴を含むLinux x64のcheckoutで：

```sh
export CC65_HOME=/path/to/cc65 PATH="/path/to/cc65/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/agent.tar.gz
export PYTHONDONTWRITEBYTECODE=1
out=$(mktemp -d)
python3 experiments/direct-assignment-1022/run_direct.py "$out"
diff -ru experiments/direct-assignment-1022/evidence "$out/evidence"
```

[版](evidence/toolchain.txt)：Python 3.12.16、Rust/Cargo 1.100.1、cc65 upstream V2.19 / Git 5552824、
Mesen Agent v0.1.0。[パッチ・実リンク・archiveのSHA](evidence/hashes.txt)も保存する。
別の空ディレクトリから2回生成し、成果全体がbyte単位で一致した。実機・Windows・全入力／全割込み位相、
描画・音声込み60 Hz、製品への採用は未確認。#1021の旧WIP、#1012・#1018は本実験に含めていない。
