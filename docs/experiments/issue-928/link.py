from pathlib import Path
import subprocess, sys

# Based on issue-883/link.py at 22ebed3; each full production tree is assembled without an experiment wrapper.
out = Path(sys.argv[1]).resolve()
roots = [Path(arg).resolve() / 'crates/vtlxx/6502' for arg in sys.argv[2:]]
if len(roots) != 2:
    sys.exit('usage: link.py OUT BASE_TREE FINAL_TREE')
out.mkdir(parents=True, exist_ok=True)
core = ['frontend/basic.s', 'frontend/source.s', 'compiler/session.s',
        'compiler/arena.s', 'compiler/emitter.s', 'compiler/owner.s', 'compiler/binding.s']
rt = ['runtime/state.s', 'runtime/primitives.s', 'runtime/arithmetic.s']
raw = ['target/sim65_cli.s'] + core + ['target/zp_layout.s'] + rt + ['target/mos6502_adapter.s']
cross = ['target/zp_layout.s', 'target/nes_cross_host.s'] + core + rt + [
    'target/nes_adapter.s', 'target/nes_startup.s', 'target/nes_interrupt.s', 'target/nes_cross_stubs.s']
for name, sources in [('raw', raw), ('cross', cross)]:
    for variant, root in zip(('A', 'B'), roots):
        objects = []
        for i, source in enumerate(sources):
            obj = out / f'{name}_{variant}_{i}.o'
            args = ['ca65', '-g', '-D', 'VTLXX_RAW']
            if name == 'cross':
                args += ['-D', 'NES_CROSS=1']
                if 1 <= i <= 8:
                    args += ['-D', 'NES_CROSS_HOST=1']
            path = root / source
            if source == 'runtime/state.s':
                args += ['-l', str(out / f'{name}_{variant}.lst')]
            subprocess.run(args + [str(path), '-o', str(obj)], check=True)
            objects.append(str(obj))
        cfg = 'target/mos6502.cfg' if name == 'raw' else 'target/nes_cross.cfg'
        args = ['ld65', '-C', str(root / cfg)]
        if name == 'raw':
            args += ['-D', 'VTLXX_LOAD=0x0200', '-D', 'VTLXX_SERVICE=0xffef']
        stem = out / f'{name}_{variant}'
        subprocess.run(args + ['-o', str(stem) + '.bin', '-m', str(stem) + '.map',
                              '-Ln', str(stem) + '.lbl'] + objects, check=True)
        print(name, variant, Path(str(stem) + '.bin').stat().st_size, 'bytes')
        print(Path(str(stem) + '.map').read_text().split('Segment list:')[1].split('Exports list')[0].strip())
