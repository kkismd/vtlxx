"""Rebuild #988 S4 from the pinned proposal; run both bodies through the #946 oracle."""
import csv
import difflib
import hashlib
import io
from pathlib import Path
import re
import struct
import subprocess as sp
import sys
import tarfile
from unittest.mock import patch

from game_s4 import HERE

EVID = HERE.parent / 'evidence'
BYTE = HERE.parents[1] / 'byte-storage-875'
sys.path.insert(0, str(BYTE / 's3'))
import game_s3 as s3
from check_sources import oracle, terrain


def sha(data):
    return hashlib.sha256(data).hexdigest()


def rows(name):
    with (EVID / name).open(newline='') as f:
        return list(csv.DictReader(f))


def reconstruct():
    body = s3.game()
    assert body.encode('ascii') == (BYTE / 's3/evidence/S3.vtl').read_bytes()
    assert sha(body.encode('ascii')) == '9b1a99cae47de013a0c5abd09d993353541b4ab492ccfe901ce1b3a93f09249e'
    proposed = [r for r in rows('eligibility.csv') if r['source_class'] == 'proposed']
    inventory = {r['id']: r for r in rows('inventory.csv')}
    assert len(proposed) == len({r['id'] for r in proposed}) == 42
    assert sorted(inventory[r['id']]['kind'] for r in proposed) == ['simple']*35 + ['truth']*7
    owners = {}
    lines = body.splitlines(keepends=True)
    current = None
    for index, line in enumerate(lines, 1):
        if m := re.match(r'\s*&=(\w+)', line):
            current = m[1]
        owners[index] = current
    # Columns point to '%' in S3, not the shifted S4 positions. Replace right to left.
    for r in sorted(proposed, key=lambda r: tuple(map(int,r['id'].split('.'))), reverse=True):
        line, col = map(int, r['id'].split('.'))
        inv = inventory[r['id']]
        before, after = r['S3'], r['proposal']
        assert owners[line] == inv['owner'] and inv['expr'] == before, r
        assert re.fullmatch(r'[A-Z](?:(?:==|!=|<=|>=|<|>)(?:[A-Z]|\d+))?', before)
        assert re.sub('[A-Z]', lambda m: m[0]+'L', before) == after, r
        start = col-1
        src = lines[line-1]
        assert src.startswith('%='+before+' [', start), r
        lines[line-1] = src[:start+2]+after+src[start+2+len(before):]
    # Independent of the positional table above: byte-exact match with the fixed patch.
    delta = ''.join(difflib.unified_diff(body.splitlines(True), lines, 'S3 (measured)',
                                         'selector conditions (proposal only)', n=0))
    assert delta.encode('ascii') == (EVID / 'proposed.diff').read_bytes()
    return body, ''.join(lines)


def build(out):
    tree = out / 'tree'
    tree.mkdir()
    base = s3.s2.BASE
    assert base == '55d4d2fd33899dec17727fcec0f18bfa318d8b70'
    archive = sp.check_output(['git','archive',base,'crates'],cwd=s3.s2.ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as t:
        t.extractall(tree, filter='data')
    sp.run(['git','init','-q'],cwd=tree,check=True)
    saved = (BYTE/'s3/evidence/report.txt').read_text().splitlines()
    report = ['#988: same C2 / fixed #985 source proposal', f'baseline {base}']
    for path in [s3.s2.U/'fixed',s3.s2.U/'ordinary',BYTE/'read',BYTE/'write']:
        patchfile = path / 'compiler.patch'
        entry = f'{patchfile.relative_to(s3.s2.ROOT)} {sha(patchfile.read_bytes())}'
        assert entry in saved
        report.append(entry)
        sp.run(['git','apply',str(patchfile)],cwd=tree,check=True)
    for tool in ('ca65','ld65','sim65'):
        report.append(sp.check_output([tool,'-V'],stderr=sp.STDOUT,text=True).strip())
    d = out/'C2'
    d.mkdir()
    with patch.object(terrain,'ROOT',tree):
        image, depth = terrain.sim65_cli(d)
    entry = f'C2 sha256 {sha(image.read_bytes())}'
    assert entry in saved
    report.append(entry)
    return image, depth, report


def main(out):
    if not __debug__:
        raise RuntimeError('requires assertions')
    out.mkdir(parents=True,exist_ok=False)
    evidence = out/'evidence'
    evidence.mkdir()
    s3body,s4body = reconstruct()
    (evidence/'S4.vtl').write_bytes(s4body.encode('ascii'))
    image,depth,report = build(out)
    for name,body in [('S3',s3body),('S4',s4body)]:
        report.append(f'{name} sha256 {sha(body.encode("ascii"))}, {len(body)} bytes')
    assert len(oracle.CASES) == 14 and sum(len(steps) for _,steps in oracle.CASES.values()) == 22
    assert oracle.sim65_cli is terrain.sim65_cli
    # Keep all setup, input, observation code and expectations unchanged.
    # Reuse the single built image for every compile/run in both variants.
    for name,body in [('S3',s3body),('S4',s4body)]:
        with patch.object(oracle,'game',lambda: body), patch.object(oracle,'setup',s3.setup), \
             patch.object(oracle,'sim65_cli',lambda _: (image,depth)):
            oracle.verify(out/name)
    with (evidence/'cases.tsv').open('w') as f:
        w=csv.writer(f,delimiter='\t',lineterminator='\n')
        w.writerow(['case','snapshots','S3_input_sha256','S4_input_sha256','common_tail_sha256','oracle_checked_stdout_sha256'])
        for key in [*oracle.CASES,'synthetic']:
            tails=[]; hashes=[]
            for name,body in [('S3',s3body),('S4',s4body)]:
                src=(out/name/(key+'.vtl')).read_bytes()
                assert src.startswith(body.encode('ascii'))
                tails.append(src[len(body):]); hashes.append(sha(src))
            assert tails[0] == tails[1]
            stdout=(out/'S4'/(key+'.stdout')).read_bytes()
            assert stdout == (out/'S3'/(key+'.stdout')).read_bytes()
            w.writerow([key,len(oracle.CASES[key][1]) if key!='synthetic' else 0,*hashes,sha(tails[0]),sha(stdout)])
    # Representative migrated simple/truth forms still need temporary stack space in C2.
    for expr,room in [('DL==0',2),('SL',1)]:
        for n in (14,15,16):
            src=('D=0 S=1 ~='+','.join(map(str,range(1,n+1)))+' %='+expr+
                 ' [ ?="T" ] ?="E"'+' ?="," ?=~'*n).encode('ascii')
            p=sp.run(['sim65','-x','200000000',image],input=struct.pack('<H',len(src))+src,capture_output=True)
            expected=b'TE'+b''.join(b','+str(i).encode() for i in range(n,0,-1))
            ok=n+room<=16
            assert (p.returncode,p.stdout)==((0,expected) if ok else (2,b'')), (expr,n,p)
            report.append(f'C2 {expr} depth={n} status={p.returncode} stdout={p.stdout.decode()!r}')
    report.append('Each: 14 cases, 22 full updates (25 cells and stack prefix), synthetic phase=2,event=16.')
    (evidence/'report.txt').write_text('\n'.join(report)+'\n')


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
