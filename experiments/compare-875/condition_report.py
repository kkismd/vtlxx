"""Offline reduction; estimate only proven selector migrations on this workload."""
import csv, operator, re
from collections import Counter, defaultdict
from pathlib import Path
from conditions import write, OPS

# Reasons apply to the pinned game's call graph. No new prep or change to definitions.
PROOFS={
 'move':{'D':'direction argument: decide 0..3; tile clobbers W/V/T, not D','S':'tile returns literal 0/1 on every exit; S=~'},
 'option':{'M':'choose passes literal direction 0..3; tile preserves M/D','D':'choose full dir then DL xor 2, high stays zero','R':'full comparison result 0/1 then RL+2 or RL=1, hence 1..3','O':'choose initializes full O=0; OL=RL only, best priority 0..3'},
 'step':{'E':'choose returns initialized N=4 or option direction 0..3; interval E=C (zero-extended dir); reverse only changes EL','G':'reverse flag passed as full literal 0 by actor; no call in interval before test'},
 'nearest':{'L':'full L=2, LL+1 once per slot, tests 3..5; no calls'},
 'actor':{'K':'actors full K=1, tests slots 1..4; nearest/step do not clobber K','E':'nearest full E=7 or EL=LL (enemy slot 2..4), immediate use','G':'step returns literal 0/1, popped whole before any call'},
 'hit':{'L':'full L=2, LL+1 to 5, no calls; early success returns L unchanged','P':'zero-extended saved enemy corner','Q':'zero-extended saved enemy corner','A':'both fire/advance call hit only after tile returned true, which excluded X<0 and X>=256; tile preserves X','B':'tile also checked 0<=Y<224 and preserved Y; point passed whole'},
 'fire':{'G':'whole return of tile (0/1) for ==0 or hit (2..4 or 7) for <5, immediately tested'},
 'advance':{'D':'zero-extended byte dir, preserved by tile/hit/impact','G':'tile returns 0/1 or hit returns 2..4 or 7; popped whole immediately','N':'full N=2 followed by NL-1 exactly until zero, tile/hit/impact do not write N'},
 'shots':{'F':'sight returns literal 0/1; full F=~; first fire may call hit/tile/impact, none writes F'},
 'decide':{'D':'zero-extended @L(.DIR), no intervening call','Y':'full Y=4 then YL=0/2, high remains 0','X':'full X=4 then XL=1/3, high remains 0'},
 'player':{'Z':'decide returns X/Y in 0..4','G':'move returns S=0/1; full G=~ then immediate test'},
 'actors':{'K':'full K=1 then KL+1 to 5; actor and transitive callees preserve K'},
 'sight':{'D':'zero-extended direction byte; no calls','A':'zero-extended ally X','B':'zero-extended ally Y','P':'zero-extended enemy X','Q':'zero-extended enemy Y','L':'full L=2 then LL+1 to 5; no calls'},
 'resolve':{'E':'contacts passes F=1 or FL=0 with high zero; F preserved by overlap; synthetic noEnemies=1'},
 'contacts':{'K':'full K=2, KL+1 to 5; overlap only writes J/A/B'},
}
def classify(r):
    e=r['expr'];o=r['owner'];k=r['kind']
    if k=='value':return 'value-only','','signed midpoint value passed to option, not consumed by condition'
    if e=='~':return 'existing-stack','','consumes producer result already on stack; no selector'
    if k=='computed' or not re.fullmatch(r'[A-Z](?:(?:==|!=|<=|>=|<|>)(?:[A-Z]|\d+))?',e):
        return 'retain-expression','','no direct selector shape; storage/mask/+8 intermediates remain full width, no extra prep proposed'
    if o=='tile':return 'retain-wide','','unrestricted signed coordinates: negative/256 checks; V>=224 must reject high values too'
    if o=='nearest' and e!='L<5':return 'retain-wide','','signed differences or full Manhattan distance; U initial 512'
    if e=='H==0':return 'unproven','','REM is loaded as a whole Cell; retaining the general whole-Cell input contract instead of relying on this fixture'
    regs=re.findall(r'[A-Z]',e); evidence=PROOFS.get(o,{})
    assert all(a in evidence for a in regs),(o,e)
    return 'proposed',re.sub('[A-Z]',lambda m:m[0]+'L',e),'; '.join(evidence[a] for a in regs)

def collect(ev):
    rows=list(csv.DictReader((ev/'inventory.csv').open()))
    classrows=[]; proposal={}
    for r in rows:
        kind,form,why=classify(r); proposal[r['id']]=bool(form)
        classrows.append(dict(id=r['id'],source_class=kind,S3=r['expr'],proposal=form,basis=why))
    write(ev/'eligibility.csv',classrows)
    import difflib
    from baseline import old
    original=old.s3.game().splitlines(keepends=True); suggested=original[:]
    for r in reversed(classrows):
        if r['proposal']:
            ln,col=map(int,r['id'].split('.')); pos=col-1+2
            line=suggested[ln-1];assert line[pos:pos+len(r['S3'])]==r['S3']
            suggested[ln-1]=line[:pos]+r['proposal']+line[pos+len(r['S3']):]
    (ev/'proposed.diff').write_text(''.join(difflib.unified_diff(original,suggested,'S3 (measured)','selector conditions (proposal only)',n=0)))

    obs=defaultdict(list); entries=defaultdict(list); allspans=defaultdict(list)
    for line in (ev/'observations.txt').read_text().splitlines():
        s=line.split()
        if s[0]=='OBS':
            t=int(s[1]); key=s[2]; a,b,operand,cmp,pop,branch,result=map(int,s[3:])
            assert b-a==operand+cmp+pop+branch
            obs[t,key].append((operand,cmp,pop,branch,result)); allspans[t].append((a,b))
        if s[0]=='ENTRY':entries[int(s[1]),s[2],s[3]].append((int(s[4],16),int(s[5]),int(s[6])))
    results=[]; totals=[]; helpers=[]
    for t,phase,net in [(2,'normal',129672),(1,'peak',217714)]:
        spans=sorted(allspans[t]); assert all(b<=c for (_,b),(c,_) in zip(spans,spans[1:]))
        agg=Counter(); unit=defaultdict(Counter)
        for r in rows:
            key=r['id']; o=obs[t,key]; n=len(o); yes=sum(x[-1] for x in o); sums=[sum(x[i] for x in o) for i in range(4)]
            for name,pc in [(OPS[r['op']] if r['op'] else '-',int(r['cmp'])),('rt_pop_condition',int(r['pop']))]:
                e=entries[t,key,name];assert len(e)==(n if pc else 0) and all(p==pc for p,_,_ in e)
                if pc:
                    assert [v!=0 for _,_,v in e]==[bool(x[-1]) for x in o]
                    sub=unit[name,r['kind']=='value'];sub['count']+=n;sub['cycles']+=sums[2 if name=='rt_pop_condition' else 1]
            old=sum(sums); candidate=''
            if proposal[key]:
                regreg=bool(re.fullmatch(r'[A-Z](?:==|!=|<=|>=|<|>)[A-Z]',r['expr']))
                load=(5+int(regreg)) if r['op'] else 3
                candidate=n*load+yes*3+(n-yes)*5
                agg.update(dict(proposed_old=old,model_same_page=candidate,page_uncertainty=yes,proposed_visits=n))
            for k,v in zip(('operand','comparison','pop','branch'),sums):agg[k]+=v
            if r['kind']=='value':agg['value_operand']+=sums[0];agg['value_compare']+=sums[1]
            results.append(dict(phase=phase,id=key,owner=r['owner'],expr=r['expr'],kind=r['kind'],visits=n,true=yes,false=n-yes,operand=sums[0],comparison=sums[1],condition_pop=sums[2],branch=sums[3],candidate_no_cross=candidate))
        for name in OPS.values(): unit[name,False]  # even absent in compiled S3 (rt_le)
        for (name,value),v in sorted(unit.items()):helpers.append(dict(phase=phase,helper=name,purpose='value' if value else 'condition',count=v['count'],cycles=v['cycles']))
        total=sum(agg[k] for k in ('operand','comparison','pop','branch'))
        assert total==sum(b-a for a,b in spans) and net>total
        totals.append(dict(phase=phase,game=net,**agg,other=net-total,model_saving_min=agg['proposed_old']-agg['model_same_page']-agg['page_uncertainty'],model_saving_max=agg['proposed_old']-agg['model_same_page']))
    write(ev/'dynamic.csv',results);write(ev/'totals.csv',totals);write(ev/'helpers.csv',helpers)
