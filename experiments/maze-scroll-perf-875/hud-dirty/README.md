# #1252 横長迷路：表示する値が変わった更新だけHUDを整形する

[実験Task #1252](https://github.com/kkismd/vtlxx/issues/1252)。基準は実験枝 `experiment/maze-scroll-perf-875` の `45250543ad2421966e87a2f38568e899aae36f1e`（#1244）。既存のOAM準備分割を両版に保持し、HUDの呼び出し方だけを変えた。正式採用や全入力での60 Hz保証ではない。[全公開の候補実測](evidence/updates.csv)・[生成物、資源、検証の内訳](evidence/report.json)・[変更前の全公開](../oam-split/evidence/updates.csv)。

## 正式ROMの結果

通常更新のnetは `wall − fresh待ち`。scene・probe・有限往復・強制遅延を性能の分母に加えない。実フレーム数は連続する公開時のPPUカウンタ差で判定し、netが29,780 cyclesを超えた行数とは別に集計した。

| 経路 | 平均net 旧→新 | 中央値 | p90 | 最大 | 29,780超 | 1/2/3フレーム実数 | 60Hz換算 更新/s |
|---|---:|---:|---:|---:|---:|---|---:|
| 自然勝利539更新 | 20,345.95→18,436.34 | 19,427→17,720 | 24,968→22,793 | 33,863→32,282 | 3→2 | 536/3/0→537/2/0 | 59.67→59.78 |
| 自然敗北233更新 | 16,683.45→15,090.76 | 14,854→13,274 | 21,192→19,611 | 27,506→25,926 | 0→0 | 233/0/0→233/0/0 | 60.00→60.00 |
| 限定tick2（1更新） | 39,303→37,722 | 同左 | 同左 | 同左 | 1→1 | 0/1/0→0/1/0 | 30.00→30.00（単一間隔） |

勝利の平均短縮1,909.61 cyclesに対し、事前の静的予測は1,909.37。tick161は予測28,504に対し28,406（NMI 1回分98 cyclesの差）、177・193は予測と同じ32,197・32,282で、依然2フレームを要する。限定tick2も予測どおり37,722。候補の勝利/敗北/限定の最小VBlank余裕は498/1,043/507 cycles、変更前は501/1,043/499。描画のVBlank余裕と通常更新の60Hz達成は別の条件である。

通常勝利の539回中536回でHUD整形・28 Bの書込みが不要になった。不変時には判定自体に17 cyclesが掛かる。変化時の静的見積りはHUDの従来の呼出（JSR 6 cycles＋本体）に15〜16 cycles追加で、通常ROMの実測は+15（tick195は1,890＋6＋15＝1,911 cycles）。比較用の19区間に判定を二重加算せず、`updates.csv` の `gate` は実行中のNMIを除いた判定入口から合流まで（呼ぶ場合はJSRと本体を含む）、`hud` は従来どおり本体のみを示す。発火しない行でHUD区間を丸ごと引いた数字を全体の短縮値にはしない。

## どこで再構築するか

- 普通の `tick` は `stage=()` の後に `EL=@L(.EVENT)&52 %=EL [ hudprep=() ]`。その後に `publish=()`（衝突検査用の `delay=()` もこの判定の後）。ゲームが毎tickでイベントをゼロにする。`impact` が敵を消して100点加算するとbit 4、`resolve` が敗北・勝利に変えると16・32が立つ。発射1/2と味方消滅8だけでは点数・生存敵数・phaseのどれも変わらない。複合イベントでも整形は一度。ELはHUDの下一桁に用いる一時値で、公開・commit・driverはこれを読まず、次のsampleがコントローラ入力で上書きする。RAMに前回値・dirtyフラグを新設しない。
- 共通stageにはcamera・必要時の列準備・oamprep（枠0..12）を残す。sceneのresidentは全64枠を隠すので、初期化・再開始ごとにoamprep→**無条件のhudprep**→first。有限probeでも、EVENTを作らず直接状態を注入するのでstage直後に無条件で整形する。DMAは毎回256 Bのまま。HUDの新しい項目や任意の外部書込みにもこのmaskが使えるとは限らない。
- 既存composerを編集せず、各モードで置換が一意・逆変換後に元sourceの全byteが一致することを検査した。位置同定専用の生成物は実行せず、マーカー除去・内部番地逆補正後の全byteを確認。変更前後の5製品（play、metadata、peak、fixture、collision）も別に比較し、stageからのJSR削除、通常tickの17 B（JSR込み）、有限probeのJSR以外の既存命令は引き続き同じ意味の番地を指すことを確認。ヘッダ、静的列、runtime、vector、CHRも検査した。通常arenaの純増は14 B。

## 観測のしかた

正式CLIで実際に生成したROMに、ホストから読取り専用の観測器とコントローラ入力を与えた。各公開前・fresh時のCPU shadowと、DMA後のPPUの全256 Bを、ゲームの独立期待値から組み立てたOAMと照合する。初期化・probe以外では、直前公開と現在の**点数・生存敵3体の数・phase**の組そのものを比較し、HUD呼出数と `$0234..$024F` の書込み回数ならびにEVENTのmaskと突き合わせる。無更新0回/0 B、更新1回/28 B。sceneのresidentから同じ領域への28書込みはHUDと別勘定。影が変化してもfresh前は表示を保持し、DMA256 B・交換・スクロール・commit、NMI復帰・APUの書込み順を従来のG3 oracleで確認する。全フレームの全画素や音の録音比較ではない。

- 自然勝利540、敗北234、限定3公開の**旧新各777公開**。#1244の保存した基準をこの実験でも再生成し、位置・frame・wall・19区間・残余・対象OAM呼出と費用・net・intervalの全行を照合。変化のある勝利tick195/270/539、敗北tick212/233だけ1回整形した。勝利tick539は命中と勝利が同時。限定tick2・発射だけの更新・イベント消去後の不変tickはいずれも0回。
- 有限往復は各1,030公開（2回のscene再構築を含む）。衝突は各3公開で、probeにEVENTなしで設定した12345点を表示、次の複合イベント29で12445点・敵2・敗北を一度に反映。遅延中は旧画面を実際に表示した。追加の有限経路ではプレイヤーから離れた通路(148,84)で味方と敵を接触させ、味方のみ死亡したEVENT=8、次いで0。味方のspriteは消えるがHUDは変化せず、双方の通常tickとも候補0回/0 B。#1207の4入力経路でも発射契機、owner、OAMを含む論理traceの全行を照合した。
- 負対照：sceneだけから無条件hudprepを取り除いたROMは、初回の公開前に `HUD calls init1: got 0 expected 1` で不合格。偶然同じ画素が続くケースだけに頼らず、書込み省略と再構築の双方を区別する。自然遅延を必須にする旧回数条件のみ#1244と同様に観測値化し、遅延時の保持条件・有限経路での強制遅延は維持。

## 容量とコンパイル

通常source 18,412→18,438 B、生成arena 8,431→8,445 / 24,576 B、手続き56/64、NES ROMは両方40,976 B。コンパイル5,847,644→5,859,749 cycles（+12,105）、コンパイラの最小Sは両版とも `$D5`。それぞれ実測と同じ明示上限ではROM未公開、+1では上限なしと同一ROMになる。追加RAM・コンパイラ常駐とも0 B。raw/sim6502実体、NESのHOST_CODE 9,670 B、TARGET_CODE 1,536 B、全BSS/ZP・arena容量は不変。通常候補source SHA-256 `76391b70c9c03642d497f06ec94fcfb65ad9179890ebc9bea6f4b551c8d3ea8b`、ROM `a128f5913827af5b01d3218a1dd126713a0acba1ee530f9f80b6d3af15cfc103`。工具条件と各モードのdigestは機械可読証跡を参照。

## 再現

Linux x86-64、Rust/Cargo 1.101.0、Python 3.12.16、cc65 Git `555282497c3ecf8b313d87d5973093af19c35bd5`、Mesen Agent v0.1.0 実行ファイル SHA-256 `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`。cc65のbinをPATHに置き、`MESEN_AGENT` を実バイナリの絶対パスに設定してリポジトリ直下から実行する。

~~~sh
cargo build --workspace --locked
P="$PWD/experiments/maze-scroll-perf-875/hud-dirty"
D=$(mktemp -d)
export MESEN_OBSERVER_BINARY="$MESEN_AGENT" MESEN_AGENT="$P/../word-immediate/mesen_observer.py"
timeout 1800 python3 -B "$P/verify_hud.py" "$D/run" target/debug/vtlxx6502
diff -ru "$P/evidence" "$D/run/evidence"
~~~

別途、`cargo fmt --all -- --check`、workspace locked build、全target Clippy（警告エラー）、通常workspaceテスト424件（子の再実行を含む表示425件）を確認。CI必須の追加native 7群は29/55/15/22/85/18/6＝230件、ignored指定・直列で全件成功。

ホストには各ROMのframe上限、Luaの20秒watchdog、個々の実行に最大600秒と完走マーカーがある。全実験は `HUD_DIRTY_AB_COMPLETE` で完了。コンパイラやゲームは変更していない。実機、Windows native、全入力・全割込み位相、音の録音・試聴は未検証。生ROM・生traceはコミットしない。
