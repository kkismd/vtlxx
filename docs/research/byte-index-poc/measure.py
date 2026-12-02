#!/usr/bin/env python3
"""Measure actual compiler output using the #754 row/column input data."""
import pathlib
import subprocess
import sys

sys.dont_write_bytecode = True
import cycles

HERE = pathlib.Path(__file__).resolve().parent


def main():
    output = pathlib.Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=False)
    cycles.instrument(output / 'raw', None)
    project = output / 'runner'
    (project / 'src').mkdir(parents=True)
    (project / 'Cargo.toml').write_text('[package]\nname="byte-index-measure"\nversion="0.1.0"\nedition="2021"\n[dependencies]\nmos6502="=0.10.1"\n')
    (project / 'src/main.rs').write_bytes((HERE / 'cycles.rs').read_bytes())
    subprocess.run(['cargo', 'build', '--offline', '--manifest-path', str(project / 'Cargo.toml')], check=True)
    for column in (False, True):
        for mode in ('normal', 'byte', 'unroll'):
            n = 15 if column else 16
            start, step, second = (3, 16, 0xa700) if column else (48, 1, 0xa600)
            count = 4 if mode == 'unroll' else 1
            def block():
                text = f' B=:($A000,IL) :=($B000,JL),:($A500,BL)'
                if mode != 'normal': text += ' J=JL+1'
                destination = 0xb001 if mode == 'normal' else 0xb000
                text += f' :=(${destination:04X},JL),:(${second:04X},BL)'
                if mode != 'normal': text += f' J=JL+1 I=IL+{step}'
                return text
            source = '&=r8 [' + block() * count + ' ] '
            if column and mode == 'unroll': source += '&=s8 [' + block() * 3 + ' ] '
            loops = n // count
            source += f'&=p [ I={start} J=0 A=0 *=A<{loops} [ r=()'
            if mode == 'normal': source += f' J=J+2 I=I+{step}'
            source += ' A=A+1 ]'
            if column and mode == 'unroll': source += ' s=()'
            source += ' ] p=()'
            name = ('col' if column else 'row') + '_' + mode
            fixture = output / (name + '.vtl')
            fixture.write_text(source)
            expected = bytearray()
            for k in range(n):
                index = (start + step*k) & 255
                terrain = ((index % 16)*3 + (index // 16)*5) % 4
                expected.extend((11+10*terrain, 11+10*terrain+(2 if column else 1)))
            data = output / (name + '.bin')
            data.write_bytes(expected)
            last_index = (start + step*(n-1)) & 255
            last_b = ((last_index % 16)*3 + (last_index // 16)*5) % 4
            final_i = (start + step*n) if mode == 'normal' else (start + step*n) & 255
            cells = f'{loops},{last_b},{final_i},{2*n}'
            print(f'\n{name}: {source}', flush=True)
            main_offset = 1 + {'normal': 32, 'byte': 65, 'unroll': 257}[mode] + 1
            if column and mode == 'unroll': main_offset += 193 + 1
            subprocess.run([str(project / 'target/debug/byte-index-measure'), str(output/'raw/probe.bin'), str(output/'raw/probe.lbl'), str(fixture), '', str(data), cells, str(main_offset)], check=True)

    # Variable position and quadrant: four fixed bodies selected by ordinary IF.
    masks = (0xfc, 0xf3, 0xcf, 0x3f)
    for quadrant in range(4):
        source = ''
        for i, name in enumerate('abcd'):
            source += f'&={name}8 [ ~=:($B000,JL)&${masks[i]:02X}|{2 << (2*i)} :=($B000,JL),~ ] '
        source += f'&=p [ J=3 Q={quadrant} '
        source += '%=Q<2 [ %=Q<1 [ a=() ] [ b=() ] ] [ %=Q<3 [ c=() ] [ d=() ] ] '
        source += '] p=()'
        fixture = output / f'attribute{quadrant}.vtl'
        fixture.write_text(source)
        expected = bytearray([0xac]*8)
        expected[3] = (0xac & masks[quadrant]) | (2 << (2*quadrant))
        data = output / f'attribute{quadrant}.bin'
        data.write_bytes(expected)
        print(f'\nattribute{quadrant}: {source}', flush=True)
        subprocess.run([str(project/'target/debug/byte-index-measure'), str(output/'raw/probe.bin'), str(output/'raw/probe.lbl'), str(fixture), '', str(data), f'3,{quadrant}', '69', 'attribute'], check=True)

    for window in range(2):
        source = ('&=a8 [ :=($B000,JL),:($A000,IL) ] '
                  '&=b8 [ :=($B000,JL),:($A100,IL) ] '
                  f'&=p [ I=17 J=3 Q={window} %=Q<1 [ a=() ] [ b=() ] ] p=()')
        fixture = output/f'window{window}.vtl'
        fixture.write_text(source)
        expected = bytearray(8)
        expected[3] = (10 if window == 0 else 20) + (3+5)%4
        data = output/f'window{window}.bin'
        data.write_bytes(expected)
        print(f'\nwindow{window}: {source}', flush=True)
        subprocess.run([str(project/'target/debug/byte-index-measure'), str(output/'raw/probe.bin'), str(output/'raw/probe.lbl'), str(fixture), '', str(data), f'17,3,{window}', '25', 'window'], check=True)


    # Fifteen cells in a 16x32 column, starting at row 15, cross the
    # 256-byte window; I is full 16-bit and the two bodies use I.low.
    def band_body(base):
        return (f' B=:(${base:04X},IL) :=($B000,JL),:($A500,BL) J=JL+1 '
                ':=($B000,JL),:($A700,BL) J=JL+1 ')
    source = ('&=a8 [' + band_body(0xa000) + '] &=b8 [' + band_body(0xa100) + '] '
              '&=p [ I=243 J=0 A=0 *=A<15 [ %=I<256 [ a=() ] [ b=() ] I=I+16 A=A+1 ] ] p=()')
    fixture = output/'band.vtl'; fixture.write_text(source)
    expected = bytearray()
    for y in range(15,30):
        terrain = (3*3+y*5+y//16)%4
        if y >= 16:
            assert terrain != (3*3+(y-16)*5)%4  # wrong first-window read
        expected.extend((11+10*terrain, 13+10*terrain))
    expected.extend((0, 0))  # unchanged bytes immediately after the column
    data = output/'band.bin'; data.write_bytes(expected)
    subprocess.run([str(project/'target/debug/byte-index-measure'), str(output/'raw/probe.bin'), str(output/'raw/probe.lbl'), str(fixture), '', str(data), '15,3,483,30', '111', 'band'], check=True)

    # Four independently selected quadrants, varying palette IDs and shadow
    # indices; neighbouring shadow bytes are checked against their initial value.
    source = ''
    for q, name in enumerate('abcd'):
        source += f'&={name}8 [ P=:(${0xa500+q*256:04X},BL) ~=:($B000,JL)&${masks[q]:02X}|PL :=($B000,JL),~ ] '
    source += '&=p [ '
    for q in range(4):
        source += f'J={1+2*q} B={(q+1)%4} Q={q} %=Q<2 [ %=Q<1 [ a=() ] [ b=() ] ] [ %=Q<3 [ c=() ] [ d=() ] ] '
    source += '] p=()'
    fixture = output/'attributes.vtl'; fixture.write_text(source)
    expected = bytearray([0xac]*32)
    for q in range(4):
        expected[1+2*q] = (0xac & masks[q]) | (((q+1)%4) << (2*q))
        assert expected[1+2*q] != 0xac
    data = output/'attributes.bin'; data.write_bytes(expected)
    subprocess.run([str(project/'target/debug/byte-index-measure'), str(output/'raw/probe.bin'), str(output/'raw/probe.lbl'), str(fixture), '', str(data), '0,7,0,3', '109', 'attributes'], check=True)


if __name__ == '__main__':
    main()
