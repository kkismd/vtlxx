# #1218: 通常の符号付き IF の `>` と `<=` を逆順の直接分岐にする

基準は実験枝 `experiment/maze-scroll-perf-875` の `b2e21ed4264119711bd1f5f60cb5edca42770aba`。#1217 の実験であり、言語拡張や正式採用ではない。自然勝利の1フレーム更新は364→437/539、最大の正味更新費用は46,616→40,427 cycles。残る102更新は2フレームを要し、60 Hz達成ではない。高速化はゲーム更新だけでなく、描画準備中の比較にも効く。

## 実装と境界

通常IFの左が全幅Cell、右が全幅Cellまたは解決済みの16bit定数（十進・hex・名前）、かつ式がそこで終わる場合だけが対象。既存reader/operator/valueで左から読み、完全なhelperアドレスと右atom、終端が確定した**後にだけ** `A>B` を `B<A`、`A<=B` を `B>=A` として生成する。途中で候補から外れた場合は元順・元helperで従来のstack経路に戻る。例えば `A>B-1` は `(A>B)-1`。左からの評価・早期binding・真EOF対transport・既知fatalの優先順位は変えない。非対象（値比較、While、byte IF、等値比較、固定body、複合条件）のための新規parser/IR/rollbackはない。

逆順即値なら `LDA #右lo; CMP 左lo; LDA #右hi; SBC 左hi`、Cellなら両LDAは右zp。共通末尾は `BVC +2; EOR #$80; BMI/BPL +3; JMP false`。CMPのcarryをhighのSBCまで保ち、N xor Vで判定する。全17 Bをowner/種別/ID/op検査後に予約し、偽分岐の絶対operandは先頭+15。旧25 Bと異なり、stackが満杯でも成立し、既存prefixは不変。一方、本物のpush overflow・pop underflowは残る。従来の直接 `<`・`>=` は同じバイトのまま。

正式raw/sim6502/NESそれぞれの実体から2演算×Cell/即値を抽出し、実リンク先helperを含めてNMOS 6502で実行した。[全24組のバイト・真偽経路とcycles](evidence/product-probes.json)。ページ跨ぎのない直接Cellは真18–19／偽20–21 cycles、即値は2 cycles短い。BVC・真分岐は取った時にページを跨げばそれぞれ+1。13値の左右全169組で厳密性の反転・overflow補正欠落・low borrowの喪失をそれぞれ異なる入力で検出。既存backend fixtureでは実生成バイトを境界に配置してBVCとBMI/BPL双方のページ跨ぎを識別。正式CLIの4演算×右5種×15²、prefix 0/15/16、A/Z・別/同一Cell・長い/入れ子/else・追続式・入力順・不正時の非実行も検証。旧版では深さ15でも2つの一時pushができず、直接比較だけがこのoverflowを除く。

CPU stack guardはK=24／S>=25を維持。[実リンク監査](audit_guard.py)はraw製品をデバッグラベル付きで再リンクして実体全体の完全一致を要求し、2ルーチンの各JSRと外向きJMP、stack操作を数える。両版とも `signed_if` はJSR12・TSX1、`cc_signed_branch` はJSR14、pushはなく各辺は同じ。S=24/25と深い入れ子でguardを検査した。

## 正式G3の同条件A/B

source SHA256 `667865762e7a5068a391ddb5535a59a2db549dd50cd1f69b16fb971c3473ba6b`、CHR `7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5` は不変。正式CLIを別checkoutでbuild。通常ROMのSHA256は基準 `98fb77d5db5c7b562c846c2b6cff305d25d3940ec0370e0d81b6703c7098579c`、候補 `9298e093d06e9da3bc8614a0109ff12cf04b743a4b262b143962938758658594`。map-only/metadataは位置同定用で実行しない。markerを除いて全バイトを復元し、通常実ROMで実行した。両版の8対象siteは各25→17 Bで、コードとfalse宛先を個別照合。対象外3,100命令はバイト一致、322命令は内部絶対番地の再配置だけ。バイト一致の命令も含む相対172・絶対646辺の着地を確認した。

全777公開（自然勝利540、自然敗北234、限定3）×両版で入力・ゲーム状態・画面・CIRAM/OAM/PPU・eventと既存の効果音レジスタ書込みを照合。基準777行は前実験の保存台帳と全列一致した。[候補の全公開台帳](evidence/candidate-publications.csv)。限定モードのinit/probeは平均に含めず、限定tick2を別集計する。#1207の右→下、左→下、新規A押下/保持、既にAを押したままの方向転換は、新しい通常ROMの実PC・実バスで再試験。両版それぞれ89公開の発射トレース全行が一致。Aなしの方向転換では自機発射なし、新規edgeでのみ発射し、保持中の旋回による再発射なし。

### 対象演算だけの排他cycles

NMI受付7 cycles・本体・RTIを除いた実PCトレース。8箇所の合計に、既存の `<,>=` や他の演算を含めない。表の回数はそれぞれ `>/<=`。個別PC・bytes・真/偽・符号補正・branchのページ跨ぎ・wait・NMI・DMA・VBlank残は[基準](evidence/baseline.json)・[候補](evidence/candidate.json)参照。代表7行の候補ではoverflow補正・ローカルbranchのページ跨ぎはともに0回だった（一般に不要という意味ではない）。

|更新|回数|> cycles 旧→新|<= cycles 旧→新|削減計|game 旧→新|net 旧→新|wall 旧→新|
|---|---:|---:|---:|---:|---:|---:|---:|
|勝利193|20/4|5,530→362|1,085→64|6,189|30,123→28,072|46,616→40,427|59,532→59,536|
|勝利229|12/0|3,308→212|0→0|3,096|13,520→13,266|27,025→23,929|29,766→29,750|
|勝利360|10/0|2,760→174|0→0|2,586|12,041→12,041|32,012→29,327|60,086→30,308|
|発射32|9/0|2,486→160|0→0|2,326|10,926→10,926|22,931→20,604|29,764→29,758|
|命中195|14/0|3,868→248|0→0|3,620|19,581→19,581|35,079→31,460|59,534→59,534|
|敗北193|16/4|4,408→284|1,085→64|5,145|21,947→19,900|35,807→30,663|59,536→59,540|
|限定2|20/4|5,510→360|1,085→64|6,171|31,032→28,981|54,141→47,969|60,094→60,104|

勝利193／限定2の対象実削減6,189／6,171は、事前の静的幅6,101..6,221／6,081..6,201内。gameはgame/player/actors/sight/shots/contactsのみ。net=wall−waitで描画等も含む。wallには次の公開待ちがあるため、その増減を対象branchの効果とはしない。勝利193ではnet改善6,189のうちゲームのみの改善は2,051 cyclesだった。

|経路|net平均 旧→新|中央値|p90|最大|29,780超|1/2フレーム旧→新|実効更新/s（60 Hz換算）|
|---|---:|---:|---:|---:|---:|---:|---:|
|自然勝利539|28,112.41→25,040.99|26,874→23,939|34,485→30,601|46,616→40,427|175→102|364/175→437/102|45.29→50.45|
|自然敗北233|21,300.55→18,881.63|19,111→17,044|27,348→24,250|35,807→30,663|4→3|229/4→230/3|58.99→59.24|
|限定2|54,141→47,969|同左|同左|同左|1→1|限定probe込み1/1→1/1|自然平均外|

game平均は勝利14,193.40→14,032.62／敗北9,402.91→9,273.33。最大は勝利30,123→28,072／敗北21,947→19,900。draw（準備からcommitまで、DMA込み）の平均は勝利13,168.78→10,271.41、敗北11,178.56→8,889.64。限定は22,273→18,152。game/wall/drawの中央値・p90・最大・閾値超件数も両版JSONのstatsにある。NMIは各98 cycles、DMA stallは513/514。最小VBlank残は勝利498→499、敗北1,039→1,041、限定509→503 cycles。値stackの最大は4、runtime CPU stack最深は自然$01E8で不変、限定は$01E8→$01EA。game単体が予算内になっても、全処理の1フレーム化は未達。

## 資源と判断材料

|製品リンク|旧|新|
|---|---:|---:|
|raw実体|11,092 B|11,134 B|
|sim6502実体|11,622 B|11,664 B|
|NES HOST_CODE／HOST_RODATA|9,575／77 B|9,603／91 B|
|NES cross実体（hostとtargetを含む）|11,276 B|11,318 B|
|通常生成arena／容量24,576 B|8,535 B|8,471 B|
|コンパイラ実行cycles|5,844,511|5,842,708|

常駐+42 B（CODE+28、RODATA+14）に対して、G3の生成コードは−64 B、自然勝利の正味更新は平均−3,071.42 cycles。3構成のZP/BSS、NES TARGET CODE/RODATA (1,536/10 B)、arena容量は不変、追加RAMなし。56手続き・3静的列・55整数名で不変。コンパイル最深S=$D5、明示limitが消費cyclesと同値なら非公開のまま停止、+1で正常ROMを生成。資源超過なし。結果はこの負荷で逆順比較を支持するが、正式採否は別判断。次に等値 `==` の需要を独立に評価し、`!=` は実需要と共有費を見て決める。HUD/While/他の融合はここでは変更しない。

## 再現

Linux x86-64、Rust/Cargo 1.101.0、cc65 Git `555282497c3ecf8b313d87d5973093af19c35bd5`、Python 3.12、py65 1.2.0、Mesen Agent v0.1.0 binary SHA256 `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`。以前の20秒有限コールバックwatchdogと600秒外部期限を使用（guest条件・完了marker・assertは変更しない）。候補stock正式NES非録音9件は標準期限で成功。実機・任意入力/割込み位相・Windows native・録音/試聴は未検証。

~~~~sh
# repository root。MESEN_AGENT は実バイナリの絶対path。
D=$(mktemp -d)
git worktree add --detach "$D/old" b2e21ed4264119711bd1f5f60cb5edca42770aba
cargo build --locked --manifest-path "$D/old/Cargo.toml" --bin vtlxx6502
cargo build --locked --bin vtlxx6502
P="$PWD/experiments/maze-scroll-perf-875/if-order"
R="$P/../if-compare/resources.py"
export MESEN_OBSERVER_BINARY="$MESEN_AGENT" MESEN_AGENT="$P/../word-immediate/mesen_observer.py"
timeout 1800 python3 -B "$P/measure_order.py" "$D/base" "$D/old/target/debug/vtlxx6502" --baseline
timeout 1800 python3 -B "$P/measure_order.py" "$D/new" target/debug/vtlxx6502 --compare-with "$D/base"
timeout 1800 python3 -B "$R" "$D/old" "$D/old/target/debug/vtlxx6502" "$D/base/play" "$D/base-res"
timeout 1800 python3 -B "$R" . target/debug/vtlxx6502 "$D/new/play" "$D/new-res"
python3 -B "$P/probe_order.py" "$D/old/target/debug/vtlxx6502" target/debug/vtlxx6502 "$D/base-res" "$D/new-res" "$D/new/play" "$D/probes" > "$D/probes.json"
python3 -B "$P/audit_guard.py" "$D/old" . "$D/base-res" "$D/new-res" "$D/guard"
cmp "$P/evidence/baseline.json" "$D/base/summary.json"
cmp "$P/evidence/candidate.json" "$D/new/summary.json"
cmp "$P/evidence/comparison.json" "$D/new/comparison.json"
cmp "$P/evidence/candidate-publications.csv" "$D/new/publications.csv"
cmp "$P/../word-immediate/evidence/candidate-resources.json" "$D/base-res/resources.json"
cmp "$P/evidence/candidate-resources.json" "$D/new-res/resources.json"
cmp "$P/evidence/product-probes.json" "$D/probes.json"
~~~~
