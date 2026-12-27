# P2-B1: byte添字の全幅storage直接転送 (#1196)

自然勝利の最大ゲーム更新は **60,293 → 46,647 cycles**。同更新の転送95回を15,290 → 1,655 cyclesにした。ただし最大更新はまだNTSC一フレームを超え、画面公開も3フレーム間隔が残る。[実験ADR #1195](https://github.com/kkismd/vtlxx/issues/1195) に基づく実験だけで、製品採用、他の添字の最適化、ゲームの変更はしない。

## 対象と非対象

- 通常の全幅Cell代入で、右辺全体が単一の全幅storage読出し、かつ添字が隣接H/LのCell byteのときのみ（例 A=@(AL)）。書込みは通常全幅storageの添字が同様のbyteで、右が裸の全幅Cellだけのとき（例 @=ZH,A）。文法、既存helper、Rustには変更なし。
- frontendは一つのCell atom readerを使い、巻き戻さない。通常文内で競合しない既存のbyte_addressに解決済みselectorと右Cell番号だけを保持する。readの候補は通常の初回代入だけで、再帰する前にassignmentを解除する。writeの候補は @H/L 専用処理と既存stack-rootの後。括弧・追加comma・演算・外側suffix等では既読atomだけを元の順にemitし、通常operandへ戻る。複数値の旧top2消費、残るprefix、入力順も変えない。固定・全幅・複合添字や X=@(BL)-K は対象外。
- emitterは owner、read/write種別、論理selector<52、Cell番号<26を確認し、12 Bを一括予約。Yへindexを一度だけ読み、low/high planeの順に転送する。Cell自身の上/下byteを添字にしても途中で別の添字にならない。生成runtimeのJSR・値stack・追加RAMなし。通常の実push/pop、NMIのレジスタ保存と所有分離は従来通り。任意割込み時の共有word更新の原子性は保証しない。
- 容量は実際のtemplateを予約する（#1022/#649）。0 B残で未確定候補の旧pushを仮予約しない。3072回の A=0 の後、@=WL,X で真EOFなら旧/新とも132（容量）。同じ内容で申告長を1余分にすると旧132→新129（source）。後者は第二Cellの隣接H/Lか裸Cellかを識別する読み取り自体が失敗するため。単独のtransportでは両版129、正常入力は両版成功。既に非候補の A=@(WL+32768) は空き0なら両版132。失敗後再開せず・runtime非開始。
- 既存コンパイルguard K24/S>=25を維持。全ての候補はstatementまたはvalueの既存guard内。Cell atom内のreaderピークはJSR cell_atom (2) + Cell退避 (1) + JSR peek (2) + peek内既監査9 = 14 B。通常IFでのselector flushはatomの復帰後に行い、Cell番号1 Bを保持してもreaderと重ならない。close_group→peekは4+9 B。復帰後のoperand再入は入口guardを通る。新emitter経由のowner検査、予約、出力は逐次であり、address出力のJSRは同時最大6 B（valueからemitter→address→write、raw writeに追加pushなし）。生成されたtransfer本体はhardware stackも使わない。

## 正式NESの実測

直前の #1190 統合 c745020b2af0c339c0f78944fe8e7e650043bd5c を基準に別checkoutから同一G3 source/CHRを正規CLIでビルド。各版で通常勝利539更新/540公開、敗北233/234、限定同時は注入準備＋1更新の3公開。G3の独立モデルで入力順、各Cell、人物・弾の位置とactive、得点・終了・イベント、CIRAM/OAM、PPU bus/画面画素を照合。巨大PCトレースは保存先をcheckoutの外に限定した。

|更新|read/write回|転送cycles 旧→新|ゲーム更新 旧→新|tick壁時間 旧→新|NMI回|待機cycles|DMA手続cycles|VBlank残|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|勝利193|75/20|15,290→1,655|60,293→46,647|89,316→89,320|3→3|12,432→26,083|532→531|1,055→1,048|
|勝利229|31/11|6,790→736|25,659→19,595|59,526→59,534|2→2|20,022→26,094|531→531|1,058→1,050|
|勝利360|18/10|4,564→496|21,221→17,144|60,082→60,086|2→2|18,405→22,486|531→531|509→507|
|発射32|26/7|5,312→575|18,827→14,085|59,542→29,766|2→1|28,613→3,676|531→532|1,051→1,048|
|命中195|57/19|12,274→1,330|39,769→28,815|59,538→59,540|2→2|4,028→14,984|531→531|1,050→1,048|
|限定2|75/20|15,290→1,655|58,537→44,883|89,874→89,882|3→3|8,131→21,793|531→531|509→501|

対象はread 7箇所15→12 B、write 3箇所17→12 B。非対象3,191命令は全byte一致、309命令は同じ移動先のJSR/JMP絶対番地のみ異なる。静的表も一致する。実対象費用はread 158→17、write 172→19、各実行の（helper内部も含む）JSRは5→0、4→0。193/限定2の差13,635は #1187 の当時の静的見積と一致し、#1190のIF短縮分は含めていない。ゲーム更新差とはページ配置等もあり同値とは限らない。wallは新NMI待ちを含み段階的に変わる。

|経路|公開間隔（frames:件数）旧→新|全公開の最小VBlank残|最大ゲーム更新|
|---|---|---:|---:|
|勝利|1:57 / 2:450 / 3:32 → 1:111 / 2:426 / 3:2|499→499|60,293→46,647|
|敗北|1:162 / 2:71 → 1:173 / 2:60|1,039→1,039|41,206→32,882|
|限定|1:1 / 3:1 → 同じ|509→501|58,537→44,883|

全版NMI 98 cycles、OAM DMA 513/514。最大値stack深さ4、観測最深hardware stackは勝利 $01E6、敗北/限定 $01E8 で不変。限定2を自然プレイに含めていない。

## 常駐費用と正当性

- 同条件のraw実体10,379→10,745 B、sim6502 10,909→11,275 B。NES HOST_CODE 8,862→9,228 B。全3リンクのコンパイラCODE **+366 B**、全RODATA/ZP/BSS不変。NES TARGET CODE/RODATA 1,536/10 B不変。arena 8,787→8,751 B（−36、容量24,576）。コンパイル5,855,517→5,858,504 cycles（+2,987）。通常CLIが同値の明示limitで失敗・未公開、+1で成功・無制限と同一ROM、読取り専用CPU観測で最低Sは両版とも $D5。
- 正式productの実生成bytesを再取得（rawは --seed 1、simは同一PRGを再リンクしてlabel付与、NESは正式ROM）。実NMOS命令のCPU検証でraw/simの添字0と255を区別。read 17→19 cycles（両planeで+1ずつ）、writeは常に19。NES整列は17/19。旧AL=2→$017Eを読み、新AL=$7EでYを再ロードする変異なら結果$4D7E、高planeをlowに変える変異なら$7E7E。いずれも正答と区別。
- 両製品入口の独立値期待で全52 selector、全26 Cell、添字0/1/127/128/254/255、6種類のword、非選択byte・隣接storage、alias、深さ0/15/16の全prefix。Rustは65536、6502は256のringで256/512/−1を別期待にした。実overflow/underflow、旧suffix/余剰comma/入出力、旧byte/IF/While、EOF/transport、owner/不正引数/残11,12,13 Bを検査。一般readの+1、一般writeの第三operandを捨てるfrontend変異は、それぞれ結果18→17、storage/余りprefix 0,9,2→3,0,42で検出。
- 正式製品への採否と混合式は別課題。実機、全入力・全IRQ/NMI位相、Windows native、録音/試聴は未検証。60 Hz達成とは言えない。

## 再現

Linux x86-64、Rust/Cargo 1.101.0、cc65 V2.19 Git 5552824、Mesen Agent v0.1.0（binary 95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0）、Python 3.12.16、py65 1.2.0。source 667865762e7a5068a391ddb5535a59a2db549dd50cd1f69b16fb971c3473ba6b、CHR 7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5、ROM 1b6fdbaa8443823afc3cddcdd27f0b708d5e918dacc33c27be079e963f20d9d6 → c0203b31e754a4ecc82ad5a4ccee691e6d3cd60cf3cf87dd5c4e846cda83bff8。fixture別digest、segment、siteの回数/cycles/実JSRは evidence/ に収録。mapは#1188と同じcheckout prefixだけの正規化。

~~~~sh
# repository root、cc65をPATHに置き、MESEN_AGENTを実行ファイルの絶対pathにする。
D=$(mktemp -d)
git worktree add --detach "$D/old" c745020b2af0c339c0f78944fe8e7e650043bd5c
cargo build --locked --manifest-path "$D/old/Cargo.toml" --bin vtlxx6502
cargo build --locked --bin vtlxx6502
P=experiments/maze-scroll-perf-875/storage-transfer
R=experiments/maze-scroll-perf-875/if-compare/resources.py
python3 -B "$P/measure_transfers.py" "$D/base" "$D/old/target/debug/vtlxx6502" "$D/old" --baseline
python3 -B "$P/measure_transfers.py" "$D/new" target/debug/vtlxx6502 .
python3 -B "$P/compare.py" "$D/base" "$D/new"
python3 -B "$R" "$D/old" "$D/old/target/debug/vtlxx6502" "$D/base/play" "$D/base-res"
python3 -B "$R" . target/debug/vtlxx6502 "$D/new/play" "$D/new-res"
python3 -B "$P/product_probe.py" target/debug/vtlxx6502 "$D/new-res" "$D/new/play" "$D/probes" > "$D/probes.json"
cmp "$P/evidence/product-probes.json" "$D/probes.json"
cmp "$P/evidence/baseline.json" "$D/base/summary.json"
cmp "$P/evidence/candidate.json" "$D/new/summary.json"
cmp "$P/evidence/baseline-resources.json" "$D/base-res/resources.json"
cmp "$P/evidence/candidate-resources.json" "$D/new-res/resources.json"
~~~~
