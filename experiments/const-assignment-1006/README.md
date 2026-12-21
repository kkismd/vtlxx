# #1019 全幅定数代入の直接生成

固定C3の通常文A–Zへ、既存の整数定数1個だけを代入する場合を比較した。
**正式NESでは通常24,674→23,738 cycles（−936、3.79%）、ピーク52,407→50,301（−2,106、4.02%）。**
生成ゲームの長さと追加RAMは不変。描画・音声込み60 Hzや製品採用は未検証。

## 対象・保証

[親 #1006](https://github.com/kkismd/vtlxx/issues/1006)、[研究 #1010](https://github.com/kkismd/vtlxx/issues/1010#issuecomment-7900399785)。
比較Aは #1017 統合 `d815d8f54385468129a03bbace5cb14e9675421a` の
[両方版](../stack-transfer-load-1006/README.md)（固定C3の5 patch＋#1007 push/store両方＋#1009 全幅/byte load両方）。
比較Bは[今回だけのpatch](compiler.patch)を最後に適用。両側で[固定source](../byte-first-875/distance/distance.vtl)、
シェル、実行順、独立oracle、入力・toolchainを固定した。製品、CI、既存実験、新構文、Cellコピー、演算、byte・storageの直接経路は変更しない。

既存のdecimal/hex/整数名前解決の3つのpush点だけを分岐させる。通常全幅文に限り
`initial_const`（C3で空いている元byte-write tagのZP slot）を最初のatomに立て、
入れ子入口および通常atomの戻りで消す。cache済みのframe endまたは従来の文終端でのみ直接化し、
文終端判定のseparator表現は既存検査と共有する。状態0/3・operator・comma・裸 `]`・その他の不正では、
追加読込・診断より先に旧pushを1回通す。decimal/hexのreader内切断、名前解決後にcacheされているtransportと
未解決名、`$ `の入力・文字・括弧・`~`などは既存順序を維持する。

Bは `JSR guard; LDA #lo; STA zp(dstLo); LDA #hi; STA abs(dstHi)`。
同じ12 Bにするため末尾を意図的に `8d lo 00` とし、既存link保証内のZP先にabsolute書込する。
emitterがactive ownerを検証してから全12 Bを予約し、raw writeする。
満杯では共有guardから最初の宛先書込より前に既存`rt_overflow` (runtime 2) へ入る。
通常depth・prefix・非対象Cellに変更なし。旧push/pop後のdead slot物理像は公開値でなく、
処理系予約域へのraw aliasを保証しない。NMIとの既存所有分離・A/X/Y保存を維持し、
同一16bit Cellへの非同期更新や2回のSTAの原子性は保証しない。

残容量12 Bで両方とも文だけ生成できるが、RTS生成に失敗し未公開。13 BでRTS→freeze→完成→公開。
残7–11 Bで旧版が先に7 Bだけ書く差は決して公開されない破棄済みownerの違いであり、
[#649](https://github.com/kkismd/vtlxx/issues/649)の失敗後rollbackを追加しない。
絶対式が合法終端でない場合は旧7 B予約を先に行い、残容量がないときの複合不正での最初の診断を保つ。

## 実測と資源

|単位|A 基準|B 定数代入|
|---|---:|---:|
|通常・更新2（cycles）|24,674|23,738|
|ピーク・更新1（cycles、NMI控除後）|52,407|50,301|
|生成ゲーム本体 / 使用arena（B）|3,879 / 5,056|3,879 / 5,056|
|raw CODE / NES HOST_CODE / TARGET_CODE（B）|9,169 / 7,632 / 1,656|9,360 / 7,813 / 1,666|
|同一load入力の正式sim65 compile cycles|7,215,626|7,224,833|
|cost通常 / ピークの最小SP（hex）|EB / E1|EB / E3|
|cost通常 / ピークの値stackピーク（Cells）|8 / 8|8 / 8|

[cost/pad/late](evidence/timing.csv)の測定窓は生成JSR game直前→復帰先直前。
ピークは実NMI 2回の120 cyclesを双方で控除。通常のNMIは0。
[全14site](evidence/assignments.csv)は条件計測窓外、通常8箇所12回／ピーク14箇所27回。
両方のROMで実命令とselector/値、所有手続、押し出しから復帰まで含めた旧109 cycles / 新31 cyclesを確認。
[実リンクguard](evidence/guard.txt)は10 B、成功分岐のpage-crossなし。
[排他的合計](evidence/totals.csv)の節約は各実行PCを集計した結果で、[他のPCの配置差](evidence/layout.csv)は0。
shellや初期化等の窓外をこの節約に加えない。
[資源](evidence/resources.csv)／[link map](evidence/segments.csv)：
予約arena 24,576 B、物理iNES 40,976 B、ZP 108 B、raw BSS 29,323 B、NES HOST_BSS 4,227 B、
TARGET_BSS 527 B、全RODATA不変。増分はhost compiler +181 B、target guard +10 B。
[compile](evidence/compile.csv)は同一10,658 Bのsrc、同じstdoutで+9,207 cycles、ホスト実時間ではない。
通常helperローカルの一時物理stackはcaller JSR込み最大3→2 B。candidate frontendの既存operand/valueガードは残し、
新しいinteger判定とemitter入口はtail-JMP、emitterのowner/reserve/raw write呼出は直列。
全ゲームSPは観測値で全位相上界ではない。NTSC目安29,780 cyclesに対し、ピーク本体だけで20,521超過。

## 検証・再現

- [正式sim65](evidence/sim.txt)は各14ケース22更新＋合成の死亡優先。
  [正式NES](evidence/nes.txt)は各18条件（36 ROM、補助計時observerの再実行を除く）。
  独立25 Cell、stack、RESET/NMI/RTI、実pad strobe＋8 reads、完了→clear→新通知後の公開を検証。
  [同一入力](evidence/inputs-rom.csv)とAの全18 ROM SHAを#1009両方版の保存値と比較した。
- [実生成と独立期待値](evidence/runtime-probe.csv)：A/Z、signed decimal両端、raw16 hex、名前付き定数、
  depth 0/15、52個の物理byteを独立読出し、全prefixと全セル番兵を比較。
  [既存fallback](evidence/fallback-templates.csv)はoperator/comma/括弧/`~`/`$`入力/文字/named複合の生成命令まで照合し、
  [入口の動作](evidence/fallback.txt)は空白・EOF・コメント・block・byteの既存挙動も対照。
- [満杯前の全状態](evidence/overflow-probe.csv)は `RT_TEST_PROBE` を有効にした別linkで、
  depth 16・全16 prefix Cells・全26 Cell・status 2を比較。計測ROMにhookを含めない。
- [診断詳細](evidence/diagnostic-probe.csv)は既存#649 probeで同じA/B exitとstdoutなしを確認。
  たとえば空き0でdecimal・hex範囲内のatom途中transportは65、解決済み名前付き整数のcached transportは
  旧push容量の33、`A=1+?`も旧first fatalの33。probe 65/66/67はfrontend、33はbackend capacity。
  [容量](evidence/tail-probe.csv)の孤立ownerは6/7/11/12/13 B、候補のownerなしも確認し、
  未完成公開なし・番兵・完成時RTS、正式診断132を照合。破棄後private rollbackは要求しない。

固定commitの履歴を含むcheckoutで、[既存の固定ツール環境](../stack-transfer-1006/README.md)（Linux x64、
Python 3.12.16、Rust/Cargo 1.100.1、cc65 upstream V2.19/5552824、Mesen Agent v0.1.0）を用意し実行：

```sh
export CC65_HOME=/path/to/cc65 PATH="/path/to/cc65/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/agent.tar.gz
export PYTHONDONTWRITEBYTECODE=1
d=$(mktemp -d)
python3 experiments/const-assignment-1006/run_const.py "$d"
diff -ru experiments/const-assignment-1006/evidence "$d/evidence"
```

[digest](evidence/artifacts.txt)のMesen archiveは
`bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2`。
出力先の子ディレクトリに実際のROM、map、ラベル、probe、ログを保存する。
実機/Windows/全割込み位相/全入力、描画・音声込み60 Hz、正式採用は未確認。
