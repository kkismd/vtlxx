# indexed byte frontend の stack 監査

対象は実験ブランチの #758 統合後、割込みなしの sim6502 / mos6502
環境である。`python3 docs/research/byte-index-poc/audit.py` は製品と同じ
13 source を `VTLXX_RAW` で assemble/link し、linked 命令の呼出し先、
PHA/PLA、tail JMP、emitter と fatal 復帰を検査する。ca65/ld65 V2.18
(Ubuntu 2.19-1) で実行した。既存の入力 library の上界と入口外の算定は
`docs/ecvtl-6502-stack-guard.md` の mos6502 節を用いる。

JSR は2 B、PHA は1 B、tail JMP は0 B。`peek` 入口からの入力経路は
sim6502 library を含め既存の9 B以下、mos6502 adapter はそれ以下。
各 guard 時の S から次の guard 入口までを数える。

| guard / 経路 | 最大追加量と根拠 |
| --- | --- |
| `byte_block` | `block_input → skip_separators → peek` は JSR 3個と peek 内9 Bで15 B。`byte_stmt` の次 guard 入口は JSR 2 B。 |
| `byte_stmt`、operator loop、`byte_arg` | indexed selector は `byte_index → byte_expect → byte_require_input → peek` の JSR 4個、`byte_expect` の生存 PHA 1 B、peek 内9 Bで18 B。異常な selector / frame end / transport error でもこの上界内で fatal は tail JMP。`byte_arg` と `byte_number` は入口で再度 guard。 |
| `byte_number` | `read_raw16` へ tail JMP。整数名は `scan_constant_name → peek` の JSR 2個と peek 内9 Bで13 B。decimal / hex も parser と peek の JSR 2個と9 Bで13 B。decimal の2 PHA は peek の前に回収する。名前検索の nested JSR は入力経路より浅い。 |
| indexed emitter | frontend は `cc_byte_indexed` へ tail JMP、emitter は owner / reserve / writer を逐次 JSR し局所 push なし。追加最大2 B。エラー時は保存 S を復元して RTS。 |

statement 終端検査は leaf。selector 読取と emitter は逐次であり、保持される
frontend の宛先は BSS であって stack を消費しない。追加された呼出しは
guard 内だけで、入口外 framing / 定数定義の既存上界19 Bに追加はない。
よって最大18 Bは既存 K=24 B以内、guard 成功条件 S>=25 を維持する。
S=24 では guard が push せず HALT し、S=25 から K=24 を消費しても S>=1。
境界の実行試験は `cargo test -p vtlxx --test sim65_frontend
compile_stack_guard -- --ignored --nocapture` で再現できる。

生成された indexed read/store は `LDY zp; LDA/STA abs,Y` のみで JSR / push
を追加しない。既存 call 構造と同じ条件付き runtime 上界145 Bを維持する。
IRQ/NMI、別 library、実機の stack 余裕はこの監査の対象外。
