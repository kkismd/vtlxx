# 8bit 手続き frontend の製品リンク測定

```sh
python3 docs/research/byte-direct-frontend/product_sizes.py /tmp/vtlxx-708-sizes
```

出力先は未作成である必要がある。基準 main `68615c3ff7c13682e50ddd061ad1aa953ebe70c2`、
emitter 統合 `b1b42c0e3f59eb12c9cefd1f7beb09ff78bfbd7b`、実行時の作業ツリーを
同じ順序の source、ca65/ld65、`VTLXX_RAW`、entropy unavailable、製品の
`mos6502.cfg`、load `$0200`、service `$FFEF` でリンクする。probe は含めない。
標準出力に segment と object 別の値を示し、各点の source・object・raw image・
map・label を保存する。`sources.txt` は番号と source の対応を示す。
`metadata.txt` に tool version、HEAD、状態、`working-tree.diff` に追跡済み差分を
保存する。作業ツリーを測るため、実験 SHA として報告する場合は clean な commit
後に実行し、保存した source と SHA の一致を確認する。

各 map について `$F000..$F003` が segment と重ならないことも確認する。これは
`tests/common/free_memory.rs` と同じ segment の比較であり、target 側予約や
実機メモリの安全性の確認を代替しない。arena は BSS に含まれる。map の追加は
image 内の命令を変更しない。サイクル計測や stack 監査はこのスクリプトでは
行わない。

## phase 別 cycles と生成 byte の計測

```sh
python3 docs/research/byte-direct-frontend/cycles.py /tmp/vtlxx-708-cycles
```

別の未作成 directory を指定する。製品 link の一時 source にラベルだけを
挿入して再リンクし、元 image と完全一致することを検査する。mos6502 0.10.1 の
命令ステップ時に PC を観測するため probe 命令の費用はない。source は長さ付き
frame で渡し、実行後の出力を各 fixture の明示期待値と照合する。生成 arena
全体のアドレスと exact bytes も標準出力に示す。基準 compiler でも通常16bitの
全 fixture を実行する。cache 済みの Rust 依存を使用する
ため `cargo --offline` が必要。

以下は `basic.s` SHA-256 `268f74c43935f2fabcab54e20e70c583bb9681de025b18ce41b28a8785d745b3`
を実装 commit `b20ecac3f44355fdf149cebb996596d7d6449510` の clean tree で
再確認した。出力は `evidence/cycles.txt` に保存した。compile は `fe_compile_run` 入口から
`rt_init` 直前、setup はその後 driver へ飛ぶ直前、runtime は driver への JMP から
復帰、return はそこから成功 RTS 直前。全件 startup 6、setup 4348、return 8 cycles。
runtime には初期化・出力等の通常 chunk と driver が含まれ、手続き本体単独ではない。

| fixture | source bytes 16/8 | compile cycles 16/8 | runtime cycles 16/8 |
| --- | ---: | ---: | ---: |
| 空 | 12 / 13 | 6082 / 6228 | 47 / 47 |
| 固定書込 | 35 / 36 | 13141 / 13084 | 1377 / 1168 |
| Cell 書込 | 22 / 23 | 9559 / 9829 | 1282 / 1157 |
| low byte | 32 / 30 | 13081 / 11879 | 1627 / 1293 |
| 固定 copy | 52 / 53 | 18142 / 17670 | 1684 / 1385 |
| high byte | 43 / 31 | 16817 / 12037 | 2981 / 1240 |
| mod256 | 32 / 30 | 13625 / 12326 | 1184 / 654 |
| shadow | 75 / 73 | 25849 / 23174 | 2363 / 1393 |
| 左結合8回 | 46 / 44 | 20905 / 18927 | 2679 / 777 |
| 1呼出 / 4呼出（16bit） | 32 / 47 | 13625 / 17363 | 1615 / 3445 |
| 1呼出 / 4呼出（8bit） | 30 / 45 | 12326 / 16064 | 1085 / 1325 |

1呼出と4呼出の runtime 差はそれぞれ1830 / 240 cycles（追加3呼出分）。
shadow の通常版は更新後の固定 address を追加で読み直し、8bit版は作業値を
保持するため read 回数が異なる。全値は guest cycles で、UART 実時間や物理
MMIO bus の観測ではない。アクセス順序は frontend の exact opcode 試験でも確認した。

手続き入口から RTS 完了までの cycles は固定書込 221 / 12、固定 copy 313 / 14、
Cell 書込 141 / 16、low byte 351 / 17、high byte 1758 / 17、mod256 551 / 21、
長い左結合 1951 / 49（いずれも実験 compiler の 16bit / 8bit）。body のみは
それぞれ RTS の6 cyclesを引き、JSR/RTS込みは更に JSR の6 cyclesを加える。
入力値依存経路を含む実測で、静的な全入力の上界ではない。最初の空 chunk の
RTS 直後が手続き入口であることを fixture 毎に確認し、入口から対応する RTS
まで観測する。

基準 compiler の同じ16bit source も動作した。例として空は compile 6036 / setup
4399 / runtime 47、固定書込は 13095 / 4399 / 1373、high byte は 16766 / 4399 /
2978 cycles（この順）。リンク配置による page crossing 等の影響を含む。

生成 byte と逆アセンブルの例（固定書込、8bit、RTS を含む）は
`A9 80 8D 00 F0 60`、`LDA #$80; STA $F000; RTS`。各 fixture の arena 全体の
exact bytes は `evidence/cycles.txt` に記録する。手続き本体の費用は 6 cycles、
RTS 込み 12 cycles、JSR/RTS 込み 18 cycles。
