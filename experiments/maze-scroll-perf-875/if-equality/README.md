# #1232：全幅 Cell の等値・不等値から直接分岐する実験

基準は `experiment/maze-scroll-perf-875@a3a6073875c30aab5b27042f7ded3f7052d7c7e5`、判断は実験限定 ADR #1231。通常の全幅 IF の等値判定を直接生成すると、迷路の自然勝利539更新のうち1フレームに収まる回数が **437→501**、60 Hz換算の実効更新数が **50.45→56.05/s** になった。まだ38更新は2フレームかかる。ゲームソース・Rust・runtime・mainの変更や正式採用ではない。

## 生成する条件と命令

左辺が裸の全幅 Cell、右辺が単独の全幅 Cell または解決済み16bit整数（十進、生hex、整数名）で、通常の `%=` 条件がそこで終わる場合だけ。既存の operator/value がソースを左から1回読み、比較役の helper の完全な番地、右辺、文末を確認してから生成する。不適格なら左・右・元helperの順で従来の式評価へ戻る。`%=A==B+1` は `(A==B)+1`。値比較、While、括弧、byte 条件、追続演算、入力を読む右辺、entropy、static/storage/raw読出しにはこの形を使わない。真EOFとtransport、未解決名や範囲外数値、arena満杯時にどこまで入力が確定しているかを区別する。既存 LT/GE/GT/LE の17 Bとオペランド順は維持。

どちらも15 Bを1回で予約する。順に `LDA lhs.lo; CMP rhs.lo; BNE lowMismatch; LDA lhs.hi; CMP rhs.hi; BEQ/BNE +3; JMP false`。右がCellならCMP zp、即値ならCMP #imm。低位が違えばEQは+6で末尾JMP、NEは+9でbody先頭。低位一致の場合は高位のEQ/NEで決まる。false 絶対operandは +13、真は +15。値stack/一時Cell・新規RAM・実行時JSRは不要。ownerとop・種別・IDを検査し、完成・patch・公開は既存契約。不足14 Bは失敗、15 Bは条件だけ入って最終RTS不足、16 Bで完成。旧25 Bは要求しない。

|ページ跨ぎなしの局所cycles|低位相違|低位一致・高位相違|両方一致|
|---|---:|---:|---:|
|EQ 即値／Cell|11／12|17／19|15／17|
|NE 即値／Cell|8／9|15／17|17／19|

分岐を取ってページを跨ぐと+1。上表は命令費用からの算出であり、ゲーム全体の費用ではない。[正式3製品プローブ](evidence/product-probes.json) は旧・新の raw、sim6502、NES から実生成した4条件を取得し、元リンク先helperを含めNMOS 6502で実行。候補の実バイトをページ端に配置し、low側とhigh側のtaken加算を区別した。低位不一致を見落とす、上位の代わりに再び低位を比較する、上位の真偽を反転する3種の負対照は実際に誤分岐した。X=767/511/766 対767はEQが真/偽/偽、NEが偽/真/真。0/15/16の値stack prefix全要素・入れ子・else・長いblock・本当のpush/pop失敗をテストした。実CLIで従来の一時pushが深さ15/16で失敗する対照も確認した。

[guard 実リンク監査](evidence/guard.txt)：debug symbol付き再リンクの raw 実体が製品と完全一致。signed_if のTSX・JSR/外向きJMPは基準と同じ。EQ/NEでは operator → 二文字を読む @double の PHA 2 B＋peek（呼出し込み11 B）に signed_if → operator のJSR 2 Bを加えて15 B。guard間予算24 B内。cc_signed_branchに増えた2箇所の JSR は既存leafの raw write を逐次呼び、追加JMPは同じpatch末尾へtail jumpするだけ。値のpushや再帰は増やさない。guard付近 S=24停止/25通過はLT/EQ/NEで確認。実機や任意IRQ/NMIでの上界を加えて主張しない。

## 同一の正式G3 A/B

別checkoutの正式CLIに同じsource `667865762e7a5068a391ddb5535a59a2db549dd50cd1f69b16fb971c3473ba6b`、CHR `7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5`。ROM SHA256は基準 `9298e093d06e9da3bc8614a0109ff12cf04b743a4b262b143962938758658594`、候補 `0245f20706c4818be855c74af9237f9d12d5e9ce03b18d3e5ee1096aac2f9ea3`。map-only は位置同定用で実行せず、markerを外し普通のROMの全byteと照合。全適格siteは move の X==0、advance の X==767 と X==0、sight の P==A の4つ（各25→15 B）。非対象で3,094命令が完全一致、352命令は内部絶対番地だけ再配置。相対184・絶対634の辺を着地まで照合した。全幅NEはG3に0箇所・0回・削減0。NEはEQと左/右の解決、15 B予約・全テンプレートを共用。NEを含めた常駐増を後掲し、NE単独は別ビルドでの推計をせず、追加のhelper表1ワード、認識・低位分岐先／高位opcode選択と正式プローブの実費を区別する。

全777公開（勝利540、敗北234、限定3）を両版の通常ROM/限定ROMで入力、各状態・画面・CIRAM/OAM/PPU・event・既存APU書込みまで照合。init/probeは性能平均から除く。基準は前回の公開行と全列一致。[候補全行](evidence/candidate-publications.csv)。#1207の右→下・左→下・新規A/保持・既にA保持中の旋回の4経路も両版の実ROMで照合し、各89公開の入力・発射・owner/OAMのバストレースが一致。

### 全経路の実行頻度

同じROMと入力を再走し、4つの開始位置・真/偽の行先にread-only callbackを置き、条件を実行した全回について開始時の実値と実際の着地点を照合した。割込みが条件途中なら受付・RTIを含めて除く。全公開のROW/STATE・選択tickの全PC列も元の観測と同じ。[全siteの旧実測](evidence/baseline-frequency.json)・[新実測](evidence/candidate-frequency.json)。

|経路|EQ実行数|内訳（X==767／P==A）|局所cyclesの総計 旧→新|
|---|---:|---:|---:|
|勝利|4,811|4,248／563|1,327,177→53,722|
|敗北|482|0／482|133,644→6,114|
|限定|19|16／3|5,217→212|

X==0 は2つともこの入力では未実行。勝利で X==767 の低位一致・上位相違が13回、P==A の両方一致は32回。実行されなかった条件に推定改善を掛けていない。

### ゲーム全体と演算だけの費用

個々の実PC・呼出回数・真偽・branchのページ跨ぎ・NMI/DMA/VBlankを[基準](evidence/baseline.json)・[候補](evidence/candidate.json)に保存した。表の対象列は7代表更新の命令トレースからIRQ受付/NMI/RTIを除いた等値siteだけ。gameはゲーム処理のみ、netは待機を引いた全処理、wallは待機込み。

|更新|EQ回数|対象cycles 旧→新|game 旧→新|net 旧→新|wall 旧→新|
|---|---:|---:|---:|---:|---:|
|勝利193|11|3,025→124|28,072→25,175|40,427→37,530|59,536→59,532|
|勝利229|8|2,192→88|13,266→11,165|23,929→21,827|29,750→29,760|
|列更新360|9|2,493→106|12,041→9,656|29,327→26,942|30,308→30,310|
|発射32|5|1,381→58|10,926→9,607|20,604→19,285|29,758→29,748|
|命中195|10|2,751→113|19,581→16,947|31,460→28,728|59,534→29,764|
|敗北193|2|553→29|19,900→19,380|30,663→30,143|59,540→59,548|
|限定2|19|5,217→212|28,981→23,980|47,969→42,968|60,104→60,108|

勝利193は即値8・Cell3が全て低位不一致で2,901 cycles削減、限定2は即値16・Cell3で5,005削減。#1202の事前幅2,832..2,901、4,888..5,005の上端に一致。他の最適化を加算していない。敗北193は P==A の真1回（17 cycles）と低位不一致の偽1回（12 cycles）の両方を通った。勝利360は上位だけ違うケースも通る。対象branchのページ加算は7行では0だが、専用プローブでは再現する。全体のgame/netと局所削減が少し違うのは配置・NMI/DMA/待ち等を含むため。

|経路|net平均 旧→新|中央値|p90|最大|29,780超|1/2フレーム|60Hz換算の実効更新/s|
|---|---:|---:|---:|---:|---:|---:|---:|
|勝利539|25,040.99→22,669.50|23,939→21,683|30,601→27,094|40,427→37,530|102→38|437/102→501/38|50.45→56.05|
|敗北233|18,881.63→18,338.07|17,044→16,264|24,250→23,730|30,663→30,143|3→3|230/3→230/3|59.24→59.24|
|限定2|47,969→42,968|同左|同左|同左|1→1|限定probe含め1/1→1/1|自然平均外|

game最大は勝利28,072→25,175、敗北19,900→19,380。描画平均は勝利10,271.41→10,271.32、敗北8,889.64→8,889.52、限定18,152不変。NMIは98 cycles、DMA stallは513/514、VBlank最小残は勝利499→498・敗北1,041・限定503 cycles。値stack最大4、runtime CPU stack最深は勝利$01E8不変。残38更新をすべて1フレームにするとは言えず、次のHUD変更時のみ再整形やstorage融合・Whileは残ったtickで別々に再評価すべきである。

## 常駐と生成物

|製品・資源|基準|候補|
|---|---:|---:|
|raw実体（CODE / RODATA）|11,134（11,016 / 101）B|11,205（11,083 / 105）B|
|sim6502実体（CODE / RODATA）|11,664（11,437 / 103）B|11,735（11,504 / 107）B|
|NES cross実体（HOST_CODE / HOST_RODATA）|11,318（9,603 / 91）B|11,389（9,670 / 95）B|
|生成arena／容量24,576 B|8,471 B|8,431 B|
|compile cycles（次の1 cycleで明示limit成功）|5,842,708|5,846,769|

常駐+71 Bに対しG3の出力−40 B。全ZP/BSSとNES TARGET_CODE/RODATA (1,536/10 B) は不変、追加RAMなし。56手続き・3静的列・55整数名、compile最深S=$D5不変。[候補のlinkと実上限](evidence/candidate-resources.json)。コンパイラcycle limitは測定のためだけに明示し、失敗時非公開・成功時ROM完全一致を確認。ゲーム・生成コードに旧上限へ合わせる節約を入れていない。

## 再現

Linux x86-64、Rust/Cargo 1.101.0、cc65 Git `555282497c3ecf8b313d87d5973093af19c35bd5`、Python 3.12.16、py65 1.2.0、Mesen Agent v0.1.0 binary SHA256 `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`。以下はrepository rootから。MESEN_AGENTは実バイナリ、cc65 tools・cfg/libは同じビルドのものを使用する。旧ログの推定値ではなく両リンクを作り直す。

```sh
D=$(mktemp -d)
git worktree add --detach "$D/old" a3a6073875c30aab5b27042f7ded3f7052d7c7e5
cargo build --workspace --locked --manifest-path "$D/old/Cargo.toml"
cargo build --workspace --locked
P="$PWD/experiments/maze-scroll-perf-875/if-equality"
R="$P/../if-compare/resources.py"
export MESEN_OBSERVER_BINARY="$MESEN_AGENT" MESEN_AGENT="$P/../word-immediate/mesen_observer.py"
timeout 1800 python3 -B "$P/measure_equality.py" "$D/base" "$D/old/target/debug/vtlxx6502" --baseline
timeout 1800 python3 -B "$P/measure_equality.py" "$D/new" target/debug/vtlxx6502 --compare-with "$D/base"
timeout 1800 python3 -B "$R" "$D/old" "$D/old/target/debug/vtlxx6502" "$D/base/play" "$D/base-res"
timeout 1800 python3 -B "$R" . target/debug/vtlxx6502 "$D/new/play" "$D/new-res"
python3 -B "$P/probe_equality.py" "$D/old/target/debug/vtlxx6502" target/debug/vtlxx6502 "$D/base-res" "$D/new-res" "$D/new/play" "$D/probes" > "$D/probes.json"
python3 -B "$P/audit_guard.py" "$D/old" . "$D/base-res" "$D/new-res" "$D/guard" > "$D/guard.txt"
cmp "$P/evidence/baseline.json" "$D/base/summary.json"
cmp "$P/evidence/candidate.json" "$D/new/summary.json"
cmp "$P/evidence/comparison.json" "$D/new/comparison.json"
cmp "$P/evidence/candidate-publications.csv" "$D/new/publications.csv"
cmp "$P/../if-order/evidence/candidate-resources.json" "$D/base-res/resources.json"
cmp "$P/evidence/candidate-resources.json" "$D/new-res/resources.json"
cmp "$P/evidence/product-probes.json" "$D/probes.json"
cmp "$P/evidence/guard.txt" "$D/guard.txt"
timeout 1800 python3 -B "$P/frequency.py" "$D/base" > "$D/base-frequency.json"
timeout 1800 python3 -B "$P/frequency.py" "$D/new" > "$D/new-frequency.json"
cmp "$P/evidence/baseline-frequency.json" "$D/base-frequency.json"
cmp "$P/evidence/candidate-frequency.json" "$D/new-frequency.json"
```

正式CLIの意味比較は18²入力×5種の右辺×6演算をRust期待と照合した。fmt・locked workspace build・全target Clippy（警告エラー）・通常424件（子再実行込み425表示）、sim65 frontend85/backend30/runtime22/negative3、native CLI55、正式NES非録音9件（ASM割込みfixture3を含む）成功。別途同じ正式raw CLIで旧・新の複合式、括弧、I/O・entropy、MMIO、static/storage、While、既知syntaxでのruntime非開始を比較した。実機・Windows native・任意IRQ/NMI位相・全入力での60Hz・録音/試聴は未検証。
