# #1039: 8bit 代入の先頭で静的 byte 配列を読む実験

ADR #1038 の実験実装。基準 A は #1037 の実験マージ `15864fb800da402ed4df32676875cbb87871a674` にある `shared-choose-1014` のゲーム B と、その累積コンパイラ（最後の差分は `static-byte-read-1006/compiler.patch`）。B は同じゲーム・同じコンパイラに本ディレクトリの `compiler.patch` だけを追加する。新構文をゲームに適用すること、正式採用、Rust 処理系への移植は範囲外。

## 生成契約

通常・固定手続きの byte RHS の**先頭**に限り、`.DATA(TL)`、`.DATA(223)`、`.DATA(.IX)` などを受け付ける。名前は一度だけ引き、整数なら従来の byte seed、静的列なら既存の byte storage operand 規則で添字を解決する。参照時点で完成している列の payload address と全幅 length を emitter に渡す。bare Cell、一般式、~、空添字、余分な operand、ALU の右 operand は拡張しない。読み出した A は、従来の byte ALU と store の入力になる。

| 添字・長さ | seed 命令（後続 ALU/store 除外） | bytes |
|---|---|---:|
| 固定・範囲内 | LDA abs（アドレスに全幅で加算済み） | 3 |
| selector、長さ 1..255 | LDY zp / CPY #len / BCC +3 / JMP bounds / LDA abs,Y | 12 |
| selector、長さ 256 以上 | LDY zp / LDA abs,Y | 5 |
| 空列または有効な byte 固定添字が列外 | JMP bounds | 3 |

すべて、active owner と全命令分の空き容量を確認してから最初の byte を書く。bounds は既存 runtime fatal (7)。後続文法を飛ばさず、不正な式は実行前の compile fatal。添字定数自体が byte 範囲外なら compile 側のエラーで、実行時の列境界とは区別する。値スタックと X は使わず、selector は Y を scratch とする。失敗時は代入前に停止。新しい実行時データ・IR はない。

## 再現

リポジトリルートで Python 3、Git、Rust/Cargo（今回 1.100.1）、cc65 V2.19（5552824）、固定の Mesen Agent v0.1.0 が必要。先行実験と同じ cc65 ソースツリー・ビルド済みツールを使う。PATH に cargo と cc65 の bin を追加し、`CC65_HOME` は cc65 のルート、`MESEN_AGENT` は実行ファイル、`MESEN_ARCHIVE` は配布アーカイブ（SHA-256 bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2）に設定する。

```sh
out=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 experiments/static-byte-seed-1006/run_seed.py "$out"
diff -ru experiments/static-byte-seed-1006/evidence "$out/evidence"
cargo clippy --workspace --all-targets --locked -- -D warnings
```

個別には runner の末尾に A / B / report を指定できる。report は両方の build/測定出力を使い境界・構文・microprobe・raw/NES CLI を実行する。出力全体には sources、link map、ROM、trace、生成命令と PC 別計数を含む。証跡は再生成可能な比較用の抜粋。将来この B を使う場合は `run_seed.build('B', d)` と `run_seed.game('B')` を使い、コンパイラ差分を落とさないこと。

## 検証と結果

- `values.csv`: payload を独立に定義し、長さ 0/1/224/255/256/257、境界 223/224・254/255、selector 上下・literal・名前定数、通常/固定、alias と後続 ALU、深さ 0/16 を含む計 288 条件。成功時は相方 byte・他 Cell・既存 prefix、失敗時は代入前の値・prefix を検査した。
- `syntax.csv`: 50 条件。未定義・前方・型違いの名前、禁止添字、不正終端、余剰 operand、ALU 右側、範囲外のあとに不正な構文がある場合、固定 ~ の初期化前後等を区別。整数 seed/byte storage/条件の既存経路と、16bit の静的列 read が従来どおり実際に push して満杯で overflow になることも対照に含めた。
- `tails.csv`: emitter を直接呼ぶ 24 条件。owner 無効、各 template の必要量 −1/ちょうど/+1、失敗時の未変更領域、終端を置けない未完成手続きの非公開、既存の最初の fatal を検査。正常 code は X に poison を入れて実行し、期待 A・X 保持・Y の役割・深さ 16 の維持を確認。bounds 経路は正常な continuation に戻らないことを確認。
- `micro.csv`: sim65 で同じ上位 byte を保持する対照 `T=(T&$FF00)|.DATA(idx)` と B の `TL=.DATA(idx)` を比較。手続き入口から RTS の直前まで（呼出し、RTS、compile を除く）。B の固定は 5 B/7 cycles、短い列の selector は 14 B/15–16、長さ 256 以上の selector は 7 B/10–11。固定時の address 繰上りは cycle 増なし、動的 abs,Y の実測ではページ跨ぎが +1。A は長さ 1/224 で 64 B/507–509、256 で 57 B/502–504、257 で 51 B/601–602。値スタックと CPU スタックの窓内使用量は A が 2 Cells/4 B、B が 0/0。これはゲームの短縮量ではない。
- `target.csv`: 実 CLI の raw/NES 両方で新 seed を含む固定手続きを生成。長さ 2 の添字 1 は $6DFF、添字 2 は status 7。NES は Mesen で失敗時の $6DA7 維持を確認し、raw は正常出力または status 7 での途中停止を確認。bounds JMP は両ターゲットそれぞれのリンクアドレス。
- `roms.csv` / `sim.csv` / `nes.txt` / `timing.csv`: 未変更の実ゲーム。A/B とも sim65 14 ケース・22 更新＋死亡優先、正式 NES 各 18 条件。A の 18 source/ROM は #1037 B と一致。今回の B も全 source/ROM、検査対象出力、PC 別計数が一致した。通常 **12,386**、ピーク **22,192** cycles（ピーク実時間 22,252 から NMI 60 を除外）。生成ゲーム 3,635 B、shell 191 B、driver 88 B、arena 4,812/24,576 B は不変。
- `segments.csv` / `images.csv` / `resources.csv` / `compile.csv`: raw/sim65 CODE と NES HOST_CODE は **+245 B**（NES 8,283→8,528）。NES TARGET_CODE は 1,656 B 不変、target code/rodata の hash 同一。常駐 RAM 増分 0。10,865 B 入力の compile だけは 7,379,164→7,380,140 cycles（+976）、出力 hash・入口/最小 SP 不変。

新 seed を使わないゲームの tick を短縮した結果ではない。描画・音声込みのフレーム予算、実機、割込みの全位相、すべてのソース・ヒープ配置は検証していない。
