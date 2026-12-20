"""#972: source-only adapter for the pinned ordinary game and its source suppliers."""
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
U = HERE.parent / 'unified-byte-875'
ROOT = HERE.parents[1]
sys.path.insert(0, str(U))
from adapt import GAME, inventory, sources
import build_game

BASE = '55d4d2fd33899dec17727fcec0f18bfa318d8b70'
S1_SHA = '1d01c3253b43cc3e1e31503e03b2c78cbce12eb6a0fb3e2a5d22f33f21563d86'
BASES = {'POSX':1, 'POSY':1, 'DIR':8, 'LIVE':8}
SIGIL = re.compile(r'@([LH]?)([=(])')
STRICT_WRITE = re.compile(r'@[LH]=[A-Z][HL],[A-Z][HL]\Z')
# Only the existing zero-initialized full destinations on this branch. The
# nested read supplying fire's write is handled by the write rule.
READS = {'I=@L(.POSX)': 'IL', 'J=@H(.POSY)': 'JL'}


def digest(data):
    return sha256(data.encode('ascii')).hexdigest()


def baseline():
    _, s1, rows, _ = sources()
    assert inventory(rows) == (U/'inventory.tsv').read_text() and len(rows) == 137
    assert digest(s1) == S1_SHA and s1 == (U/'evidence/S1.vtl').read_text()
    assert build_game.initialize('packed', build_game.SPAWN) in s1
    return s1


def index(expr):
    field, slot = re.fullmatch(r'\.([A-Z]+)(?:\+([0-6KLGJ]))?',expr).groups()
    base = BASES[field]
    # Fold named constants only here, not in the transfer syntax.
    value = str(base+int(slot or 0)) if not slot or slot.isdigit() else f'{slot}L+{base}'
    return 'WL='+value


def migrate(src, label, rows=None):
    result = []
    owner = label
    for line_no,line in enumerate(src.splitlines(keepends=True),1):
        code,sep,comment = line.partition(';')
        for m in re.finditer(r'&=(\w+)(?:,8)?\s+\[',code):
            owner = m[1]
        pieces = []
        start = 0
        for m in re.finditer(r'\S+',code):
            token = m[0]
            sites = list(SIGIL.finditer(token))
            if not sites:
                continue
            assert token.count('@') == len(sites)
            pieces.append(code[start:m.start()])
            start = m.end()
            seq = [token]
            reasons = []
            for site in sites:
                half, op = site.groups()
                why = 'full Cell: preserve 16-bit access'
                if half and op == '=':
                    assert site.start()==0 and not STRICT_WRITE.fullmatch(token)
                    ix, value = token[3:].split(',')
                    prep = [index(ix)]
                    if value.isdecimal():
                        assert 0<=int(value)<=255
                        prep += ['WH='+value]
                        selector = 'WH'
                    elif re.fullmatch('[ABCXYZ]',value):
                        selector = value+'L'
                    else:
                        assert token=='@L=.DIR+K,@L(.DIR+J)' and owner=='fire'
                        prep = [index('.DIR+J'),'WH=@L(WL)',*prep]
                        selector = 'WH'
                    seq = [*prep,f'@{half}=WL,{selector}']
                    why = 'replace partial write; acquire index/value before store'
                elif half:
                    if owner=='actor' and token in READS:
                        ix = token.split('(')[1][:-1]
                        seq = [index(ix),f'{READS[token]}=@{half}(WL)']
                        why = 'seed: dominating I=0 J=0, preserve zero high'
                    elif token=='@L=.DIR+K,@L(.DIR+J)':
                        why = 'seed to WH before replacing WL with destination index'
                    elif token.startswith(('%=','move=','?=')):
                        why = 'retain condition/call/probe in ordinary 16-bit expression'
                    else:
                        why = 'retain full destination: no zero-high precondition or signed intermediate'
                reasons.append(why)
            replacement = ' '.join(seq)
            for site,why in zip(sites,reasons):
                if rows is not None:
                    rows.append((label,owner,line_no,m.start()+site.start()+1,token,
                                 'write' if site[2]=='=' else 'read',site[1] or 'Cell',
                                 replacement,why))
            pieces.append(replacement)
        result.append(''.join(pieces)+code[start:]+sep+comment)
    return ''.join(result)


def census(src, strict):
    c = Counter()
    for line in src.splitlines():
        code = line.partition(';')[0]
        assert code.count('@')==len(list(SIGIL.finditer(code)))
        for m in SIGIL.finditer(code):
            c[(m[1] or 'Cell',m[2])]+=1
            if strict and m[1] and m[2]=='=':
                assert STRICT_WRITE.fullmatch(code[m.start():].split()[0]), (m[0],code)
    return c


def body(rows):
    s1 = baseline()
    # Prove that callers do not use W as a live input or output: this is the
    # complete old executable W use-list, not a search of prose descriptions.
    uses = [line.split(';')[0].strip() for line in s1.splitlines()
            if re.search(r'(?<![.\w])W[HL]?(?!\w)',line.split(';')[0])]
    assert uses == ['W=~','%=W<0 [ #=1 ]','%=W>=256 [ #=1 ]','T=(V&240)+.XCOL(W)']
    assert all(re.search(r'(?m)^\s*\.'+f+r' := '+str(b)+r'$',s1) for f,b in BASES.items())
    s2 = migrate(s1,'S1',rows)
    # Keep the inherited owner contracts truthful in the generated S2 itself.
    for old,new in [
        ('Direct A/B/C/H/I/J/G. Transitive nearest+step, K unchanged.',
         'Direct A/B/C/H/I/J/G + WL. Transitive nearest+step; K unchanged.'),
        ('owner-private G=hit slot; no scratch clobbers.',
         'owner-private G=hit slot; WL/WH transfer scratch.'),
        ('K=5/6; direct J,X,Y,G.', 'K=5/6; direct J,X,Y,G + WL/WH.'),
        ('Direct X/Y/D/N/G, transient point and steps.',
         'Direct X/Y/D/N/G + WL/WH, transient point and steps.')]:
        assert s2.count(old)==1
        s2=s2.replace(old,new)
    counts = Counter(r[1] for r in rows if r[0]=='S1' and r[5]=='write' and r[6]!='Cell')
    assert counts==dict(actor=3,impact=1,fire=4,advance=4,restart=28,player=3,resolve=1,contacts=1)
    assert sum(r[5]=='read' and r[6]!='Cell' for r in rows if r[0]=='S1')==40
    assert s2.count('=@L(WL)')==2 and s2.count('=@H(WL)')==1
    assert census(s1,False)==census(s2,True)
    return s1,s2
