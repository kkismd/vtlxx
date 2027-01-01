# 横長 MAZE WARS を遊ぶ（UG05）

[UGK!のツールを準備](../../handbook/README.md)し、`crates/ugk` からビルドする。

```sh
cargo build --release --locked
cli=target/release/ugk6502
"$cli" compile examples/maze-scroll/maze.ugk --format nes --mirroring vertical \
  --chr-bin examples/maze-scroll/maze-scroll.chr -o maze-scroll.nes
```

エミュレータでROMを開くとタイトルが表示される。**Startを離してから押す**と開始。十字キーで進行方向を選び、Aの押し始めで発射する。押しっぱなしでは連射しない。味方と協力して敵を倒すとGAME CLEAR、自機が倒れるとGAME OVER。どちらも5桁のスコアを表示して止まり、Startの解放→押し直しでタイトルへ戻る。同じ操作でもう一度遊べる。プレイ中のStartでは場面を変えない。

[タイトル](../../../../docs/validation/issue-1362/title-full.png)／[スクロール中](../../../../docs/validation/issue-1362/play-full.png)／[勝利](../../../../docs/validation/issue-1362/clear-full.png)／[敗北](../../../../docs/validation/issue-1362/over-full.png)／[タイトル復帰](../../../../docs/validation/issue-1362/returned-full.png)／[再プレイ](../../../../docs/validation/issue-1362/replay-full.png)。[同じフレームの上下8pxを除いた版](../../../../docs/validation/issue-1362/)も用意した。画像はすべて #1362 時点のROMのMesenフレームバッファから採取したもの。

## 動作の分担

[正式入口](maze.ugk)は通常のUGKコード。最後のゲーム更新で得た勝敗・点数・イベントを保持し、最後のHUDを少なくとも丸1画面出してから結果を構築する。静止画面ではゲーム更新や効果音を処理し直さない。タイトルと結果ではfresh通知ごとに通常側が1Pを読み、Startの解放→押下を判定する。開始時の全8 bitを別に保管し、ゲームの初期化に渡すため、Start＋A保持だけでは弾が出ない。

[共通の描画](renderer.ugk)はプレイ中、1P入力を通常側でのみ読む。初回は画面を有効にした後の余分な待機を挟まず、各更新の直前に1回読む。NMIは準備済みのOAM・必要な地形列と上段BG HUDを公開する。未公開なら前回の世界・HUDを保持し、前回確定したカメラで表示を分割する。場面切替時は前回の公開を待った通常側がblankを要求する。次のNMIがVBlank内に描画とNMIを止め、専用のackを返す。通常側はackを確認してPPU所有を受け取り、無効化後のfresh通知を待たない。通常側が全2 KiBのnametable（属性含む）、パレット、OAMを作る間は待機APIを使わない。完了後はSTATUSで古いVBlankを捨ててから新しいVBlankを待ち、DMA・scroll・描画・NMIを復帰する。長い準備は表示を消した区間で、通常の1フレーム更新には含めない。

効果音は保存版の短いイベントフィードバック。通常側がゲーム更新直後に優先順（敗北→勝利→味方消滅→命中→自機発射→味方発射）で1組のpulse 2レジスタだけを書く。タイトルで両ch停止、プレイ準備完了後に両chを有効化、結果でpulse 1だけを止めて最後の効果の減衰を妨げない。pulse 1の周期制御は描画公開後のNMIが担当する。NMI無効の再構築中はそのカウンタも止まるため保存版の任意位相一致を主張しない。BGMや追加音源はない。

## 上段HUDの正式計測 (#1387)

[正式2入口の照合・自然入力と人工負荷の結果](../../../../docs/validation/issue-1387/README.md)。自然ゲーム672更新は1フレーム。最終VBlank必須PPU書込み（最大1,200 cycles）後も、可視領域で分割してからRTIする（自然最大4,269 cycles）。NMI全体の長さをVBlank超過と読み違えない。

## 下段スプライトHUD版C1の計測（履歴 #1377）

[比較条件・台帳・再現手順](../../../../docs/validation/issue-1377/README.md)。場面付きROMのSHA-256は `c41713d52d076989097e9faafdd2cdd4a49eddae8ef534329d33527289c9810d`。

## #1362時点の実測（以下の表は旧ROM）

Linux x64・固定Mesen Agent v0.1.0、NTSC、同じ1P入力の更新順を使用。自然勝利は427更新・300点（地形列12交換）、敗北は233更新・0点（交換なし）。両経路＋各再プレイ6更新の**すべての連続公開が1フレーム**。結果でStartを押したまま待っても次の場面へ飛ばない。初期化と通常公開を区別した。全61440画素を保存版PNGと照合したタイトル・勝利・敗北画面はRGB完全一致。

| cycles（最小 / 中央 / 最大） | 勝利 | 敗北 |
|---|---:|---:|
| ゲーム処理（JSR→対応RTS完了） | 3,010 / 6,470 / 15,119 | 2,725 / 2,742 / 10,703 |
| 通常処理（pad snapshot→ready store、効果音含む） | 6,040 / 9,563 / 18,169 | 5,755 / 5,767 / 13,728 |
| NMI先頭→最後の期限付きPPU書込み（DMA待ち込み） | 1,048 / 1,049 / 2,115 | 1,048 / 1,049 / 1,057 |
| NMI先頭→RTI完了（DMA待ち込み） | 1,181 / 1,182 / 2,248 | 1,181 / 1,182 / 1,190 |
| 最後のPPU書込みからVBlank終了までの最小余裕 | 149 | 1,207 |

再プレイ6更新のゲーム最大9,385、通常処理最大12,415 cycles。描画停止中の構築は別計測：cold resetからタイトル表示まで117,324、描画OFF→プレイ表示208,415、勝利結果59,519／敗北結果59,512、タイトル復帰59,521 cycles（新しいVBlankまでの同期待ちを含む）。最後の勝利画面のcameraは253。別の人工ROMは終局時だけ257（NT1）にし、結果・タイトル・初期状態への復帰を区別した。人工条件を自然勝利に足さない。

| 製品の資源 | 値 |
|---|---|
| NES 2.0 / NTSC NROM-256 | header 16 B + PRG 32,768 B + CHR 8,192 B = 40,976 B |
| SHA-256 | ROM `73174157ac86c94d71cbb74ef83d9c2488e49700c725cd3e34231f738f48e446` |
| 内訳 SHA-256 | header `09c8b985d0706e6e1242dd4525fa924c51e37d466fad97809461e4659f176402`、PRG `847585ebee98952599f96cbc042c8965f171a16973d427ed1dbe29e983706d73`、CHR `7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5` |
| ユーザーPRG | `$8200..$9b55`（6,486 B、読出専用データ込み） |
| ターゲットRAM／stack | 通常213 B（`$0300..$03d4`）、user ZP 0、shadow OAM 256 B。F=6、N=1、登録あり上界14+2(F+N)=28 B。自然経路で観測した最深SPは `$ef`（16 B）。 |
| コンパイラ | image 6,065 B、ZP 119 B。平坦入力23,676 B、独立NMOSで成功storeまで11,990,311 cycles、最深10 B、共有work 1,812 distinct書込み先。完成PRGはCLIと独立CPUで全バイト一致。 |

## 同じ条件で検証する

UG04と同じ[固定Mesenの入手・ハッシュ確認](../../handbook/nes.md#自動で表示を確かめる)、Python 3＋py65 1.2.0＋Pillowが必要。保存版から直接取り出した参照マップ・文字・台帳と、[独立ゲームモデル](../../tests/probe_ug05_game.py)を使用する。

```sh
out=$(mktemp -d)
git show e00b63d4ad04a750013e53315db75dbe249e1e5f:crates/vtlxx/examples/nes/maze-scroll/maze-scroll.vtl > "$out/reference.vtl"
python3 tests/probe_ug05_scenes.py "$cli" /path/to/mesen-agent "$out/reference.vtl" "$out/scenes"
ca65 -g -I asm asm/compiler.s -o "$out/compiler.o"
ld65 -C asm/product.cfg "$out/compiler.o" -o "$out/compiler.bin" -Ln "$out/compiler.lbl"
python3 tests/probe_ug05_scene_cpu.py "$out/compiler.bin" maze-scroll.nes "$out/compiler.lbl"
```

自然ROMにはテスト専用マーカーを埋めず、入力以外を書き換えない。各更新でゲーム全状態・全CIRAM・shadow/実OAM・スクロール・必要な列とDMA・APUレジスタを確認し、場面ごとの実画面と最終プレイ画面を照合する。実OAM属性の未実装bitは区別する。別のNMOS試験では実ROM中の効果音呼出しに64通りのイベントの組合せを与え、優先した1組だけが書かれることを確認する。変種ROMではStart長押し、seedの破棄、片側NTだけの初期化、OAMの消し忘れ、古いスクロール、未完成画面の表示、早すぎる発音、終局音の優先・再消費を個別に検出する。

ソフトウェアの確認であり、任意入力・任意NMI位相・実機（[#1353](https://github.com/kkismd/vtlxx/issues/1353)）・Windowsネイティブ・聴感の保証ではない。プレイヤーによる試遊と最終判定は [#1363](https://github.com/kkismd/vtlxx/issues/1363)。
