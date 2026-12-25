# #1141 通常・固定8bit式の定数シフト（実験C1）

製品基準 C0 は `07491c238248e9ef3e085e358178c409f34af7d3`。#1139 の静的予想ではなく、#1140 の実験限定契約に基づき、C0 に [compiler.patch](compiler.patch) を適用した C1 を実際にアセンブル・リンクして調べた。Rust の言語仕様、製品、他の実験には適用しない。count=0 は採用していない。正式採用の判断でもない。

## 測定結果

|生成本体（外側の呼出・末尾の RTS を除く）|本体 B|シフトのみ cycles|本体 cycles|
|---|---:|---:|---:|
|C0、C1 共通 `AL=BL`|4|なし|6|
|C1 `AL=BL<<1`|5|2|8|
|C1 `AL=BL>>4`|8|8|14|
|C1 `AL=BL<<7`|11|14|20|
|C1 カメラ商の4文|26|2箇所、各4命令|42|
|C1 固定手続き、indexed read → shift → indexed store → 固定store → Cell|19|4命令|30|

正式 NES ROM を Mesen Agent で実行。単文は本体先頭から RTS 直前までと、実際に ASL/LSR を実行した区間を別に観測。1/4/7 回のシフト部分は 1/4/7 B で、上の単文では別途 `LDA zp` と `STA zp` の計 4 B / 6 cycles が必要。全fixtureで本体の SP は入口と同じ $F9、値stack は深さ2のまま（$1357, $BEEF）。固定手続きは $4016 を1回読み、$2003 を順番に2回書くこと、両方の値と最終Cellを実バスで照合。8bit結果は同一ソースの Rust 実行による期待ではない。

商の4文は `NL=KL>>4 TL=KH<<4 NL=NL|TL NH=0`。K=$02AF、N=$FE38、T=$7D14 で実行し、K は不変、N=42、T=$7D20。TL が scratch。これは 0..768 向けの商を求める断片で、clamp・カメラ全体・表引きとの比較は含まない（#1143）。

|実際にリンクした構成|C0→C1 実体 B|CODE 内訳の変化|
|---|---:|---|
|mos6502 raw、entropy未取得|9,730→9,838|CODE 9,634→9,742|
|sim6502 CLI|10,260→10,368|CODE 10,055→10,163|
|NES cross（hostとtargetを含む）|9,914→10,022|HOST_CODE 8,221→8,329、TARGET_CODE 1,536 のまま|

常駐compilerは各 +108 B。RODATA、ZP、BSS、生成arenaの容量 24,576 B はすべて不変（実アドレスと内訳は [report.json](evidence/report.json)）。NES target RODATA は10 B、TARGET_BSS 527 B、共有 ZP 込み 108 B、HOST_BSS 4,227 B。コンパイラだけが変わるためカメラの実行時RAMを増やさない。

同じ初期化・呼出・観測用書込みを含むソース全体を計測。生の NMOS CPU 観測は raw が `fe_compile_only` 入口→呼出元復帰、cross が `nes_cross_entry`→ホスト停止で、仮想入力サービス自体には時間を加算しない。区間・入口 SP が異なるため両構成を直接比較しない。cross の生成arenaは、同じソースを正式CLIがパッケージしたROMと全バイト照合した。

|全source|raw compile cycles|cross compile cycles|cross HW使用 B（入口SPからの最大下降）|arena B|
|---|---:|---:|---:|---:|
|C0 旧文 `AL=BL`|33,896|33,989|20|104|
|C1 同一旧文|33,902|33,999|20|104|
|C1 右4|34,868|34,964|25|108|
|C1 商4文|42,289|42,380|25|126|

旧文のROMは digest まで一致。既存ソースのcompile費用には演算子判定追加とリンク配置による差が含まれる。追加shift源の数値は異なる入力全体であり、同一入力の高速化率ではない。raw の HW使用は旧文18 B、追加源23 B。Windows ネイティブ、実機、全 IRQ/NMI 位相、ゲーム全体は未測定。

## #1142 への引渡し

パッチ SHA-256: `98e2684ab75f90b84187bcead102712660b6f75825e40de11b9434c42a3f7da9`。変更は frontend/basic.s と compiler/emitter.s だけ。共通 `byte_operators` の現在の lookahead が < または > のときだけ `shift_count`。入力 A は1文字目（未consume）、X は上限**排他**（byte=8）。2個目は隣接・同方向必須。整数解析は既存 `byte_number → read_raw16`、結果の高位ゼロ・low 1..上限未満を検査して A=0左/1右、X=count を返す。名前lookupを跨ぐ direction/上限に既存 `byte_operation/byte_index_temp` を使用。固定storeの宛先・index、通常代入先、固定body初期化には触らない。次段で比較側が1文字目をすでに消費している入口から流用する場合、上記未consume前提と lookahead を照合すること。

`cc_byte_shift` はそれぞれ emitter 所有 scratch に退避し、active owner と direction/count を検証、実長 n を1回だけ予約し、n 個の $0A / $4A を出力。出力関数は A 保持、Y は変わる。通常 ALU のアドレス種別には追加していない。RTL 新設・値stack guard追加なし。固定 `~` はRHS完成後の値、通常文は保持しない。CPU stack guard は既存 `byte_operators` と `byte_number` を維持。1文字目判定後の `shift_count`→`byte_expect` は従来の最大16 B に JSR 1段=2 B を加えた18 B、guard境界間の K=24 B を超えない。count reader と emitter の各呼出しは直列で、compiler全体の入口から測った HW使用量とは区別する。

## 再現

Linux x86-64、Python 3.12、py65 1.2.0、固定 Rust/Cargo 1.100.1、cc65 V2.19 tag（ツール表示 V2.18 Git 5552824）、Mesen Agent v0.1.0。ca65/ld65/sim65 と cargo が PATH にあること。MESEN_AGENT は [正式NES runner](../../../crates/vtlxx/tests/fixtures/nes/README.md) 用の実行ファイルの絶対パス。各バイナリのdigestは証跡にある。パッチの外に基準と候補を分け、例としてこの実験ブランチのリポジトリルートから実行する。

```sh
set -eu
base=07491c238248e9ef3e085e358178c409f34af7d3
ex="$PWD/experiments/shift-1139/byte"
tmp=$(mktemp -d)
git worktree add --detach "$tmp/C0" "$base"
git worktree add --detach "$tmp/C1" "$base"
git -C "$tmp/C1" apply --check "$ex/compiler.patch"
git -C "$tmp/C1" apply "$ex/compiler.patch"
python3 -m venv "$tmp/py"
"$tmp/py/bin/pip" install 'py65==1.2.0'
# Set MESEN_AGENT, cc65 PATH, and Rust 1.100.1 before running.
"$tmp/py/bin/python" "$ex/verify.py" "$tmp/C0" "$tmp/C1" "$tmp/out"
diff -u "$ex/evidence/report.json" "$tmp/out/report.json"
cd "$tmp/C1"
cargo fmt --all -- --check
cargo build --workspace --locked
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
NES_PYTHON=python3 cargo test -p vtlxx --locked --test native6502_cli --test sim65_backend --test sim65_frontend --test sim65_negative --test sim65_runtime --test nes_emulator -- --ignored --test-threads=1
```

`verify.py` は **空の新しい出力パス**を要求する。失敗時の生成実体・ROM・リンクmap/label・ソース・Luaは作業場所に残る。ツールバイナリのビルドが異なるとそのdigestは変わりうるため、それだけの差を測定差と混同しない。製品の既存CIと、この隔離した patched build は別の検証である。

* `cases.py`: sim6502 CLI 正例35・負例30・framing/first-fatal 15件。左右、境界、整数名、左結合、固定raw読み/書き、static/storage seed、他方byte、満杯の16個を異なる値で積んで全数pop検査。代表10件は正式 native CLI からも同じ観測。既存比較・bitwait等の回帰には既存テストを併用。
* `machine.py`: 実リンクしたbackendの直接呼出し10件。owner/方向/上下限、1/7回の残容量 n−1/n/n+RTS。メモリバスと予約入口を観察し、妥当時のみ一括予約し、成功後だけ生成範囲へ書く順序・内容・arena外canaryを確認。予約失敗と後続RTS不足を分離し、破棄後のrollbackは要求しない。
* `verify.py` / `observe.lua`: C0 1件、C1 6件の正規ROMでCPU本体と副作用を計測。右4 ROMの最初のLSRだけを同じ1 B・2 cyclesのASLへ置換した**破棄用負対照**は、速度ではなく `shift result` で期待どおり失敗。正常結果に手書き置換は使わない。

固定環境で fmt / locked build / Clippy（全target・警告をerror）成功。通常 workspace test は418件成功表示。候補の opt-in は native CLI 48、sim65 frontend 75 / backend 23 / negative 3 / runtime 22、NES 6、計177件（子プロセスによる同一テスト再実行を含めると178表示）、失敗0。通常テストの418表示にも子実行1件を含む。各種別を明示選択して実行し、空選択を合格と扱っていない。
