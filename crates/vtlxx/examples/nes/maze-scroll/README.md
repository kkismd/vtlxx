# MAZE WARS：横長迷路（試遊候補）

736×224ピクセルの迷路を進み、味方と一緒に敵3体を倒す横スクロールゲームです。[完成済みの固定画面版](../maze/)とは別のサンプルです。

## 遊び方

NTSC NROM-256対応エミュレータ（Mesenなど）で1Pを標準NESコントローラに設定し、生成した `maze-scroll.nes`（配布された試遊ROMでも可）を開きます。

| 操作 | 動作 |
| --- | --- |
| タイトルでStartを離して押す | 得点0・敵3体から開始します。Startを押したままでは次の画面に進みません。 |
| 十字キー | 開始直後は右向きで停止。動き始めると、キーを離しても直進します。通路の途中でも逆方向で反転できます。 |
| 曲がりたい方向を先に押す | 最後の要求を1件覚え、実際に曲がれる交差点で曲がります。進行方向を再入力すると予約を取り消せます。 |
| Aを押す | 最後に進んだ向きに1発（自機4発まで）。連射するには離して押し直します。開始時にStartと同時に保持していたAでは発射しません。味方は独立した4枠から自動発射します。 |
| 勝敗が決まったら | 敵3体を倒すと300点でGAME CLEAR、敵と接触するとGAME OVER。結果でStartを離して押すとタイトルへ戻り、再度Startで最初から遊べます。プレイ中のStartは無効です。 |

方向キーだけで弾が出た場合は、1Pのすべてのキーボード割り当てを確認してください。例えば第1設定の「S＝下」と第2設定の「S＝A」が重なっている場合、不要な方だけ外します。

画面を切り替える間は2つの背景面とスプライトを初期化するため、タイトル・結果への切り替えで約2フレーム、プレイ開始で約10フレーム黒くなります。HUDの7文字は画面上端から224〜231行目（0始まり）。上下を8ピクセルずつ切り取る設定でも、各文字の8行が残ります。

## ソースからROMを作る

リポジトリルートでRust/Cargoとcc65の `ca65`・`ld65` をPATHに通してください。入力は同じディレクトリの `maze-scroll.vtl` と `maze-scroll.chr` だけです。外部地図・Python・実験用生成器は不要です。CLIは既存ROMを上書きしないので、以下は毎回新しい出力先を作ります。

**Linux**
```sh
out_dir=$(mktemp -d) &&
cargo run --release --locked --bin vtlxx6502 -- \
  crates/vtlxx/examples/nes/maze-scroll/maze-scroll.vtl -o "$out_dir/maze-scroll.nes"
```

**Windows PowerShell**
```powershell
$out = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("vtlxx-maze-scroll-" + [guid]::NewGuid()))
cargo run --release --locked --bin vtlxx6502 -- crates/vtlxx/examples/nes/maze-scroll/maze-scroll.vtl -o (Join-Path $out.FullName "maze-scroll.nes")
```

## マップを編集する

[maze-scroll.vtl](maze-scroll.vtl) の `.MAPTOP`・`.MAPMID`・`.MAPLOW` が全地形です。上から5行＋5行＋4行の縦の帯で、1行には3画面分の地形を直接書いています。左が西、上が北。1文字が16×16ピクセルで、`0` は壁、`1` は通路です。各行46文字・全14行を保って変更し、再ビルドすると、編集位置の背景と当たり判定が両方変わります。左右の面は互いのコピーではありません。初期マップの共有壁は0始まりの列15・30に各1本で、開口は行1・5・11です。

試遊候補は生成コード用領域9,060/24,576 B、手続き枠64/64（空き0）。地形データだけの変更に新しい手続きは不要です。実ROMの測定条件・資源・未検証範囲は[横断検証の記録](../../../../../docs/validation/issue-1307/README.md)を参照してください。
