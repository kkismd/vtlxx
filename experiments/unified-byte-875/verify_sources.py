"""Verify both fixed game bodies independently via #946's sim65 oracle."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
from adapt import BASE, HERE, GAME, inventory, sources
sys.path.insert(0, str(GAME))  # #944 slots and #946 game both have a verify.py.
import verify as baseline
from check import execute, output

# Expected fields below are fixed before running C0. No S0/S1-derived oracle.
def local_checks(body, image, out):
    # Poison both incoming direction scratch Cells: decide must initialize both
    # full Cells before the selected writes, even when one axis was not requested.
    src = body + 'X=$1200 Y=$3400 @=.PAD,128 @=.DIR,1\n~=$1234\ndecide=()\n'
    execute(out, 'high-decide', src + output('~','X','Y','~'), ['1,1,4,4660'], image)
    # #946's late shell can actually leave I=400 across the next game call.
    # At center actor clears both goal Cells before calling nearest. With K=1
    # the target at x=148 wins over x=228; read full after that lookup
    # via choose's goal inputs; step selects right (1), from x=84 to x=85.
    from game_cases import INIT
    from build_game import setup
    src = (body+setup(INIT,0,0,0)+'I=400 J=$3400 K=1\n~=$1234\nactor=()\n')
    execute(out,'high-goal',src+output('I','J','@L(.POSX+1)','@L(.DIR+1)','~'),
            ['148,20,85,1,4660'],image)
    # Isolate the nonzero reverse arm that the fixed game normally passes as 0.
    # rem=15, heading right at (21,20): reverse left to the previous center.
    src = body + 'E=$1200 F=$3400\n~=$1234\nstep=21,20,1,15,0,0,1\n'
    execute(out, 'reverse-step', src+output('~','~','~','~','~','~'),
            ['1,0,3,20,20,4660'], image)
    # Enter the two-step owner with N.high stale (the first N=2 must remain a
    # full write). Both points (41,24),(42,24) pass; no live enemies. Inspect
    # the full consumed counter, packed point, and caller prefix immediately.
    src = (body+'K=5 N=$1200 @H=.LIVE+5,1 @L=.DIR+5,1\n'
           '@L=.POSX+5,40 @H=.POSY+5,24\n~=$1234\nadvance=()\n')
    execute(out,'high-advance',src+output('N','@L(.POSX+5)','@H(.POSY+5)','~'),
            ['0,42,24,4660'],image)

def main(out):
    if not __debug__:
        raise SystemExit('Python assertions must be enabled')
    root = HERE.parents[1]
    subprocess.run(['git','diff','--exit-code',BASE,'--','crates/vtlxx/6502',
                    'experiments/maze-game-872'],cwd=root,check=True)
    assert len(baseline.CASES)==14 and sum(len(x[1]) for x in baseline.CASES.values())==22
    s0,s1,rows,counts = sources()
    assert inventory(rows) == (HERE/'inventory.tsv').read_text()
    out.mkdir(parents=True,exist_ok=False)
    report=[]
    for variant,body in [('S0',s0),('S1',s1)]:
        dst=out/variant
        # Reuse the complete original build + cases + independent per-update
        # assertions unchanged; inject ONLY its source supplier for this call.
        with patch.object(baseline,'game',lambda: body):
            baseline.verify(dst)
        image=dst/'correctness.prg'
        (dst/'game.vtl').write_bytes(body.encode('ascii'))
        local_checks(body,image,dst)
        report += [f'{variant} game.vtl sha256 {sha256(body.encode()).hexdigest()}',
                   f'{variant} C0 correctness.prg sha256 {sha256(image.read_bytes()).hexdigest()}']
        for key in [*baseline.CASES,'synthetic','high-decide','high-goal','reverse-step','high-advance']:
            report += [f'{variant} {key}: '+line for line in (dst/(key+'.stdout')).read_text().splitlines()]
    (out/'report.txt').write_text('\n'.join(report)+'\n')
    print(f'{sum(counts.values())} sites, {sum(row[4]!="-" for row in rows)} changed; '+str(out/'report.txt'))

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('new_output_directory',type=Path)
    main(ap.parse_args().new_output_directory.resolve())
