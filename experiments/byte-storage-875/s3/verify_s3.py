"""Reproduce the fixed #972 inputs, then test unchanged oracles against C2 and C0."""
import argparse
import csv
import difflib
import hashlib
import io
from pathlib import Path
import subprocess as sp
import sys
import tarfile
from collections import defaultdict
from unittest.mock import patch

import game_s3 as source
from game_s3 import s2
import check_sources as prior


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tsv(path, header, rows):
    with path.open('w') as f:
        w = csv.writer(f, delimiter='\t', lineterminator='\n')
        w.writerow(header.split())
        w.writerows(rows)


def compare(out, ref):
    if not __debug__:
        raise RuntimeError('requires Python assertions')
    out.mkdir(parents=True, exist_ok=False)
    evidence = out/'evidence'
    evidence.mkdir()
    # Reuse #972's assembled inputs instead of performing a second site census.
    # Pin the actual sources, not just the input manifest that travelled with them.
    with (s2.HERE/'evidence/inputs.tsv').open() as f:
        for r in csv.DictReader(f, delimiter='\t'):
            assert sha(ref/'inputs'/(r['name']+'.vtl')) == r['sha256'], r['name']
    old = (ref/'inputs/body/S2.vtl').read_text()
    rows = []
    new = source.reduce_s2(old, 'body', rows)
    assert new == source.game()
    (evidence/'S3.vtl').write_text(new)
    (evidence/'S2-S3.diff').write_text(''.join(difflib.unified_diff(
        old.splitlines(True), new.splitlines(True), 'S2.vtl', 'S3.vtl', n=0)))
    # Rebuild from a pinned source archive, never from a previously patched tree.
    tree = out/'C2-tree'
    tree.mkdir()
    raw = sp.check_output(['git', 'archive', s2.BASE, 'crates'], cwd=s2.ROOT)
    with tarfile.open(fileobj=io.BytesIO(raw)) as f:
        f.extractall(tree, filter='data')
    sp.run(['git', 'init', '-q'], cwd=tree, check=True)
    report = [f'baseline {s2.BASE}', 'Python '+sys.version.split()[0]]
    for name in ['ca65', 'ld65', 'sim65']:
        report.append(sp.check_output([name, '-V'], stderr=sp.STDOUT, text=True).strip())
    fixed_hashes = (s2.HERE/'write/evidence/report.txt').read_text().splitlines()
    for stage in (s2.U/'fixed', s2.U/'ordinary', s2.HERE/'read', s2.HERE/'write'):
        path = stage/'compiler.patch'
        entry = f'{path.relative_to(s2.ROOT)} {sha(path)}'
        assert entry in fixed_hashes
        sp.run(['git', 'apply', str(path)], cwd=tree, check=True)
        report.append(entry)

    d = out/'C2'
    d.mkdir()
    with patch.object(prior.terrain, 'ROOT', tree):
        candidate, depth = prior.terrain.sim65_cli(d)
    c0 = ref/'C0/correctness.prg'
    assert sha(c0) == '5835c5f419b22f70334236c087d26a1a6ebd60857dba43b5960bfd31e20e10b6'
    ref_depth = int(next(l.split()[1] for l in c0.with_suffix('.lbl').read_text().splitlines()
                         if l.endswith(' .rt_depth')), 16)
    assert depth == ref_depth   # identical input, including the stack depth observations
    report += [f'{k} sha256 {sha(p)}' for k, p in [('C0', c0), ('C2', candidate)]]
    expectations = defaultdict(list)
    for line in (s2.HERE/'evidence/verification.txt').read_text().splitlines():
        key, value = line.split('\t', 1)
        expectations[key].append(value)
    inventory = []
    def record(label, before, after):
        assert s2.census(before, False) == s2.census(after, False)
        inventory.append((label, s2.digest(before), s2.digest(after), len(before), len(after),
                          len(before.splitlines()), len(after.splitlines())))
        p = out/'inputs'/(label+'.vtl')
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(after)
    record('body', old, new)

    for key, (initial, _) in prior.oracle.CASES.items():
        before = (ref/'inputs/setup'/f'{key}.vtl').read_text()
        after = source.reduce_s2(before, 'setup/'+key, rows)
        assert after == source.setup(*initial)
        record('setup/'+key, before, after)
    # Includes the genuine #972 poison cases and their tail assertions. Test
    # C2/S2 and C2/S3 separately against the pinned oracle, not against each other.
    tests = sorted((ref/'inputs/sim').glob('*.vtl'))
    assert len(tests) == len(prior.oracle.CASES) + 7 == 21
    outputs = []
    for p in tests:
        key = p.stem
        before = p.read_text()
        assert before.startswith(old)
        suffix = before[len(old):]
        # Standard case setup already inventoried above; no double counted body.
        after = new + source.reduce_s2(suffix, 'sim-tail/'+key,
                                        None if key in prior.oracle.CASES else rows)
        record('sim/'+key, before, after)
        for name, image, actual in [('C2-S2', candidate, before), ('C2-S3', candidate, after),
                                    ('C0-S3', c0, after)]:
            dest = out/name
            dest.mkdir(exist_ok=True)
            prior.execute(dest, key, actual, expectations[key], image)
            outputs.extend((name, key, v) for v in (dest/(key+'.stdout')).read_text().splitlines())
    for name, k, physical, late in [(k,k,False,False) for k in prior.oracle.CASES] + [
            ('boot','boot',True,False), ('cost','load',False,False),
            ('pad','load',True,False), ('late','load',True,True)]:
        before = (ref/'inputs/nes-source/C1'/f'{name}.vtl').read_text()
        actual = source.nes_source(k, physical, late)
        assert actual == new + source.reduce_s2(before[len(old):], 'nes/'+name)
        if k == 'boot':
            assert 'restart=()\nenable=()' in actual
        record('nes/'+name, before, actual)

    # Stronger than relying on full-state equality after another update:
    # finalized constant transfers perform the writes but do not touch either
    # scratch byte. Observe both destinations and W immediately after setup.
    from game_cases import INIT
    fixture = new + 'W=$5AC3\n' + source.setup(INIT,0,0,0)
    fixture += prior.output('@(1)', '@(8)', 'WL', 'WH')
    prior.execute(d, 'constant-setup', fixture, ['5140,257,195,90'], candidate)
    outputs.append(('C2-S3', 'constant-setup', (d/'constant-setup.stdout').read_text().strip()))
    # Test the analogous claim about restart at boot without running the NES.
    fixture = new + 'W=$A53C @=1,$C3D4 @=8,$5A5B restart=()\n'
    fixture += prior.output('@(1)', '@(8)', 'WL', 'WH')
    prior.execute(d, 'constant-restart', fixture, ['5140,257,60,165'], candidate)
    outputs.append(('C2-S3', 'constant-restart', (d/'constant-restart.stdout').read_text().strip()))
    assert sum(r[5] for r in rows if r[0] == 'body') == 69
    print('C2/S2, C2/S3, C0/S3: each passed 14 cases/22 updates + synthetic + 6 auxiliary; '
          '2 additional C2 scratch checks. NES sources only.')
    tsv(evidence/'changes.tsv', 'source owner line S2 S3 removed reason', rows)
    tsv(evidence/'inputs.tsv', 'source S2_SHA256 S3_SHA256 S2_bytes S3_bytes S2_lines S3_lines', inventory)
    tsv(evidence/'verification.tsv', 'compiler_source case stdout', outputs)
    (evidence/'report.txt').write_text('\n'.join(report)+'\n')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output', type=Path, help='new output directory')
    ap.add_argument('reference', type=Path, help='unchanged #972 check_sources.py output')
    args = ap.parse_args()
    compare(args.output.resolve(), args.reference.resolve())
