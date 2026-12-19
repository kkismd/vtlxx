"""Render either representation of the one fixed-slot owner."""
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT/'terrain'), str(ROOT/'move')]
from terrain import tile_source
from check import execute, output

FIELDS = ('POSX','POSY','DIR','LIVE','REM')
# Index 0 is a test guard; 1..33 / 1..19 belong to game state.
BASE = {'cell':(1,8,15,22,29), 'packed':(1,1,8,8,15)}
VIEW = {'cell':('',)*5, 'packed':('L','H','L','H','')}


def storage(mode, code):
    for field, view in zip(FIELDS, VIEW[mode]):
        # Require the full name; numeric slot tails are shared unchanged.
        code = re.sub(r'@(?=[(=]\.' + field + r'\b)', '@'+view, code)
    return code


def source(mode, trace=False):
    decl = ''.join(f'  .{key} := {base}\n' for key,base in zip(FIELDS,BASE[mode]))
    # Include the procedures, never the earlier standalone fixture owners.
    common = (tile_source('C') + (ROOT/'move/move.vtl').read_text()
              + (ROOT/'npc/choose.vtl').read_text() + (ROOT/'npc/step.vtl').read_text())
    owner = (HERE/'owner.vtl').read_text()
    if trace:
        # Verification-only prints at dispatch/lookup/selected goal, before
        # the next state-changing operation. No added scratch or mirror.
        for entry, log in [('Z=~ K=0', output('0')), ('^=1\n    %=@(.LIVE+K)', output('K')),
                           ('^=1\n    %=@(.LIVE+L)', output('L')),
                           ('nearest=()', output('E','I','J')),
                           ('step=A,B,C,H,I,J,0', output('K','I','J'))]:
            if entry.startswith('^=1'):
                old, sep, rest = entry.partition('\n')
                replacement = old + sep + log + rest
            elif entry.startswith('step='):
                replacement = log + entry
            else:
                replacement = entry + '\n' + log
            assert owner.count(entry)==1
            owner = owner.replace(entry, replacement)
    return decl + common + storage(mode,owner)


def initialize(mode, rows):
    lines = []
    for k,row in enumerate(rows):
        for field,value in zip(FIELDS,row):
            if value is not None:
                lines.append(f'@=.{field}+{k},{value}')
    return storage(mode,'\n'.join(lines)+'\n')


if __name__=='__main__':
    from argparse import ArgumentParser
    from expected import CENTER
    ap = ArgumentParser(description='Render #944 formal source with the fixed initial setup and one update.')
    ap.add_argument('mode',choices=BASE)
    mode = ap.parse_args().mode
    print(source(mode)+initialize(mode,CENTER)+'update=1')
