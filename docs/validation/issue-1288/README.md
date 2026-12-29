# 6件の直接生成を統合した正式製品の累積検証（#1288）

保存最終版の横長迷路を正式製品でコンパイルすると、保存実験と **ROM全40,976 Bが一致**する。固定画面サンプルは変更していない。初期の横長ソースと最終横長ソースでは、同じコンパイラを使っても性能が異なる。

対象は [#1288](https://github.com/kkismd/vtlxx/issues/1288)、[親Tracker #1277](https://github.com/kkismd/vtlxx/issues/1277)、[Research #1278](https://github.com/kkismd/vtlxx/issues/1278)、採用ADR [#1279](https://github.com/kkismd/vtlxx/issues/1279) / [#1280](https://github.com/kkismd/vtlxx/issues/1280) / [#1281](https://github.com/kkismd/vtlxx/issues/1281)。性能と意味の確認だけで、新規のコンパイラ最適化、G4、ゲームの移植・仕様変更は含まない。

## 初期G3（source `66786576…`）と保存最終（`97c0b876…`）を分ける

### 初期G3：同じゲームソース・異なるコンパイラ

|経路|1フレーム更新 採用前→正式|net平均 採用前→正式|net最大 採用前→正式|正式版の最小VBlank余裕|
|---|---:|---:|---:|---:|
|自然勝利|0→501 / 539|51,382.65→22,669.50|108,186→37,530|498 cycles|
|自然敗北|117→230 / 233|37,053.47→18,338.07|75,491→30,143|1,041 cycles|
|限定重負荷|0 / 1（4→2フレーム）|108,103.00→42,968.00|108,103→42,968|503 cycles|

### 保存最終：同じゲームソース・異なるコンパイラ

|経路|1フレーム更新 採用前→正式|net平均 採用前→正式|net最大 採用前→正式|正式版の最小VBlank余裕|
|---|---:|---:|---:|---:|
|自然勝利|49→539 / 539|38,798.24→16,918.14|72,004→28,608|499 cycles|
|自然敗北|162→233 / 233|31,944.09→14,675.85|57,349→24,190|1,045 cycles|
|限定重負荷|0 / 1（3→2フレーム）|79,480.00→34,617.00|79,480→34,617|505 cycles|

1フレーム率は実際のPPU公開frame差で数えた。自然勝利は539更新・540公開、敗北は233更新・234公開。限定は初期表示と準備を含む3公開のうちtick2だけで、4 NPC・8弾・カメラ127→128・列交換・HUDの同時負荷。限定は自然平均に混ぜない。netはPPU同期の壁時間からfresh待ちを引いた値で、ゲーム更新だけの値ではない。各公開で19区間の排他的な和が壁時間と一致することを確認した。DMA/NMIは実際に走った分を含む。参考予算は29,780 cycles、速度は60換算の実効更新/秒。画面のVBlank余裕とゲーム更新予算は別の指標。中央値・p90は昇順配列の `floor((n-1)*p)`。

- [routes.csv](routes.csv)：自然・限定の実測を別行にし、net／game／wall／waitの平均・中央値・p90・最大、実frame間隔の分布、予算超過tick、VBlank残を収録。
- [stages.csv](stages.csv)：プランナー用の段階推移。中間5段は各正式PRでの実測の引用で、今回は採用前・採用後を再走した。個別テンプレートの削減量を単純加算した推計ではない。
- [measurements.json](measurements.json)：3コンパイラ×3ソースの識別・資源、局所命令の実byteとCPU費用、経路のカウンタ・stack・画面・負対照。今回新しく収録する採用前×最終の[全777行](baseline-final.csv)以外の重複台帳は再掲載しない。初期の旧／新は[保存G3](https://github.com/kkismd/vtlxx/tree/ee778d7cccb27154140a8dc79bae83db88ec8b9a/experiments/maze-scroll-1156/integrated/evidence)／[全比較採用後](https://github.com/kkismd/vtlxx/blob/ee778d7cccb27154140a8dc79bae83db88ec8b9a/experiments/maze-scroll-perf-875/if-equality/evidence/candidate-publications.csv)、最終の新は[#1264台帳](https://github.com/kkismd/vtlxx/blob/ee778d7cccb27154140a8dc79bae83db88ec8b9a/experiments/maze-scroll-perf-875/hit-x-first/evidence/candidate.csv)に該当する。実測各行を比較し、CSVの単なるファイル名や見た目だけで同一とはしない。 `ledger_digests` はCSVファイル全体のSHA-256ではなく、各経路の派生列も含む28列の正規化SHA-256。列順・整列・改行・[4台帳の再計算手順](reproduce.md#画面公開台帳の正規化sha-256)を定義する。

## 何を同じにしたか

採用前はタグ `archive/nes-maze-fixed-v1` の `caad3d7d`、正式は全6件統合後のmain `5e445526`、保存実験は `ee778d7c`。3つを別checkout・別の正式CLIから同じツールでビルドした。同じ入力は実験の合成器と固定CHRを読み取って作り、すべての系列間で実バイト一致を確認。通常ROMの画面と状態を評価するのは採用前と正式。保存実験CLIは通常・限定・位置資料を新規に生成して正式の出力と全byte比較。完全に同じROM・条件を再生する3回目を独立測定として水増ししない。正式製品のROMを実験の測定値で代用していない。

|同じ入力|arena 採用前→正式（/24,576 B）|compile cycles 採用前→正式|通常ROM SHA-256 先頭16桁 採用前→正式・保存実験|
|---|---:|---:|---|
|固定版|6,955→6,892|5,450,505→5,447,251|`c78030cc5b9f0541`→`46e504a2f69c2d70`|
|初期G3|8,907→8,431|5,868,093→5,846,769|`0a79ca19ed139fed`→`0245f20706c4818b`|
|保存最終|9,049→8,562|5,999,854→5,977,245|`e4f75202ef1bc712`→`7668efbb195aafbf`|

固定版は52手続き（上限64）、整数名46＋静的列2。横長2入力の通常版はいずれも56手続き、整数名55＋静的列3（名前/列合計128枠）。ソース・CHR不変の固定版でもarenaが63 B小さくなるため、旧ROMと新ROMのdigestは違う。全ROMのCHRは `7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5`。

[provenance.json](provenance.json) は各PRの作業base・レビューhead/tree・main統合の第1親／merge tree・VTLXX subtree・CI/run・レビューリンクと対象パスを照合した結果。レビュー後の並行UGK・共通文書等の変更でrepository tree全体が異なる場合も、各PRのmergeで入ったのはレビュー済みVTLXX対象blobだけである。正式／保存実験間の `crates/vtlxx` 全体で異なるのは製品向けREADME 2件のみ。固定版tagのsource/CHRのblobは現在も同一で、タグを更新していない。

## 固定画面と横長の意味をどう確かめたか

固定版は同じ自然入力でタイトル→プレイ→敗北→タイトル→再プレイ→勝利→タイトル→再プレイの8シーン・382更新を観測。方向予約（89更新）、独立した4+4弾の所有・発射・退役（12更新）、得点と状態、OAM/PPU、APUイベント、fresh NMI/DMAを既存oracleと照合した。8シーンでのパッド取得から更新完了までの最大は21,382→19,568 cycles。VBlank余裕の最小1,463 cycles、値stack最大4、hardware stackの最深書込み $01EA は変わらなかった。速度が変わったからといって、入力後に誤った状態を早く描画しただけでは合格しない。

横長はゲーム状態・スコア・弾プール、コントローラ、画面上の座標とスクロール、CIRAM/OAM・画素、PPU書込み・DMA・fresh通知、APUイベント・書込み順を既存の独立oracleで確認した。保存最終での `hit` 5,199回は全幅Gとcall元の生存値を照合。別の12ケース（Xの上位が違う、下位の借り、端7/8、先勝ち・inactiveなど）と発射・前進直後のcall元も検査。低位だけで判定するとbank例で7の代わりに2、逆順ならinactive-first例で3の代わりに4になり、両方とも負対照が失敗した。#1207は全9経路435更新・444公開の発射要求・実入力・OAM等の論理traceが採用前と正式で同じ既存台帳に一致した。エミュレータのキー割当すべてを検査したわけではない。

## 資源と適用範囲

|製品実link|実体B 採用前→正式|CODE / RODATA 増分|
|---|---:|---:|
|6502 raw（entropy未seed）|9,957→11,205|+1,230 / +18|
|sim6502|10,487→11,735|+1,230 / +18|
|NES cross|10,141→11,389|host +1,230 / +18|

常駐は各 **+1,248 B**。これはコンパイラの費用で、ゲームのROMファイル長や使用RAMの増加ではない。NES TARGETのCODE/RODATA=1,536/10 Bはpackager前のリンク実体も完全一致。NESのZP 108 B、target BSS 527 B、host BSS 4,227 B、実arenaの容量24,576 Bは不変。sim6502のZPはランタイム込み134 B（NESと別）。実際の全9コンパイルで最小Sは `$D5`。3版・3入力ともNESの既定無上限で正常公開、明示上限=実測値ではrc2＋新規ROMなし、+1で無上限時と全byte一致。通常非対話の既定4Mとは別契約（#1168/#1169）。runtimeの値stackとCPU stack、割込みの回数は[経路別記録](measurements.json)を参照。

正式raw/sim6502/NESの実命令列を取り出してpy65でも実行した。代表費用はNES製品例で、外側のJSR・RTSは含めない。

|適用する通常文|実生成長|代表費用 (cycles) と反証点|
|---|---:|---|
|全幅IF `<, >=`|17 B|Cell比較で真18–19・偽20–21。低位のborrowを高位へ伝え、signed overflowを補正。|
|selector添字の全幅storage読／書|12 Bずつ|NESの整列planeで旧158／172→新17／19（旧15／17 B）。raw・simはindexed readの実際のページ跨ぎで+2。添字と宛先が重なる例も確認。|
|全幅Cell同士 `+, -`|13 B|20。旧helper列263。宛先alias、carry・borrow喪失を識別。|
|全幅Cell±十進定数|13 B|18。旧helper列261。符号・桁あふれは16bitのまま。|
|全幅IF `>, <=`|17 B|逆向きのCell比較で真18–19・偽20–21。即値とCell、高低の借りは別ケース。|
|全幅IF `==, !=`|15 B|即値EQの低位相違/高位だけ相違/一致11/17/15、NE 8/15/17（非跨ぎ）。CellはCMP zp分が増える。ページ跨ぎも別配置で確認。初期G3はNEの需要0で、高速化量には算入しない。|

ADR #1022は実際に使う資源の契約。直接生成のための余分なstack処理は要求しないが、本物のpush/popはfull/emptyで失敗する。深さ0/15/16の全prefix、alias、直後の通常文、複合式・While・値比較・byte経路、readerの元順・真EOF／途絶・失敗診断、一括予約・owner・長いbranchの着地点/RTS、CPU stack guard K=24を正式CLI・frontend/backend試験で検査した。#649/#219/#221の全入力compile完了前にruntimeや部分ROMを公開しない契約も維持する。エラー確定済みのprivate状態のロールバックや任意割込み位相での原子性を追加要件としていない。

## 検証範囲

- 正式checkoutでfmt、locked workspace build、全targetのClippy（警告エラー）成功。通常テスト424件成功（子プロセス再実行込みの表示425）。
- Linuxの追加検査は録音テストを除く289件を確認した。[suite名・件数と再試行記録](tests.json)。native CLI 55、sim65 frontend 85／backend 30、runtime 22等を含む。0件やskip、初回失敗を成功には数えていない。
- 正式NESの非録音9件は**標準条件で8成功、1件はホスト20秒期限で停止**。既存assembly fixture全体をホスト期限150秒で再走して正負例すべて完了。最初に止まったruntime0のROM・Lua SHA-256は両回完全一致（ゲスト9フレーム・期待値も同一）。Mazeの通常ROM生成・独立4+4弾・方向予約・8シーン、正式生成例など他8件は標準条件で成功。
- 別枠の累積計測では、ホスト負荷でLua watchdogが先に切れた経路を2→25秒、固定版8シーンの個別再確認を外側240秒で再走した。ゲストのフレーム数・ROM・全assertは同じ。正式固定版の8シーンは上の標準fixtureでも成功している。

[再現手順](reproduce.md)。これはLinux x86-64の実ROM・指定した自然入力と限定入力、固定Mesen Agentの実測である。実機、Windows native、すべての入力・割込み位相、録音試聴を保証しない。保存最終の自然経路で予算を達成しても、全入力で60 Hzという結論や、横長サンプルの正式採用判断にはならない。
