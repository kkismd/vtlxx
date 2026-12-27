# P0: 横スクロール迷路の更新費用を生成命令に戻す

[#1187](https://github.com/kkismd/vtlxx/issues/1187) / [親 #875](https://github.com/kkismd/vtlxx/issues/875)。**最初の独立PoCは、純粋な全幅Cellどうし・Cellと定数の符号付き比較を分岐に融合する案（#983の未採用部分）を推す。** 自然最大行のゲームだけで比較系34,193 cycles。game外のスプライト準備でも7,204 cyclesで、弾の走査を減らすだけでは消えない。次点は全幅storageの単純な読書き。P1のY先行は自然最大で効くが、列更新の代表行では余計な仕事になった。**ここでは計測・判断資料だけを提供する。** ゲーム、製品compiler、runtime、ABI、CI、既採否、#1156/M07完了条件は変えていない。

## 対象と結果（単位: NTSC CPU cycles）

通常ROMはG3 `265b5b052dbb539a760a485df20619bf0ebfcd5a` から正式CLIで再生成した **0a79ca19ed139fed1446994c0f3cf03f2d0422573419698f3698452beca793b5**。前3行は同じ自然勝利入力（上16更新→右、31更新ごとA）。最後はG3既存fixtureの初期注入のみ。自機・4NPC・8弾の前後座標・状態、pad、公開frame、camera、世界列、VBlank残は [状態台帳](evidence/routes.json)。通常は540公開すべて、限定は3公開すべて[保存台帳](../../maze-scroll-1156/integrated/evidence/)の全フィールドと一致。命令ごとの時刻は下の4行と、発射と命中が実際に起きる2行だけを採った。敗北233更新は保存台帳と既存モデルの再集計であり、今回のROM再走ではない。

|経路/tick (公開frame)|状態と選定意図|全wall|game|game内 全幅storage / 全幅比較 / 全幅加減 / stack・呼出 / その他|
|---|---|---:|---:|---|
|勝利193 (457)|自然最大、自機196→197、camera73、弾8枠前進・4 NPC中心|119,100|87,343|16,316 / 34,193 / 18,612 / 3,388 / 14,834|
|勝利229 (558)|列なし中央値付近、自機232→233、camera109|59,534|34,142|7,345 / 11,573 / 6,549 / 2,326 / 6,349|
|勝利360 (822)|列あり中央値付近、自機363→364、camera240、世界39|60,086|26,623|5,119 / 8,282 / 5,501 / 1,900 / 5,821|
|限定2 (20)|自機251→252、camera127→128、世界32、4 NPC中心＋8弾|119,666|80,927|16,316 / 31,465 / 15,705 / 3,388 / 14,053|

各行で上の5項目＝game。全tickも、19個の既存排他区間それぞれにPC時間を再集計し**各列まで一致、未帰属0**。その他は不明分ではなく、byte直接計算・byte storage、定数/Cellコピー、controlの接続、I/O等の実行済み命令。全6行・区間別5分類・全手続きの排他/包含・入口回数は [rows.json](evidence/rows.json)。割込受理7＋本体・RTI=98/回は中断元から引いた。DMA手続き531/532のうちstallsは513/514（当該リンクで実測）。wait・NMI・DMAをゲームの所要時間に混ぜない。CPU時刻を間引いて推定したものではない。

## 必要だった仕事と、そのために払った命令費用

**弾。** 自然193はshots 53,956（うちhit 40,484）、8回advance・地形16回・hit16回、active敵48件、X範囲内8、Yも範囲内0。限定は同じ16回・48件でもhit 30,494、X範囲内0。通常229は地形/判定各8回・active16件、360は各8回・active8件。わずかな座標差でX差分と2つ目の比較が実行されたり省略されたりする。実弾の半歩2回と、各回の地形チェック→座標書戻し→敵判定を区別した。193では同一弾の全幅X書戻しも16回（2,752 cycles）。中間の位置や敵activeを書き換えない案をこの額の「節約」とは数えない。

4代表行ではfire/impactは0回なので、その欠測を静的推測で埋めず**自然32/195のみ**補足。32はpad129でtryfire→fire 1回（包含2,331）、射手のactive確認・地形1回・即時hit1回、その後advanceでhit2回、命中なし。195はadvanceからhit15回、実命中1回・impact 427 cycles・score0→100。発射→前進、敵死亡の即時反映・最初の命中で打切り、既存弾は射手の死亡と独立という契約を変えない。hitは既にX/Y入力・G出力の手続きで、#1046の引数転送を新たな大口費用とみなさない。

**人・地形・接触。** 193と限定ではstep 4/choose 4、229は3/0、360は2/0。中心探索は4方向×4体のoption→tile 16回、途中歩行には無い。193のchoose自体9,677、nearest 4,122、actor自体2,745（子のstep/nearestを除く）。nearestはactive3件でXを全幅読出し、Yはbyte、符号付きX差と目標比較を行う。各actorで位置を読み、成功時だけ全幅X＋byte Y・方向・残りを書く。途中の縦移動等ではXが不変でも書くが、毎回「変化したか」を比較する費用を含まずに除去可能とはしない。player→move 1回・地形2回。moveへ渡す3値と返る3値、保存中の射撃edgeは実stackであり、内部の不要な一時pushとは別。contactsのoverlapは193/229/360/限定で6/4/2/6回。193はcontacts 8,247（うちoverlap 6,697）。`A=@(WL)` を6回、`%=A>=P` を6回、`%=R<8` を6回。Y差に進むのはXで近い時だけ。共有Cellの生存区間を広げたり、死亡前の値をcacheする案は採らない。

G1bの[同じ局所条件](../../maze-scroll-1156/game/results.json)は**既存の包含計測**。local_mid固定9,783→横長23,762、four_centers 13,903→40,510、eight_shots 16,549→57,504。eight_shotsのhitは双方16回で4,624→24,208、advance 8回8,454→41,312、shots 1回9,063→41,921。これらは親子であり差を合算しない。four_centersではchoose 4回2,822→11,928、横長ではoption→tileが加わりtile全体5→21回。一方midのstep 4回2,572→1,592。すべてが単調に重くなるわけではない。**局所fixtureと自然193の差をコンパイラ効果とはしない**。

**表示準備。** OAM13枠に対してactiveのみXを全幅で読みcameraを引く。193/229/360/限定でactive 13/8/7/13、左clip 0/0/0/4、右clip 3/4/3/3。2つの符号付き比較は左で落ちても両方実行（193は26比較7,204 cycles）。非activeとclipはY255等で隠し、4 byteの固定oamwrite自体は通る・13回650 cycles、JSR 13×6は呼出側。OAM全体14,174/9,676/8,806/14,078。camera 2,999/2,999/2,735/2,735。prepareは列あり2行だけ6,135、東bankを14回読み、空行を含めtilepair 15回。bank読出しそのものは `AL=.EAST(BL)+1` が14×14=196、主な費用は `*=IL<28` が15回4,114（このWhileは既採用のbyte IFではなく全幅経路）。HUDは毎回数字・敵数・状態を整形し固定7枠へ書く。取扱いは次節。

### 元の文・リンク先・費用を追う

[全訪問site](evidence/sites.csv) は **合成したplay sourceの行番号**・文・先頭PC・実生成バイト・各行の `回数/min/max/合計`。[代表の各opcode](evidence/opcodes.csv) は生成バイト・ニモニック・call先・「実cycles×実行回数」の分布。実行されなかった分岐は空。各アセンブリ命令の通常コストの表と違い、runtimeへのJSRの値は内部の実命令・JMP先・RTSを含む。ゲーム内の手続きへのJSRは6のみ、子は子に帰属。例えば:

|文・先頭PC|実際の仕事|193の回数×単価（合計）|
|---|---|---|
|hit `P=@(WL)` $AA27|LDA WL/LDX #0→rt_push→rt_load_storage（need_one、低8bit index、上下plane）→rt_store_reg（need_one）|48×158=7,584|
|hit `%=X>=P` $AA36|2組LDA/LDX＋push→rt_ge→compare_cells→need_two→0/1→commit_binary→pop_condition→BNE/JMP|48×272..281=13,208|
|hit `R=X-P` $AA4F|2組load/push→rt_sub（need_two、cell_sub、commit_binary）→store_reg|30×263=7,890|
|advance `@=WL,X` $AD04|index/値をpush→store_storage（need_two）→上下plane|16×172=2,752|
|oamprep `X=@(BL)-K` $BB91|index/readまではstorage、Kのloadから差/書戻しまでは加減|13×319=4,147|
|hit `QL=@L(WL)` $AA85|LDY zp/LDA abs,Y/STA zp、追加stackなし|8×10=80|

実stack `%=~` はpop_condition/need_one（例 shots $AD98、51 cycles）、実引数/戻り値や生成手続きのJSR/RTSはstack・呼出。文内一時pushと内部guardは**使った文**に帰属し、共通helperの時間を別に加算しない。採用済みbyte IF・全幅直接定数/copy・byte storage直接転送・静的byte read・定数shiftは新設候補ではない。複合文はindex/read prefixと最終store helperをstorage、残りを消費する演算に分類。構造的closeに付くJMP・implicit RTSもバイト範囲を持つ。混合条件を一律に「stackを無くせば全額節約」と数えない。

## P1: 同じゲーム・同じコンパイラで試すか

- **Y先行**: active敵を訪れた時点のX/Yと敵位置を読むだけで保存し、現在のX workの実費、`0<=Y-enemyY<8`、旧経路でYを読まなかった訪問を突合。合法Yでは差のbyte wrapと範囲検査は同義。順番変更により飛ばすX部は元のPCで実測。逆に新たに払うY部は `WL=LL+.ACTOR_Y; QL=@L(WL); RL=YL-QL; %=RL<8`、生成列は [opcodes.csv](evidence/opcodes.csv)。index 10＋読出10＋減算11＋分岐8/10＝39（通過）/41（棄却）、既存配置。この値は旧Y通過経路とも照合。同じ縦帯で旧Xが落とす敵には39 cycles余計。再配置page差と新NMIは未計測。

|行|active / Yで先に棄却|元のX省略分（実測）|旧Xが落とした訪問で追加するY（静的）|正味短縮見積|
|---|---:|---:|---:|---:|
|193|48 / 24|19,272|1,592|17,680|
|229|16 / 8|7,866|640|7,226|
|360|8 / 0|0|312|**−312**|
|限定2|48 / 48|27,838|1,968|25,870|

限定2の弾8個はすべて同じY180だが、判定対象の敵には同じ縦帯が**なかった**。逆向きの実例は360（8件とも縦帯内、X範囲外）。文字どおりY座標同値と、8px縦帯内は別集計。active/enemy順、最初の命中、impactの即時反映、二度の1px判定を維持した同一入力A/Bなら価値あり。Yを先に試すと元は触らないQL/RLも更新するので、callerでX/Y・K/N/D等のlive値とstack prefixを守り、Q/Rは全returnでdeadかをA/B時に確認する。4行から539更新の総短縮量は出さない。
- **HUD**: 初期化後の実ゲーム経路で `(score,残敵,phase)` が変化したのは勝利195/270/539の3回、敗北212/233の2回。536/231回は再整形不要。リセット・初期化・OAM再構築時は強制描画する。いまのgameはimpact/phase変更でEVENT $04/$10/$20を立て、検査した両経路でmask $34は表示3項の変化と一致。他のwriterを加えたら理由を再確認する。候補のCPU列は `LDA $0318; AND #$34; BNE prep; RTS`、変更なし14 cycles、変更時9前後追加。元のJSRは存続。保存CSVの変更なしHUD実費1,183,322/378,572からこのguard費を引いた比較値は1,175,791/375,320 cycles **経路全体**（勝利あたり平均2,181/tick程度）。再配置、event管理、復帰・再開を含む新ROMでの値ではない。表示位置・cropping・内容は変更しない。

## P2: 独立PoCの順序（すべて静的案、未実装）

各候補を**同じ元の6行に別々に**当てた [templates.csv](evidence/templates.csv) に対象文の動的回数、旧実費、置換列の上下見積を示す。既存guardのうち不要なのは文内で実際に使わなくなる一時stackだけ（#1022）。本物のpush/pop、prefix、早期binding、owner-local targetの完成後解決、生成失敗時の未公開と全入力成功後の実行（#649）は残す。下記の命令は6502の説明用で、製品への導入ではない。

1. **#983: 値を作らずに比較→分岐。** 最小対象は `%=X>=P` のような純粋な全幅CellとCell/既知定数の `<` / `>=` のみ。条件が完全にこの形のときだけ選ぶ。通常の比較値0/1を要求する文、`~`、comma、storage、call、MMIO等を含む式は対象外。byte IFの既採用経路に再実装しない。候補: `LDA XL; CMP PL; LDA XH; SBC PH; BVC +2; EOR #$80; BPL +3; JMP false`（`<` はBMI）。lowのCMPのcarryを維持し、highはborrow込み差のN xor Vでsigned16。±32768付近を含む全high byte対とlow borrow有無131,072通りを候補の数式で検査。RAM/temp stack/戻り値なし、trueはfall-through、falseは既存のowner内absolute patch。17 B、基礎18..21 cycles＋短いtaken branchのpage差最大2、定数右辺は2 cycles少ない。旧25 B・272..281 cycles。193でこの純粋形125回（hit78、その他47）、旧34,523に対し**31,768..32,393短縮見積**。Y先行後も非hitだけで11,956..12,191の候補が残る（新ROMでの再計測が必要）。まず単独の通常IFでowner/long block/全signed境界/満杯prefixを検証し、それからWhileのback-edge/patchも別に検証する。表はIF/Whileの該当形を含み、初段IFのみの成果ではない。署名付き比較以外の6演算すべてを一度に特化しない。
2. **#1006: 全幅storageとCellの単純転送。** 6502 256 Cell ring（index低8bit）、上下plane固定、単純純粋selectorのみ。`P=@(WL)`: `LDY WL; LDA $0300,Y; STA PL; LDA $0400,Y; STA PH`＝12 B/17 cycles（正式NES整列時）、旧15 B/158。逆 `@=WL,X`: `LDY WL; LDA XL; STA $0300,Y; LDA XH; STA $0400,Y`＝12 B/19、旧17 B/172。indexを先にYに固定するので読先とのalias可。JSR/RTS・stack guard不要、writeの低→高も維持、非整列targetのindexed readはpage差を別計算。193で単純read75回とwrite20回、各10,575/3,060短縮見積。混合式 `X=@(BL)-K` はこの見積から除外。6502のringをRustの広いstorageへ持ち込まない。
3. **#1012/#1021/#1057: 文内の全幅加減。** `R=X-P` は `SEC; LDA XL; SBC PL; STA RL; LDA XH; SBC PH; STA RH`、wrap16、13 B/20 cycles、旧22 B/263。加算はCLC/ADC。両方単純Cellの場合に限り、上位byteを後から読むため各Cell範囲のaliasも検証。`X=X+1` は `INC XL; BNE +2; INC XH`、6 B/8..12（page差込み保守上限13）、旧22 B/261。193の該当39回＋10回では9,477＋2,480..2,530。従来の「Cell−定数」だけをそのまま再開しない。
4. **#955: 分離stackの2値をその場更新。** 上の直接生成と**競合する**対照案。通常のpushとstoreを残し、実際に存在する2値の演算helperだけを変更。`JSR helper; ...` 内で `LDX depth; CPX #2; BCS ok; JMP rt_underflow; ok: DEX; CLC; LDA lo-1,X; ADC lo,X; STA lo-1,X; LDA hi-1,X; ADC hi,X; STA hi-1,X; DEC depth; RTS`（subはSEC/SBC）。旧呼出込み121に対し53..54、実underflowは書込前、上位prefix非干渉、成功時1個減。現行split planeのZP,X、成功パスのpage差を含む。193のadd/sub 86回で5,762..5,848。単純文の直接生成を先に行うとその場所にはもはやhelper自体が無い。全面ABI変更や新構文 #958は不要。

**数字を足す前に。** P1で飛ばすhitにはP2に数えた比較・load・subがすでに含まれる。P2相互のうち上表の純粋文は種類を切り分けたが、stack案と文内演算の効果は重なる。高頻度の複合文を単純文とみなした上積みや、全539更新への代表行外挿はしない。採否には再リンク後のcompiler常駐CODE/RODATA、生成arena・guard・失敗境界、値/副作用と実入力を同じ条件でA/Bすることが必要。

## 時間予算と再現

NTSC約29,780 cycles/frame。保存済み勝利539行は平均約26.5更新/s、wait控除後平均51,382.65、最大108,186。平均で約42%、最大約72.5%減が1 frameと比較する目安。限定同時は119,666−11,563=108,103（うちNMI392）。一方、描画はVBlank約2,273の枠に収まり、G3自然最小残499。描画の余裕はゲーム側のCPU余裕ではない。実行時間が変われば割込回数・位相・DMA・待ちも変わる。この実験には最適化後の計測も60Hz達成保証もない。

Linux x64 / Python 3.12.16、Rust/Cargo 1.101.0、cc65 V2.19 git 5552824（表示V2.18）、Mesen Agent v0.1.0、実行ファイルSHA-256 `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`。[固定ツール導入](../../../crates/vtlxx/tests/fixtures/nes/README.md)。[入力/ROM/CHR/正式link map・labelsのdigest](evidence/digests.json)。cross.mapのSHA-256だけはld65のImports list内に現れるcheckout絶対prefixを `<ROOT>/` に置換して算出する。source相対path、行番号、他のmap内容は保持し、他ファイルは元bytesのSHA-256。通常ROMの生成手続きはmetadataと限定ROMの同一位置・同一bytes、実行にmarkerを入れない。

```sh
cargo build --locked -p vtlxx --bin vtlxx6502
# MESEN_AGENT に上記配布物の実行ファイル絶対pathを指定、ca65/ld65はPATHへ
D=$(mktemp -d)
P=experiments/maze-scroll-perf-875/profile
python3 -B "$P/capture.py" --out "$D/raw"
python3 -B "$P/analyse.py" "$D/raw" "$D/evidence"
python3 -B "$P/candidates.py" "$D/raw" "$D/evidence"
diff -ru "$P/evidence" "$D/evidence"
```

- アドレス表はG3の未実行JSR表。文→PC割当てだけは、同じsourceに識別用storeを挿した別コンパイルで決める（**一度も実行しない**）。storeを除去し、JSR/JMPの内部絶対番地のみ元に戻した全命令バイトが通常ROMのarenaと一致しなければ停止する。実行時間・頻度・状態は元のROMのみ（限定はG3元fixtureそのもの）。正式版へのdebug hook追加なし。
- 各選定tick入口から復帰までMesenの各実行PC間の時刻差を取り、同命令を生成した文に戻す。runtime helperから別helperへのJSR/JMPは元の生成JSRに留め、codeからgame手続きへの呼出は別frame。NMI入口7 cyclesを手前の命令に誤算入せず、RTI終了で復帰。既知負対照: hit `P=@(WL)` の先頭LDAの時間だけを比較bucketへ移しても総和は変わらないが、独立の15 B storage列「158 cycles×回数、他bucket 0」が棄却する。既存G3のゲーム/RAM/OAM/PPU/イベント検査も有効。PC traceそのものは作業ディレクトリのみ。
- CLIごと180秒、各ROM最大600秒＋frame budget（journey 1600、peak 150）。測定データ量を限定し、新しいCPU環境や汎用profilerは使わない。ゲーム/製品・以前の実験には変更なし。Windows native・実機・任意入力・全割込位相は未検証。以前の録音回帰1件は今回も対象外、音声の新規生成・録音なし。
