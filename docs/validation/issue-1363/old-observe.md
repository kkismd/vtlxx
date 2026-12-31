# VTLXX 保存版の追加観測

比較対象は `archive/nes-maze-scroll-v1` のコミット
`e00b63d4ad04a750013e53315db75dbe249e1e5f`。旧[実ROM検証](../issue-1305/README.md)
の全アサーションと独立モデルをそのまま動かし、観測用のフックだけを追加する。
モデルのcheckoutは `ee778d7cccb27154140a8dc79bae83db88ec8b9a`。
製品・アーカイブ・既存テストを編集しない。`win`、`loss`、`peak`、`right` で
実行ROMは全て正式CLIによる 40,976 B、
SHA-256 `1e6d4b61fe2e64c6893e7a3459660c6c4461897b4401c349acca9969b16da1a9`。
`hold` は #1305 既存の人工待機追加ROMであり正式製品性能に含めない。

固定環境はRust 1.101.0、cc65 Git
`555282497c3ecf8b313d87d5973093af19c35bd5`（V2.18表示）、
Mesen Agent v0.1.0（tgz SHA-256
`bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2`、
実行binary SHA-256
`95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`）、
Python 3/ffmpeg。旧製品の正式CLIを固定checkoutからbuildする。
以下は比較報告を含むrepository rootからの再現例（`MESEN_AGENT` を設定済みのものとする）。

```sh
git worktree add --detach .tmp/1363-old e00b63d4ad04a750013e53315db75dbe249e1e5f
git worktree add --detach .tmp/1363-model ee778d7cccb27154140a8dc79bae83db88ec8b9a
(cd .tmp/1363-old && cargo build --release --locked --bin vtlxx6502)
for mode in win loss peak right hold; do
  python3 -B docs/validation/issue-1363/old-observe.py \
    .tmp/1363-old .tmp/1363-model .tmp/1363-old/target/release/vtlxx6502 \
    ".tmp/1363-old-$mode" "$mode"
done
```

`old-observe.py` は固定checkoutの `verify.py` の原文を読み、
`trace.lua` に `old-observe.lua` の観測のみを挿入して実行する。
既存の製品と同一機械列との照合・state oracle（入力順、全storage、actor、
弾、勝敗等）・両NT、palette、全OAM、スクロール・実画面・APUの検証を保持する。
容量のあるLuaログの末尾だけを誤集計しないよう、比較行は一括出力し、
両ログの行数とordinalの連続性を照合した。各経路の期待行数は
win=427+6、loss=233+6、peak=1、right=1+6、hold=1。自然経路の一時台帳は
比較側で同ordinalのUGK!観測と結合するため、本文側の比較台帳と別には保存しない。
並列実行時のホストLua期限のみ180秒へ延長し、ゲスト側の条件は旧試験から変更しない。

- `paired.csv`: `game=1` は本編、`game=2` は再プレイ。
  `tick` は1起点の実ゲーム更新番号。 `pad,prev` はゲーム入口で読んだ実padと
  ゲーム前のPREV storage slot。入力を外から指定した値だけではなくCPUが消費した値を確認。
- `game_cycles`: 実ゲーム処理 `game` を呼出すJSRから対応RTS完了後の最初の命令まで。
  差は包括時間。CPU stackの実復帰番地とSPで対応付ける。`game_nmi_cycles` はその区間の
  NMIハード入口7 cyclesからRTI完了までの費用で、`game_cycles` から引けば中断除外。
  VTLXXではcamera処理を含まない。 `project_cycles` は別手続 `project` の同方式、
  cameraとwindowの算出を含む。UGK!のcamera単独処理とはそのまま同一視しない。
- `interval` は連続表示の最後のPPU IO書込みが観測されたフレーム番号差、
  `wall_cycles` は同じ観測点間のゲストCPU cycles（待機とNMIを含む）。
  `nmi_cycles_in_wall` はその区間のNMI総費用。通常の自然プレイのFPSと
  機能別CPU処理費用は別の値として評価する。
- `last_ppu_frame/scanline/dot` は描画中 `$2000..$2007` またはDMAレジスタ
  `$4014` への最後の書込みフック。DMAの後にもPPUのscroll書込みが行われるため、
  最終IOの時点にはDMA停止時間も経過済み。`vblank_remaining` は同一NTSC境界
  `((261-scanline)*341+1-dot)//3` による残CPU cycles。
  旧commit戻り時点の余裕 `old_commit_margin` とは区別する。
- `old_commit_interval/wall/fresh_wait/net/margin` は #1305 と同じcommit観測、
  待機除外。新側の通常処理やNMIの時間をこれと直接比較しない。
- `blank.csv`: `$2001` の描画停止書込みから次の描画有効書込みまで。
  `off_cycle` は起点のCPU累積cycles。行の順はタイトル→本編初回→結果→タイトル復帰→再開。
  自然・右NT経路では5行、peak/holdは2行。起動時の初回タイトルに至る場合だけ
  CPU起動から表示までの時間は `off_cycle+blank_cycles`。通常更新から分離する。

#1305 の既存負対照は同じ固定製品環境でそのまま再実行し、
`dummy-read` (unexpected PPUDATA read)、`no-edge` (storage 22)、
`half-clear` (clear order)、`stale-oam` (shadow OAM)、
`stale-scroll` (nametable/scroll) を全て期待診断で識別した。

```sh
for mutant in dummy-read no-edge half-clear stale-oam stale-scroll; do
  G4C_MUTANT="$mutant" python3 -B .tmp/1363-old/docs/validation/issue-1305/verify.py \
    .tmp/1363-model .tmp/1363-old/target/release/vtlxx6502 ".tmp/1363-old-$mutant" loss
done
```

追加観測では自然勝利の377更新目、自然敗北の1更新目、各再プレイの6更新目を
`matched-play`、`matched-replay` として撮影し、既存のCHR画素oracleも適用する。

自然経路同士で同じ入力更新番号の新旧実画面をPillowでRGB比較した。
勝利経路・敗北経路それぞれのタイトル、結果、上記プレイ、再プレイの
full（256×240）とcrop（256×224）全16枚が完全一致。
旧側はタイトル復帰の各CIRAM・OAM・palette・PPU状態を照合するが、
2回目タイトルのPNGは同名として重複記録しない。
