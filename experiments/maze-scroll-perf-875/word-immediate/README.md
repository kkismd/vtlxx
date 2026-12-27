# P3-A1: 通常の全幅Cellと十進定数の加減算代入（#1210）

[ADR #1209](https://github.com/kkismd/vtlxx/issues/1209) に基づく実験。基準は experiment/maze-scroll-perf-875 の `7694778630015508dfb6901342cbd3cc9f7387a5`。#1207の発射調査追加後、#1190/#1196/#1200が統合済みのROMが対象。旧C3の正式採用保留（#1021/#1057）は変更しない。main、G3固定枝、完成固定版、ゲームsource/CHR、既存証跡、Rust参照仕様、runtime helperは変更なし。

## 実装契約

通常の全幅Cell代入のうち `D=L+n` / `D=L-n`（裸A–Z、既存の十進符号付き16bit literal、正規separatorまたは真EOFで完結）だけを対象とする。宛先と左Cellが同じ場合（例 `A=A+1`）も対象。既存Cell同士経路を優先し、右の読取りは既存parse_literalで一回だけ行う。終端を確認する前に直接生成しない。複合・comma等では既読左と十進値を従来順でpush、同じoperatorを呼び、元のoperand continuationへ復帰する。固定body、IF/While、8bit、hex/名前/文字、括弧、I/O・storageの複合式を新規対象にしない。

新entryはop・左Cell ID・宛先Cell ID・active ownerを検査後、実長13 Bを一括予約。CLC/SEC; LDA zp(L.lo); ADC/SBC #n.lo; STA zp(D.lo); LDA zp(L.hi); ADC/SBC #n.hi; STA zp(D.hi)。LDA/STAはcarry/borrowを保存し、低位storeの先行で上位が損なわれる別名はない（同一または非重複word）。追加RAM、値stack/JSRなし、入口D=0と既存NMI所有を維持。word書込みの原子性は保証しない。既存Cell–Cellとemitterの局所的な処理を共用し、旧22 B予約や擬似stack guardは追加しない。

compile stack監査：valueのguardからtry_cell_arithmeticへtail jump。十進parse_literal→peekのJSR二段4 B＋既存peek内部9 B＝13 B。十進×10のPHA2はreader呼出前に解消。既存cell_atomで持つIDのPHA1＋JSR二段4＋peek内部9＝14 B。数値とoperatorは独立scratch、direct_destination→cached_end→separatorは最大6 B、emitter→owner/reserve/raw writeの各最大4 B・追加PHAなし。fallbackは逐次でありliteral→emitのscratchは別。旧compile guard K=24 / S>=25を維持。

## 正式NES計測方法

G3 source/CHR SHA256 はそれぞれ `667865762e7a5068a391ddb5535a59a2db549dd50cd1f69b16fb971c3473ba6b`、`7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5`。正常ROM SHA256 基準 `619f38290490660301ae8d6003a41de135019501e8f7a101e62c5c7ce76150e1`、候補 `98fb77d5db5c7b562c846c2b6cff305d25d3940ec0370e0d81b6703c7098579c`。別checkoutでCLIを構築し、既存の計測・独立state/render oracleを利用する。metadataとmap-onlyは位置同定専用で、実行することはない。markerを除き再配置を戻した全生成バイト（静的表を含む）が通常版と一致した上で、実ROMのPCを対応付ける。非対象3,006命令はバイト一致、363命令は対応する内部JMP/JSR絶対番地の再配置のみ。対象19 siteの各旧22 B/新13 Bは実バイトを独立テンプレート期待と比較した。

CPU PCトレースのNMI受理7 cyclesと本体/RTIを対象文費用から除外し、各文の開始回数・排他的費用を集計。対象文は旧7 JSR（内部を含む）・261 cycles→新0 JSR・18 cycles。#1202 の事前見積を実観測と照合する。自己±1は対象内数、#955・過去3最適化を重ねて引かない。gameはgame/player/actors/sight/shots/contactsの和、net=wall−wait、drawはcamera/prepare/oam/hud/dma/transfer/scroll/commitの和。wait、DMA、NMI・描画費をゲーム費用と同一視しない。平均は算術平均、中央値/p90は#1202と同じ昇順floor((n−1)×p)の観測値とする。限定のprobe1は性能母数に含めず、tick2を別集計。公開間隔には全公開間の値を保存する。

## 正式NESのA/B結果

通常ROMの同一ゲーム・入力・初期状態・全オラクルを基準/候補それぞれ777公開で検証した（自然勝利540、自然敗北234、限定3）。限定は既存注入fixtureであり、自然平均に混ぜない。通常の新規対象19 site（加算9、減算10）のみを変更し、既存Cell–Cell5 site、加減算を含むbyte代入114 site、他の非対象命令は前述の再配置以外変化しない。

|代表更新|加算/減算回|対象文費用 旧→新|対象削減|game 旧→新|net 旧→新|wall 旧→新|
|---|---:|---:|---:|---:|---:|---:|
|勝利193|19/10|7,569→522|7,047|37,176→30,123|53,669→46,616|59,534→59,532|
|勝利229|12/2|3,654→252|3,402|16,684→13,520|30,529→27,025|59,538→29,766|
|勝利360|11/2|3,393→234|3,159|14,716→12,041|35,173→32,012|60,090→60,086|
|発射32|4/3|1,827→126|1,701|12,633→10,926|24,637→22,931|29,754→29,764|
|命中195|10/3|3,393→234|3,159|22,501→19,581|38,242→35,079|59,540→59,534|
|敗北193|10/10|5,220→360|4,860|26,813→21,947|40,673→35,807|59,540→59,536|
|限定2|26/10|9,396→648|8,748|39,786→31,032|62,992→54,141|89,878→60,094|

全7行の対象頻度と排他削減は#1202事前見積に一致。game差とnet差は非対象命令のページ配置・NMI位相等も含むので、対象文の単純差とは区別する。個別site、wait、NMI回数、DMA、VBlank残は各[基準](evidence/baseline.json)・[候補](evidence/candidate.json)のselected欄を参照。

|経路|net平均 旧→新|中央値|p90|最大|29,780超件数|
|---|---:|---:|---:|---:|---:|
|自然勝利539|31,425.11→28,112.41|29,328→26,874|39,833→34,485|53,669→46,616|267→175|
|自然敗北233|22,492.17→21,300.55|19,846→19,111|28,333→27,348|40,673→35,807|14→4|
|限定tick2のみ|62,992→54,141|62,992→54,141|62,992→54,141|62,992→54,141|1→1|

|経路|公開間隔 1/2/3frame 旧→新|実効更新/s (60 Hz換算)|最大game 旧→新|最小VBlank残（初期も含む）|
|---|---:|---:|---:|---:|
|自然勝利|272/267/0→364/175/0|40.12→45.29|37,176→30,123|498→498|
|自然敗北|219/14/0→229/4/0|56.60→58.99|26,813→21,947|1,039→1,039|
|限定（probeを含む間隔分布）|1/0/1→1/1/0|自然平均外|39,786→31,032|505→509|

自然勝利のdraw平均13,446.50→13,168.78、最大22,017→21,530。自然敗北では平均11,201.48→11,178.56、最大13,046不変。限定draw22,272→22,273。drawはDMA転送を含む準備・公開の和であり、その全てがVBlank内で実行されるという意味ではない。NMI98 cycles/回、DMA stall513/514、全公開VBlank内。候補敗北のVBlank最小1,046は更新限定であり、初期公開込みでは1,039。候補最大gameは1frame予算を僅かに上回り、netでは175勝利更新、4敗北更新が超過するため60Hz達成ではない。候補の全経路で最深CPU stack $01E8、値stack最大4（基準も同じ）。[候補全777公開の区間台帳](evidence/candidate-publications.csv)とJSON統計に、初期や限定probeを含む全行を保存した。

### 発射回帰

#1207の通常ROM PC位置を直接流用せず、実バイト照合済みのsource対応から再確定。既存4経路（22/20/22/21更新、各版89公開）で$4016のH/L/strobeと8 read、保存要求の全16bit値、actors/sightでの保存、shots入口の自機/味方2値と消費後、owner別scan/発射、弾OAM、EVENTとeffect書込み、独立モデルの所有状態を検査した。左右→下tick21/19ではA edge/eventなし。新規A保持では立上がり時のみ自機発射、すでに保持した状態で下へ曲がっても新規発射しない。両版の観測全行一致。GUI入力割当は調査対象外。

## 資源

|リンク|基準|候補|
|---|---:|---:|
|raw実体|10,991 B|11,092 B|
|sim6502実体|11,521 B|11,622 B|
|NES HOST_CODE|9,474 B|9,575 B|
|通常生成arena|8,706 B|8,535 B|
|正式NESコンパイル cycles|5,855,318|5,844,511|

3リンクのcompiler CODE増分は101 B、RODATA、ZP/BSS、NES TARGET CODE/RODATA、arena容量24,576 Bは不変。正式NESコンパイルの最深Sは両版$D5。同値の明示limitで失敗（出力なし）、+1で成功、無制限で得たROMと一致。実資源上限内なので短名化等の節約はしていない。

## 再現

Linux x86-64、Rust/Cargo 1.101.0、cc65 Git `555282497c3ecf8b313d87d5973093af19c35bd5`（V2.19）、Python 3.12.16、py65 1.2.0、Mesen Agent v0.1.0 SHA256 `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`。既存toolchainをPATHに置く。MESEN_AGENTには実バイナリの絶対path。初回は並列計測時に既存Lua observerの2秒コールバックwatchdogで未完走となったため、実ROM・guest cycles・60Hzの判定条件は一切変更せず、この実験だけobserver watchdogを有限20秒とし再計測した。既存runnerのframe数、600秒外部期限、終了protocol/marker/オラクルは不変。実機、Windows native、任意入力/IRQ位相、録音・試聴は未検証。

~~~~sh
# repository root。BASE は独立checkout（新規一時領域）。
D=$(mktemp -d)
git worktree add --detach "$D/old" 7694778630015508dfb6901342cbd3cc9f7387a5
cargo build --locked --manifest-path "$D/old/Cargo.toml" --bin vtlxx6502
cargo build --locked --bin vtlxx6502
P="$PWD/experiments/maze-scroll-perf-875/word-immediate"
R=experiments/maze-scroll-perf-875/if-compare/resources.py
export MESEN_OBSERVER_BINARY="$MESEN_AGENT"
export MESEN_AGENT="$P/mesen_observer.py"
timeout 1800 python3 -B "$P/measure_immediate.py" "$D/base" "$D/old/target/debug/vtlxx6502" "$D/old" --baseline
timeout 1800 python3 -B "$P/measure_immediate.py" "$D/new" target/debug/vtlxx6502 . --compare-with "$D/base"
timeout 1800 python3 -B "$R" "$D/old" "$D/old/target/debug/vtlxx6502" "$D/base/play" "$D/base-res"
timeout 1800 python3 -B "$R" . target/debug/vtlxx6502 "$D/new/play" "$D/new-res"
python3 -B "$P/product_probe.py" "$D/old/target/debug/vtlxx6502" target/debug/vtlxx6502 "$D/base-res" "$D/new-res" "$D/new/play" "$D/probes" > "$D/probes.json"
cmp "$P/evidence/baseline.json" "$D/base/summary.json"
cmp "$P/evidence/candidate.json" "$D/new/summary.json"
cmp "$P/evidence/comparison.json" "$D/new/comparison.json"
cmp "$P/evidence/candidate-publications.csv" "$D/new/publications.csv"
cmp "$P/evidence/baseline-resources.json" "$D/base-res/resources.json"
cmp "$P/evidence/candidate-resources.json" "$D/new-res/resources.json"
cmp "$P/evidence/product-probes.json" "$D/probes.json"
~~~~
