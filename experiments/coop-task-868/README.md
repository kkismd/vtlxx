# #915: 独立 NES ROM と周期 NMI
現在の fixture は #918 までを含む。[待機表・時間更新の検証](clock.md) を参照。[#917 の wait 契約・結果](wait.md) も参照。[#916 の追加契約・結果](continuation.md) を参照。以下の #915 測定は当時の基準と保存証拠であり、現在の ROM の SHA ではない。

[ADR #868](https://github.com/kkismd/vtlxx/issues/868)・[Tracker #869](https://github.com/kkismd/vtlxx/issues/869) の実験限定。基準 main 2514e9f2389db20c8207c06dca3af49133dfa35c。既存 RESET、NMI wrapper、adapter、ZP layout、runtime、nes.cfg を再利用した手書き NTSC NROM-256。

## 実行前の期待値と安全根拠

RESET → rt_init → root。tick と marker を 0 にし、PPUSTATUS で残存 VBlank を消して NMI を明示許可する。描画は無効。独立 PPU frame/scanline と登録 vector 入口から連続する3 VBlank に各1 NMI、各回 tick +1、RTI から割込み元 PC への復帰と A/X/Y/P・SP 復元を期待。最後に marker $A5 → root RTS → RESET 継続 → 既存 halt (A=0)。NMI なしでは完了に達せず、誤増分は書込みと復帰時の期待値、誤復帰は PC/CPU 状態と順序で識別する。

RESET の SP は $FF。rt_init と root の leaf への JSR 2 B は同時生存しない。NMI 有効後の root JSR 2 B + CPU 3 B + wrapper PHA 3 B + body JSR 2 B = 最大10 B (SP≥$F5)。body は INC/RTS のみ。SEI、DMC 無効、APU frame IRQ inhibit、BRK なし。IRQ/BRK 停止は入口3 B、handler と halt は push なし。到達しない入口3 Bを保守的に足しても13 B (SP≥$F2)。後続は call graph・SP 変更時に再算定。

実 map：ZP $0000–$0063、stack $0100–$01FF、OAM $0200–$02FF、runtime BSS $0300–$050E、fixture BSS $050F–$0510、CODE $8000–$86CA、RODATA $86CB–$86D4、VECTOR $FFFA–$FFFF。

## Build / Run

root から ca65 / ld65 / Python 3。MESEN_AGENT は既存 [NES fixture README](../../crates/vtlxx/tests/fixtures/nes/README.md) と同じ digest 確認済み v0.1.0。毎回新しい OUT を指定する。

```sh
python3 experiments/coop-task-868/rom.py build /tmp/vtlxx-915-build
MESEN_AGENT=/absolute/path/to/mesen-agent \
  python3 experiments/coop-task-868/rom.py run /tmp/vtlxx-915-run
```

OUT に ROM、map、labels、各 listing、ROM と入力の SHA-256・vector・JSR operand・RAM 配置を含む build.json、run 生ログを保存。#916 は fixture.s の nes_driver / nes_nmi_body / tick とこの入口を再利用できる。正式生成 ROM、SP 切替、scheduler、task、描画、実機、Windows は本段階の対象外・未確認。

## 実行結果

Debian 13 x86_64、Python 3.12.16、cc65 release V2.19 (git 5552824、
ca65/ld65 表示 V2.18)、Mesen Agent v0.1.0。独立 ROM の
SHA-256 は 03993d57d7304d64be39cce91c012b9ae8f63c2a5cf606dfca59bdfd87481a98。
[build JSON](evidence/build.json) はこの run の map/listing/labels の
digest と実 ROM の読み戻し値を保存する。vector RESET=$8000、NMI=$8055、
IRQ=$8064。JSR の実 operand は $804E→$86AA (root)、$805B→$86C7 (NMI body)。
root RTS=$86C6、RESET 継続=$8050、halt=$8076。

[実行 trace](evidence/trace.txt)：この実行では frame 4/5/6 で3回、各 RTI
で SP=$FD へ戻り tick 1/2/3、最後は正常 halt に到達、marker=$A5。
body 入口の最小 SP=$F5。絶対 frame/scanline・cycle は固定の合否値ではない。

#919 の実行・証拠は [scheduler.md](scheduler.md) を参照。
