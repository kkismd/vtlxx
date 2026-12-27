"""Counterfactual successful-path costs. These are *not* optimized ROM runs."""
import re
from collections import Counter
from capture_current import g


def alternatives(mp,sp,direct,count,site,hist,visits,labs):
    sums={}; overlap=Counter(); actual=Counter(); predicates={}; by_helper=Counter()
    def add(k,n,old,lo,hi):
        v=sums.setdefault(k,[0,0,0,0]); v[0]+=n;v[1]+=old;v[2]+=lo;v[3]+=hi
    def terminal(p):
        # Generic JZ leaves true fall-through or executes the final false JMP.
        a,op,_,_,_=sp[p][2][-1];assert op==0x4c
        f=sum(hist.get(a,{}).values());yes=count[p]-f
        back=[i[0] for _,_,seq in sp.values() for i in seq if i[1]==0x4c and i[3]==p] if mp[p][3].startswith('*=') else []
        predicates[sp[p][0]]=dict(true=yes,false=f,body_exit_jmp=f'{a:04x}',backedges={f'{i:04x}':sum(hist.get(i,{}).values()) for i in back})
        return yes,f
    for p,n in count.items():
        t=mp[p][3];name=None
        if m:=re.fullmatch(r'([A-Z])=([A-Z])([+-])(\d+)',t):
            name='immediate';add(name,n,site[p],18*n,18*n)
            if m[1]==m[2] and int(m[4])==1:
                # Candidate for the SAME executions; no addition to immediate.
                lo,hi=(8,13) if m[3]=='+' else (11,16)
                add('self'+m[3]+'1 (subset)',n,site[p],lo*n,hi*n)
        elif t=='X=@(BL)-K':
            name='storage_sub';add(name,n,site[p],25*n,25*n)
        elif re.fullmatch(r'\*=[A-Z]>=\d+',t):
            yes,no=terminal(p);add('while16',n,site[p],16*yes+18*no,19*yes+20*no)
        elif t=='*=IL<28':
            yes,no=terminal(p);add('while8',n,site[p],8*yes+10*no,9*yes+10*no)
        elif m:=re.fullmatch(r'%=[A-Z](==|>|<=)([A-Z]|\d+)',t):
            # Reverse operands for > or <=. == may short-circuit the low byte.
            yes,no=terminal(p);imm=int(m[2].isdecimal())
            if m[1]=='==':
                lo,hi=9-imm,22-2*imm  # loose bound covers both paths/placement
            else:lo,hi=18-2*imm,23-2*imm
            add('other IF '+m[1],n,site[p],lo*n,hi*n)
        for a,_,_,_,dest in sp[p][2]:
            if dest not in ('rt_sub','rt_add'):continue
            h=hist.get(a,{});calls=sum(h.values());by_helper[dest]+=calls
            if not calls:continue
            old=sum(c*k for c,k in h.items());actual.update({str(c):v for c,v in h.items()})
            add('#955',calls,old,53*calls,54*calls)
            if name:
                overlap[name]+=calls;overlap[name+':cost']+=old
    for kinds in [('immediate',),('storage_sub',),('immediate','storage_sub')]:
        old=sum(sums.get(k,[0]*4)[1] for k in kinds)
        after=sum(sums.get(k,[0]*4)[2] for k in kinds)
        oldh=sums.get('#955',[0]*4)[1]-sum(overlap[k+':cost'] for k in kinds)
        nh=sums.get('#955',[0]*4)[0]-sum(overlap[k] for k in kinds)
        # Different kinds of units: report the directly generated statements
        # and the number of *remaining* helper calls separately in the ledger.
        add('+'.join(kinds)+' then #955',nh,old+oldh,after+53*nh,after+54*nh)
    # Cycle model for current Y-test opcodes. Identify each real operand;
    # account for indexed load and taken branch page crossings explicitly.
    wanted=['WL=LL+.ACTOR_Y','QL=@L(WL)','RL=YL-QL','%=RL<8']
    xs=['WL=LL+.ACTOR_X','P=@(WL)','%=X>=P','R=X-P','%=R<8']
    py=[next(p for p in sp if mp[p][1]=='hit' and mp[p][3]==tok) for tok in wanted]
    codes=[[i[1] for i in sp[p][2]] for p in py]
    assert codes==[[0xa5,0x18,0x69,0x85],[0xa4,0xb9,0x85],[0xa5,0x38,0xe5,0x85],[0xa5,0xc9,0x90,0x4c]]
    off=sp[py[0]][2][2][3];plane=sp[py[1]][2][1][3]
    assert off==48 and plane==labs['rt_storage']
    br,_,_,disp,_=sp[py[-1]][2][2]
    extra=int((br+2)>>8!=(br+2+disp)>>8)
    ysum=Counter();hitrows=[]
    for (enemy,x,y,ex,ey),v in visits:
        xin=0<=x-ex<8; yin=0<=y-ey<8
        ycost=10+10+int((plane&255)+((off+enemy)&255)>255)+11+(8+extra if yin else 10)
        xcost=sum(v[k] for k in xs); paid=sum(v[k] for k in wanted)
        assert paid==(ycost if xin else 0)
        ysum['active']+=1;ysum[f'x{int(xin)}y{int(yin)}']+=1
        ysum['omitted_x_measured']+=xcost*(not yin);ysum['added_y_static']+=ycost*(not xin)
        hitrows.append([enemy,x,y,ex,ey,xcost,paid,ycost])
    ysum['saving_static']=ysum['omitted_x_measured']-ysum['added_y_static']
    return sums,dict(actual),dict(overlap),dict(ysum),hitrows,predicates,dict(by_helper)
