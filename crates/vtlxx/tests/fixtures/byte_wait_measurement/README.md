# 実験限定 bit 待機の計測（#752）

ca65/ld65/da65、Python 3、Rust、`mos6502` 0.10.1 の offline cache と git object `8fb6cb91abf826293d46043c5f0c1f64c3ef0f0e` が必要。割込みなし、mos6502 の論理アクセスであり、実機バスや PPU の検証ではない。実 MMIO は使用しない。

```sh
python3 crates/vtlxx/tests/fixtures/sim65/measure_byte_wait_versions.py /tmp/vtlxx-752-map
python3 crates/vtlxx/tests/fixtures/byte_wait_measurement/compare.py
cargo test -p vtlxx --test sim65_frontend byte_wait_source_clear_then_set_same_address -- --ignored --nocapture
VTL752_INTEGRATED=1 bash crates/vtlxx/tests/fixtures/byte_wait_measurement/reproduce747.sh /tmp/vtl747-integrated
```

最初の command は main `5310f73e751e9284fd791536714e43c15ee86fcb`、#751 merge `1e2b0a14256748ca45fb6be096ed6c128995c328`、作業木をそれぞれ全 source から raw link し、map、labels、逆アセンブルを保存する。#747 対照の厳密な再現には同 main SHA の checkout 上で `reproduce747.sh` を `VTL752_INTEGRATED` なしで実行する。出力先は未使用 directory とする。この script は #747 最終報告の再現手順を保存し、PPU fixture の Cell A 最終値を assert し、統合版 source を追加した。

同一構成で CODE は main 7557、#751 後 7663、統合作業木 7769 B。RODATA 50、BSS 29299、ZEROPAGE 108 B は不変。arena 24576 B は BSS 内。統合作業木で BSS 末尾 $930E、対象の $A000〜$A002 と非重複。map は対象 build ごとに再確認する。

| actual source | source / 生成全体 B | compile cycles | 1 / 2 / 4 回目成立、JSR と RTS 込み | read 間 | 最終 read→write 1 / 2 |
|---|---:|---:|---|---|---|
| #747 最良、main | 92 / 71 | 31645 | 208 / 381 / 727 | 170、以降 173 | 174 / 180、反復後 177 / 183 |
| 統合版、set 待機 | 57 / 40 | 18847 | 46 / 57 / 79 | 11 | 24 / 30 |

両者とも入力列 0…0、$40、後続 write $A002=1,2 と Cell A=0 を照合。統合版は raw 値を明示的に `~=~&0` で 0 にして Cell を揃えるため、作業値を保持した状態の意味論は同一ではない。実行時値はこの配置と入力に限定される。

actual source の連続待機 `*=$A000,$40,0 *=$A000,$40,1` から生成した 29 B の owner を $0300 に配置して実行するテストは、同一 address の入力 $C0,$80,$80,$C0 と $A002 への write 1,2 を順に検証する。前 frame の $C0 では clear が成立せず、$80 の後にのみ set を待つ。read 完了間隔は 11 / 12 / 11 cycles、最後の read 完了から write 完了までは 14 / 20 cycles。値は生成コードと mos6502 による論理観測であり、実機 PPU の検証ではない。

`compare.py` は別の assembly fixture と独立命令モデルで同じ clear→set 入力、write 1,2 と別の Cell=42 を比較する。raw は各待機の成立直後に TXA を実行する #750/#751 基準方式である。raw / masked / BIT 無効化の snapshot はそれぞれ $C0 / $40 / 未更新 $55 であり、同じ意味論ではない。JSR/RTS 込みは 83 / 71 / 60 cycles、crossing 配置では 84 / 72 / 61、生成量 39 / 35 / 29 B。raw の read 間隔は 11 / 12 / 11、$80FC 配置では 12 / 12 / 11 cycles。成立 read→2 write は 27 / 33 cycles。配置 $80FC の最初の branch で page crossing が発生する。比較 fixture は snapshot と Cell を別途格納するため、上記 actual source の write までの費用とは直接比較しない。

stack audit: `byte_stmt` guard から `byte_expect` → `byte_require_input` → `peek` は、それぞれの JSR 6 B、PHA 1 B と peek 内既存上界 9 B で最大 16 B。`byte_number` は入口で再度 guard し、`read_raw16` → `parse_literal` → `peek` は JSR 4 B、PHA 2 B、peek 内 9 B で最大 15 B。`cc_byte_wait` は caller と leaf helper の JSR 各 2 B で最大 4 B、失敗は `session_backend_error` → `session_abort` で保存した S に戻り RTS、追加 push はない。linked label と逆アセンブルは上記 map command で保存する。既存 K=24 / S>=25 を維持し、IRQ/NMI は対象外。
