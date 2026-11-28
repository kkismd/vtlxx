# 製品リンクの計測

実装 commit `b20ecac3f44355fdf149cebb996596d7d6449510` の clean tree で
再計測した。測定した `basic.s` の
SHA-256 は `268f74c43935f2fabcab54e20e70c583bb9681de025b18ce41b28a8785d745b3`。
再現手順・出力の保存方法は [README](README.md) を参照。ca65 / ld65 は
V2.18 Ubuntu 2.19-1、probe なしの製品 raw link を使用した。

| 項目 | 基準 main | emitter 統合 | frontend 統合 | 基準からの差 |
| --- | ---: | ---: | ---: | ---: |
| CODE | 6876 | 7106 | 7713 | +837 |
| RODATA | 40 | 50 | 50 | +10 |
| ZEROPAGE | 108 | 108 | 108 | 0 |
| BSS | 29291 | 29293 | 29299 | +8 |
| arena（BSS 内） | 24576 | 24576 | 24576 | 0 |
| basic object CODE | 3868 | 3868 | 4475 | +607 |
| emitter object CODE | 574 | 804 | 804 | +230 |

frontend の CODE 差は emitter 統合後から +607 B、BSS は +6 B。この時点の
CODE 全体の増加は #704 の目安 600 B を超える。

同条件の途中計測では、固定書込の手続きは通常16bitの221 cyclesに対して
8bitは12 cycles（RTS込み）、高位 byte 取得と Cell 格納は1758に対して17
cyclesだった。いずれも fixture の特定入力に対する値であり、他の workload
や MMIO の物理動作を保証しない。通常16bit手続きは追加コンパイラ CODE を
必要としない低費用の既存代替だが、stack 検査や汎用演算を通るため上記の
runtime 差がある。直接 opcode 表方式は #707 の同一契約比較で採用方式より
CODE+RODATA が15 B大きく、現時点で低費用化の根拠にはならない。parser の
共有や機能縮小は未実装・未計測であり、意味論や失敗契約の維持も未検証である。

`$F000..$F003` は3点の link map に含まれるどの segment とも重ならない。
arena の範囲は順に `$2916..$8915`、`$2A06..$8A05`、`$2C6B..$8C6A`。
この確認だけでは target 予約および実機上の安全性を証明しない。
phase ごとの実測・生成 bytes は README の別スクリプトで取得できる。
map、label と実測結果は `evidence/` に保存した。linked stack 監査は
別の監査資料を参照する。
