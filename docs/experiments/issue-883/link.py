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