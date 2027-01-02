# 折返し回廊 / Switchback

黒画面で自動再生する、NTSC NES向けの独立サンプル。Pulse 1 は旋律と合いの手、Triangle は低音、Noise は打楽器。Pulse 2 は音楽に使わず、Aを押した瞬間から6フレームの効果音に使う。Aを押し続けても1回だけ。Startで音を止め、RESETで曲の先頭から再開する。ゲームや既存の単音例の置き換えではない。

## ビルドして聴く

`crates/ugk` から実行する。通常のUGK!ビルドと同じく、ca65 と ld65 を PATH に置く。

```sh
cargo build --release --locked
target/release/ugk6502 compile examples/switchback/switchback.ugk --format nes -o /tmp/Switchback.nes
target/release/ugk6502 compile examples/switchback/switchback.ugk --format prg -o /tmp/Switchback.prg
```

エミュレータで開くのは `.nes`。PRGは32,768 B、NESは40,976 B（ヘッダー16 B＋PRG＋空のCHR 8 KiB）。[#1390 の確定版](https://github.com/kkismd/vtlxx/issues/1390)と全バイト一致。SHA-256はそれぞれ `a3cc4edb1652d3208e9958c9412ab749de5ba78a742aea082edbc61db9729e27` と `eda96f5eb67691844fc2764677776c6663fdc411c533ce773e7473c4a0b51f94`。

## 譜面を読む・変える

4声原案から3声版を作った経緯と、正本JSONから配列を再生成するコマンドは[制作・編集ガイド](music-workflow.md)を参照。

- 4/4、8分音符を基本にした8ビート。1拍24、1小節96 NTSCフレームで、16小節＝1,536フレーム（約25.56秒、約150.25 BPM）。8分の刻みは12フレームだが、すべての音を12フレームにそろえる意味ではない。
- [演奏本体](../../examples/switchback/switchback.ugk)が読み込む[音楽データ](../../examples/switchback/trio-data.ugk)は、[編集用の正本](../../examples/switchback/music/score.json)から生成する。各声の `id / span / gate` は音色・音高の番号、次の発音までの長さ、鳴らす長さ。Pulse 1 は `pid/pspan/pgate`、Triangle は `tid/tspan/tgate`、Noise は `nid/nspan/ngate`。gate後の残りが休符。Noiseの音量変化は音色ごとに6値の `nenv` を引く。声ごとのイベント数124/91/138と各表の長さ、各声のspan合計が同じ周回長になることを確認する。
- [作曲時に確定した絶対時刻表](trio-events.csv)と[各音色の定義](shapes.json)は検査の独立した期待値。演奏コードやROMの実行結果から生成しない。意図して曲を変えた場合だけ、期待値・固定SHA・記録を別途見直す。
- 音楽はNMIが進め、効果音は前景でパッドを読みPulse 2だけを操作する。起動時の全体初期化と終了時の全体消音は、この分担の対象外。Triangleの休符は線形カウンタを止める操作で、DACが必ず0になるという意味ではない。

## 高速検査（CIと同じ）

```sh
# 既存UGKテストと同じ py65==1.2.0 を用意した環境で、ネット接続は不要
python3 tests/switchback/probe.py target/release/ugk6502
```

公式CLIのPRG/NESを照合し、製品のRESET/NMIベクタから独立CPUで実行する。PPUや音響出力の模擬ではなく、パッド直列入力と起動時のVBlank応答を供給し、APU書込みを順序・時刻・値・回数まで照合する。無入力／効果音あり各3,098回（2周＋26 tick）、別の同一RAMで55回→Start停止→RESET→82回、計6,333 NMI。Aを32・1,534・1,604 tickで押す（長押し、周を跨ぐ効果音、単押し）。音楽3声に同じ期待値を適用し、無操作時は前景によるPulse 2発音もないことを調べる。spanを延ばす・保持時にもtimer-highを書く・効果音が全体enableを書く3つの故障版を別々にコンパイルし、それぞれtick 19/1/32で失敗することも確認する。

## 大きさ・計測範囲

ユーザーPRG 1,883 B＝譜面1,267＋音楽tick 343＋起動/前景273。静的RAM 17 B＝共有変数11＋NMIローカル2＋通常ローカル4（ユーザーZP/OAM 0、runtime ZP 2は別）。#1390での通常スタック実測最大12 B。音楽tick入口からRTS完了まで109～369 cycles、NMIベクタ先頭からRTI完了まで193～453 cycles（割込み受理の7 cycles・前景は含まない）。CIのCPUではpy65 1.2.0の `DEC abs` の費用だけを3から正しい6へ直しており、Mesenでの実測レンジと一致する。描画しない独立ROMの数値であり、ゲームのVBlank余裕やあらゆる入力での上限ではない。

## 任意：同じ起点で演奏・効果音を録る

録音はCIに含めない。基準はMesen Agent v0.1.0（core 2.1.1）、NTSC、既定のAPUミックス、48 kHz・16-bit stereo。録音用バイナリ・WAV・ROMはリポジトリに保存しない。

1. 上記で生成した同じROMを使い、各回を同じ電源投入状態から開始する（セーブ状態や別テイクの途中からつながない）。無操作の回と、指定tickでAを押す回を、それぞれ3,090ビデオフレーム録る。演奏tickは最初に音楽NMIが呼ばれる回を1と数え、ビデオフレームの通算番号で代用しない。
2. 入力ありの回は前景読取りが32～41、1,534～1,540、1,604 tickのAを拾うようにする。それ以外は離し、Startは押さない。無操作の回と同じ音声設定・初期状態を使う。
3. 無操作音声の最初の非ゼロサンプルを共通の開始位置とし、音楽tick入口のCPU時刻を記録する。tick 1→3,073の差を48,000/1,789,773倍して四捨五入した長さで2周を切り出す（基準2,453,573ステレオサンプルフレーム）。周期端で波形を書き換えない。
4. 効果音の聞き比べは両方を同じtick 1,477～1,597未満で切る（同じ原点で両端を個別に丸め、基準95,843ステレオサンプルフレーム）。効果音の前後の安定区間で差が0、周を跨いで鳴っている間だけ差があることを確認する。試聴用の基準は両方とも+12 dB、クリッピングなし。各テイクを別々に正規化しない。

#1390の保存パッケージを使う場合、SHA-256は `2bb81889f22ef3fb54ab5c51c5ec080d74310a4f7945d2c0558fd8c2a036d26a`。同梱READMEの録音手順とマニフェストで検証できる。これらは実ROMをエミュレータで録音する手順で、先行のソフト合成試聴版とは別物。物理NES・PALは未検証。
