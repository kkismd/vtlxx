"""Reproduce #972; the old game snapshots/assertions are never rewritten."""
import csv
import difflib
import io
import struct
import subprocess as sp
import sys
import tarfile
from unittest.mock import patch
from migrate import *

sys.path.insert(0,str(GAME))
import verify as oracle
import verify_sources as aux
import nes_game
import terrain
from check import execute, output


def run(out):
    if not __debug__:
        raise RuntimeError('requires Python assertions')
    out.mkdir(parents=True,exist_ok=False)
    evidence = out/'evidence'
    evidence.mkdir()
    sp.run(['git','diff','--exit-code',BASE,'--','crates','experiments/maze-game-872',
            'experiments/unified-byte-875'],cwd=ROOT,check=True)
    rows, inputs, report = [], [], []
    s1,s2 = body(rows)
    (evidence/'S2.vtl').write_text(s2)
    (evidence/'S1-S2.diff').write_text(''.join(difflib.unified_diff(
        s1.splitlines(True),s2.splitlines(True),'S1.vtl','S2.vtl',n=0)))
    assert len(oracle.CASES)==14 and sum(len(v[1]) for v in oracle.CASES.values())==22
    def audit(label,src):
        dst = migrate(src,label,rows)
        assert census(src,False)==census(dst,True)
        return dst

    def record(label,src,strict=True):
        counts = census(src,strict)
        inputs.append((label,digest(src),len(src),sum(counts[k,'='] for k in ('L','H')),
                       sum(counts[k,'('] for k in ('L','H')),counts['Cell','='],counts['Cell','(']))
        p=out/'inputs'/(label+'.vtl')
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(src)

    record('body/S1',s1,False)
    record('body/S2',s2)
    setups={}
    for key,(initial,steps) in oracle.CASES.items():
        old=build_game.setup(*initial)
        new=audit('setup/'+key,old)
        assert new.count('@L=')+new.count('@H=')==28
        record('setup/'+key,new)
        setups[old]=new
    def setup(*initial):
        return setups[build_game.setup(*initial)]
    # Keep the supplier used by aux.local_checks unpatched (its old high-goal
    # setup is a real extra client). Swap out its tail before native execution.
    def checked(d,key,src,want,image):
        assert src.startswith(s2)
        tail=src[len(s2):]
        if key=='high-goal':
            orig=build_game.setup(aux_goal_rows,0,0,0)
            assert tail.startswith(orig)
            dst=audit('extra/high-goal-setup',orig)
            tail=dst+audit('extra/high-goal',tail[len(orig):])
        elif key in extra_keys:
            tail=audit('extra/'+key,tail)
        elif key=='synthetic':
            tail=audit('oracle/synthetic',tail)
        else:
            prefix=setup(*oracle.CASES[key][0])
            assert tail.startswith(prefix)
            # Inventory actual per-update observation sites, not just owners.
            tail=prefix+audit('oracle/'+key,tail[len(prefix):])
        src=s2+tail
        record('sim/'+key,src)
        report.extend(f'{key}\t{w}' for w in want)
        execute(d,key,src,want,image)
        assert (d/(key+'.stdout')).read_text().splitlines()==want

    from game_cases import INIT as aux_goal_rows
    extra_keys={'high-decide','high-goal','reverse-step','high-advance'}
    sim=out/'C0'
    with patch.object(oracle,'game',lambda:s2),patch.object(oracle,'setup',setup),patch.object(oracle,'execute',checked):
        oracle.verify(sim)
    image=sim/'correctness.prg'
    with patch.object(aux,'execute',checked):
        aux.local_checks(s2,image,sim)

    # K=2 at a center takes the *other* actor goal branch than high-goal.
    # Poison both full destinations, choose distinct player X/Y; read both full
    # values after step/choose (not just their lows or the selected heading).
    from game_cases import patched
    poison=audit('extra/actor-poison-setup',build_game.setup(
        patched(aux_goal_rows,{0:(36,20,1,1,0)}),0,0,0))
    focus=s2+poison+'K=2 I=$7A00 J=$4B00 W=$DEAD ~=$1234 actor=()\n'+output('I','J','K','~')
    record('sim/actor-poison',focus)
    execute(sim,'actor-poison',focus,['36,20,2,4660'],image)
    report.append('actor-poison\t'+(sim/'actor-poison.stdout').read_text().strip())

    # Distinguish swapped planes/indices, unobserved other byte, stale value
    # after index preparation (WH and WL share physical W). Exercise the actual
    # sequence from fire, not a handwritten new transfer.
    proof=migrate('@L=.DIR+K,@L(.DIR+J)','fire')
    assert proof in s2
    focus='J=0 K=5 W=$DEAD @=8,$A503 @=13,$7B01 ~=$1234\n'+proof+'\n'
    focus+=output('@(8)','@(13)','WL','WH','~')
    record('sim/fire-copy',s2+focus)
    execute(sim,'fire-copy',s2+focus,['-23293,31491,13,3,4660'],image)
    report.append('fire-copy\t'+(sim/'fire-copy.stdout').read_text().strip())

    # The original source suppliers create the actual NES inputs; sample code
    # has no storage token in either version. Do not run NES in this stage.
    old_shell=(GAME/'nes.vtl').read_text()
    new_shell=(U/'fixed/nes.vtl').read_text()
    for name,shell in [('C0',old_shell),('C1',new_shell)]:
        assert not census(shell,False) and audit('shell/'+name,shell)==shell
        record('shell/'+name,shell)
        for name2,k,p,l in [(k,k,False,False) for k in oracle.CASES]+[
                ('boot','boot',True,False),('cost','load',False,False),
                ('pad','load',True,False),('late','load',True,True)]:
            with patch.object(nes_game,'game',lambda:s2),patch.object(nes_game,'setup',setup):
                actual=nes_game.nes_source(k,p,l)
            assert actual.startswith(s2+old_shell)
            actual=s2+shell+actual[len(s2+old_shell):]
            if k=='boot':
                assert 'restart=()\nenable=()' in actual and census(actual,True)==census(s2,True)
            else:
                assert setup(*oracle.CASES[k][0]) in actual
            record('nes-source/'+name+'/'+name2,actual)

    # Native C1 built in an isolated archive from just the two prerequisite
    # patches. The same compiler frontend/runtime entry as C0 (sim65_cli).
    tree=out/'C1-tree'
    tree.mkdir()
    arc=sp.check_output(['git','archive',BASE,'crates'],cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(arc)) as t:
        t.extractall(tree,filter='data')
    sp.run(['git','init','-q'],cwd=tree,check=True)
    for stage,expected in [('fixed','013096cdc096aec7fe9b6cbd604f6329502fb1e31a78c6b886f54265e7add7c5'),
                           ('ordinary','fab7338cc7bcb9a9b505b2417d195c826870c4f5cb4d1226d11d062272886fa7')]:
        p=U/stage/'compiler.patch'
        assert sha256(p.read_bytes()).hexdigest()==expected
        sp.run(['git','apply',p],cwd=tree,check=True)
    c1=out/'C1'
    c1.mkdir()
    with patch.object(terrain,'ROOT',tree):
        image1,_=terrain.sim65_cli(c1)
    def ctrl(name,img,src,code,want):
        b=src.encode()
        actual=sp.run(['sim65','-x','200000000',str(img)],input=struct.pack('<H',len(b))+b,capture_output=True)
        assert (actual.returncode,actual.stdout)==(code,want.encode()),(name,actual)
        report.append(f'{name}\tstatus={code}, stdout={want!r}, stderr={actual.stderr.decode().strip()!r}')
    ctrl('C1/S1',image1,s1+'?=42',0,'42')
    ctrl('C1/S2',image1,s2+'?=42',130,'')
    unit='?=42 @=1,$1234 WL=1 IL=@L(WL) ?=IL'
    ctrl('C0/new-read',image,unit,0,'4252')
    ctrl('C1/new-read',image1,unit,130,'')
    ctrl('C1/old-read',image1,unit.replace('IL=@L(WL)','I=@L(WL)'),0,'4252')
    report.extend(f'{n}\tsha256={sha256(p.read_bytes()).hexdigest()}' for n,p in [('C0',image),('C1',image1)])
    (evidence/'verification.txt').write_text('\n'.join(report)+'\n')
    for name,header,data in [
        ('sites','source owner line column token access plane S2 reason',rows),
        ('inputs','name sha256 bytes byteWrites byteReads cellWrites cellReads',inputs)]:
        with (evidence/(name+'.tsv')).open('w') as f:
            w=csv.writer(f,delimiter='\t',lineterminator='\n',quoting=csv.QUOTE_NONE)
            w.writerow(header.split()); w.writerows(data)
    print('C0 full source and fixtures verified. C1 accepts S1, rejects S2. No C2/NES execution or timing.')
if __name__=='__main__':
    run(Path(sys.argv[1]).resolve())
