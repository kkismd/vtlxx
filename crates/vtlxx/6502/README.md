# VTLXX 6502 ターゲット

このディレクトリは VTLXX の 6502 target と host 別 adapter を置く。`target/sim65_adapter.s` が byte と EOF を carry flag で区別する `serial_in`、readinessを提供できない場合に Fatal statusを返す `serial_try_in`、1 byte の `serial_out`、8-bit status の `halt` を提供する。`serial_in` は A に任意の byte（`$ff` を含む）を返し carry clear、EOF は carry setで返す。`serial_try_in` はsim65 stdinを読まず X=3 (Fatal/unsupported) を返す。A register を受け渡しに使う呼び出し規約と `sim6502.lib` への接続はこの target 内だけの取り決めであり、portable VTLXX runtime ABI ではない。

## 通常の全幅 Cell 代入と一時資源（#1022 / #1056）

6502 frontend は通常の A–Z 宛で RHS が単独の符号付き十進整数、raw hex、解決済みの名前付き整数、または全幅 Cell の場合、8 B の命令列を生成する。自己コピーを含め、値 stack を使わないので、満杯でも実行できる。文字 literal、byte selector、括弧・演算・comma、実際の push/pop はこの対象ではない。例えば満杯で `A=B+$01` は overflow、空で `A=~` は underflow のままである。通常時の値・stack effect は Rust と共通だが、一時資源不足の発生条件は profile が実際に使う資源による。割込みに対する Cell 更新の原子性は保証しない。

通常の全幅 Cell 同士、または全幅 Cell と符号付き十進即値との単独加減算（[ADR #1281](https://github.com/kkismd/vtlxx/issues/1281)）は、13 B を一括予約して `CLC`（加算）または `SEC`（減算）を置き、下位・上位の順に `LDA zp; ADC/SBC zp; STA zp` を生成する。低位からの carry / borrow は上位の演算まで保持する。Cell 同士は20 cycles。右項が十進即値なら下位・上位の演算をそれぞれ `ADC/SBC #lo`、`ADC/SBC #hi` とし、13 B / 18 cycles で生成する。いずれも追加 RAM・値 stack 不要。宛先と入力が同じでも上位 byte は上位の読取り前に変更されない。これは割込みに対する16 bit 書込みの原子性を保証するものではない。

通常 driver・通常手続き・block の Cell byte 代入は [限定8 bit 式](../README.md#cell-の-byte-読み書き) を使う。RHS を CPU A で計算してから `STA zp`（2 B / 3 cycles）で選択 byte だけを更新し、文末で作業値を破棄する。値 stack の空きは不要。例えば `AL=1` は4 B / 5 cycles、`AL=BL` は4 B / 6 cycles、`AL=AL+1` は7 B / 10 cycles（生成断片のみ、JSR/RTSなし）。通常式における byte の読取りと storage の `@H` / `@L` は別の経路である。

通常 Cell byte 代入の先頭での静的列読取りは、完成済みの payload を直接参照する。固定添字は `LDA abs`（3 B）、固定範囲外・空列は既存 bounds fatal への `JMP`（3 B）。動的添字は長さ1..255なら `LDY zp; CPY #len; BCC +3; JMP bounds; LDA abs,Y`（12 B）、256以上なら `LDY zp; LDA abs,Y`（5 B）。いずれも後続演算・最終storeを含まない。値 stack と追加RAMは使わず、16bit式の静的列参照は従来どおり。

### 全幅 storage と Cell の単独転送

[通常の全幅 storage 転送](../README.md#storage)で添字が Cell の byte の場合、読取り・書込みとも12 Bを一括予約する。生成コードはまず `LDY zp` で添字を固定し、storage の下位面、上位面（下位面の256 B後）の順に転送する。読取りは各面の `LDA abs,Y; STA zp`、書込みは各面の `LDA zp; STA abs,Y`。正式 NES の整列配置では、それぞれ17／19 cycles。非整列の raw・sim でページをまたぐ読取りは両面それぞれ +1 cycle、書込みは配置によらず19 cyclesとなる。値 stack と追加 RAM は使わず、非対象の一般式に必要な実 push/pop の検査は残る。割込みに対する全幅転送の原子性は保証しない。

### 定数回の論理シフト

[言語側の回数と式の規則](../README.md#定数回の論理シフト)に従い、通常・固定 byte 式は CPU A の作業値に `ASL A` / `LSR A` を n 回生成する（n B、2n cycles）。通常16 bit 式は評価済みの stack top の有無を検査し、分離した上下 byte に左なら `ASL/ROL`、右なら `LSR/ROR` を n 回適用する。生成断片は左右とも 7+4n B、正常経路は 6+12n cycles（top があるときの分岐がページをまたぐ場合は +1）。例えば右4は 23 B・54〜55 cycles。どちらも左辺の評価、結果の格納や手続きの呼出しを含まない。回数を積む命令、新しい runtime helper、追加 RAM は不要。

## 正式 NES cross link の構成と資源

この節の配置・資源表は記載された SHA における歴史的測定であり、現行値ではない。
[#883 測定資料](../../../docs/experiments/issue-883/README.md) は、通常 Cell byte の read/write がいずれも5 B の helper 呼出しだった当時の記録である。

以下は main `ca33326392b5eccbdcb8e737a9c7fdec7cfe4466`、Linux x64、ca65/ld65 V2.18（Ubuntu package 2.19-1）での実 link。通常 raw は entropy 取得不可（`SIM65_ENTROPY_SEED` 未定義）の構成である。両端を含むアドレスで表示する。`nes_cross.cfg` は host compiler と NES runtime を一度に絶対配置し、実体ファイルは host ENTRY/CODE/RODATA と target CODE/RODATA の順で 8,369 B。host 実体 6,727 B と target 実体 1,642 B の和で、BSS、arena、header、vector、CHR は含まない。`nes.cfg` を使う独立 assembly fixture の link とは異なる。

| 構成 | segment | 配置（両端を含む） | サイズ |
| --- | --- | --- | ---: |
| 共通 | ZEROPAGE | `$0000..$006b` | 108 B |
| 通常 raw | ENTRY / CODE / RODATA | `$0200..$0210` / `$0211..$21c6` / `$21c7..$21f8` | 17 / 8,118 / 50 B |
| 通常 raw | BSS | `$21f9..$9483` | 29,323 B（arena 24,576 B 込み、除外 4,747 B） |
| NES host | ENTRY / CODE / RODATA | `$0800..$084d` / `$084e..$221e` / `$221f..$2246` | 78 / 6,609 / 40 B |
| NES host | BSS | `$2247..$32c9` | 4,227 B |
| NES target | CODE / RODATA | `$8000..$865f` / `$8660..$8669` | 1,632 / 10 B |
| NES target | BSS | `$0300..$050e` | 527 B |
| NES target | arena | `$9ffa..$fff9` | 24,576 B |

通常 raw の上記条件での実体は 8,185 B。明示 seed または OS entropy 取得成功時は adapter に `SIM65_ENTROPY_SEED` が渡される。命令列からの静的算出では `entropy16` が 2 B から 6 B に増え、同じ toolchain・順序では CODE 8,122 B、raw 実体 8,189 B、後続 RODATA/BSS の開始・終端は各 4 B 後ろになる。#824 の中間報告と比べ、#825 の結果領域追加で host ENTRY が 50 B、BSS が 7 B 増え、その他の上記 segment は一致する。ZP 108 B のうち `$0000..$0063` の 100 B は compile/runtime で時間的に共有し、`$0064..$006b` の 8 B は compiler 専用。共有 `cell_add/sub/mul` は target CODE に一組だけあり、算術呼出し中に共有 ZP offset 85..90 と target BSS scratch を使用する。host は平坦 64 KiB であり `$0800` 以降は NES RAM ではない。host service `$7ff0..$7fff` は別予約。

NES 内部 RAM 2,048 B は ZP page `$0000..$00ff`、hardware stack `$0100..$01ff`、OAM shadow `$0200..$02ff` を予約し、runtime BSS `$0300..$050e` の後 `$050f..$07ff` に 753 B が空く。共有 ZP の実使用 100 B と page 全体の予約を区別し、未使用の 156 B を一般 RAM に解放しない。mirror は容量に加算しない。将来の属性 shadow/staging は実装済み予約ではない。

PRG 32,768 B は runtime 予約 `$8000..$9ff9` 8,186 B、生成 arena 24,576 B、vector `$fffa..$ffff` 6 B。runtime 実体 1,642 B を除く予約内 6,544 B は arena や自由領域ではない。packager は header 16 B、PRG、CHR 8,192 B を合計 40,976 B とし、未使用 PRG を `$ff` で埋め、driver/NMI の operand と vector を確定する。host compiler/BSS は ROM に含めない。

### 計測の再現

repository root から次を実行する。`build_image` と `nes::build` の source 順、define、cfg、通常 raw の link define に対応し、同一 link の map・labels と実体長を保存する。通常 raw は entropy 取得不可の場合を再現し、`SIM65_ENTROPY_SEED` を定義しない。出力先は新規一時 directory である。

```sh
tmp=$(mktemp -d)
python3 - "$tmp" <<'PYLINK'
from pathlib import Path
import subprocess, sys
root = Path('crates/vtlxx/6502')
out = Path(sys.argv[1])
core = ['frontend/basic.s', 'frontend/source.s', 'compiler/session.s',
        'compiler/arena.s', 'compiler/emitter.s', 'compiler/owner.s', 'compiler/binding.s']
rt = ['runtime/state.s', 'runtime/primitives.s', 'runtime/arithmetic.s']
raw = ['target/sim65_cli.s'] + core + ['target/zp_layout.s'] + rt + ['target/mos6502_adapter.s']
cross = ['target/zp_layout.s', 'target/nes_cross_host.s'] + core + rt + [
    'target/nes_adapter.s', 'target/nes_startup.s', 'target/nes_interrupt.s', 'target/nes_cross_stubs.s']
for name, sources in [('raw', raw), ('cross', cross)]:
    objects = []
    for i, source in enumerate(sources):
        obj = out / f'{name}{i}.o'
        args = ['ca65', '-D', 'VTLXX_RAW']
        if name == 'cross':
            args += ['-D', 'NES_CROSS=1']
            if 1 <= i <= 8:
                args += ['-D', 'NES_CROSS_HOST=1']
        subprocess.run(args + [str(root / source), '-o', str(obj)], check=True)
        objects.append(str(obj))
    cfg = 'target/mos6502.cfg' if name == 'raw' else 'target/nes_cross.cfg'
    args = ['ld65', '-C', str(root / cfg)]
    if name == 'raw':
        args += ['-D', 'VTLXX_LOAD=0x0200', '-D', 'VTLXX_SERVICE=0xffef']
    subprocess.run(args + ['-o', str(out / f'{name}.bin'), '-m', str(out / f'{name}.map'),
                          '-Ln', str(out / f'{name}.lbl')] + objects, check=True)
    print(name, (out / f'{name}.bin').stat().st_size, 'bytes')
    print((out / f'{name}.map').read_text().split('Segment list:')[1].split('Exports list')[0])
print('labels and maps:', out)
PYLINK
```

成功時 host の入力は u16 little-endian 長と raw source bytes の frame。S=`$ff`、D=0、割込みなしで `nes_cross_entry` に入り、compile-only の戻り後に driver・終端（排他）・外部 entry 各 u16 と marker 1 B を host BSS に確定する。marker を設定後、実停止 `$7ff1` に status 0 で到達した場合のみ、host は検査済み範囲を所有する。source wait `$7ff0` は byte/EOF/Fatal を返す。fatal は非公開のまま停止する。入口から残る frame は 2 B、wait JSR は追加 2 B。guard 間 K=24、S>=25、入口外 19 B を加え S>=234（IRQ なし）。#825 は入口に 6 cycles、完了点から停止まで無要求時 65 cycles（旧 5 より 60 増）を追加し、leaf `cc_mark` の JSR は一時 2 B を要する。

同版の private `build` / `compile` と `artifact_from_memory` を一時 test から呼び、`HostOutcome::GuestExit` の cycles と同じ成果物の `bytes.len()` を確認した。仮想 host service の処理時間は含まない。再現には `nes.rs` の `image_tests` 内で `build()`、`frame_input(source, b"")`、`compile(&image, frame, external, 4_000_000)`、`artifact_from_memory(&image, &mut cpu.memory, external.is_some())` をこの順に呼ぶ。測定用 test は製品に含めない。

次の一時 test は同じ観測を再現し、終了時に source を元に戻す。作業中の `nes.rs` を上書きするため、実行中にそのファイルを編集しない。

```sh
python3 - <<'PYMEASURE'
from pathlib import Path
import subprocess
p = Path('crates/vtlxx/src/bin/vtlxx6502_host/nes.rs')
original = p.read_bytes()
marker = b'    #[test]\n    fn label_parser_rejects_conflicting_values()'
test = b'''    #[test]
    #[ignore]
    fn measure_830() {
        let image = build().unwrap();
        let formal = std::fs::read(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/fixtures/nes/formal.vtl")).unwrap();
        for (name, source, ext) in [
            ("constant", b".NN:=3*7 .MM:=.NN+5-2 A=.MM".as_slice(), None),
            ("formal-no-nmi", formal.as_slice(), None),
            ("formal-nmi", formal.as_slice(), Some(b"handler".as_slice())),
        ] {
            let frame = crate::frame_input(source, b"").unwrap();
            let (outcome, mut cpu) = compile(&image, frame, ext, 4_000_000).unwrap();
            let artifact = artifact_from_memory(&image, &mut cpu.memory, ext.is_some()).unwrap();
            println!("{name}: {outcome:?} arena={} remaining={}",
                     artifact.bytes.len(), 24576 - artifact.bytes.len());
        }
    }

'''
assert original.count(marker) == 1
try:
    p.write_bytes(original.replace(marker, test + marker))
    subprocess.run(['cargo', 'test', '-p', 'vtlxx', '--bin', 'vtlxx6502',
                    'measure_830', '--', '--ignored', '--nocapture'], check=True)
finally:
    p.write_bytes(original)
PYMEASURE
```

| source / external | compile 開始から実停止 | 完成 arena / 残量 |
| --- | ---: | ---: |
| `.NN:=3*7 .MM:=.NN+5-2 A=.MM` / なし | 10,538 cycles | 17 / 24,559 B |
| `tests/fixtures/nes/formal.vtl` / なし | 348,051 cycles | 666 / 23,910 B |
| 同 source / `handler` | 348,462 cycles | 666 / 23,910 B |

#824 の 10,467 cycles は同定数式の旧完了点までの測定で、現行の停止までの値ではない。上限 4,000,000 は実測値ではない。host は source を一回読み、link・compile・pack を各一回行い、完成 arena の取得と ROM への各 copy、ROM の一回の書込み・確定を行う。

## NES target 専用 link

`target/nes_startup.s`、`nes_adapter.s`、`nes_interrupt.s`、`nes.cfg` は NROM-256/NTSC の内部実行環境であり、通常の mos6502 build には入らない。RESET は IRQ・DMC・描画を止め、PPUSTATUS を読んだ後に二度の VBlank を待ち、書込み無視期間後に PPUCTRL/PPUMASK を再度 0 にする。live frame のない状態で内部 RAM を消去し、OAM shadow を `$ff` にした後、共通 `rt_init` と link 時に解決される `nes_driver` を一度ずつ呼ぶ。`nes_driver_operand` はその JSR operand の link symbol である。正常復帰と fatal は `halt` 入口の A で区別し、NMI、描画を停止して待機する。入力と entropy は取得不可、文字出力は内部 status 8 で停止する。正式 vector の選択と ROM 構築は上記 packager が行う。

登録 NMI 入口 `nes_nmi_registered` は A/X/Y を保存し、link 時に解決された `nes_nmi_body` を通常の JSR/RTS で呼び、復元して RTI する。`nes_nmi_operand` はその JSR operand の位置であり、最終 body と vector の選択は packager の責務である。未登録入口 `nes_nmi_unregistered` は RTI のみ、`nes_irq` は内部理由 9 で既存 halt へ移る。RESET と登録だけでは NMI を有効化しない。halt は SEI 後に PPUCTRL と PPUMASK を 0 にする。停止に移行中の NMI が保留されても、handler が NMI enable を操作せず次の NMI までに終了する限り、handler 復帰後に停止へ進む。IRQ frame 上で NMI が一度発生する場合も同じである。

main と NMI は runtime scratch、値 stack、処理系予約 RAM を互いに破壊してはならない。同じ 16bit Cell を非同期更新せず、NMI 専用 Cell/RAM や 1 byte 通知と所有権移譲を使う。PPU の latch・address・scroll の操作も main と NMI で競合させない。固定8bit body の bit 待機を含め、各 handler を次の NMI までに終了させるのは利用者の責任であり、timeout はない。

割込み stack の静的監査: RESET は S=$ff に設定し、RAM 消去中に live frame はない。`rt_init` は leaf で driver とは同時に生存しない。driver JSR 2 B、逐次実行する chunk JSR 2 B、完成済み binding のみを呼ぶ最大64段の通常手続き 128 Bを保守的に合算する。現行 emitter の call は直接 JSR、return は RTS であり、runtime の state/arithmetic/primitives と NES adapter の現行 call graph では生成コードからの JSR を含め最大6 B。比較経路の `rt_eq` 等 → `compare_cells` → `rt_need_two` が JSR 3段で、他の helper や PHA の同時使用量はこれ以下である。NES adapter は追加 push なし、入出力 fatal は halt へ JMP する。これに登録 NMI の CPU frame 3 B、A/X/Y 3 B、body JSR 2 Bを足して146 B、IRQ/BRK frame 3 B上で NMI が到着する停止経路をさらに保守的に合算して149 B、S は少なくとも $6a。固定8bit emitter の命令は通常の load/store/演算、indexed access と bit 待機で、body 内の JSR/PHA はなく、RTS は wrapper の JSR frame を消費する。これは raw access が予約領域を壊さず、IRQを通常使用せず、NMI が入れ子にならない条件での現行 call graph の静的評価であり、正式 cross link でも runtime 命令と ABI は同じである。

登録 wrapper は hardware entry 7、保存 13、JSR 6、復元 16、RTI 6 の合計48 cycles、stack 8 B（body とその RTS は別）。未登録は RTI のみ。追加 segment は CODE 20 B、RODATA/ZP/BSS 各 0 B。既存の 24 KiB arena を変更しない。

試験 driver を含む ca65/ld65 link では ZP `$0000..$0063` (100 B)、BSS `$0300..$050e` (527 B)、CODE `$8000..$8661` (1634 B)、RODATA `$8662..$866b` (10 B)。stack `$0100..$01ff` と OAM `$0200..$02ff` を予約し、BSS 後の内部 RAM は 753 B 空く。arena `$9ffa..$fff9` は連続 24576 B、vector は `$fffa..$ffff`。runtime 領域の残りは fixture を含め 6542 B。これらは当該 fixture の実測で、driver の大きさに依存する。現行 cross link の命令列では RAM clear loop は 9,983 cycles（`256 × (4 + 6 × 5 + 2 + 3) - 1`。`sta $0000,x` は zero-page indexed）、OAM loop は 2,559 cycles（`256 × (5 + 2 + 3) - 1`）。共通 `rt_init` は入口から RTS まで `18 + (52 × 9 - 1) + 2 + (256 × 15 - 1) + 6 = 4,332` cycles（呼出元 JSR 6 cycles 別）。各 loop の最終分岐だけ 1 cycle 短い。`-Ln` の `rt_init=$8000` と ca65 listing の loop offset `$000e..$0012`、`$0014..$001c`、`nes_reset=$85f6` と RESET listing の分岐先 `$8621` / `$863a` を同一 link で照合し、いずれも分岐による page crossing はない。#820 の約 10,239 cycles は最初の zero-page indexed store を 5 cycles とした見積りであり、現行実体では 4 cycles に訂正する。これは固定費であり、二 VBlank 待ちを含まない。重複は起動時だけであり共通 runtime の契約を維持するため残す。二 VBlank の待ち時間は起動位相に依存する。

RESET の RAM 消去中には stack frame がない。`rt_init` と driver の JSR は各 2 B、fixture の runtime helper はさらに JSR 2 段まで生存し、観測した最小 S は正常 `$fd`、fatal `$f9` で wrap しない。adapter 自体は追加 push を行わず、入口から serial_in は JMP 3 cycles、try は LDX/RTS 8 cycles、out は LDA/JMP 5 cycles、entropy は SEC/RTS 8 cycles（caller の JSR と後続 fatal/halt は別）。

NTSC NES の起動時、PPUCTRL/PPUMASK などへの書込みは約 29658 CPU cycles 無視され得る。[NESdev の PPU power up state](https://www.nesdev.org/wiki/PPU_power_up_state) に記載された、PPUSTATUS 読出しで既存 VBlank を消してから二度待つ手順に従い、待機後に制御値を再書込みする。mesen-agent v0.1.0 では二度の VBlank、待機後の書込みと無効状態を観測したが、独立 ROM による起動直後の非ゼロ書込みは反映され、write 無視期間そのものは再現できなかった。

`source_in` はコンパイル時のソース入力、`compile_halt` はコンパイル時のスタック枯渇による停止を担当する target-private symbol である。通常の mos6502、sim65、scripted adapter では、それぞれ `serial_in`、`halt` と同一アドレスを共有する。NES cross link では別アドレスの host 側 adapter に接続する。runtime の文字入力と停止は引き続き `serial_in` と `halt` を使用する。

`target/sim65_scripted_adapter.s` はnative試験専用で、通常adapterと同時にはlinkしない。fixtureが所有するタグ付きイベント列を `serial_in` と `serial_try_in` で共有し、TryのNotReady/Byte/EOF/FatalとWait入力の順序を再現する。2-byte eventの範囲外・不完全event・tag 0..3以外はfixture破損としてsim65 status 64で終了する。これは入力FatalのX=3や同期入力失敗status 6とは別である。明示EOFのみstickyになり、明示FatalはTryでX=3、Waitでstatus 6となる。この経路はCLI optionや標準sim65 stdinのreadinessを提供しない。

host 側の `tests/sim65_6502.rs` が `ca65 -t sim6502`、`ld65 -t sim6502`、`sim65 -x` を起動する。生成物は OS の一時ディレクトリに作られ、テスト終了時に削除される。

```sh
cargo test -p vtlxx --test sim65_6502 -- --ignored
```

通常の `cargo test --workspace` は cc65 を必要としない。

`entropy16` は target-private adapter symbol で、成功時は carry clear / A=low / X=high、取得不可は carry setを返す。`vtlxx6502` はOS由来raw16値または `--seed` のraw16値を選択したadapterのprivate assemble定数として渡す。OS取得に失敗した場合は取得不可adapterをlinkし、`!`未使用sourceの実行を妨げない。実機adapterは同じsymbol/ABIを実装して差し替える。

## 通常 storage byte 転送（#924 / #1066）

通常16bit式の `@L/H(operand-list)` は従来どおり `rt_load_storage_low/high` を呼び、index をゼロ拡張済みの byte に置換します。これと異なり、通常 Cell byte 代入の先頭 `@L/H(s)` と部分書込み `@L/H=s,t` は値 stack を使用しません。製品リンクで解決した512 Bのstorage下位/上位面に対し、固定 index は絶対番地、Cell selector index は `LDY zp` と絶対Y番地を使います。read は3/5 B（Cellへの格納まで5/7 B）、write は5/7 B。追加のtarget RAMは不要です。固定8bit bodyの語彙は変わりません。[採用 ADR #1066](https://github.com/kkismd/vtlxx/issues/1066)。

[#928 の正式構成の測定](../../../docs/experiments/issue-928/README.md)：
基準 `97c6eb14` に対し raw CODE は +193 B（runtime +82 B、frontend +111 B）。
NES cross は TARGET_CODE +82 B、HOST_CODE +111 B。RODATA/ZP/BSS と arena の
サイズは不変です。I=1 の7組の比較では旧 mask/merge 比で生成文 10–31 B、
sim6502 の校正後 188–1754 cycles、値 stack peak 1 Cell を削減しました。
#922 は patch を含む候補実験であり、ここでは製品生成コードを無変更で実行しています。
値は当該 runner・入力・配置での結果で、他 index、実機／NES cycles、
ゲーム全体の性能を保証しません。NES では正式 ROM の RESET/main から
代表結果を独立期待値で観測し、既存 NMI/DMA/PPU の検証を維持しました。

## Runtime helper（#274）

`runtime/state.s`、`runtime/arithmetic.s`、`runtime/primitives.s` は現在の6502 target の実行状態と primitive を実装する。native emitter は `rt_init` を一度呼び、その後に以下の entry point を JSR で呼ぶ。いずれも target 内の link contract であり、portable VTLXX API ではない。

sim65 では、全 source の compile と driver 完成の後に `rt_init` へ移るため、compile 専用 Zero Page scratch と runtime 状態を `target/zp_layout.s` の同じ **100 B**（`zp_phase`）に時間的に重ねて配置する。compile 時に生存する領域は offset `0..79`、runtime view は `0..99` を使用する。加減乗算の共有 scratch `+85..90` は各算術呼出しの間だけ両フェーズで使用し、compile 時の `0..79` と重複しない。driver entry、frontend/backend の結果 status、および両フェーズで使う cc65 library の領域は別予約であり、この100 Bに含めない。compile failure は runtime 開始前に戻る。runtime から新たな source compile へ戻る経路はない。

| entry | 入力 | value stack effect |
| --- | --- | --- |
| `rt_push` | A = Cell low byte、X = high byte | `( -- value )` |
| `rt_store_reg` | X = fixed register index 0..25 | `( value -- )` |
| `rt_load_storage` / `rt_store_storage` | stack 上の address | `( address -- value )` / `( address value -- )` |
| `rt_peek` / `rt_poke` | stack 上の raw16 address | `( address -- byte )` / `( address value -- )` |
| `rt_add`, `rt_sub`, `rt_mul`, `rt_div`, `rt_rem` | stack 上の operands | `( lhs rhs -- result )` |
| `rt_and`, `rt_or`, `rt_xor` | stack 上の operands | `( lhs rhs -- result )` |
| `rt_eq`, `rt_ne`, `rt_lt`, `rt_le`, `rt_gt`, `rt_ge` | stack 上の operands | `( lhs rhs -- 0\|1 )` |
| `rt_print_number`, `rt_print_char` | stack 上の value | `( value -- )` |
| `rt_read_char` | — | `( -- char_or_eof )` |
| `rt_try_read_char` | — | `( -- char_or_status )` |
| `rt_read_entropy` | `entropy16` on first draw | `( -- random_value )` |

通常式で Cell を値 stack に積む場合、全幅は `LDA zp; LDX zp`、byte は `LDA zp; LDX #0` で直接読み、どちらも `JSR rt_push` を続ける（各7 B）。

helper は A/X/Y と processor flags を保存しない。`rt_push` の引数と `rt_store_reg` の X 以外に CPU register の入力契約はない。Cell は signed 16-bit で、A-Z の各 Cell は little-endian。値 stack は 16 Cell の下位・上位 byte を別々の 16 B 領域に保持する（runtime 私有配置であり公開 ABI ではない）。A-Z は 26 Cell、storage は下位8 bitで選ぶ256 Cellの ring。A-Z と stack は zero page、storage は通常 RAM に置く。`rt_init` は register、storage、stack depth を初期化する。

storage の private 512 B は下位 byte 256 B、上位 byte 256 B の順に配置する。両ページを同じ下位8 bit添字でアクセスし、初期化時に両方を消去する。これは raw address の公開や NMI との共有保証ではない。[#878 の実験](https://github.com/kkismd/vtlxx/tree/73b0921b35faaf1d318936980206ec97c74dbd34/docs/experiments/issue-878) と同じ helper 命令により、添字倍化と窓分岐・重複経路を除去する。実験の通常文実測は 4〜13 cycles 削減、生成文は 13/13/26 B で不変（JSR operand は再配置される）。値は実験条件での観測であり正式版の再測定値ではない。

issue #888 の正式 link（基準 main `22ebed3b926cb910323fea31e96e822c3b404246`、ca65/ld65 V2.18、上記 link 手順）では raw CODE 8368→8336 B、NES TARGET_CODE 1657→1625 B。raw RODATA 50 B、ZP 108 B、BSS 29323 B、NES TARGET_RODATA 10 B、TARGET_BSS 527 B、HOST_CODE 6834 B、HOST_RODATA 40 B、HOST_BSS 4227 B、arena 24576 B は不変。NES storage は `$0300..$04ff`、target BSS は `$0300..$050e`、stack `$0100..$01ff`、OAM `$0200..$02ff`、arena `$9ffa..$fff9` で重ならない。helper 呼出先は同一 link の symbol を使用し、追加 RAM、padding、hardware stack はない。実機は未検証。

`rt_and` / `rt_or` / `rt_xor` は raw 16 bit の上下 byte を独立に演算する。演算本体は decimal flag と carry flag に依存しないが、operand 検査と結果格納に使う既存 stack helper は D=0 を前提とする。

`rt_peek` は address の1 byteを読み `0..255` の Cell にゼロ拡張し、`rt_poke` は value の下位8 bitを書き込む。アドレスは保護されず、RAM / ROM / MMIOへの応答は実際のターゲットに依存する。処理系の stack、scratch、code、storage 等を破壊した後の正常実行は保証しない。両 helper は `Y=0` の `LDA (zp),Y` / `STA (zp),Y` を使う。NMOS 6502 の `STA (zp),Y` はダミー read を伴うため、言語上の各呼出し1回の論理 read / write と CPU バス上のアクセス回数は異なる。read に副作用のある MMIO の適合や IRQ/NMI を含む実機動作は未検証である。

fatal status は underflow = 1、overflow = 2、division by zero = 3、remainder by zero = 4、entropy unavailable = 5、input failure = 6、static byte bounds = 7 とし、いずれも #273 の `halt` へ移る。これは sim65 fixture が success と runtime error を区別するための target 内の値である。error 検出前に stack operand を消費しない。

sim65 の失敗時状態確認だけに `RT_TEST_PROBE` を指定すると、HALT 直前に fixture の `rt_test_probe` を呼ぶ。通常の target build にはこの hook は入らない。

`rt_read_char` は `$` PrimaryRead の固定runtime targetである。stack空き容量をtransport readより先に検査し、NULを読み捨てて1..255またはEOF=-1を1 Cellとしてpushする。EOFはruntime session内で記憶し、後続readも-1を返す。sim65 adapterの `_getchar` はbyteとEOFだけを区別し、recoverable I/O failureを個別に表せないため、このtargetではそのerror分類を検証できない。

`rt_try_read_char` はバッククォート PrimaryRead の固定runtime targetである。stack容量を先に確認してから `serial_try_in` を1回だけ呼び、ByteはNULを含めてその値、NotReadyは0、EOFはstickyな-1として1 Cell pushする。Fatalはstatus 6で停止し、CellやEOF状態を変更しない。通常sim65 adapterはreadinessを提供しないため、入力を消費せずstatus 6を返す。NotReady・NUL・共有EOFのnative検証には通常adapterと別リンクするscripted adapterを使う。

#336変更前後の`ca65` object比較ではfrontend CODE +17 B、runtime primitives CODE +53 B、runtime state CODE +5 B。合計production CODE +75 Bで、Zero Page、BSS、RODATAは増加しない。scripted adapterの呼出回数probeはCODE +3 B、DATA +1 B。`rt_try_read_char`は常駐Zero Page scratchを使わず、provider callのJSR段数は既存`rt_read_char`と同じ。追加PHAやhardware-stack guardはない。

`rt_read_entropy` は `!` PrimaryRead の固定runtime targetである。16 Cell容量を先に検査し、PRNG stateが未初期化の場合だけ `entropy16` からseedを一度取得する。seed 0は`$ACE1`へ正規化し、各評価で16bit xorshift `<<7, >>9, <<8` を順に適用して、更新後stateの上位15bitを1 Cell pushする。stateのゼロ値を未初期化sentinelとして使い、`rt_init`でクリアする。取得失敗はstatus 5でHALTし、sentinel、stack、他の言語stateを変更しない。adapterを差し替えない共通runtime fixtureは引き続き取得不可を返す。

変更前の`main`と`ca65` object segment sizeを比較すると、frontend CODE +17 B、runtime primitives CODE +298 B、runtime state CODE +11 B、sim65 adapter CODE +2 B、合計CODE +328 B。runtime state BSS +2 B（16bit state）、primitives BSS +2 B（16bit scratch）、合計BSS +4 B。ZPとRODATAは増加せず、100 B phase shareも変更しない。初回adapter呼出しのJSR return addressは2 Bで、既存`$` readと同じruntime呼出し段数。追加のPHAやhardware-stack guard経路はない。CPU stack高水位の実測・実機上限保証は行っていない。サイズは変更前後の各module object segmentの差であり、リンク後の総配置比較ではない。

```sh
cargo test -p vtlxx --test sim65_runtime -- --ignored
```

## 静的byte列のbackend契約（#620）

`cc_static_begin` は実行中のownerに追跡付きskipを出力し、`cc_static_byte` は検証済みraw byteをAで順次受け取る。`cc_static_finish` が成功した場合のみ `cc_static_start` と `cc_static_length` の各2 byteを完成済みの絶対位置と長さとして保存できる。失敗時はcompile-run全体を破棄する。frontendはtop-levelでのみ呼び、名前管理と式の入れ子中の値保持を担当する。読出しのemit時は保存済みの組を同じ領域へ設定して `cc_static_read` を呼ぶ。生成コードはstack topの16bit signed indexを範囲検査し、成功時にunsigned byteへ置換する。長さ1〜255では29 byte、256では22 byteの直接読出しを生成し、空または257以上では従来の19 byteで位置と長さを `rt_read_static` に渡す。未解決skipはowner完成を妨げ、patchは追跡中のoperandに限られる。

正式sim65 CLIの同一moduleを変更前後でリンクした結果、CODEは6711→6992 B、BSSは34907→34915 B、ZEROPAGEは132 Bで不変。arenaは24576 B、patch/completed bitsetは各3072 Bで不変。compile時の既存patch経路は追加JSRの深さが従来のuntrack呼出しと同じであり、既存guardを変更しない。新しいbackend入口は未接続で、frontend接続時に呼出し元を含むguard監査が必要。runtimeのreadはJSRに加え一時PHAを1 B使用する。IRQ/NMIを含む実機の動的高水位は未測定。

## Native compiler backend（#275）

`compiler/` は source syntax を扱わない 6502 固有 backend である。`cc_init` は 1 回の compile-run に先立って 24,576 B のコード・静的byte列共有 arena、binding、owner を初期化する。generated code は arena の RAM に残り、owner 完了後の entry address は u16 の絶対 address として利用できる。backend の確定した失敗は `cc_status` に原因を記録し、共通 session 中止処理で caller へ戻る。runtime は開始しない。失敗した session の内部状態は再利用しない。

`compiler/arena.s` は生成コードと静的byte列の24,576 B arenaと、同時に未解決のoperand addressを追跡する49件の表（98 B）を保持する。手続テンプレートのsource保存領域や仮想readerは廃止済みであり、通常のsource frameは`frontend/source.s`が読み取る。コードの予約・patch・owner完成と、完成済みbindingのみ公開する順序は維持する。

target 内の呼び出し規約は次の通り。u16 の主引数・戻り値は A=low、X=high。`cc_patch` は A/X に operand low-byte address、`cc_arg` に書き込む u16 を取る。`cc_is_bound`、`cc_publish`、`cc_resolve` は `cc_name_len` と `cc_name` に入れた ASCII 小文字1〜8文字の通常 Write 名を取る。`cc_is_bound` は bound なら carry set、unbound なら carry clear を返し、有効な問い合わせでは `cc_status` と binding table を変更しない。`cc_publish` は直前に完成した未公開 owner の entry を取得し、公開成功時に権限を消費して A/X に entry を返す。`cc_resolve` は完全名から A/X に target を返す。raw arena pointer、table layout、scratch は frontend 向け contract に含めない。

target-private な `fe_compile_only_external` は、`fe_external_name_len` と `fe_external_name` に固定8bit手続き名の ASCII 小文字1〜8文字を指定する。成功時は carry clear、A/X に driver、`fe_external_entry` に完成済み固定8bit手続きの entry を返す。両 entry は次の compile session まで有効な arena 内参照である。失敗時は carry set、外部要求の不正または解決不能は `fe_compile_status=5`、結果領域は未規定。入力不正は source 読取前に拒否し、解決不能は全 source と driver の完成後に判定する。従来の入口は外部要求なしで動作する。

| 操作 | 役割 |
| --- | --- |
| `cc_mark`、`cc_emit_byte`、`cc_patch` | append と既存 operand の little-endian patch |
| `cc_push_const`、`cc_call`、`cc_return`、`cc_jump`、`cc_jz` | 固定のnative命令列を生成（廃止された手続テンプレートとは別） |
| `cc_load_reg`、`cc_store_reg` | X = register index 0..25 を受け取り、load は ZP の上下byteを A/X に読み `JSR rt_push`（7 B）、store は従来どおり index と helper call（5 B）を生成 |
| `cc_load_reg_byte` | X = byte offset 0..51。通常16 bit 式の read は選択した ZP byte を A に読み、X=0 として `JSR rt_push`（7 B）を生成 |
| `cc_jump_placeholder`、`cc_jz_placeholder`、`cc_patch_here`、`cc_jump_to` | absolute target の後方 patch と直接 jump |
| `cc_begin_owner`、`cc_complete_owner` | owner の開始、未解決参照の検証、final RTS、completed target |
| `cc_define_label`、`cc_label_jump` | owner-local の numeric label と forward fixup |

`cc_status = 0` は成功。非ゼロは compile-run failure で、1 arena full、2 invalid patch、3 owner misuse、4 duplicate label、5 label full、6 fixup full、7 unresolved reference、8 binding error。失敗後の継続は契約に含めない。placeholder は patch 完了まで追跡し、未解決のまま owner を完了できない。完了済み owner の bytes は patch できない。binding には完了済み owner の entry だけを登録できる。

JZ用の生成命令列が呼ぶ `rt_pop_condition` は runtime value stack の top Cell を 1 つ consume し、0 の場合に zero flag を立てる target 内 helper。source control の解釈は持たない。

```sh
cargo test -p vtlxx --test sim65_backend -- --ignored
```

### 固定8bit手続きの backend 契約（#729 / #733）

固定8bit手続きは通常Writeと同じ owner、名前表、完成後公開、呼出しを使う。frontend の専用非再帰 parser が字句、範囲、作業値の初期化と固定宛先を検査し、解決済み操作を backend に渡す。backend の private ABI は `cc_byte_op`（A=操作 0..6、X=operand 種別 0..2、`cc_byte_operand` が2 byte）（Cell mode は解決済み index と selector を受け取る）であり、公開 API ではない。

7操作は LDA / STA / AND / ORA / EOR / CLC;ADC / SEC;SBC。即値、zero page、absolute のうち STA 即値を除く20合法 mode を生成する。固定メモリアクセスは非 indexed の LDA/STA、各加算前に CLC、各減算前に SEC を出力する。Cell 格納は 選択した byte への `STA zp`（2 B / 3 cycles）1命令で、反対側の byte と A の作業値を保持し、X も変更しない。各 template は全体を事前予約し、owner 完成後のみ公開する。専用 runtime helper / RAM や追加 zero page は不要である。

既存の D=0 と、処理系の状態にアクセスが干渉しないことを前提とし、割込みなしで検証した。固定 STA の生成命令契約は上記の通常 `rt_poke` の indirect STA と区別するが、実機 bus の動作を実証したものではない。indexed アクセス、loop、IRQ/NMI や NES profile は対象外である。

### 正式製品の資源計測（#735）

同じ製品 mos6502 raw link（`VTLXX_RAW`、load `$0200`、service `$ffef`）を ca65/ld65 V2.18 (Ubuntu 2.19-1)、mos6502 0.10.1、割込みなしで比較した。次は過去の sim65 配置とは異なる測定である。基準と途中の値は [#739](https://github.com/kkismd/vtlxx/pull/739)、[#740](https://github.com/kkismd/vtlxx/pull/740)、[#741](https://github.com/kkismd/vtlxx/pull/741) の報告、最終行は正式 main `9e9811b1c6e15e47333700ac843b451fb0d4690d` の再計測である。

| 製品構成 | CODE | RODATA | ZP | BSS | arena（BSS内） |
| --- | ---: | ---: | ---: | ---: | ---: |
| 旧 main（`dbaf5ed`） | 6876 | 40 | 108 | 29291 | 24576 |
| 共通改善後（`a99b0ae`） | 6837 | 40 | 108 | 29291 | 24576 |
| emitter 後（`80ed050`） | 7066 | 50 | 108 | 29293 | 24576 |
| frontend 後（`9e9811b`） | 7557 | 50 | 108 | 29299 | 24576 |

単位は byte。機能固有の差は共通改善後から CODE +720、RODATA +10、BSS +8、旧基準から CODE +681。arena は BSS の内数であり重複加算しない。600 B は評価目安であり hard gate ではない。#741 の候補 raw image は最終 PoC `8fb6cb91abf826293d46043c5f0c1f64c3ef0f0e` と byte 一致した。

次は #850 の構文移行前に行った測定記録であり、固定8bit定義例の `&=p8` は現在の source では使用できない。測定値と当時のsource表記は保存する。同じスクリプトによる正式 main の再計測で、`&=p [ A=A+1&255 ] A=250 p=() ?=A` と `&=p8 [ A=AL+1 ] A=250 p=() ?=A` は共に `251` を出力し、生成全体はそれぞれ 63 / 44 B、compile は 13702 / 12281 cycles、runtime は 1611 / 1081 cycles、compile 中の最小 S は `$E7` / `$E9`。手続き本体は RTS を含め 31 / 12 B、551 / 21 cycles。phase 計測の label だけを追加した image は raw image と byte 一致した。これらは固定入力の観測であり、全経路の上界ではない。他の fixture は #741 と [#717](https://github.com/kkismd/vtlxx/issues/717) を参照。

#741 の linked listing/raw 監査では byte 経路の6 guard、K=24 / S>=25、guard 間最大17 B以下、入口外19 Bを確認している。runtime の145 Bは64段非再帰呼出し等の条件付き上界であり、新たな実測値ではない。詳細と限定条件は [stack guard監査](../../../docs/ecvtl-6502-stack-guard.md) を参照。実機 bus・IRQ/NMI は未検証。

## Frontend framing reader（#290）

`frontend/source.s` は `u16` little-endian length headerを読み、指定 byte 数だけ `source_in` から取得する bounded reader (`fe_init` / `fe_next`) を提供する。sourceを保存せず、remaining countが0になった後は入力 helperを呼ばない。premature EOFは `fe_status = 1` と carry setで返す。`frontend_framing` sim65 fixture は source bytesの後ろにある runtime input sentinelを読めることと、truncated sourceをfailureにすることを確認する。

```sh
cargo test -p vtlxx --test sim65_6502 source_framing -- --ignored
cargo test -p vtlxx --test sim65_6502 truncated_source_frame -- --ignored
```

## Basic source frontend（#276 / #293 / #301 / #304）

`frontend/basic.s` は `fe_init` / `fe_next` の 1 byte 先読みだけで source を読み、top-level runtime code を ownerごとの completed chunk にする。top-level の `&=p [ ... ]` は ASCII 小文字1〜8文字の Write definitionを開始する。既存 bindingを body owner開始前に `cc_is_bound` で調べ、既に定義済みなら拒否する。未定義なら現在のchunkを完了し、required blockを新しい named ownerへcompileし、owner completion成功後にだけ `cc_publish` する。definition owner自体はruntime sequenceへ含めない。block内の label / IF / While は named ownerへinline compileされる。EOF後に最大65個の chunk targetをsource順に直接callする final driver ownerを完成し、そのtargetだけをruntime entryとして実行する。chunk table容量はfrontend所有のcompile-only資源であり、超過は frontend の compile-run failureにする。したがってcompile failureでは、先に完成したchunkがあってもruntimeを開始しない。`p=...` は compile時に `cc_resolve` したtargetへの直接callとなり、`p=()` は operandなしのcallとなる。両方ともWriteの共有value stackを使う。`fe_compile_run` は成功時 carry clear、compile 失敗時 carry setで返し、`fe_compile_status` は source/transport = 1、syntax = 2、literal range = 3、compile/backend resource = 4を示す。source frameの終端以降はreaderを呼ばず、残りのserial bytesはruntime inputとして保持する。

IfElseの分岐先パッチとWhileの出口パッチ・ループ先頭は、`frontend/basic.s`の構造化された入れ子深さに対応する2つのprivateな16要素テーブルに保持する。旧`compiler/work_stack.s`と`cc_work_*`は[#524 / PR #537](https://github.com/kkismd/vtlxx/pull/537)で撤去済みであり、汎用source work stackは使用しない。`frontend/source.s`はsource frameの有界readerとして引き続き使用する。

### 通常Writeの名前と定義件数（EC10 #453）

通常のユーザー定義Write手続は `&=readnum [ ... ]` で定義し、`readnum=RHS` または `readnum=()` で呼びます。名前はASCII小文字1〜8文字で、`a` と `ab`、`read` と `reader` を完全名で区別します。同名の再定義、未定義呼出、forward callはコンパイルエラーです。callee-firstの順序で定義し、本文の完成後だけbindingを公開します。実行時の呼出はコンパイル時に解決したtargetを使用し、名前の再検索はしません。

**6502初期targetの通常Write上限は64件**です。65件目はコンパイル失敗となり、runtimeは開始しません。64件すべてを定義するsourceでも、arena等の別の資源上限は独立に適用されます。最大64定義に対しtop-level source chunkは最大65件です。Rust referenceには64件という件数制限を設けていません。6502 `compiler/binding.s` の現在のprivate名前表は `length:u8 | name[8] | completed target:u16` の11B×64件（704B）であり、これはportableな言語仕様やruntime APIではありません。

現行の直接テストは [`tests/sim65_long_write_names.rs`](../tests/sim65_long_write_names.rs)（64件成功、65件目失敗、65 chunk順序）と [`tests/long_write_names.rs`](../tests/long_write_names.rs)（Rustの65件以上、完全名照合、失敗時binding）です。長名導入時のROM/RAM/stack比較は [当時の監査記録](../../../../docs/ecvtl-6502-long-write-resources.md) にあり、その数値は現在の配置ではありません。[PR #537](https://github.com/kkismd/vtlxx/pull/537) のCLIのZP/BSS/CODE/RODATA測定も当時の構成による歴史的な値です。いずれも全経路の動的stack高水位の実測を意味しません。

コンパイル時のCPU hardware stackは、通常経路6箇所（statement、required_block、operand内2箇所、value、通常 IF の signed_if）と byte 経路10箇所（byte_block入口とloop、byte_stmt入口とoperator loop、byte_arg、byte_number、通常 IF の byte_condition、ordinary_byte_seed、storage_byte_store、pure_byte_operand の入口）で残量を検査する。Sが25未満の場合に限り、通常の復帰を行わず、`fe_compile_status=4`、exit132で即時HALTする。stdoutは空で生成runtimeは開始しない。通常のsyntax/source/backend失敗は従来どおり呼出元へ返す。閾値・linked library・入口外経路の根拠と再監査条件は[stack guard監査](../../../docs/ecvtl-6502-stack-guard.md)を参照。

現在の対象は signed i16 十進 literal、raw16 の16進 literal、A-Z register、`@(address)` read / `@=address,value` write、byte直接アクセス `:(address)` / `:=address,value` / `:=()`、算術・比較・bitwise AND `&` / OR `|` / XOR `^`、定数回の論理シフト `<<` / `>>`、`?` / `$` output、grouping、左結合の式、左から右への comma operand、RHS 先頭だけの `~`、`&=p [ ... ]` normal Write definition / `&=p,8 [ ... ]` fixed 8-bit definition と lowercase Write call、top-level named integer 定義と RHS / numeric label operand 参照、anonymous block `[ ... ]`、one/two-arm IF `%=`、native While `*=condition` である。definition bodyは独立ownerへcompileされ、block内の label / control はそのownerを使う。ordinary blockは surrounding owner へ inline compileされ、numeric label namespaceを共有する。IF の else は次 source form が `[` のときだけ読み、block 深さは16までである。通常 IF で条件の先頭が隣接する Cell byte selector のときは、selector 単独の非ゼロ判定または符号なし比較を直接生成する（偽側への absolute JMP 込みで単独7 B、比較9 B）。この条件は値 stack を使わず、一般式には戻らない。通常 IF の左が裸の全幅 Cell で、条件全体が `<`、`>=`、`>`、`<=` のいずれかと右の全幅 Cell / 整数（十進・16進・定義済み整数名）1個で完結する場合は、符号付き16 bit 比較を17 Bで直接生成する。`>` と `<=` は左右を source 順に解決してから、生成時だけ逆順の `<` と `>=` にする（定数を1だけずらさない）。低位の CMP の carry を高位の SBC に渡し、signed overflow 時に符号を反転する。同じ左右辺の形の `==` と `!=` は、符号ではなく16 bit全体の一致・不一致で判定し、15 Bで直接生成する。低位が異なれば高位を読まずに結果が確定し、低位が等しいときだけ高位を比較する。真なら直後の block へ進み、偽なら同じ owner 内へ JMP する。値 stack・追加RAMは使わない。これ以外の裸 Cell 条件と、括弧・`~` から始まる IF は従来の stack 経路を使う。While は先頭が selector でも通常の bounded RHS 条件式として扱い、その後に required body block を1つ取り、条件コードをループ先頭へ生成する。backend の JZ placeholder、direct jump、patch を使って loop を生成する。IF の forward patch と While の exit patch / loop target は、block の入れ子深さに対応する frontend-private な各16-entry table に保持する。式の入れ子上限は独立している。条件式の結果は runtime で各反復1 Cell消費される。named integer はトップレベルで `.NAME := value` と定義し、`.NAME` と参照する。名前本体は `[A-Z][A-Z0-9_]+` の2〜16 byteで、接頭の `.` は名前の長さに含めず表にも保存しない。右辺は signed i16 decimal literal、16進 literal または定義済み整数名を `+` / `-` / `*` でつないだ式で、左結合・優先順位なし、各演算は16 bitで wrap する（`2+3*4` は20）。十進リテラルは `-32768..32767` で、負号を付けられるのは十進リテラルだけである。例えば `.WIDTH:=8 .HEIGHT:=8 .SIZE:=.WIDTH*.HEIGHT .BASE:=.SIZE+7` と領域を配置できる。整数と静的byte列の合計は compile-run あたり128件までである。通常 statement と同じ空白・改行・コメント・source 終端で区切り、`.MAX:=10 .MIN:=-1 A=.MAX` のように同一行に置ける。`:=` の前後には ASCII space / HTAB を許すが、式内部の空白・改行は許さない。括弧、除余、比較、bitwise 演算、register、入力、乱数、stack、静的byte列名・添字は式に使えず、例えば `.AA:=1 +2`、`.BB:=(1+2)`、`.CC:=-.AA` は失敗する。通常式では grouping、除余、bitwise 演算も使える。全二項演算子は同一優先順位・左結合で、実行時の operand は左から右へ評価し短絡しない。シフトの回数はコンパイル時に確定する。bitwise 演算は raw 16 bit に適用し signed Cell を返す。専用 NOT はなく、`B^-1` または `B^$FFFF` で全16 bitを反転できる。静的byte列の数値要素には十進または16進のリテラルを使い、式や定数名は使えない。定義後のみ参照でき、重複定義と旧形式 `==NAME,value` や裸の複数文字定数参照は compile failure となる。constant table / spelling は compile-only で runtime code へ出力しない。`^=operand` は owner-local numeric label を定義し、`#=operand` は同じ owner 内へ無条件 jump する。operand は decimal、16進 literal または `.NAME` 形式の定義済み named integer で、直接 label 式は使えない。解決後の範囲は `0..32767`。label / fixup の重複、未解決、容量超過は backend compile failure となり runtime を開始しない。

```sh
cargo test -p vtlxx --test sim65_frontend -- --ignored
```

採用 ADR [#679](https://github.com/kkismd/vtlxx/issues/679) の16進 literal は `$` と大文字 ASCII の16進数字1〜4桁であり、raw16 pattern を Cell に格納する。通常式の値位置では `$` 直後が16進数字なら literal、それ以外は従来の待機入力となる。`$=$41` は文字 `A` を出力する。名前付き整数・静的byte列・直接ラベルでは裸の `$` は無効であり、静的byte要素は `0..255`、直接ラベルは `0..32767` の範囲に限る。詳細と例は [crate README](../README.md#expression) を参照する。

`?="..."` は ASCII bytes を改行なしで出力する。文字列は生成コード arena 内に最大255 byteずつ格納し、実行時に固定長 helper で出力する。空文字列は出力せず、escape と複数行文字列には対応しない。arena の容量不足や不正な文字列では runtime を開始しない。

## 手動実行 CLI（#365）

`target/sim65_cli.s` は CLI 専用entryで、`_main` から `fe_compile_run` を一度呼ぶ。compile成功時は既にfrontendが実行したruntimeの後で `halt(0)` し、compile error時は `fe_compile_status` を `$80` と OR したtarget statusで終了する。test probe用entryとは分離し、追加serial readやsentinel出力を行わない。

crate root の `vtlxx6502` host binary は source を raw bytes で読み、長さを u16（最大65,535 bytes）で検証し、little-endian length header を付ける。`ca65` / `ld65` を使い mos6502 adapter を固定 raw image に link し、専用 host で実行する。一時 directory は終了時に削除する。Linux の全機能に加え、Windows x64 native / MSVC では開発利用向けに非対話実行と NES ROM 生成をサポートする。Windows interactive / raw とその他 OS の実行要求は source 読込前に拒否する。独立した sim65 fixture は従来の設定と `sim6502.lib` を使う。

repository root からの例（製品実行には `ca65` と `ld65` が必要）:

```sh
printf 'A=$ ?=A' > /tmp/input.vtl
printf 'A' > /tmp/input.bin
cargo run -p vtlxx --bin vtlxx6502 -- /tmp/input.vtl --runtime-input /tmp/input.bin
```

このコマンドは `65` を出力する。非対話では `--runtime-input` が指定されなければ runtime 入力は空の EOF であり、stdin を待たない。`--seed` は符号付き16 bit の初期 seed を指定し、省略時は OS entropy を使う。固定 seed により `!` の値を再現できる。`--cycle-limit` は正の guest cycle 数で、非対話の既定は 4,000,000、対話時の既定は無制限である。上限到達時は status 126 で終了する。入力待ち時間は guest cycles に含まれない。

mos6502 は対話・非対話のどちらでも guest 出力を標準出力へ逐次送出する。host の診断は標準エラーへ出す。対話では runtime 入力を標準入力に接続する。`--interactive` と `--runtime-input` は併用できない。端末の既定 canonical mode では通常、改行まで入力が届かない。

```sh
cargo run -p vtlxx --bin vtlxx6502 -- /tmp/input.vtl --interactive
```

逐字入力が必要な場合は Linux の TTY 上で raw mode を明示する。次の例では Try がその時点の入力を一度だけ読み、その後 Wait が次の文字を待つ。

```sh
printf '?=` ?=$' > /tmp/try.vtl
cargo run -p vtlxx --bin vtlxx6502 -- /tmp/try.vtl --interactive --raw-tty
```

`--raw-tty` は mos6502 の `--interactive` と TTY stdin が必要で、echo を無効にする。正常終了・エラーおよび SIGINT / SIGTERM / SIGHUP / SIGQUIT では端末設定を復元する。SIGTSTP では停止前に復元し、SIGCONT 後に再適用する。捕捉できない SIGKILL / SIGSTOP ではこの復元を保証できない。

source と runtime は同じ入力 session を共有するが、source frame の読み取りと compile 完了後に runtime が開始する。Wait (`$`) は入力を blocking で待ち、NUL を読み捨て、byte または EOF の -1 を返す。Try（バッククォート）は待たずに最大1 byteを消費し、未到着と raw NUL を 0、EOF を -1 として返す。EOF は後続の Wait / Try でも維持され、Fatal は guest status 6 で停止する。通常 sim65 の Try は未対応で入力を消費せず status 6 となる。

mos6502 用 adapter と host の間では、private service `$FFEF` が Try、`$FFF0` が Wait、`$FFF1` が A の 1 byte 出力、`$FFF2` が A の status による非復帰の終了を担う。出力は byte をそのまま書き、flush が成功してから guest に戻る。これらは portable runtime ABI ではなく、通常の sim65 adapter とは別である。`$FFF3..$FFFF` は未提供 service として拒否する。

製品は内部 link した header のない raw image のみを使う。配置は zero page `$0000..$00FF`、hardware stack `$0100..$01FF`、load / entry `$0200`、service 予約 `$FFEF..$FFFF` である。host は実行ごとにゼロ初期化 RAM に payload を置き、PC=`$0200`、S=`$FF`、D=0、I=1、cycles=0、IRQ/NMI なしで開始する。BSS と zero page は file に含めず、C startup、software stack、`sim6502.lib` は使用しない。loader は payload の空と最大長（65,007 B）を検査するが、任意の短縮・破損、旧形式や CPU 違いを識別できない。外部 image の入力は受け付けない。source frame の長さ header はこの image と別である。

byte 直接アクセス先の選定では、対象と同じ構成の object を `ld65 -m mapfile` で link し、map の segment list と linker 設定を照合する。ZEROPAGE、CPU hardware stack、ENTRY、CODE、RODATA、DATA、BSS（生成 arena を含む）および service 予約との非重複を確認する。sim6502 ではさらに使用する cc65 software stack の範囲も確認する。raw payload 長には BSS や ZP が含まれず、歴史的な map も現行配置を示さないため、いずれからも空き RAM を推定できない。製品 CLI の `byte_access_test_address_is_free_in_product_link` は `build_image(Some(1234))` と同じ object の map で `$F000..$F003` の非重複を検査するが、これは現在のテスト条件に限り、ユーザー領域 API や実機 RAM の保証ではない。

mos6502 host は標準の [`mos6502` 0.10.1](https://crates.io/crates/mos6502/0.10.1)（BSD-3-Clause）を使い、固定された依存元と version は [Cargo.lock](../../../Cargo.lock) に記録する。CPU core と cc65 は改造しない。

## 現行の6502資源構成

現在のsim65用コンパイラは、生成コードと不変の静的byte列を保持する **24,576 B（24 KiB）arena** を使用する。コードと手続テンプレートsourceを共有する旧方式は[#528](https://github.com/kkismd/vtlxx/issues/528)と[#529 / PR #534](https://github.com/kkismd/vtlxx/pull/534)により廃止された。patch追跡には最大49件のoperand address表（98 B）を使用し、成功したpatchは一度だけ消費する。完成履歴のbitsetは廃止し、直前に完成したownerからのみ公開することで、ownerの完成・公開とコード境界の検査を維持している。

以下は #652 当時の sim65 CLI の同一 module・cc65 V2.18 による歴史的な静的リンク計測であり、現行製品の配置ではない:

| 領域 | 前提 main | 変更後 |
| --- | ---: | ---: |
| ZEROPAGE | 134 B | 134 B |
| BSS | 32,265 B | 29,291 B |
| CODE | 6,979 B | 6,913 B |
| RODATA | 41 B | 33 B |

変更後のarenaは `$2993..$8992`、patch表は `$8993..$89f4`、BSSは `$1d92..$8ffc`。CPU stackは `$0100..$01ff`、cc65 software stackは `$f7f0..$ffef` で、BSS末尾からsoftware stackまで26,611 B空く。共有ZPの `zp_phase` は100 B予約で、entry、status、cc65共通ZPは別領域である。アドレスはABIではなく、実際の配置はlink mapを正本とする。IRQ/NMIを含む実機安全性はこの計測の対象外。

## 過去の計測記録: Micro TREK の sim65 E2E と資源（#513）

この節のアドレス、領域、cycles、stackに関する記述は **#513で計測した当時の構成を保存する歴史的記録** である。現在のarenaはコードと静的byte列を共有し、汎用work stackはすでに削除されている。以下のテストや測定スクリプトを最新`main`で実行しても、当時の配置やcyclesが再現されるとは限らない。現行の値は上節と最新の実装・計測PRを参照する。

基準 main `07350a863c450529d098fbd5f2bf896deb9d00cf`、Ubuntu cc65 package 2.19-1 の ca65/ld65/sim65 V2.18 で測定。正本 `examples/micro_trek.vtl` を変更せず固定 seed 0 で使う。以下は repository root から実行する。

```sh
cargo test -p vtlxx --test micro_trek_e2e
cargo test -p vtlxx --test sim65_micro_trek_e2e -- --ignored
python3 crates/vtlxx/tests/fixtures/micro_trek/measure_sim65.py
```

E2E は Rust 側の 5 テストに対応する 7 入力系列を raw stdout/stderr と正常終了で比較し、別に Linux の対話モードで `COMMAND :` を入力前に受信してから X を送る。一括実行は 4,000,000,000 cycles、各子プロセスは 120 秒を上限とする。Rust 側の独立した出力期待値も維持する。CLI は内部 storage や PRNG の最終値を公開しないため、その一致は主張しない。Rust の `micro_trek_lifecycle::replay_initialization_continues_the_random_stream` は storage[192] の継続を、`micro_trek_turn_end::win_precedes_dock_and_attack_even_when_energy_and_days_are_exhausted` は勝利優先を直接検査する。実 CLI の勝利は未到達。6502 の `sim65_runtime::storage_all_cells_aliases_and_reinitialization` は 256 Cell と ring の非 alias を検査する。EOF と敗北・RETRY は上記 E2E で観測する。

正式 module の `ld65 -m/-Ln` 静的配置は ZP `$0000..$008c` (141 B)、CODE `$0229..$2069`、RODATA `$206a..$209a`、DATA `$209b..$20e1`、BSS `$20e2..$a78a`。arena `$2b9e..$8b9d` は 24,576 B、patch/completed bitset は各 3,072 B、定数表は 128×19 = 2,432 B、storage は 256×2 = 512 B。CPU stack は `$0100..$01ff`、cc65 software stack は `$f7f0..$ffef`、BSS 末尾から後者までの空きは 20,581 B。終端 wrap と静的重複はない。compile/runtime ZP overlay は 111 B、entry と両 status は独立した 4 B、cc65 共通 ZP は 26 B。アドレスは ABI ではない。

測定当時の script は同じ module の link map/labels を生成し、sim65 `-c` で総 cycles を別実行で取得した。現在の script は製品 build と source list が異なり、`compiler/session.s` が含まれないため、再利用時には確認が必要である。EOF 30,211,835、表示後 X 31,352,775、2 回敗北・RETRY 47,418,752 cycles。compile/runtime 相別は未計測。script は別途 frontend の一時コピーに成功した `fe_build_driver` の直後、runtime 開始前の `cc_cursor` を出力して停止する診断を挿入する。診断 binary の arena は `$2bad`、cursor は `$687f`、生成量 15,570 B、残り 9,006 B。ゲームは P0a を使わない。この値は診断 binary の測定であり production CLI の直接観測ではない。

動的 CPU S、value/work stack、cc65 software SP の最大使用量は本測定では未計測で、全経路の動的安全性は未証明。静的非重複はその証明ではない。compile guard は S < 25 を検出するが runtime や IRQ/NMI に適用しない。この測定時点の共有 arena と template 専用テストは #528 によって廃止された。現行の arena と owner の検証は `sim65_backend` を参照。EC09 #463 の完了判定には、未測定の stack と相別 cycles、および実 CLI 勝利未到達を含めて評価が必要。

