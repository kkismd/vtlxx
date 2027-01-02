# 折返し回廊 / Switchback を作った工程・直す工程

**これから3声版を直すなら、[正本の score.json](../../examples/switchback/music/score.json) から始める。** 4声原案、昔のZIP、音声ファイルは要らない。曲の調整と、決めた音符をNES用の配列に変換する作業は別である。

## 制作時：4声から3声へ

|段階|何を決めたか|実際の入力 → 出力|
|---|---|---|
|4声を作曲|音楽担当が、迷路で折り返すような短い動機と戦闘の8ビートを16小節に配置。コード進行を渡して旋律を自動生成したのではない。|`Switchback-score.zip` の `switchback.py` に小節ごとの主旋律・内声、低音・打楽器のパターンを記述した。展開したフォルダーで `python3 switchback.py` → 4声と単音比較版の試聴WAV、`events.csv`、**単音比較版だけ**の `pulse1-data.json` と `switchback-score.ugk`。CSVの Mono は比較版で、5番目の声ではない。|
|3声に編曲|効果音用にPulse 2を空けた。単に1声を消したのではなく、主旋律102音の隙間へ小さな合いの手22音を置き、低音の2か所とNoiseの音色も調整した。|`Switchback-Battle-Trio-source.zip` の `original-events.csv` は上記CSVのコピー。展開先で `python3 arrange.py` → `trio-score.json`、`trio-events.csv`、`trio-data.ugk` を**同時に**生成。さらに `python3 render.py` はそのJSONからソフト合成の試聴WAVを作る。|
|NESで確認|Pulse 1＝旋律・合いの手、Triangle＝低音、Noise＝打楽器。Pulse 2のAボタン効果音がこれらを途切れさせないことを確かめた。|正式UGK!ソースと配列 → コンパイラ → PRG / NES ROM → Mesenで試聴・録音。[#1390](https://github.com/kkismd/vtlxx/issues/1390) の再現ZIPはこの段階の記録で、[正式採用PR #1392](https://github.com/kkismd/vtlxx/pull/1392)にソースと独立検査を収録。|
|8分版を採用|主旋律102音の音高・順序・音量・音色を保ち、32音の開始を移動（70音は同じ）。合いの手を22→3音とし、Pulse 1の全105音は12フレーム刻みで入る。TriangleとNoiseは変更なし。|[#1395](https://github.com/kkismd/vtlxx/issues/1395) で試聴承認した8分版JSONを正本とし、同じ変換器・演奏本体でROMを再生成。gateだけを変更した比較版ではない。|

旧 `arrange.py` はこの曲専用の**編曲レシピ**で、編集した `trio-score.json` やCSVを読み戻す変換器ではない。再実行すると3つの出力を上書きする。旧音源を再現する場合だけ、制作ZIPの作業コピーで上記コマンドを使う（ソフト合成にはNumPy・SciPyが必要）。これらの旧スクリプト自体は本リポジトリにはない。ソフト合成WAVはエミュレータ録音でも実機録音でもない。

## 今の編集入口：正本 → 2つの出力

[新しい変換器](../../examples/switchback/music/generate.py)は編曲しない。指定された3声の発音を、絶対時刻表・再生用配列の2形式に書き出す。旧JSONで重複していた音名とタイマー値などは正本で二重管理せず、旧JSONになかった lead / answer などの役割も正本に残した。

`score.json` の `tracks` は各声ごとの発音順。1行が1回の発音で、先頭は全声ともフレーム0。形式は **[音名または打楽器名, span, gate, 役割]**、Pulse1だけは5番目に `pulse_tones` の音色名を付ける。例えば最初のPulse1の `span=12, gate=11` の **gateだけを10**にすると、発音が1フレーム短く、休みが1→2フレームになる。次の音の開始は12のまま。他の声やテンポは変わらない。

- **音の高さ／色：** 音名（例：`D5`、`Eb5`）を変えるとNTSC音源用タイマーを再計算する。Pulseのデューティ比・音量は `pulse_tones` で指定する。Noiseは `noise_hits` の打楽器名・周期番号・フレームごとの音量（最大6段）で指定し、gateはその段数以内にする。
- **時間：** 1拍24、4/4の1小節96フレーム。1イベントは `1 <= gate <= span <= 255`、1声1～255イベント。各声のspan合計が `loop_frames`（正式版1,536）に一致すること。作曲用CSVの `frame` は0始まり、`bar` は1始まり。
- **派生値：** タイマー、音色番号、`rest`（span − gate）や絶対時刻は編集しない。音色番号は各声の初出順、CSVは同時刻ならチャンネル名順で出力する。CSVもUGKもUTF-8・LF。

### 1. コピーで生成・ビルド・試聴

`crates/ugk` で次を実行する。Python 3 標準ライブラリだけで変換できる。ビルドには[サンプルREADMEのツールチェーン](README.md)が別途必要。

```sh
work=$(mktemp -d)
music=examples/switchback/music
cp "$music/score.json" "$work/score.json"
# $work/score.json を編集する。最初は無変更でもよい。
python3 "$music/generate.py" "$work/score.json" --out-dir "$work"
cp examples/switchback/switchback.ugk "$work/"
cargo build --release --locked
target/release/ugk6502 compile "$work/switchback.ugk" --format nes -o "$work/Switchback.nes"
target/release/ugk6502 compile "$work/switchback.ugk" --format prg -o "$work/Switchback.prg"
```

演奏本体は同じフォルダーの `trio-data.ugk` を読む。出力した `Switchback.nes` をエミュレータで起動し、修正箇所・周回境界・A効果音との重なりを聴く。録音条件は[録音手順](README.md)を参照。無変更なら `cmp "$work/trio-data.ugk" examples/switchback/trio-data.ugk` が成功し、PRG/NESのSHA-256も同READMEの値になる。意図した編集後はこれらの値が変わってよい。

### 2. 変更を採用する

採用する編集だけを正本に反映し、その正本から出力したUGK配列を `examples/switchback/trio-data.ugk` に置く。[保管CSV](trio-events.csv)・[音色の期待値](shapes.json)・ROMハッシュは独立検査の基準で、自動更新しない。作業用CSVと保管CSVの差を見て、対象の音・全声の長さ・意図しない変更がないかをレビューする。編曲の意図・試聴結果・実際の新しい発音時刻や音色を照合してから、必要な期待値・ハッシュ・記録だけを別途改訂する。ROMから期待値を逆生成して検証済みとはしない。

```sh
python3 tests/switchback/test_score.py
python3 tests/switchback/probe.py target/release/ugk6502
```

前者は標準Pythonで正本の再生成・gate編集・エラーを検査する。後者は `py65==1.2.0` が必要で、演奏と効果音を独立した期待値と照合する。曲を変えた直後に旧期待値で失敗するのは正常。検査に合わせて無条件に基準をコピーするのではなく、音楽担当と独立レビュー担当が差分を確認する。
