# 場面付き横長 MAZE WARS：C1 の製品検証 (#1377)

**通常側が1Pを取得し、NMIは列を書き、前回の公開を完了させる。** ゲームロジック・コンパイラ・runtime・音源・CHRは変更していない。先行の [入力所有 #1372](https://github.com/kkismd/vtlxx/issues/1372)、[初回の同期 #1373](https://github.com/kkismd/vtlxx/issues/1373)、[共通列転送 #1374](https://github.com/kkismd/vtlxx/issues/1374) の累積候補を対象とした。[3版の性能図・コード比較](comparison.md)。[旧正式版の測定](../issue-1363/README.md)は同じROMではない。

## ROMと観測結果

基準 main `e4d792b89d18fff51d9d7c156e367c0594871659`（tree `4f42d8ea6ca0bdf1d64f253ea04328911e2f067d`）。#1374 証跡 ZIP `3a8f97d4ef0700edd8959e47c10145d5349aadefeca12f77a374d60a6800509e` の全346 manifest項目を照合し、A0 → A1 → C1差分を順に再適用した。候補から移したゲームソースは `renderer.ugk`・`maze.ugk`・`play.ugk` のみ。自然経路は正式CLIの非改変ROMに1Pだけを与え、観測器は外部Lua。人工経路の初期状態注入は混ぜない。

|CLI出力|SHA-256|
|---|---|
|旧正式・場面付き|73174157ac86c94d71cbb74ef83d9c2488e49700c725cd3e34231f738f48e446|
|C1・場面付き|c41713d52d076989097e9faafdd2cdd4a49eddae8ef534329d33527289c9810d|
|C1・即プレイ|2563febd421a1bbe6f57771e19c8ec4712dc3bab2095596514ff0f0b0b446b94|
|C1・場面付きraw PRG|dad6ce875c9a22336cf5c06a8317959831fb1b50c5611448bb8c4ab6e076bc73|
|C1・即プレイraw PRG|4c989489423178357f578c7012fb3c17e8b18ce4d6b4b1e7ed7f5657412da228|
|共通CHR|7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5|

debug・releaseそれぞれでPRG/ROMを生成し、両版一致、実験C1の両ROMと全バイト一致。NROM-256 vertical、header 16 B＋PRG 32 KiB＋CHR 8 KiB。32 KiBはファイル内領域で、利用者が生成したコード・読取専用データは6,648 B（旧6,486 B）。通常RAM214 B（+1）、user ZP 0、shadow OAM256 B、F=6/N=2なので割込み込みstack上界30 B（+2）。場面付き自然実測SP=$EF、人工sweepでは$ED。常駐compiler 6,065 B/ZP119 B。平坦ソース24,523 B、guest compile 12,791,815 cycles、compiler SP最深10 B、work書込み先1,853。独立CPUコンパイルの完成PRGとCLIが全バイト一致。

- **自然**: 独立ゲームモデルをVTLXX保存版から抽出した地形で実行する。開始seed 24／136、再開137、再開後の6入力は129,129,128,129,16,128。672実消費入力の状態・画面・APU順序を照合。5 actor/8弾、camera、HUD・CIRAM・実/影OAM、全画面および上下8px cropの期待値を状態から導出。自然勝427更新300点、敗233更新0点、再開6×2。新しい[勝利](natural-win.csv)・[敗北](natural-loss.csv)の672行×43観測列はすべて実験C1と一致。実8 serial bitを復号してIRQ側のパッド取得がないことも検査する。
- **時間**: 4回の開始／再開の初回公開は2→1f、残る668更新は従来どおり1f。NMI先頭→最後の期限付きPPU書込みは最大2,115→1,173 cycles、RTI完了まで2,248→1,306（ハードウェア割込み進入7 cyclesはどちらにも含めない）。VBlank最小余裕 勝150→1,090、敗1,206→1,632 cycles。tick248の余裕はA1 574→C1 1,092、C1最小は別のtick 280・328・360・392。OAM DMA・アドレス設定・scrollを除く2×30書込みのみは1,020→504 cycles（2呼出のJSR/RTS込み）。自然CSVの `fg` はパッド値転送直前→ready、`call_to_ready` は手前の入力取得呼出からready。worldはcameraを除いたgame時間でVTLXXの旧netとは境界が異なる。
- **同じ物理時刻付近に押す対照**: 最初のshow後8,000 cyclesでAを押す（命令境界で旧+8,000、新+8,002）。旧は最初のstrobe+29,233で押下を読み、tick1で発射/2fに公開。C1はstrobe+33では未押下、2回目+30,000で読み、tick2で発射/2fに公開。初回1f化を「常に発射入力が1f早い」とは解釈しない。
- **人工**: [peak/rightの各1更新](artificial.csv)は旧・新とも初期show最後のPPU書込み起点。4NPC+8発+交換はwall30,351/入力含みFG26,937/VBlank余裕1,090 cycles、右端は29,807/14,459/1,634。両方1f。wallは同じ走査位置間の差でなく、1fは実際のPPUフレーム番号差。別入口の全幅往復961＋crowd3=964公開（28交換、6回hold、8/9/20 sprites、127/128/129・255/256/257往復）、全256パッド値。CPUで入力途中・ゲーム・列・OAM・ready前後の実命令間に割込み、非公開画面保持、公開後DMA1・60転送・レジスタ復帰を検査。
- **転送試験**: 旧／C1正式2版を再実行。列内30値をすべて異ならせ、32合法開始アドレス×2パターン×4 ready/busy 条件=各256 CPU（計512）と各12 Mesen実バス（計24）。NMIのPPU/DMA/ready順、2列の値を実際に読む順と書く順、レジスタ復帰を照合。#1374の4実験版合計1,024 CPU/48 Mesenとは別。故障を実ソースに入れた負対照は即プレイ7、場面9＋4、入力／初回11、列転送9（指標間の重複あり）。故障の診断まで個別に確認しており、「終了した」だけを成功にしない。

## 再現

Linux x64、Rust 1.101.0、cc65 `555282497c3ecf8b313d87d5973093af19c35bd5`、Mesen Agent v0.1.0 SHA-256 `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`、py65 1.2.0・Pillow。図の再生成はmatplotlib/numpyも使用する。以下はrepo rootから。旧3比較では、保存VTLXX・旧UGKの自然台帳はすでに確定した #1363 のCSVを用いる（VTLXX全経路を再計測したという意味ではない）。旧UGKの列・同時刻Aは旧正式ROMを再生成して再試験する。

```sh
set -eu
here=$PWD/docs/validation/issue-1377
u=$PWD/crates/ugk; data=$u/examples/maze-scroll; out=$(mktemp -d)
export MESEN=/absolute/path/to/mesen-agent
export REF=$out/reference.vtl
git show e00b63d4ad04a750013e53315db75dbe249e1e5f:crates/vtlxx/examples/nes/maze-scroll/maze-scroll.vtl > "$REF"
git worktree add --detach "$out/base" e4d792b89d18fff51d9d7c156e367c0594871659
git worktree add --detach "$out/model" ee778d7cccb27154140a8dc79bae83db88ec8b9a
export CARGO_TARGET_DIR=$out/target
(cd "$u"; cargo fmt --all -- --check; cargo build --workspace --locked; cargo build --workspace --locked --release; cargo clippy --workspace --all-targets --locked -- -D warnings; cargo test --workspace --locked; cargo test --workspace --locked --release)
export CLI=$CARGO_TARGET_DIR/release/ugk6502
for p in debug release; do for e in maze play; do
  c=$CARGO_TARGET_DIR/$p/ugk6502
  "$c" compile "$data/$e.ugk" --format prg -o "$out/$p-$e.prg"
  "$c" compile "$data/$e.ugk" --format nes --mirroring vertical --chr-bin "$data/maze-scroll.chr" -o "$out/$p-$e.nes"
done; done
"$CLI" compile "$out/base/crates/ugk/examples/maze-scroll/maze.ugk" --format nes --mirroring vertical --chr-bin "$data/maze-scroll.chr" -o "$out/base.nes"
for m in win loss; do
  python3 "$here/natural.py" "$CLI" "$MESEN" "$REF" "$out/natural-$m" "$m"
  cmp "$here/natural-$m.csv" "$out/natural-$m/observations.csv"
done
for m in peak right; do python3 "$here/stress.py" "$out/release-maze.nes" "$MESEN" "$out/model" "$out/stress-$m" "$m"; done
for k in base C1; do
  rom=$out/base.nes; test "$k" != C1 || rom=$out/release-maze.nes
  python3 "$here/column_cpu.py" "$k" "$rom"
  "$MESEN" "$rom" --home "$out/column-$k" --frames 64 --lua "$here/column_mesen.lua" --timeout 90 > "$out/column-$k.jsonl"
  python3 -c 'import sys,json; j=[json.loads(s) for s in open(sys.argv[1])]; e=next(x for x in j if x["event"]=="lua_log"); assert j[-1]["ok"] and not e["error_count"] and "PASS 12" in e["text"]' "$out/column-$k.jsonl"
done
python3 "$here/physical.py" "$MESEN" "$out/base.nes" "$out/release-maze.nes" "$out/physical"
python3 "$here/snapshot.py" "$out"
python3 "$here/phases.py" "$out"
python3 "$here/negative_input.py" "$out"
python3 "$here/negative_column.py" "$out"
```

CPU10（calls/storage/elements/rom/words/widths/mmio/ug03/nmi/reset）、UG04 Mesen 8経路＋3負対照、UG05 [地形](../../../crates/ugk/examples/maze-scroll/README.md)・[移動](../../../crates/ugk/examples/maze-scroll/movement.md)・[ゲーム](../../../crates/ugk/examples/maze-scroll/game.md)・[即プレイ](../../../crates/ugk/examples/maze-scroll/display.md)・[場面回帰](../../../crates/ugk/examples/maze-scroll/scenes.md)も実行。UG04のROMは既知の `2b867c2a5a9837c47873d3f4bce4ec1e4f30401da9c564f846c61bb1894ba232` のまま。実機RESET [#1353](https://github.com/kkismd/vtlxx/issues/1353)、全入力・全割込み位相、Windowsネイティブ、聴感は未検証。試遊・明示的な完成判定は [#1363](https://github.com/kkismd/vtlxx/issues/1363) に残す。
