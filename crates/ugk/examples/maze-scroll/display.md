# プレイ画面を動かす（#1361）

`crates/ugk` で[環境を準備](../../handbook/README.md)してから：

```sh
cargo build --release --locked
cli=target/release/ugk6502
"$cli" compile examples/maze-scroll/play.ugk --format nes --mirroring vertical \
  --chr-bin examples/maze-scroll/maze-scroll.chr -o maze-scroll.nes
```

エミュレータで `maze-scroll.nes` を開く。十字キーで移動、Aボタンの押し始めで発射。進行方向と壁の関係・NPC・味方弾・得点は[ゲーム更新](game.md)と同じ。下の7文字は5桁得点・残敵数・状態を示す。勝敗が決まると最後のプレイ画面を表示し続ける。ここにはタイトル・結果専用画面、Startによる再プレイ、音声処理はない。

## 生成する画面

[共通描画モジュール](renderer.ugk)は `game.ugk` をそのままimportする。地形はUGKソースに直接記載、8192 Bの[CHR](maze-scroll.chr)は[保存版](https://github.com/kkismd/vtlxx/tree/e00b63d4ad04a750013e53315db75dbe249e1e5f/crates/vtlxx/examples/nes/maze-scroll)と同一。ROMはNROM-256・NES 2.0、vertical mirroring（左右に別々のnametable）。壁=タイル1、床=2を2×2で描く。32ワールド列を2面に常駐させ、物理列はワールド列 mod 32。左端の常駐列は `clamp((camera_x >> 4) - 7, 0, 14)`。左端が1進む／戻る時だけ、入ってきた16 px分を2本×30 byteの縦列として書く。最下2タイル行と属性は0。

- **起動（描画停止中）。** `init_display` がゲームの初期配置、32 palette byte、全2 KiBのnametable、初期地形と256 Bのshadow OAM、DMA・scrollを準備する。VBlankを待って描画とNMIを有効化。初期化中はNMIはPPUを書かない。
- **通常処理。** [入口](play.ugk)は最初のfresh通知の後、通常側で1P全8 bitを読み、`restart_game`に渡す。初回は同じ値を使い、次回以降は前のready消費後に1回だけパッドを読む。各回1回だけ `game_tick`。NMIが前のpayloadを消費してから `stage_scroll`・`stage_objects` を実行。得点・勝敗のイベントで `stage_hud` も実行し、最後にのみ `ready = 1;`。待機から戻っても `ready` を条件として再確認する。次のシーンからも初期化と通常公開は混同しない。
- **NMI。** 1Pのstrobe→8回読みは通常処理のみ。NMIは入力にアクセスしない。A/B/Select/Start/上/下/左/右はbit0..7。未公開なら描画側は通知だけで、どの下書きも描画しない。公開ならOAMADDR=0でDMAを1回。新しい地形列があればSTATUSでラッチを整え、increment 32で固定添字30個の共通NMI手続きを2回呼び、60 byteを書き、CTRL（カメラ上位bitでNT選択）・水平scroll・垂直0の順に戻す。常駐列を確定して最後にreadyをクリア。ハードウェア割込内でwordの原子性や二重bufferを前提にしない。
- **OAM。** actor5＋弾8はword差 `world_x - camera_x` が0..255の範囲内でliveの場合に表示。範囲外は4 BともFF。HUD7枠は画面Y224..231（OAM Y=223）、X=16/24/32/40/48/80/104で、上下8pxを除いても残る。残り44枠はFF。低byteのみの座標比較はしない。スプライト9枚以上の走査線で先頭8枚以外が選択されないのは本体仕様。測定は走査線制限あり。

## 再現

[UG04と同じ固定Mesen](../../handbook/nes.md#自動で表示を確かめる)、Linux x64、Python 3 + py65 1.2.0。以下は上のビルド後、`crates/ugk` から実行する。

```sh
out=$(mktemp -d)
ref=e00b63d4ad04a750013e53315db75dbe249e1e5f
git fetch --quiet --depth=1 origin "$ref"
git show "$ref:crates/vtlxx/examples/nes/maze-scroll/maze-scroll.vtl" > "$out/reference.vtl"
python3 tests/probe_ug05_display.py "$cli" /path/to/mesen-agent "$out/reference.vtl" "$out/runs"
```

台帳は保存版の勝利・敗北のもの、ゲーム状態とOAMは保存版地形・独立整数モデルからの期待値で、候補ROM出力を正解にしていない。自然経路はパッド入力のみ。各公開ごとに2,048 BのCIRAM（属性も含む）、全64枠のshadowと実OAM、スクロール・転送量・公開回数と全ゲーム状態を照合する。実OAMの属性の未実装bitはマスクする。画素の期待値はCHRの2 bitplane、固定palette、スプライトの先頭8枚から合成する。full 256×240には上下8pxを除く256×224も含む。エミュレータ専用マーカー・状態書換え、人工負荷の待ち時間はいずれも自然ROMに入らない。

人工の[別入口](../../tests/ug05-sweep.ugk)は同じ製品描画・NMIを使う。0→480→0を1pxずつ、961公開・28交換、準備途中の6 NMIで旧CIRAM・OAM・スクロール・実画面を保持することを検証。別の3公開で8/9/20枚の走査線占有を作り、先頭8枚からの実画素とHUDの表示を照合する。自然の最大カメラは280で、敗北は移動なし。全幅往復を自然勝利に数えない。

### 測定範囲

固定NTSCで、コンパイラ時間・blanking中の起動・ゲーム更新・通常側の描画準備・VBlankのPPU期限を区別する。6502の実バスに現れた最後のPPU書込みまでのNMI時間はOAM DMAの513/514 cycles停止を含む。全体はRTI完了まで。フレーム予算の目安は29,780 cycles、VBlankは2,273 cycles。保存VTLXXのnet値を単純な倍率に換算しない。実機RESET (#1353)、Windowsネイティブ、任意入力・任意の割込み位相、音・場面遷移は本件の実証外。

### #1361統合時の実測（履歴）

以下は [#1367の統合時](https://github.com/kkismd/vtlxx/commit/3aa9b8e718f3d17a4c09b11f9a0fef5c1fa1d6e0) の値。[場面付きの正式ROM](scenes.md)の値とは分ける。

値は **min / 中央値 / max**（奇数件）。foregroundは各tickのパッド読取り直前からready公開storeまで（fresh待ち・起動・NMIを含まない）。gameはJSRから対応RTS終了まで。非ゲーム分は各更新のforegroundからその更新のgameを引いたもので、列準備・OAM・必要なHUD更新・公開を含む。

| 自然入力 | 勝利427更新・300点 | 敗北233更新・0点 |
|---|---:|---:|
| game cycles | 3,010 / 6,470 / 15,119 | 2,725 / 2,742 / 10,703 |
| foreground cycles | 5,902 / 9,425 / 18,031 | 5,617 / 5,629 / 13,590 |
| 非ゲーム分 cycles | 2,892 / 2,912 / 6,862 | 2,887 / 2,892 / 3,744 |
| NMI先頭→最後のscroll書込み cycles | 1,042 / 1,043 / 2,108 | 1,042 / 1,043 / 1,043 |
| NMI先頭→RTI終了 cycles | 1,097 / 1,098 / 2,163 | 1,097 / 1,098 / 1,098 |
| VBlank最小残り（最後の期限付き書込み） | 155 cycles | 1,220 cycles |
| 列交換／公開間隔 | 12交換、毎回1 frame | 0交換、毎回1 frame |

初期化はMesen CPUカウンタ265,689で初回NMIを有効化。初期の大量転送は描画停止中で、通常のVBlank予算には算入しない。前段のraw PRGのgame単独最大15,095/10,703と今回の15,119/10,703は別バイナリでの値。自然勝利の片道ではupdate247/248/249がcamera127/128/129。248で画面外のcol32がslot0に入り、375/376/377は255/256/257、376でNTが切り替わる。377の画面(255,16)はworld(512,16)、古いcol0の壁ではなくcol32の床。424→425でcamera256→255へ戻る。これらの全画素を実フレームバッファで照合している。

人工往復＋走査線試験ではカメラ480、最小余裕170 cycles。明示的に公開を6 NMI遅らせた1箇所のみ間隔7 frames。これは自然経路の成績ではない。公開順序・未公開DMA・片方のNT選択・列未転送・低byteへのwrap・HUD旧Y・パッド順の7種の別コンパイルをそれぞれ区別した。自然ROMに対して全256通りのパッド組合せも確認した。

| 製品リンク・資源 | 実測／上界 |
|---|---|
| header / PRG / CHR | 16 / 32,768 / 8,192 B。header SHA-256 `09c8b985d0706e6e1242dd4525fa924c51e37d466fad97809461e4659f176402`、PRG `86dfb08517f1f1165cef37a5639de3b927ddb4d20464cc7ad9a6768e495732e7`、CHR `7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5`。ROM 40,976 B、SHA-256 `5eb6cf79b8892a387558517f420076322ff01dee6e43fb40b450ac34f082e052`。 |
| ユーザーPRG | `$8200..$9805` 5,638 B。予約区画の空きを実体と扱わない。 |
| ターゲットRAM | 通常201 B（`$0300..$03C8`）、user ZP 0、shadow OAM 256 B。NMI通知等の予約ZPは別。 |
| ターゲットstack | F=6（play→game_tick→actors_motion→npc_motion→choose_npc→neighbor→tile）、N=0。登録あり上界14+2(F+N)=26 B。実測最深SPは自然F1、別driverの人工EF。 |
| コンパイラ | image 6,065 B・ZP 119 Bとも既存のまま。正式CLIと独立NMOSで32 KiBのPRGが完全一致。平坦ソース19,829 B、入口から成功storeまで9,719,118 cycles、最深stack 10 B、共有作業域1,468 distinct書込先（ピーク生存量ではない）。 |
