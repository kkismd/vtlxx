# インデックス付き byte 操作の正式適合・再計測

Issue [#768](https://github.com/kkismd/vtlxx/issues/768) の横断適合、利用文書、正式再計測の記録。仕様は採用 ADR [#763](https://github.com/kkismd/vtlxx/issues/763)、親 Tracker は [#762](https://github.com/kkismd/vtlxx/issues/762)。測定は 2026-12-05、Linux、ca65/ld65/sim65 V2.18、Rust 1.99.0、Python 3.12.3、`mos6502` 0.10.1 で実施した。

## Rust / 6502 適合

`tests/native6502_cli.rs` の同一 source fixture を Rust `Machine` と製品 `vtlxx6502` CLI で別々に実行し、各々を固定期待値と照合する。成功 fixture は通常 memory と共用し、非 zero high byte、index 0/1/255、page crossing、異なる read/store base と index、RHS 評価後の index 変更、Cell 更新、作業値保持を含む。store 先には更新前の値と異なる値を書き、誤った隣接 store 先には別の sentinel を置いて両方を確認する。別 fixture は更新前後で異なる index による read をし、通常 procedure 経由で indexed body を呼び、通常 value-stack sentinel の保持を確認する。README の indexed read/store 例もそのまま実行する。

compile-error fixture は先行 `?=42` を付け、Rust の `SourceError::Compile` と空 output sink、6502 の compile failure と空 stdout を確認する。拒否対象は H / `@` / 裸 register / 即値 / `~` index、小文字 selector、非定数 base、静的 byte 列、未定義整数、空白・括弧・comma の誤り、indexed ALU 右 operand、未初期化作業値、通常 Write 内の byte 操作、未完了 body である。failure 後の破棄済み内部状態は観測しない。

製品 raw link の map 検査は固定 seed 1234・製品と同じ object 構成で `$F000..$F1FF` 全域を対象にする。raw 計測 fixture は `$A000..$A1FF`、`$A500..$A803`、`$B000..$B0FF` と全 linked segment の重複を検査し、service `$FFEF..$FFF2` とも分離する。危険な予約領域への製品実行、実機 bus、IRQ/NMI の保証は主張しない。16 bit wrap と命令 byte/cycle の対応は既存 Rust / NMOS 6502 独立モデルの backend test で確認する。

## 製品 raw link

確定実験 [#755/#758 SHA `9f514adba0974287d97faaa69e48b6914c5caafd`](https://github.com/kkismd/vtlxx/commit/9f514adba0974287d97faaa69e48b6914c5caafd) の `product_sizes.py` を一時展開して実行した。比較対象は issue 指定の基準 main `5310f73e751e9284fd791536714e43c15ee86fcb`、正式 emitter 統合後 `64ee533c3a65bcec97233111bfaf482c06e259c5`、正式 frontend 統合後 `40d27379f3aa536cd7222b782bec551127c707ed`。同じ 13 source、ca65/ld65 V2.18、`VTLXX_RAW`、load `$0200`、service `$FFEF` を使った。

| 段階 | CODE | RODATA | ZP | BSS（arena 含む） |
| --- | ---: | ---: | ---: | ---: |
| 基準 main | 7,557 B | 50 B | 108 B | 29,299 B |
| 正式 emitter 後 | 7,628 B | 50 B | 108 B | 29,299 B |
| 正式 frontend 後 | 7,760 B | 50 B | 108 B | 29,302 B |

frontend 統合による基準 main からの差は CODE +203 B、BSS +3 B。RODATA、ZP、arena は不変。値は hard limit ではなく、測定条件を揃えた比較記録である。

## 実生成 workload の再計測

同じ確定実験の `measure.py` / `cycles.py` / `cycles.rs` を一時展開し、正式 frontend を含む現在の製品 raw image を計測した。runner の一時 `Cargo.toml` には親 workspace と分離する空の `[workspace]` を加えた。13 source、load `$0200`、service `$FFEF`、`mos6502` 0.10.1 を使用。生成 image と計測用 label だけを加えた image の byte 一致、全出力、全 Cell、隣接保持を確認した。行32 byte は出力 `$B000..$B01F` と sentinel `$B020..$B021`、列30 byte は `$B000..$B01D` と sentinel `$B01E..$B01F` を照合する一時期待値差分を加えた。row/col の通常、byte、固定展開の6方式すべてで sentinel の2 byte を含む全34/32 byteを検証した。列帯も出力直後2 byteを検証する。列帯は異なる2窓で地形 ID が変わる fixture、属性更新は4 quadrant 全てで対象 bit が実際に変わる fixture を使った。

| workload / 方式 | main cycles（RTS 含む、JSR 除く） | body B | 全生成 B | source B | compile cycles |
| --- | ---: | ---: | ---: | ---: | ---: |
| 行 32 B / 通常 16 bit index 更新 | 24,880 | 32 | 174 | 132 | 42,584 |
| 行 32 B / byte index 更新 | 14,112 | 65 | 167 | 141 | 45,414 |
| 行 32 B / 4個固定展開 | 5,196 | 257 | 359 | 395 | 113,087 |
| 列 30 B / 通常 16 bit index 更新 | 23,374 | 32 | 174 | 132 | 42,584 |
| 列 30 B / byte index 更新 | 13,279 | 65 | 167 | 141 | 45,414 |
| 列 30 B / 4個固定展開・端数別 body | 4,375 | 257 + 193 | 559 | 670 | 187,416 |
| 2窓跨ぎ列帯 30 B | 24,028 | 54 × 2 | 263 | 250 | 76,499 |
| 動的 palette 属性 4件 | 4,794 | 26 × 4 | 637 | 544 | 172,671 |

body B は手続き本体、全生成 B は呼出し・追加 RTS を含む arena 使用量。全 runtime は main に setup 等を加えた別区間で測定した。行方式は main +53 cycles、列方式は +53 cycles、列固定展開は +65 cycles。2窓跨ぎ列帯では +65 cycles、属性4件では +89 cycles。compile cycles は compile 区間であり runtime に含まない。外部 JSR は main cycles に含めない。

### arena、stack、論理 RAM 配置

リンク済み監査は成功し、compiler arena は 24,576 B、今回の最大生成 workload（属性4件）は 637 B。frontend selector の静的最大一時 stack 使用量は18 B（4 JSR、live PHA 1 B、peek 9 B）、K stack は24 Bで成功条件は entry S>=25。entry framing/constants は19 B以下で従来上限を維持し、emitter の追加最大は2 B。conditional runtime stack bound は145 Bを維持する。実 workload の sim65 観測は phase順 startup/compile/setup/runtime/return で、`stack_s_start=[FF, FD, FD, FB, FD]`、`stack_s_min=[FD, E3, FB, F1, FD]`。window fixture の compile 最小 S は E6。静的上限と fixture 観測値は別の検査結果である。

fixture の論理 RAM 配置は以下の通り。map は `$A000..$A0FF`、window map は `$A000..$A1FF`。row tables は `$A500..$A503` / `$A600..$A603`、column tables は `$A500..$A503` / `$A700..$A703`。row 出力32 Bは `$B000..$B01F`、column 出力30 Bは `$B000..$B01D`。window band は map 512 B、table 領域 `$A500..$A703`、出力 `$B000..$B01D`。属性4件は palette arrays `$A500/$A600/$A700/$A800` 各4 B、shadow/output `$B000..$B01F`。raw link の RAM safety 検査は `$A000..$A1FF`、`$A500..$A803`、`$B000..$B0FF` の各全範囲と全 linked segment を対象にし、service `$FFEF..$FFF2` と非重複である。

比較の参考として、#754 の[計測記録](https://github.com/kkismd/vtlxx/issues/754#issuecomment-7333222225)は基準 SHA `5310f73e751e9284fd791536714e43c15ee86fcb`、ca65/ld65、`mos6502` 0.10.1、IRQ/NMI なし、行 y=3 / 列 x=3、stride16 map、procedure entry から RTS まで（JSR 除外）という条件で、通常16 bit fixture の行 56,576 / 列 53,089 cycles、別の procedure split fixture は67,136 cyclesを記録している。これは上表の indexed 構文を使う「通常 16 bit index 更新」行とは異なる fixture であり、今回再測定した値ではない。実フレーム期限、分割再開、dirty 管理、動的座標、ゲーム処理、IRQ/NMI、実機 PPU/bus 費用は未測定で、ゼロや保証として扱わない。

## 再現コマンド

Issue 指定の確定実験から `measure.py`、`cycles.py`、`cycles.rs`、`product_sizes.py`、`audit.py` を一時展開する。`product_sizes.py` の emitter revision は issue 指定の `64ee533c3a65bcec97233111bfaf482c06e259c5` に合わせる。`measure.py` の一時 runner には上記 workspace 分離行を加え、row/col の二つの隣接 sentinel を確認するため `cycles.rs` 初期化と期待値に一時差分を加える。この差分は測定後に破棄し、正式 source tree には含めない。

```sh
python3 docs/research/byte-index-poc/product_sizes.py /tmp/vtlxx-768-sizes
python3 docs/research/byte-index-poc/measure.py /tmp/vtlxx-768-measure
python3 docs/research/byte-index-poc/audit.py
```

正式手順では三つの出力先が未作成であることを確認して実行する。
