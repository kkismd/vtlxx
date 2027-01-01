# Pocket Lantern を聴く・変更する・検証する

[演奏プログラムと譜面](../../examples/nes-bgm.ugk)は同じファイルにある。NTSC NES の Pulse 1 一声だけで演奏する独立サンプルで、ゲーム用のサウンドドライバではない。以下は `crates/ugk/` から実行する。

## 聴く

```sh
cargo build --release --locked
target/release/ugk6502 compile examples/nes-bgm.ugk --format nes -o /tmp/pocket-lantern.nes
```

生成物をNTSC NESエミュレータで開く。黒画面のまま、操作なしで演奏が始まる。32イベント・390フレーム（約6.49秒）で先頭に戻る。RESETで先頭から再生し直す。音量を上げる前にエミュレータのミュートとPulse 1の有効状態を確認する。

## 譜面を書く

- `pitch` と `length` の同じ位置が1イベント。両表の長さを `events`（1〜255）に合わせる。
- 音高は `period_lo` / `period_hi` の添字で、`$ff` は休符。周期表は同じ長さとし、11 bitのtimer値は8〜2047とする。NTSCで音の基本周波数はおおよそ `1789773 / (16 * (timer + 1))` Hz。
- 長さは1〜255のNMI回数。同じ音高でも別イベントにすれば再発音する。長く伸ばす音は一つのイベントにする。保持中にAPUを書き直さず、休符の開始時だけ音量を落とす。
- 起動時に状態を初期化し、以後はNMIだけが「次イベント」と「残りフレーム」の2 Bを変更する。前景ループには描画・演奏データ転送・パッド入力はない。
- 数値表を編集したらビルド前に `python3 tests/bgm/run.py --check` で個数・範囲を検査する。これはサンプルの譜面形式専用で、汎用のUGK!パーサーではない。意図して譜面を変更した場合だけ、独立の期待値（`oracle.py`）も手で見直す。演奏コードから期待値を自動生成しない。

## 高速なCPU検査（CIと同じ）

既存のUGK!ビルド用cc65とRustのほか、Pythonの仮想環境へ `py65==1.2.0` を入れる。以下の検査にMesenとNumPyは不要。

```sh
python3 tests/bgm/check_inputs.py
python3 tests/bgm/probe.py target/release/ugk6502
```

正式CLIからそれぞれ生成した32 KiB PRGと40,976 BのNES（ヘッダ＋PRG全域＋ゼロCHR）を照合する。CPUは既知のRESET後状態から通常のentryを通る。正式PRGのNMIベクタへ人工割込みを入れ、累積音長から計算した期待値とAPU書込みを毎回比較する。デモ788回、同音再発音・長さ1/255・休符を含む境界例922回、さらに休符をミュートしない誤実装を37回目で検出する。これはPPUタイミングや音質の検査ではない。

## 任意：エミュレータの実録・RESET・時系列

Mesen Agent v0.1.0（音声とLuaに対応するビルド）とNumPyを用意する。例はシェルの `PATH` に `mesen-agent` がある場合。静かな状態で正確に比較するため、別の新規出力先・設定を使う。

```sh
export CLI="$PWD/target/release/ugk6502"
export MESEN="$(command -v mesen-agent)"
export OUT="$(mktemp -d)"
python3 tests/bgm/run.py demo boundary busy resets finite finite_reset duration mute hold loop
python3 tests/bgm/verify.py
python3 tests/bgm/preview.py "$OUT/demo/capture.wav" "$OUT/pocket-lantern.wav"
image=$(find target/release/build -name compiler.bin -print -quit)
python3 tests/bgm/metrics.py "$image" "$OUT/demo/out.prg"
```

`run.py` は正式ソースを読み、境界値・前景占有・通常停止・RESET・4つの故障を別々のROMで実行する。観測器はAPU書込み、NMI先頭からRTI完了まで、イベント本体、スタックを記録する。故障は音長+1／休符ミュート欠落／保持中にもtimer-high書込み／ループ先違いで、それぞれ19／37／1／391 tick目に初めて識別される。正常6シナリオと故障4シナリオの記録は `$OUT` 以下に残る。

`verify.py` はPCMをAPU書込みとは別に確認する。デモ2周の発音52件、境界例の孤立音3つの周波数、休符、停止後0.5秒、音の立ち上がり／減衰を検査する。試聴用WAVは実録から2周622,974サンプル（48 kHz stereo、12.978625秒）を切り出し、+12 dB、両端2/10 msのフェードをかける。未加工PCMは各シナリオの `capture.wav`。ROM・WAV・ログは生成物でリポジトリには含めない。

基準版の再現値と適用範囲（[#1385](https://github.com/kkismd/vtlxx/issues/1385)）：

| パス | tick本体（cycles） | NMI先頭→RTI完了（cycles） |
| --- | ---: | ---: |
| 発音開始 | 87 | 171 |
| 休符開始 | 67 | 151 |
| 保持 | 23 | 107 |
| 最終イベント開始・先頭へ戻す | 91 | 175 |

この例は描画を行わない。割込み進入前のハードウェア動作は計測外で、表はゲームのVBlank余裕を示さない。ユーザーPRG 204 B（譜面・周期82＋コード122）、RAM 2 B、ユーザーZP 0 B、ターゲットスタック最大12 B。コンパイラは別CPUの計測で6,065 B・451,590 cycles・最大スタック10 B。実機・PAL・Windowsネイティブ・全割込み位相・人間の聴感は未検証。

## 固定条件での再現ハッシュ

基準は #1385 の main `a510c74aa9c91fccaecffe899f7ae7f2a93f85b5`（tree `4f38b4af4d38aec4def328f0dca4ed57afde3467`）。Linux x86-64、Rust/Cargo 1.101.0、cc65 commit `555282497c3ecf8b313d87d5973093af19c35bd5` の正式CLIでビルドした。録音は Mesen Agent v0.1.0（core 2.1.1、実行ファイルSHA-256 `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`）、新規設定、NTSC、48 kHz stereo 16 bit PCMを使用。独立CPU検査はpy65 1.2.0、PCM検査・試聴用WAV作成はNumPy 2.3.5。

上記の再現手順で生成した次の3ファイルは #1385 の確定成果物と全バイト一致した。

| 生成物（`$OUT` 以下） | バイト数 | SHA-256 |
| --- | ---: | --- |
| `demo/out.prg` | 32,768 | `2059dc9455afe13729702e97348bb6627ba53dd58b7d5b44aec6402ce900078f` |
| `demo/out.nes` | 40,976 | `2d2be9986d613f16cc7ce7be9a3054b4d41c37ff95a48e27e123ab6fab8a0f74` |
| `pocket-lantern.wav` | 2,491,940 | `591122b2836b4cd02e54b650bbf302c56a21ed7b103ef0d2c22243dc548b5ac4` |

```sh
sha256sum "$OUT/demo/out.prg" "$OUT/demo/out.nes" "$OUT/pocket-lantern.wav"
```

別の譜面・ビルド条件・エミュレータのバージョンや音量設定でのハッシュ一致を保証するものではない。
