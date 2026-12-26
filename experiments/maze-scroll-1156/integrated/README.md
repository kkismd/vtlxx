# G3：横スクロール迷路の固定HUDと同時負荷

[#1180](https://github.com/kkismd/vtlxx/issues/1180)・[採用済み実験契約 #1176](https://github.com/kkismd/vtlxx/issues/1176)。**通常入力による勝利までの539更新は、2/3/4映像フレーム間隔が414/107/18回。1フレーム間隔は0回。** 一方、必要な列転送・OAM・スクロールを含む画面公開は、検証したすべての経路でVBlank内に完了した。ゲーム全体の処理時間と、準備済みの画面を公開する時間は別である。実験枝のみ。固定版・G1/G2・旧E・言語処理系・main・M07完成条件は変えない。

![通常プレイ、539更新、300点、カメラ419で勝利](evidence/maze-scroll-g3-win-256x240.png)
![上の画像から上下8行を除いた同じフレーム](evidence/maze-scroll-g3-win-256x224.png)

上は正式通常ROMの256×240画像。下は**同じ画像の行8..231**で、再実行・拡縮・補間なし。全体画像の行232..239に白い文字が128画素あり、クロップ後にはHUDが一切残らない。全画面では左から `00300 0 W`。この結果は表示環境の制約として記録し、配置を勝手に変更しない。

## 再現

repository rootで実行。Rust/Cargo 1.101.0、cc65 V2.19（Git 5552824、自称V2.18）、Python 3.12.16、Mesen Agent v0.1.0。配布tar.gz SHA-256 `bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2`、実行ファイル `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`。画像クロップのみPillowを使う。LuaはPPU/CPUバスと実画素を観測し、1P pad以外はROMに外部入力しない。

```sh
cargo build --locked -p vtlxx --bin vtlxx6502
G=experiments/maze-scroll-1156/integrated
D=$(mktemp -d)
python3 -B "$G/source.py" play > "$D/integrated.vtl"
cp crates/vtlxx/examples/nes/maze/maze.chr "$D/"
target/debug/vtlxx6502 "$D/integrated.vtl" -o "$D/integrated.nes"

# MESEN_AGENTは実行ファイルの絶対パス。各出力先は新規。
python3 -B "$G/verify.py" --out "$D/check" --measure --negative
python3 -B "$G/report.py" "$D/check" "$D/evidence"
```

[集計結果](evidence/results.json) と `evidence/*.csv` に全公開の生台帳を収録。列の並びと単位は下記。RAM注入で状態を作る限定ケースと自然入力を合算して性能・到達可能性を主張しない。実行予算はフレーム数と外部wall時間の二重制限。終了マーカーと所定の公開数を要求し、タイムアウトを成功・負対照の棄却には数えない。

## 何を組み合わせたか

- [G2](../render/README.md)統合 `f53c1c86f062af4b108d5485a36de05a29929a97` の `render/source.py compose('play')` と固定版 `archive/nes-maze-fixed-v1@caad3d7` の `maze.vtl` をSHA-256で固定し、一意の箇所だけを組み替える。別コピーのゲーム・描画器を正本にしない。通常ROMにはアドレス表・デバッグ入出力・強制遅延・限定座標なし。自然経路は検査用ROMでなくこの**通常ROMそのもの**を起動する。アドレスは別ビルドの未実行JSR表から取り、全製品手続きの生成バイト一致、ROM NMI vectorと実リンク配置を照合する。
- `tick` がpadを1回読み、G1b全ゲームを1回実行し、固定版の既存 `effect` を1回実行。次のcameraと必要列を準備し、13個のgame sprite、7個のHUD spriteの順に同じOAM shadowを完成させる。古い通知をclear→新しいNMIでset→DMA1回→必要時のみ左右30 B→CTRL/scroll→camera/Lを確定。初回・再初期化はblank中に両NT/属性/palette/全OAMを再構築する。終局は1回公開後にgame/effectを止めるがNMIは続く。タイトル・結果画面を実装しない。
- gameはOAM 0..12（5体＋8弾）。HUDは13..17に得点の万・千・百・十・一の桁をX=16,24,32,40,48、18に残敵をX=80、19にR/W/DをX=104。得点最後の右端55から残敵まで24px、残敵右端87から状態まで16px空ける。全HUDはOAM Y=231、画面Y=232..239、attr=0。数字tile16..25、状態29/32/34。44枠は非表示。スコア・敵active・phaseは読むだけ。固定版の数字抽出を再利用し、旧BG文字staging `$0620..$062F` を使わない。row14のBGは空、通常時に属性やBG HUDを書かず、scanline splitもない。
- 既存の診断APU制御だけを使う。`apuinit` は一度だけ、play開始時に `$4015=3 → $4003=0`。NMIは既存の `notify` のまま `$4002 → $4000 → $0640 → $0610`、PPU・ZP・gameに書かない。mainの `effect` / `trigger` は固定版をそのまま使い、自機死亡＞勝利＞味方死亡＞命中＞自機発射＞味方発射を1つだけ選ぶ。無イベント時はPulse2に書かない。新規音・録音・試聴・波形評価は行わない。

## 同じ時間を二度数えない計測

以下はNTSC CPU cycles。wallはupdate手続き入口からRTS後まで（初期化は別枠）。CSVの `game` はgame本体のうち `player,actors,sight,shots,contacts` を除く部分。`game_total` はこの6項目の合計であり、合計と内訳を再加算しない。他の列は `effect,camera,prepare,oam,hud,wait,nmi,dma,transfer,scroll,commit,delay,driver`。`driver` は各JSR等の未帰属分。`nmi` は割込受理7 cyclesからRTI完了までを中断元から除外、1回98 cycles。`dma` はOAMADDR/JSR先処理・RTSを含む531/532 cycles（DMA stallは513/514）。`residual` は公開手続きRTS後の実scanline/dotから求めた残りで、wallに含めない。各行で全排他項目の和＝wallを検査。

| 経路（初期化を除く） | 更新 | game合計 | effect | HUD | wall | VBlank残 |
|---|---:|---:|---:|---:|---:|---:|
| 東固定・自然敗北 |233|12,387–58,450|63–143|1,592–2,133|29,748–89,324|1,046–1,058|
| 自然勝利・転送なし |523|16,434–87,343|79–143|1,592–3,211|58,978–119,108|1,046–1,058|
| 自然勝利・60 B |16|22,201–40,473|109–127|2,133–2,674|60,078–89,868|499–510|
| 限定・4 NPC中心＋8弾＋世界列32 |1|80,927|109|1,592|119,666|502|
| 限定往復・意図的遅延1回 |1|0|0|1,592|356,999|499|

**同時ピークの実例。** 限定で自機X251,Y180右、TURN=$0104、ほか4体中心で残0、8弾X=24/48/72/96/320/352/384/416、全て右・Y180。まずcamera127/L0を実際に公開。次に正式pad→本物のgameを1回通し、自機252、4体残15、8弾全てX+2、event0、camera128/L1、世界32列交換。game内訳184+2,318+20,329+1,827+48,022+8,247=80,927。effect109、camera2,735、準備6,135、game OAM14,078、HUD1,592、待ち11,563、NMI392、DMA531、転送538、scroll30、commit505、driver531。合計119,666。自然の最大gameは別のtick193（87,343、うち弾53,956、wall119,100、転送なし）。最大同士を足した架空の同時費用ではない。

- 自然敗北233更新、公開間隔1/2/3フレーム=117/112/4。自然勝利は上16更新後に右、31更新ごとA。539更新、camera419、score300、全16列交換。score0/100/200/300、敵3..0、R/W/Dを独立モデルと実OAMで照合。固定画面X/Yの実画素・全256 Bのshadow/DMA/実OAM・CIRAM両面2 KiB・全属性0・scrollを検査。自然経路のactive弾Yの最大は207（画面外の世界座標も含む）。限定にY223を与えた実画像ではスプライト枠は223..230、glyphの実インクも確認。HUD7枠は232..239なので同じ走査線にgame/shotを使わない。223を自然到達とはしない。
- 往復は本物のrendererに限定座標を渡すもの。両端clamp、255/256、511/512、13 game＋7 HUD同時、属性0、フレーム前後の維持、再初期化を確認。32列交換中の28回は元と同一内容だが、4つのPPUADDR・60 PPUDATAと確定世界列で識別した。残る4回は行1/5/11で異なり、端の実画素も照合。全1,537静的遷移。遅延1回は11 NMIの間、旧CIRAM・実OAM・scroll・確定camera/Lを保ち、次のfreshで一度だけ公開。自然勝利でも539回で待機clear前に682 NMIを観測、追いつき再生なし。
- NMIの実レジスタ書込順・値、tick 255→0→1、RTI後のA/X/Y/P/SPを監視。自然勝利の最終event=$24では勝利を選ぶ。限定の得点12,345では5桁の順を個別識別でき、実gameで自機死亡・味方死亡・命中・発射が重なる$1Dを作り、自機死亡の1組だけを確認する。終局eventを送った直後に通知複数回分の遅延を挿入し、旧表示維持・再triggerなし・fresh公開1回・凍結後の周期処理継続を検証。
- 初回の自然経路は328,793 cycles。blank中の2面初期化（clear1,920 B・属性128 B・palette32 B・resident1,920 B）は通常tickと別。RAM guard、実page1最深$01E4、値stack最大4/16。各場面の実測・負対照・台帳は [evidence](evidence/) を参照。

## 資源・限界と次の判断

通常source 18,408/65,535 B、整数名55＋静的表3/128、手続き56/64、arena 8,907/24,576 B。比較：G2は17,072 B・58名/表・51手続き・arena8,089 B。増分は1,336 source B、5手続き、818 arena B。通常のNES compile costは5,868,093 cycles（明示同値で失敗、+1で同一ROM成功）。NES既定の無制限を使い、以前の4Mを上限としない。限定往復は59手続き・arena9,978 B。製品リンクのZP108 B、target BSS $0300..050E（527 B）、page1 HWstack、既存page2 OAM、$0610通知、$0660..067D/$0680..069Dの60 B stage、$06D0/D1 headerはそのまま。診断tickに固定版既存の$0640をG2に対し1 B再使用。新規予約・HUD staging・属性shadowなし。CHRは既存の8 KiBで不変。通常ROMはNROM-256/vertical mirror・40,976 B。

|通常版|SHA-256|
|---|---|
|source|`667865762e7a5068a391ddb5535a59a2db549dd50cd1f69b16fb971c3473ba6b`|
|ROM|`0a79ca19ed139fed1446994c0f3cf03f2d0422573419698f3698452beca793b5`|
|CHR|`7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5`|

G2の同じ勝利経路は1/2/3/4フレーム=29/435/72/3。今回もgame最大87,343 cyclesは同じだが、常に払うHUD整形と周期NMI等が加わり、勝利経路で1フレーム更新はない。G1bのNPC中心/弾の単独費用は描画を含まず、今回の同時負荷に単純加算できない。固定版#1174は別地形、固定画面・BG HUDで終局画面遷移を持つ。旧E #1130は1 sprite・属性転送8 B・別の世界を対象にした列更新試験で、VBlank最小残878 cyclesと今回を同一条件の速度比としない。

今回の具体的な不足は、**VBlankへの転送ではなくgame/弾・描画準備の複数フレーム化**、および**上下クロップ時のHUD不可視**である。次段で60 Hzを必要とする場合は、先に高負荷行の弾更新・OAM構築・HUD変更時だけの再整形等を同一ルートで比較したい。HUDの安全領域や走査線・速度・言語機構の変更は本実験の承認範囲ではない。#958/#875の採用・G4・製品化・全負荷60 Hzを結論しない。

通常workspaceのfmt/locked build/Clippy全target警告エラー・通常テストを確認。既存正式NESは録音しない9件を直列実施し9件成功。残り1件 `nes_emulator_sound_example` はPCMをWAV録音する試験のため今回実施しない。G3音声経路の根拠は既存制御のレジスタバス観測で、発音品質・PCM・実機・Windowsネイティブ・全入力/全位相・全負荷は未検証。
