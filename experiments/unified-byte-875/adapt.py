"""#961 only: pin #946's packed body, fingerprint every audited site, never edit a shell."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
GAME = HERE.parent / 'maze-game-872' / 'game'
sys.path.insert(0, str(GAME))
from build_game import game as original

BASE = '32cf35adbca32630ea82fa139eb9e8e8d8265bc0'
S0_HASH = 'b4b239d3d67d83b38132a445c842c6fd24969610a95046ca29f897495ba3dae1'
# Key = 1-based generated line, exact old token. Not a text/global substitution.
# Each selected site has an explicit destination, RHS and proof in README.
EDITS = {
    (96,'R=R+2'):('RL=RL+2','opt'), (97,'R=1'):('RL=1','opt'),
    (98,'N=M'):('NL=ML','opt'), (98,'O=R'):('OL=RL','opt'),
    (108,'D=D^2'):('DL=DL^2','dir'),
    (134,'E=C^2'):('EL=CL^2','reverse'), (134,'F=15-H'):('FL=15-HL','reverse'),
    (162,'E=L'):('EL=LL','nearest'), (162,'I=P'):('IL=PL','goal'),
    (162,'J=Q'):('JL=QL','goal'), (164,'L=L+1'):('LL=LL+1','scan'),
    (199,'L=L+1'):('LL=LL+1','scan'), (231,'N=N-1'):('NL=NL-1','steps'),
    (236,'K=6'):('KL=6','slots'), (237,'K=5'):('KL=5','slots'),
    (238,'K=6'):('KL=6','slots'),
    (281,'X=1'):('XL=1','pad'), (282,'X=3'):('XL=3','pad'),
    (283,'Y=0'):('YL=0','pad'), (284,'Y=2'):('YL=2','pad'),
    (303,'K=K+1'):('KL=KL+1','actors'), (318,'L=L+1'):('LL=LL+1','scan'),
    (338,'F=0'):('FL=0','contact'), (339,'G=1'):('GL=1','contact'),
    (344,'K=K+1'):('KL=KL+1','contact')
}


def keep(owner, token):
    dest, rhs = token.split('=', 1)
    if rhs == '~':
        return 'pop'
    if '@' in rhs:
        return 'storage'
    if '.' in rhs or '(' in rhs:
        return 'general'
    if owner in ('move','advance','step') and dest in 'PQXY':
        return 'xy'
    if owner == 'nearest' and dest in 'URSG':
        return 'distance'
    if (owner, dest) in [('fire','J'),('step','E'),('step','F')]:
        return 'first-write'
    if rhs.isdecimal():
        return 'first-write'
    raise ValueError((owner,token))


def sources():
    s0 = original()
    assert sha256(s0.encode('ascii')).hexdigest() == S0_HASH
    s1, rows, counts, used = [], [], Counter(), set()
    for ln, line in enumerate(s0.splitlines(keepends=True), 1):
        code = line.partition(';')[0]
        owner_start = re.match(r'\s*&=(\w+)\s+\[', code)
        if owner_start:
            owner = owner_start[1]
            counts[owner] = 0
        edits = []
        for m in re.finditer(r'(?<!\S)[A-Z]=\S+', code):
            old = m[0]
            key = (ln,old)
            if key in EDITS:
                assert key not in used
                used.add(key)
                new, reason = EDITS[key]
                edits.append((m.start(), m.end(), new))
            else:
                new, reason = '-', keep(owner, old)
            counts[owner] += 1
            rows.append((owner,ln,m.start()+1,old,new,reason))
        for start,end,new in reversed(edits):
            line = line[:start]+new+line[end:]
        s1.append(line)
    # Independently enumerate the possible bare left sides without assuming
    # whitespace before them. This also catches a future token-splitting error.
    code = '\n'.join(line.partition(';')[0] for line in s0.splitlines())
    assert len(rows) == len(re.findall(r'(?<![\w.@])[A-Z]=(?!=)', code))
    assert used == EDITS.keys()
    return s0, ''.join(s1), rows, counts


def inventory(rows):
    return 'owner\tline\tcolumn\tS0\tS1 (- means unchanged)\tproof/reason\n'+''.join(
        '\t'.join(map(str,row))+'\n' for row in rows)
