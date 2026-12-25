# #1142 通常16bit式の定数論理シフト（実験 C2）

[実験ADR #1140](https://github.com/kkismd/vtlxx/issues/1140) に沿った 6502 実験。製品 C0 は `07491c238248e9ef3e085e358178c409f34af7d3`、#1141 の統合は `256a9b0a1c77a457af65f43a552831691af10377`（C1）。製品、Rust reference、正式test、旧実験、8bit候補を変更しない。採用判断・カメラ処理全体の比較は本Issueの結果ではない。

## 実装と #1143 への引渡し

C0 に [byte patch](../byte/compiler.patch)（SHA-256 `98e2684ab75f90b84187bcead102712660b6f75825e40de11b9434c42a3f7da9`）、次に [word patch](compiler.patch)（`102bdb7377a5a81c3e3faaca2ebd81491e157c424ffbf5b228592498dbc102ac`）を適用する。C1 と C2 は異なるソースツリー・製品リンクで実行する。通常16bit式の比較の1文字先読みを使い、同じ記号2個だけをシフトと認識。2文字を消費した所から `shift_number` をbyte/wordで共用し、既存整数readerで十進・大文字hex・先行整数名を処理。countは1..15、byteは従来の1..7。word countの区間に限りreaderを厳密なsource transport判定に切替え、正常時直ちに戻す。fatal時はsessionを破棄。通常二項演算では `operator` がcarry clearと旧runtime target、シフトはcarry setと A=0左/1右・X=count を返す。operandは既存LHSを一度評価した後、シフトだけはcountをpushせず専用 `cc_word_shift` を呼ぶ。group/comma/stack seed/alias・左結合、既存のsigned算術と比較は変更しない。

emitterはactive owner/direction/countを確認し、7+4n B全体を1回で予約。既存静的列の先頭7 B（targetの `LDX rt_depth; BNE +3; JMP rt_underflow`）を共用し、続いて左右それぞれの4 Bをn回出力。深さ1..16で `zp-1,X` がtopに一致することを各linkで確認。左はlowのASL→highのROL、右はhighのLSR→lowのROR。分離plane・underflow番地は実targetから解決、target scratch、新runtime helper、count push不要。通常のLHS pushのoverflowや、空seedのunderflowは除去しない。

CPU stack guardは #1141 同様 K=24 / S>=25（監査対象adapter・割込みなし）。operand operator-loopのguardから既存 `JSR operator` 2 B＋従来の比較target退避2 B＋`peek` 呼出込み最大11 Bが同時生存する。shift時は2 Bの退避を回収してから、operator → shift_number → byte_number の既存guardに到達（当該区間のJSRは計6 B）。戻った後のemitterはowner・reserve・raw writeを順に呼び、reader frameと重ならない。再帰・一時PHA・guard前の深い経路を追加しない。後述のコンパイラ全体の実測高水位はguard区間当たりの上限とは別。

## 生成コードと実CPU

正式NES NROM-256、Mesen Agentで実測。シフト本体は生成guard入口から最後のRMW直後まで、手続き本体は先頭から末尾RTS直前まで。後者は内部のpush/store等の呼出と復帰込み、外側のJSR/RTSなし。値stackの要素数、CPU S、旧値、MMIOバスを実行中に観測。測定結果・実番地・opcode・全source/正式ROM digest・ROMと全byte照合したcross出力・リンク実体/segmentは [report.json](evidence/report.json) に収録。

|代表入力|シフトのみ B / cycles|本体 B / cycles|値stack|
|---|---:|---:|---|
|既存topを左1（taken branch跨ぎ）|11 / 19|11 / 19|1→1|
|既存topを右4（非跨ぎ／跨ぎ）|23 / 54、55|23 / 54、55|16→16、旧prefix全要素保持|
|既存topを右8（非跨ぎ）|39 / 102|39 / 102|1→1|
|既存topを左15／右15（非跨ぎ）|67 / 186|67 / 186|1→1|
|`A=B>>4`（非跨ぎ）|23 / 54|35 / 156|2→3→2|
|`A=:($4016)>>1`（非跨ぎ）|11 / 18|26 / 182|2→3→2、対象ポートread 1回|

正常n回は guard 6（跨ぎなら7）＋12n cycles。右4の非跨ぎ配置は**前置の静的列だけ**を足し、同一演算・満杯stack・同じ16値で測定。空の `~=~<<1` はgenerated guard→既存underflow入口が8 cycles、RMW未到達でdepth・両plane・全26 Cellの領域が不変。実行時count pushは生成されず、実際のLHS pushで満杯なら別途overflow=2。右4の最後の値を検査する負対照では、同じ長さ・同じcycleのまま最初のRORの参照planeだけをlow→highに変え、誤りを結果検査で検出した。正常ROMの生成にパッチ済み命令の手書き差替えは使わない。

## コンパイラの常駐量とコンパイル費用

|実リンク|C1→C2実体 B|CODE B|RODATA B|
|---|---:|---:|---:|
|raw（entropyなし）|9,838→9,957|9,742→9,853|79→87|
|sim6502|10,368→10,487|10,163→10,274|81→89|
|NES cross|10,022→10,141|HOST 8,329→8,440|HOST 69→77|

C1比常駐+119 B（CODE +111、RODATA +8）。C0比はC1の+108 Bを含め+227 B。ZP/BSS/arena容量24,576 B・NES target CODE 1,536 B/RODATA 10 B/BSS 527 Bは不変。raw/cross ZP 108 B、sim ZP 134 B（cc65分を含む）。コンパイラの増分を生成アプリのRAM/ROM消費に加えない。

|同じ入力|完成arena B|raw compile cycles C1→C2|cross compile cycles C1→C2|cross compiler HW使用 B|
|---|---:|---:|---:|---:|
|旧全幅コピー `A=B`|59|20,647→20,658|20,741→20,750|21→21|
|旧2項演算 `A=B+1`|73|22,036→22,052|22,129→22,142|24→24|
|C1のbyteシフト `AL=BL>>4`|59|22,098→22,111|22,191→22,201|25→25|

上記3組はC1/C2で実際の完成ROMも一致。各入力には初期化・手続き呼出などを含み、word算術の分岐とコンパイラ配置差も含む。新しい入力 `A=B>>4` のC2は完成arena 86 B、raw/cross 22,848/22,954 cycles、HW使用24/26 B。rawは `fe_compile_only` 入口→呼出元復帰、crossは `nes_cross_entry` →ホスト停止（入力サービスそのものはCPU外）。これらは異なる区間・異なるsourceで、直接の高速化率や全入力上限ではない。実機・Windows native・任意IRQ/NMI位相、実ゲームのフレーム予算は未検証。

## クリーンな再現方法

Linux、Rust/Cargo 1.100.1、cc65 V2.19 (5552824)、Python 3.12、py65 1.2.0、Mesen Agent v0.1.0（MESEN_AGENTに実行ファイルの絶対パス）。cc65は実行ファイルと `sim6502.lib` を同一ビルドから用意。実験ブランチのリポジトリルートから：

```sh
set -eu
base=07491c238248e9ef3e085e358178c409f34af7d3
ex="$PWD/experiments/shift-1139"
tmp=$(mktemp -d)
for v in C1 C2; do
  git worktree add --detach "$tmp/$v" "$base"
  git -C "$tmp/$v" apply --check "$ex/byte/compiler.patch"
  git -C "$tmp/$v" apply "$ex/byte/compiler.patch"
done
git -C "$tmp/C2" apply --check "$ex/word/compiler.patch"
git -C "$tmp/C2" apply "$ex/word/compiler.patch"
python3 -m venv "$tmp/py"
"$tmp/py/bin/pip" install py65==1.2.0
"$tmp/py/bin/python" "$ex/word/verify.py" "$tmp/C1" "$tmp/C2" "$tmp/out"
diff -u "$ex/word/evidence/report.json" "$tmp/out/report.json"
cd "$tmp/C2"
cargo fmt --all -- --check
cargo build --workspace --locked
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
NES_PYTHON=python3 cargo test -p vtlxx --locked --bin vtlxx6502 --test native6502_cli \
  --test sim65_6502 --test mos6502_cli --test mos6502_tty --test sim65_frontend \
  --test sim65_backend --test sim65_negative --test sim65_runtime --test nes_emulator \
  -- --ignored --test-threads=1
```

[verify.py](verify.py) は新しい出力先を要求し、基準から独立した一時git indexにpatchを順に合成、作業ツリーの製品ファイルと照合してからraw/sim/crossの各製品をビルド。実行ファイルのビルドが違えばツールdigestも変化し得る。CLIは107件（正57、不正27、実stack障害2、宣言長/真EOF/先行確定fatal 21）、うち21件は正式native CLIでも同じ出力とstatusを検査。`$FFFF>>4` と `-1/16`、左結合/複合/stack seed、先行名、全byte保持、固定byteの継続、入力ABを一度ずつ読む例を含む。backend直接呼出は3リンク×10件で、reserveとwriteの順・内部引数・範囲外canary・owner、1/15回の残量「全長−1/ぴったり/末尾RTS込み」を識別。NESは3 C1 + 12 C2=15正式ROM（空guardの意図した実行時失敗経路も含む）と別の破棄用負対照。通常CIとpatched compilerの検証は別である。

固定 Rust 1.100.1 の C2 で fmt、locked workspace build、全target Clippy（警告はエラー）、通常workspaceテスト（子再実行を含む418成功表示）を確認した。上記opt-inは直列で244件成功（native CLIの子再実行を含む245表示）：vtlxx6502 29、mos6502 CLI 17/tty 6、native6502 CLI 48、NES 6、sim65_6502 15/backend 23/frontend 75/negative 3/runtime 22。失敗0。
