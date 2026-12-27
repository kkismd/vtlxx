"""Join measured instruction intervals to source; execute no marker program."""
import re
from collections import Counter, defaultdict
from capture_current import ab, c, g
from analyse import BUCKET, GAME, GROUP, pc_map

DIRECT = {'if':'compare16','read':'storage16','write':'storage16','sub':'arithmetic16','add':'arithmetic16'}


def false_targets(sites):
    marked, _ = c.marked(g.compose('play'))
    tokens = ' '.join(s.partition(';')[0] for s in marked.splitlines()).split()
    marks = [i for i,t in enumerate(tokens) if t=='XL=231']
    assert len(marks)==len(sites)
    out={}
    for n,(p,_,_,tok) in enumerate(sites):
        if not re.fullmatch(r'%=[A-Z](<|>=)([A-Z]|\d+)',tok):continue
        i=marks[n]+2
        assert tokens[i]=='['
        depth=1
        while depth:
            i+=1;depth+=(tokens[i]=='[')-(tokens[i]==']')
        # False skips the generated JMP over an else block, if present.
        pos=next(k for k in range(n+1,len(sites)) if marks[k]>i)
        out[p]=sites[pos][0]
    return out


def classify(b, sites, labs):
    c.OPS[0x50]=(2,'BVC')
    mp,sp=pc_map(b,sites,{v:k for k,v in labs.items()})
    false=false_targets(sites); direct={}
    def reg(s):return labs['rt_regs']+2*(ord(s[0])-65)+(len(s)==2 and s[1]=='H')
    def word(v):return list(v.to_bytes(2,'little'))
    lo=word(labs['rt_storage']);hi=word(labs['rt_storage']+256)
    for p,(label,h,seq) in sp.items():
        tok=mp[p][3]
        if m:=re.fullmatch(r'%=(.)(<|>=)([A-Z]|\d+)',tok):
            lhs,op,rhs=m.groups(); literal=rhs.isdecimal()
            arg=int(rhs) if literal else reg(rhs)
            ops=[0xa5,reg(lhs),0xc9 if literal else 0xc5,arg&255,0xa5,reg(lhs)+1,
                 0xe9 if literal else 0xe5,arg>>8 if literal else arg+1,0x50,2,0x49,128,
                 0x30 if op=='<' else 0x10,3,0x4c,*word(false[p])]
            kind='if'
        elif m:=re.fullmatch(r'([A-Z])=@\(([A-Z][LH])\)',tok):
            d,s=map(reg,m.groups())
            ops=[0xa4,s,0xb9,*lo,0x85,d,0xb9,*hi,0x85,d+1];kind='read'
        elif m:=re.fullmatch(r'@=([A-Z][LH]),([A-Z])',tok):
            s,d=map(reg,m.groups())
            ops=[0xa4,s,0xa5,d,0x99,*lo,0xa5,d+1,0x99,*hi];kind='write'
        elif m:=re.fullmatch(r'([A-Z])=([A-Z])([+-])([A-Z])',tok):
            d,l,r=map(reg,(m[1],m[2],m[4]));plus=m[3]=='+'
            op=0x65 if plus else 0xe5; kind='add' if plus else 'sub'
            ops=[0x18 if plus else 0x38,0xa5,l,op,r,0x85,d,0xa5,l+1,op,r+1,0x85,d+1]
        else:continue
        assert bytes(ops).hex()==h,(label,h,bytes(ops).hex())
        direct[p]=kind
        for pc,*_ in seq:
            pp,proc,line,t,_,dest=mp[pc]
            assert not dest
            mp[pc]=(pp,proc,line,t,DIRECT[kind],dest)
    assert Counter(direct.values())==dict(read=7,write=3,sub=5,**{'if':15})
    return mp,sp,direct


def walk(row,trace,hitdata,b,labs,mp,sp,direct):
    hist=defaultdict(Counter); frames=[['tick','driver',0]]
    groups=defaultdict(Counter);coarse=Counter();exc=Counter();inc=Counter();edge=Counter()
    site=Counter();count=Counter();detail=defaultdict(Counter);nmi=stall=0
    hit=None;visits=[]; irq=False; current=None; action=0
    read=lambda pc:b[pc-32768]
    def finish():
        if current is not None:hist[current][action]+=1
    for i,(pc,cy) in enumerate(trace):
        nxt=trace[i+1][0] if i+1<len(trace) else None
        if nxt==labs['nes_nmi_registered']:
            cy-=7;nmi+=1;coarse['nmi']+=7
        if pc==labs['nes_nmi_registered']:irq=True
        if irq:
            coarse['nmi']+=cy
            if read(pc)==0x40:irq=False
            continue
        assert cy>=2 and frames
        if pc>=g.BASE:
            finish();current=pc;action=0
        else:assert read(current)==0x20
        action+=cy
        p,proc,line,tok,bucket,dest=mp[current]
        f=frames[-1]; assert proc==f[0]
        grp=f[1]; exc[proc]+=cy;coarse[grp]+=cy
        for f in frames:f[2]+=cy
        groups[grp][bucket]+=cy;site[p]+=cy
        name=('direct_'+direct[p] if p in direct else bucket)
        if name=='other':
            if '<<' in tok or '>>' in tok:name='shift_or_shift_expression'
            elif re.match(r'[A-Z][LH]=\.\w+\(',tok):name='static_byte_seed'
            elif re.fullmatch(r'(?:a9..85..){2}',sp[p][1]):name='word_constant'
            elif re.fullmatch(r'(?:a5..85..){2}',sp[p][1]):name='word_copy'
            elif re.match(r'[A-Z][LH]=',tok):name='byte_assignment'
            elif re.match(r'%=[A-Z][LH]',tok):name='byte_IF'
        if name=='stack/call':
            if read(current)==0x60:name='user_RTS'
            elif read(current)==0x20 and int.from_bytes(b[current-32767:current-32765],'little')>=g.BASE:name='user_JSR'
            elif '~' in tok:name='explicit_stack'
        detail[grp][name]+=cy
        if cy>16:
            assert grp=='dma' and cy-6 in (513,514)
            stall+=cy-6
        if pc==p:
            count[p]+=1
            if proc=='hit' and tok=='WL=LL+.ACTOR_X':
                hit=Counter();visits.append(hit)
        if proc=='hit' and hit is not None: hit[tok]+=cy
        op=read(pc)
        if pc>=g.BASE and op==0x20:
            target=int.from_bytes(b[pc-32767:pc-32765],'little')
            if target>=g.BASE:
                caller=mp[target][1];edge[f'{proc}>{caller}']+=1
                frames.append([caller,GROUP.get(caller,grp),0])
        if pc>=g.BASE and op==0x60:
            inc[proc]+=frames.pop()[2]
            if proc=='hit':hit=None
    finish()
    assert not frames and not irq and coarse['nmi']==nmi*98 and stall in (513,514)
    assert dict(coarse)=={k:int(row[k]) for k in g.FIELDS[6:-1] if int(row[k])}
    wall=int(row['wall'])
    assert sum(site.values())==sum(exc.values())==inc['tick']==wall-coarse['nmi']
    assert all(sum(v.values())==coarse[k] for k,v in groups.items())
    assert all(sum(v.values())==coarse[k] for k,v in detail.items())
    # Independent, operand-specific expectations for the ENTIRE contributing
    # span, not just its first opcode or the wall total.
    known=next(p for p in direct if mp[p][1:4:2]==('hit','P=@(WL)'))
    def check(mapping):
        bucket=Counter()
        for a,h in hist.items():
            if mapping[a][0]==known:
                bucket[mapping[a][4]]+=sum(c*n for c,n in h.items())
        assert dict(bucket)==({'storage16':17*count[known]} if count[known] else {}),bucket
    check(mp)
    if count[known]:
        bad=dict(mp);v=mp[known];bad[known]=(*v[:4],'other',v[5])
        try:check(bad)
        except AssertionError:pass
        else:raise AssertionError('cost-neutral misclassification accepted')
    assert len(hitdata)==len(visits)
    return dict(scopes=dict(coarse),by_scope=dict(groups),by_form=dict(detail),exclusive=dict(exc),
                inclusive=dict(inc),calls=dict(edge),nmi=nmi,dma_stall=stall,
                unmatched=wall-sum(site.values())-coarse['nmi'],
                negative_misclass_rejected=bool(count[known])), count,site,hist,list(zip(hitdata,visits))
