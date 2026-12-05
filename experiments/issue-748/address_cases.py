from pathlib import Path
import struct, subprocess

base = Path('.tmp/issue-748')
cases = {
    'call': '&=p [ A=7 ] p=()',
    'labels': '&=p [ #=20 ^=10 A=1 #=30 ^=20 #=10 ^=30 ] p=()',
    'flow': 'A=0 *=A<2 [ A=A+1 ] %=A [ B=3 ] [ B=4 ]',
    'static': '.DATA := ["XYZ"] A=.DATA(1)',
    'storage': 'A=$1234 @=3,A B=@(3)',
    'indexed': '&=p8 [ :=($0600,AL),7 B=:($0600,AL) ] p=()',
    'chunks': 'A=1 &=p [ B=2 ] A=3 p=()',
}
expected = {
    # Values derive from the selected $8800 origin and fixture instruction
    # positions, rather than reading the generated branch operands.
    'call': [(14, '20 01 88'), (18, '20 00 88 20 0e 88')],
    'labels': [(1, '4c 13 88'), (16, '4c 16 88'), (19, '4c 04 88')],
    'flow': [(32, '4c 3a 88'), (55, '4c 0c 88'), (68, '4c 56 88'), (83, '4c 62 88')],
    'static': [(0, '4c 06 88 58 59 5a'), (13, 'a9 03 85 5d a9 88 85 5e')],
    'storage': [(0, 'a9 34 a2 12'), (24, '20 e1 80'), (34, '20 b6 80')],
    'indexed': [(1, 'a9 07 a4 29 99 00 06 a4 29 b9 00 06 85 2b a2 00 86 2c')],
    'chunks': [(42, '20 00 88 20 1a 88 60')],
}
for name, source in cases.items():
    data = source.encode('ascii')
    source_file = base / f'case-{name}.src'
    artifact = base / f'case-{name}.bin'
    source_file.write_bytes(struct.pack('<H', len(data)) + data)
    proc = subprocess.run(['experiments/issue-748/runner/target/debug/nes-map-runner', str(base/'split/split.bin'), str(source_file), str(artifact)], capture_output=True, text=True)
    print(name, 'status', proc.returncode, proc.stderr.strip())
    if proc.returncode == 0:
        data = artifact.read_bytes()
        print('metadata', *(hex(n) for n in struct.unpack('<HHH', data[:6])))
        print('bytes', data[6:].hex(' '))
        for offset, literal in expected[name]:
            wanted = bytes.fromhex(literal)
            actual = data[6 + offset:6 + offset + len(wanted)]
            assert actual == wanted, (name, offset, wanted.hex(), actual.hex())
        print('fixed expectations passed')
        subprocess.run(['experiments/issue-748/runner/target/debug/address_probe', str(artifact), name], check=True)
    else:
        raise SystemExit(f'{name} failed')
