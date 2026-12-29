"""Build a product ROM and independently collect the matching cross-link map."""
import hashlib
import re
import subprocess
from pathlib import Path

FILES = [('6502/target/zp_layout.s', False), ('6502/target/nes_cross_host.s', True), ('6502/frontend/basic.s', True), ('6502/frontend/source.s', True), ('6502/compiler/session.s', True), ('6502/compiler/arena.s', True), ('6502/compiler/emitter.s', True), ('6502/compiler/owner.s', True), ('6502/compiler/binding.s', True), ('6502/runtime/state.s', False), ('6502/runtime/primitives.s', False), ('6502/runtime/arithmetic.s', False), ('6502/target/nes_adapter.s', False), ('6502/target/nes_startup.s', False), ('6502/target/nes_interrupt.s', False), ('6502/target/nes_cross_stubs.s', False)]

def build(d, cli, source, root, archive, g):
    d.mkdir(parents=True, exist_ok=True)
    src = d / "integrated.vtl"
    src.write_text(source, encoding="utf-8", newline="\n")
    chrdata = (archive / g.g2.FIXED_CHR).read_bytes()
    assert g.sha(chrdata) == "7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5"
    (d / "maze.chr").write_bytes(chrdata)
    rom = d / "integrated.nes"
    subprocess.run([cli, src, "-o", rom], check=True, timeout=180)
    objects = []
    for i, (name, host) in enumerate(FILES):
        obj = d / f"{i}.o"
        args = ["ca65", "-D", "NES_CROSS=1", "-D", "VTLXX_RAW"]
        if host:
            args += ["-D", "NES_CROSS_HOST=1"]
        subprocess.run([*args, root / "crates/vtlxx" / name, "-o", obj], check=True)
        objects.append(obj)
    subprocess.run(["ld65", "-C", root / "crates/vtlxx/6502/target/nes_cross.cfg",
                    "-o", d / "cross.bin", "-Ln", d / "cross.lbl",
                    "-m", d / "cross.map", *objects], check=True)
    binary=rom.read_bytes()
    assert len(binary)==40976 and binary[:8]==b'NES\x1a\x02\x01\x01\0' and binary[-8192:]==chrdata
    seg=(d/'cross.map').read_text().split('Segment list:')[1].split('Exports list')[0]
    segments={k:[int(v,16) for v in (a,b,c)] for k,a,b,c in re.findall(r'^(\w+)\s+(\w{6})\s+(\w{6})\s+(\w{6})\s+',seg,re.M)}
    assert segments['ARENA']==[g.BASE,0xfff9,24576] and segments['TARGET_BSS'][:2]==[0x300,0x50e] and segments['ZEROPAGE'][2]==108
    labels={k:int(v,16) for v,k in re.findall(r'^al (\w+) \.(\S+)$',(d/'cross.lbl').read_text(),re.M)}
    data=binary[16+g.BASE-0x8000:16+32768-6].rstrip(b'\xff')
    assert data[-1]==0x60
    info=dict(arena_bytes=len(data),source_bytes=len(src.read_bytes()),procedures=len(re.findall(r'^\s*&=\w+(?:,8)?\s+\[',source,re.M)),
       static_columns=len(re.findall(r'^\s*\.\w+\s*:=\s*\[',source,re.M)),
       integer_names=len(re.findall(r'^\s*\.\w+\s*:=\s*(?!\s*\[)\S',source,re.M)),
       source_sha256=g.sha(src.read_bytes()),rom_sha256=g.sha(binary),chr_sha256=g.sha(chrdata),segments=segments)
    assert info['source_bytes']<=65535 and info['procedures']<=64 and info['integer_names']+info['static_columns']<=128 and len(data)<=24576
    return dict(d=d,rom=rom,data=data,labs=labels,info=info)
