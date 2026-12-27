# P3: 3種類の直接生成を入れた同一ゲームの再計測（#1202）

**高負荷対策の次の単独PoCは、通常の全幅 `D=L±十進整数` のうち、純粋で文末が確定したものだけの直接生成を推す。** 自然勝利の最大行で29回・7,569 cyclesが残り、6502の局所列なら522 cyclesの見積。対して、以前は有力だった敵判定のY先行は、同じ状態で正味わずか96 cyclesの見積になった。平均を改善したい場合には、compilerを変えずにHUDの再整形を減らす別案がある。どちらも未実装・未採用で、下記の結果だけでは60 Hzにならない。

対象は [#875](https://github.com/kkismd/vtlxx/issues/875) の実験枝 `81d412cbdfa4699bb64d73ec37f1bebb3a276070`（#1190/#1196/#1200統合後）。旧P0の測定は[こちら](../profile/README.md)。通常G3 source・CHR・ゲーム内容は同一。以下はこの1組の入力と初期状態での結果であり、main・G3固定・M07/F1/F2の契約を変えない。

## 何が1フレームに収まらないか

正式CLIで生成し、先行実験と同じMesen Agent/既存の独立oracleで全777公開を再実行した。勝利539更新・敗北233更新、限定は初期設定から2更新のうち1回が注入probe、1回が実ゲームtick。各経路1回のinitと限定probeは下表の分母に含まない。net＝公開処理のwall−fresh待ち時間。割込み・DMA・描画等は含み、gameだけの費用ではない。

|経路|実ゲームtick|net平均|中央値|p90|最大|29,780超|公開間隔 1/2/3 frame|
|---|---:|---:|---:|---:|---:|---:|---|
|自然勝利|539|31,425.11|29,328|39,833|53,669|267|272 / 267 / 0|
|自然敗北|233|22,492.17|19,846|28,333|40,673|14|219 / 14 / 0|
|限定同時（注入後）|1|62,992|62,992|62,992|62,992|1|0 / 0 / 1|

昇順0始まりの `floor((n−1)×p)` を採る。勝利の列交換あり16回はすべて2 frame、net平均37,209.69。なし523回でも251回は2 frameで、**自然最大は列交換なし**。勝利平均で1,645、最大で23,889、限定最大で33,212 cyclesの差が目安。敗北平均は既に下回るが最大は10,893超える。位相・割込み回数、DMA stall、公開タイミングは再配置で動くので、この差を削れば必ず間に合うとはしない。勝利の実頻度は約40.12更新/秒。最小VBlank残は勝利498・敗北1,039・限定505。残り描画時間とゲーム更新余力は別である。

[全777公開の19区間](evidence/publications.csv)と[間隔×列交換別統計](evidence/routes.json)。#1200の状態・イベント・資源、全代表行、最大game、最小VBlank、間隔分布が一致。現在の自然最大は既存の勝利193なので追加の勝利traceは不要。敗北だけ最大193を追加観測し、再実行の全234行が最初の台帳と一致した。

## 同じ仕事を最新の生成PCへ戻す

通常ROM SHA256 `619f38290490660301ae8d6003a41de135019501e8f7a101e62c5c7ce76150e1`、source `667865762e7a5068a391ddb5535a59a2db549dd50cd1f69b16fb971c3473ba6b`、CHR `7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5`。全4製品のsource/ROM/CHR/label/mapは[#1200証跡](../word-arithmetic/evidence/candidate.json)と照合（mapだけImports内のcheckout絶対prefixを正規化）。通常・metadata・限定のゲーム部分が同一。map-only版は**実行せず**、markerを除き内部JSR/JMPの絶対番地を戻した全生成バイト（配列を含む）が通常版と一致してから対応を使う。

次の6行はP0とpad・敵/弾を含む更新前後の状態・camera・世界列・呼出回数を突合。[旧/新のsourceとPCの対応](evidence/paired-sites.csv)、[最新各siteの回数/排他cy](evidence/sites.csv)、[代表opcodeの実測分布](evidence/opcodes.csv)。追加の敗北行はP0の別状態と比較しない。

|経路/tick|net|game|shots / actors / contacts|OAM / camera / prepare / HUD|
|---|---:|---:|---|---|
|勝利193|53,669|37,176|16,200 / 14,885 / 2,459|10,796 / 2,223 / 0 / 1,592|
|勝利229|30,529|16,684|9,690 / 2,197 / 1,751|7,608 / 2,223 / 0 / 2,133|
|勝利360|35,173|14,716|9,378 / 1,288 / 1,074|6,994 / 2,213 / 6,135 / 2,674|
|勝利32（発射）|24,637|12,633|3,961 / 2,613 / 2,427|6,380 / 2,231 / 0 / 1,592|
|勝利195（命中）|38,242|22,501|14,494 / 2,624 / 1,751|9,502 / 2,223 / 0 / 2,133|
|限定2|62,992|39,786|19,296 / 14,412 / 2,428|10,728 / 2,213 / 6,135 / 1,592|
|敗北193|40,673|26,813|6,797 / 14,626 / 2,458|8,156 / 2,231 / 0 / 1,592|

勝利193の**包含**費用（旧P0→新）。shots 53,956→16,200、内部のadvance 53,604→15,848、さらに内側のhit 40,484→6,304。actor 20,575→14,658、step 13,708→11,657、choose 12,159→10,108、nearest 4,122→1,432。contacts 8,274→2,459、overlap 6,697→1,305。oamprep 14,174→10,796、camera 2,999→2,223、hudprep 1,592→1,592。親子を足さない。例えばchooseの現在の**排他**は7,626。列交換の勝利360ではprepareの6,135は残った。各手続きの両値・辺回数、前後状態は[details](evidence/details.json)。

* P0の5分類を維持したうえで、IFはsourceの比較/両operand・条件反転・block偽宛先を含む17 B全体、storageはselectorと両plane/Cellの12 B、算術は3 Cell・符号・carryを含む13 B全体を照合。全静的siteは15 / (read 7＋write 3) / sub 5（add 0）。各opcodeは1分類だけ。混合文はindex/read prefixと残りALUを分離。値stackの本物のpush/pop、JSR/RTS、byte代入/IF、定数/copy・静的byte read・shiftは新しい直接16bit文ではない。
* 勝利193の**全tick**は直接IF 121回・2,208 cy（先行版2,202。overlapの `%=R<8` のBVCが新配置 $B3FD→$B401 でページを跨ぎ、6回分＋6）。即値はCellより低/高の読出しで各1 cy安く、N xor V補正と真/偽経路にも差がある。全幅read 75×17、write 20×19、sub 39×20は保存実測一致。うち**game内**は5分類順 storage 2,681 / compare 7,138 / arithmetic 9,135 / stack-call 3,388 / other 14,834、合計37,176。OAMは別に1,405 / 3,826 / 2,899 / 162 / 2,504＝10,796。同じ名前の共有helperや包含値を上積みしない。
* PC間隔からNMI受理7を中断元から除外し本体・RTIと合算した98/回、DMA手続き内stall 513/514、wait・driverを分離。各行で手続き排他和＋NMI＝wall、各19区間と一致、**未帰属0**。opcode表のruntime JSRは内部/RTS込み、user手続きへのJSRは呼出命令だけ。独立期待はhitの `P=@(WL)` の全spanがstorage=17×実行回数。先頭LDYだけotherへ移す同総和の負対照を同じ判定に通し、全7行とも拒否（単なる総和検査では通る）。

## 次候補の比較：現ROMの実費と未実装列の見積を分ける

[候補表](evidence/candidates.csv)のmeasured列のみ実測、low/highは現配置相当の成功経路の静的範囲。以下の数字は同じtickの代替案で、無条件には加算できない。

1. **純粋な全幅Cellと定数の加減（#1012）。** 勝利193で29回、7,569→522、限定36回9,396→648。左Cellを読み `CLC/SEC; LDA L.lo; ADC/SBC #lo; STA D.lo; LDA L.hi; ADC/SBC #hi; STA D.hi` の13 B/18 cy、carry/borrow・wrap16・自己代入を保存。幅・文末・純粋な整数が確定した時だけ、追続演算/comma/入力/selector等は旧経路。旧#1021の旧負荷における定数減算ピーク0や#1057保留を取り消す決定ではない。**最初はこの1種類の通常文のみ**を別TaskでA/Bし、RAM/常駐増、構文エラー/transport・深さ0/15/16・本物のoverflowを検証する。追加の自己専用経路は初回に入れない。
   * 自己+1（10回）は上記の内数。 `INC lo; BNE end; INC hi` はlow非wrap約8・wrap12 cy（配置込み8..13の保守値）。自己−1（2回）は `LDA lo; BNE keep; DEC hi; keep: DEC lo`、borrow有無で11..16。即値一般の18と比べた追加分だけが新たな節約。bit演算は活性siteの多くが既にbyte直接列で、今回の7行に純粋な全幅 `D=L [&|^] operand` は見つからず、新規節約0と仮定せず対象なし。
   * **#955単独**は現ROMの `rt_add/rt_sub` を実呼出先から拾う。193で22＋25回、各121 cy（JSR/RTS込みを今回再計測）。既存stack2値のみに `LDX depth; CPX #2; BCS ok; JMP underflow; ok: DEX; CLC/SEC; LDA lo-1,X; ADC/SBC lo,X; STA lo-1,X; LDA hi-1,X; ADC/SBC hi,X; STA hi-1,X; DEC depth; RTS`、53..54 cyの静的対照。underflow時無書込、prefixを保存。単独3,149..3,196短縮。定数文29回を先に消すと残り18回、**併用8,253..8,271**（7,047＋47回分ではない）。ABI変更不要だがRAM/常駐差はまだ測っていない。
2. **純粋IFの未対象演算（#983）。** 既に直接の `<,>=` と別。勝利193で `>` 20回5,530、`<=` 4回1,085、`==` 11回3,025。 `>,<=` は左右を逆にしたlow CMP→high SBC→BVC/EOR→BMI/BPL→既存のfalse JMP。同じ意味でも即値を左Aに載せ、元のCellをCMP/SBCする。 `==` はlow不一致でfalseへ、残る場合にhighを比較（LDA/CMP/BNE; LDA/CMP/BEQ; JMP false）で値0/1を作らない。候補表は早期棄却・ページ差の保守幅。広い比較全種を同時に追加せず、まず実在する `X>255` 等を採否別に扱う。 `<,>=` で得た削減をもう一度足さない。
3. **複合storage（#1006）。** OAMの `X=@(BL)-K` 13回×319＝4,147のうちprefix 1,405＋後続差/書戻し2,742。 `LDY BL; SEC; LDA $0300,Y; SBC KL; STA XL; LDA $0400,Y; SBC KH; STA XH`＝17 B/25 cy（正式NES整列）、13回325、3,822短縮。Yに最初のindexを固定し、両planeの同じ要素、highの借り、index/宛先/引くCellのalias、prefixと旧fallbackを守る。全幅readだけの転送とは異なる。純粋selector・純粋Cell・終端の確認前に読取りや書込を前倒ししない。#955と併用なら残34回、6,100..6,134。定数文と複合を両方先に消す対照なら残5回、計11,204..11,209。prefixや共通rt_subを重ねて引かない。
4. **Whileを区別。** 列生成の `*=IL<28` は符号なしbyteの純粋条件だが現状は一般式。勝利360で15回4,114、うちtrue 14＋false 1。 `LDA IL; CMP #28; BCC body; JMP end` でtrue 8..9/false 10、計122..136。別の `*=R>=10000/1000/100/10` は全幅signed、勝利193で4回すべてfalse、1,106→72..80。360で6回（true 2）、1,656→104..118。即値low CMP→high SBC→N xor V、真fall-through/偽絶対patchを使う。owner-localで確定するfalse先・既存のloop先頭へのbackedge（360のbyte loop $B9F9→$B999 が14回）を別計上し、新たなstack消費やIFと同じ単発分岐にはしない。signed WhileとHUD省略効果は同じ仕事を含む。
5. **source側2案。** [全hit訪問](evidence/visits.csv)の実X/Y・enemy、実際に踏んだX列とY列を保存。Y-rejectで消すXは最新PCの実費。新たなYは現在の `WL=LL+.ACTOR_Y; QL=@L(WL); RL=YL-QL; %=RL<8` のopcode・添字・絶対plane/分岐ページから10＋10＋11＋8/10と算出し、現在Yに進んだ全訪問と照合。勝利193は48訪問、消える1,688−追加1,592＝**96**、229は664−640＝24、360は0−312＝−312、限定2は2,688−1,968＝720。新配置での分岐page・NMI位相は未測定。敵順・最初の命中による即時impact・各弾の2回の1px判定、live Cellと戻り値を維持。今は優先しない。
   * **HUDは平均対策の別の小実験。** 初期/再開/画面再構築は必ず全7枠を再整形し、通常tickだけ `LDA $0318; AND #$34; BNE prep; RTS`（変更なし14、あり追加9..10）を仮定。score/残敵/phaseの変化は勝利195/270/539、敗北212/233でEVENT maskと一致。勝利536回の不変時の実費1,183,322からguardを引いた総差1,175,788..1,175,791（平均約2,181 cy/tick）、敗北375,318..375,320（平均約1,611）。勝利最大行では1,592−14＝1,578。初期化・新writer・OAM再構築の強制フラグは実装時に設計・検証する。HUD表示位置・内容を削らず、通常DMAやVBlank転送費の削減と混同しない。

**常駐費と優先順位。** 今のNES HOST_CODE 9,474 Bは旧8,440から＋1,034 B、arena 8,706/24,576、既存3件の追加RAMなし。Aの即値文は既存 `cell_atom`・`cached_end`・`direct_destination` と算術emitterの宛先/carry処理の共有候補。 `signed_if` は独自 `if_pending` とRHS leaf/終端を保留し、storageはselector読取り後のdelimiterを必要とする。共有できるのは主にatom識別/非消費終端判定であり、再帰時の保留解除・EOF/transport診断の順序・部分emit非公開を一括化してよい証拠はない。次に左右逆IF（実siteで優先）かHUD、次に複合storage・限定While、#955は直接化後に残る呼出で再判断。新候補の常駐CODE/RODATA、実RAM/stack、parser分岐増、生成arena、位相は**未測定**。汎用IR/#958・言語/ABI変更・正式採用は提案しない。

## 再現

Linux x86-64、Python 3.12.16、Rust/Cargo 1.101.0、cc65 V2.19 (Git5552824)、Mesen Agent v0.1.0実行ファイルSHA256 `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`。cc65をPATHに、MESEN_AGENTを上記バイナリの絶対pathに設定する。[toolchain](../../../crates/vtlxx/tests/fixtures/nes/README.md)。有限のビルド期限・Mesen frame/600秒期限を既存入口から使用し、raw命令ログとリンク中間物はcheckout外にのみ置く。

~~~sh
cargo build --locked -p vtlxx --bin vtlxx6502
P=experiments/maze-scroll-perf-875/reprofile
D=$(mktemp -d)
python3 -B "$P/capture_current.py" "$D/raw" target/debug/vtlxx6502
python3 -B "$P/report.py" "$D/raw" "$D/evidence"
diff -ru "$P/evidence" "$D/evidence"
~~~

新規temp 2個で全手順を再実行し、全8証跡をbyte照合。実機、Windows native、全入力/全IRQ・NMI位相、録音・試聴、置換案の新ROM速度は未確認。親 #875/#1156/#862/#1128/#1012/#1006 への判断資料であり、新たなゲーム/製品変更ではない。
