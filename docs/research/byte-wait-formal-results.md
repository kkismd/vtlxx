# 固定8bit手続きの専用待機：正式適合と再計測

[#809](https://github.com/kkismd/vtlxx/issues/809)、親 [#795](https://github.com/kkismd/vtlxx/issues/795)、採用 ADR [#796](https://github.com/kkismd/vtlxx/issues/796)。測定対象は main `6d0a8b3458198530d88f014532f2dd803a234a26`、比較基準は `1ee32ca614817b65c3fad62fc6b2cd60c972074f`、emitter 統合後は `fe28a5f20508f81515e64460a993db7c84b3ec65`。2026-12-05、Linux、ca65/ld65 V2.18、Rust 1.99.1、Python 3.12.3、`mos6502` 0.10.1 で測定した。以下の実測値は旧実験結果の転記ではない。

## Rust / 6502 横断適合

`native6502_cli` の同一 source を Rust `Machine` と製品 CLI で別々に実行し、それぞれ独立した期待出力 `65,65,19,55,19,66;192,65,34,66,34,193,4660,77,1234` と照合する。named 整数、複数 bit の any-set、mask 外 bit を含む raw 値、非 zero の clear 成立、未初期化の入口、後続 ALU/store、indexed と Cell、非対象メモリ・stack を含む。indexed store 先は待機元と異なり、各回の sentinel 99 / 88 から 19 / 34 への更新を直接確認する。indexed read は別アドレスの 55 / 66 を読み、直前の作業値 19 / 34 と区別する。再呼出しの結果を `;` で区別するため、以前の結果の再利用も検出できる。反転した条件による無期限待機は Rust 子プロセスの時間制限、6502 の cycle limit で有限観測する。

負例は mask 0/256、condition 2/257、前方の整数名、静的 byte 名、余剰 operand、通常 body、未完 body などを含む。それぞれ先行出力を置き、両製品が compile error を返し外部出力が空であることを確認する。mask や condition の切捨て、通常 body への構文漏出、失敗前の runtime 開始を検出できる。固定 seed 1234 の製品 link map に対し、既存 frontend test が `$F000..$F1FF` 全域と全 linked segment の非重複を確認する。該当範囲は CPU stack `$0100..$01FF` と service `$FFEF..$FFF2` にも重複しない。

Rust private helper の入力列は any-set `$80,$81,$FF` から `$81` を2 read、clear `$C0,$41,$80,0` から `$80` を3 read で返すことを検証し、成立後の再読と masked 値の返却を区別する。6502 backend の actual 命令 fixture は動的 read 列、有限 step、page crossing、アドレス範囲を検証し、frontend fixture は実生成 owner の read/write と clear→set を検証する。Rust の静的 RAM 自体では外部変化を再現できない。

## raw 製品の領域

各版の13 source とその版の config を `VTLXX_RAW`、load `$0200`、service `$FFEF` で link した。arena は BSS に含む。

| 版 | CODE | RODATA | BSS | ZEROPAGE | arena |
| --- | ---: | ---: | ---: | ---: | ---: |
| 基準 | 7,750 B | 50 B | 29,302 B | 108 B | 24,576 B |
| emitter 後 | 7,856 B | 50 B | 29,302 B | 108 B | 24,576 B |
| frontend 後 | 7,962 B | 50 B | 29,302 B | 108 B | 24,576 B |

統合版 map は ENTRY `$0200..$0210`、CODE `$0211..$212A`、RODATA `$212B..$215C`、BSS `$215D..$93D2`、ZEROPAGE `$0000..$006B`。workload の `$A000..$A002` はそれら、CPU stack `$0100..$01FF`、service `$FFEF..$FFF2` と重複しない。基準版の BSS 末尾は `$92FE`。この配置は論理 RAM の検査であり物理 bus の検証ではない。

## 実生成コードの workload

[#747](https://github.com/kkismd/vtlxx/issues/747) の set 待機 fixture と、[実験の再現手順](https://github.com/kkismd/vtlxx/blob/e7d0ee3e68331dee32fb64bcfd72c39ff36f310d/crates/vtlxx/tests/fixtures/byte_wait_measurement/README.md) を用い、各版の実 compiler が生成した code を `mos6502` で実行した。計測用 label のみを加えた image と製品 image の byte 一致を確認する。入力 `$A000` の 1、2、4 回目の read でそれぞれ `$40`、それ以前は 0 とし、read 回数と順序、続く `$A002` への 1、2 の write、Cell A=0 を独立期待値で確認した。各実行は 500,000,000 cycle の上限と外側の 180 秒の制限を設けた。

| 版・方式 | source B | body B | 全生成 B | compile cycles | runtime cycles（1 / 2 / 4回目成立） |
| --- | ---: | ---: | ---: | ---: | --- |
| 基準・従来方式 | 92 | 14 + 11 + 26 | 71 | 31,829 | 208 / 381 / 727 |
| 統合版・従来方式 | 92 | 14 + 11 + 26 | 71 | 31,853 | 208 / 381 / 727 |
| 統合版・専用待機 | 57 | 28 | 40 | 19,012 | 46 / 57 / 79 |

全生成量は owner 間の framing と呼出しを含む arena 使用量。runtime は対象 procedure への JSR と RTS を含み、compile は別区間。従来方式の read 間隔は初回 170、以降 173 cycles、成立 read から write 1/2 までは即時成立で 174/180、反復後 177/183 cycles。専用待機は read 間 11、成立 read から write 1/2 まで 24/30 cycles。観測位置は対象命令の開始時で、各 read と write が同じ4-cycle絶対 addressing のため差は完了時でも同じ。今回の専用待機 branch は page crossing しない。専用方式は raw snapshot を `~=~&0` で明示的に0化して Cell を揃えており、作業値の意味は従来方式と同一ではない。

実生成した同一 address clear→set の別 fixture は `$C0,$80,$80,$C0` の4 read と write 1,2 を検証し、29 B、read 間 11/12/11、最後の read→write 14/20 cycles だった。上表とは別 fixture である。独立 assembly 比較では raw/masked/BIT の snapshot が `$C0/$40/$55` と異なり、39/35/29 B、JSR/RTS 込み 83/71/60 cycles。`$80FC` 配置で最初の taken branch が page crossing すると各 +1 cycle、raw の read 間は 12/12/11 となる。これは生成 compiler の比較ではなく、snapshot と Cell の追加格納も含む別 fixture である。

NTSC の約113.67 CPU cycles/走査線は評価目標であり実機保証ではない。IRQ、NMI、DMA、実機 PPU、物理 bus は未検証。Rust の通常 RAM は外部変化しないため、動的 read 列は6502 fixture と Rust private helper の有限観測で確認する。

## stack

統合版の guard は K=24 B、entry S>=25。`byte_stmt` から `byte_expect` → `byte_require_input` → `peek` は JSR 6 B、PHA 1 B、peek 内上限 9 B で16 B。`byte_number` は再 guard 後 `read_raw16` → `parse_literal` → `peek` の JSR 4 B、PHA 2 B、peek 内 9 B で15 B。`cc_byte_wait` と leaf helper は caller と内部 JSR 計4 B、fatal 経路は保存した S に復帰する。これは静的上界であり、実 workload の観測最小値とは別である。統合版の従来方式の phase 順 startup/compile/setup/runtime/return の S 最小値は FD/E7/FB/F3/FD、専用方式は FD/E9/FB/F7/FD。guard の閾値と fatal 復帰は既存 actual frontend fixture でも確認した。

## 再現

以下は repository root で実行する。`/tmp/vtlxx-809-*` の出力先は事前に存在しないものを使う。二つの git object `e7d0ee3e68331dee32fb64bcfd72c39ff36f310d` と `8fb6cb91abf826293d46043c5f0c1f64c3ef0f0e`、ca65/ld65、`mos6502` 0.10.1 の offline cache が必要。workload script は全比較 fixture を実行し、対象の `poll_ppu` と `poll_newppu` を出力する。

```sh
python3 crates/vtlxx/tests/fixtures/sim65/measure_frontend_wait.py 1ee32ca614817b65c3fad62fc6b2cd60c972074f fe28a5f20508f81515e64460a993db7c84b3ec65
python3 crates/vtlxx/tests/fixtures/sim65/measure_frontend_wait.py fe28a5f20508f81515e64460a993db7c84b3ec65 6d0a8b3458198530d88f014532f2dd803a234a26
mkdir -p /tmp/vtlxx-809-script /tmp/vtlxx-809-base /tmp/vtlxx-809-current
git show e7d0ee3e68331dee32fb64bcfd72c39ff36f310d:crates/vtlxx/tests/fixtures/byte_wait_measurement/reproduce747.sh > /tmp/vtlxx-809-script/reproduce747.sh
git show e7d0ee3e68331dee32fb64bcfd72c39ff36f310d:crates/vtlxx/tests/fixtures/byte_wait_measurement/compare.py > /tmp/vtlxx-809-script/compare.py
git archive 1ee32ca614817b65c3fad62fc6b2cd60c972074f | tar -x -C /tmp/vtlxx-809-base
git archive 6d0a8b3458198530d88f014532f2dd803a234a26 | tar -x -C /tmp/vtlxx-809-current
# repo_git は本 checkout の絶対 git directory
repo_git=$(git rev-parse --absolute-git-dir)
(cd /tmp/vtlxx-809-base && timeout 180 env GIT_DIR="$repo_git" bash /tmp/vtlxx-809-script/reproduce747.sh /tmp/vtlxx-809-base-result)
(cd /tmp/vtlxx-809-current && timeout 180 env GIT_DIR="$repo_git" VTL752_INTEGRATED=1 bash /tmp/vtlxx-809-script/reproduce747.sh /tmp/vtlxx-809-current-result)
python3 /tmp/vtlxx-809-script/compare.py
cargo test -p vtlxx --lib wait_reads_until_first_match_and_retains_raw_byte
cargo test -p vtlxx --test sim65_backend byte_wait -- --ignored
cargo test -p vtlxx --test sim65_frontend byte_wait -- --ignored
cargo test -p vtlxx --test native6502_cli byte_wait_sources_match_reference -- --ignored
cargo test -p vtlxx --test sim65_frontend byte_wait_source_clear_then_set_same_address -- --ignored --nocapture
cargo test -p vtlxx --test sim65_frontend byte_wait_guard_threshold_and_fatal_return -- --ignored --nocapture
```
