"""Private, uninstrumented linked sim65 machine code + isolated I/O providers.
The real game/CLI and NES runs do not import py65 or use these providers.
"""
from py65.devices.mpu6502 import MPU
from run_split import prev
class Memory(list):
    def __init__(self):super().__init__([0]*65536);self.events=[]
    def __getitem__(self,i):
        v=super().__getitem__(i)
        if isinstance(i,int):self.events.append(('R',i,v))
        return v
    def __setitem__(self,i,v):
        super().__setitem__(i,v)
        if isinstance(i,int):self.events.append(('W',i,v))

def verify(d,v):
    symbols=prev.labels(d/'sim/correctness.lbl')
    blob=(d/'sim/correctness.prg').read_bytes()
    assert blob[:6]==b'sim65\x02'
    load=int.from_bytes(blob[8:10],'little')
    z=symbols['zp_phase'];dep=z;reg=z+33;lhs=z+85;rhs=z+87;res=z+89
    storage=symbols['rt_storage'];rng=symbols['rt_rng_state'];last=0xe345
    assert (dep,reg,lhs,rhs,res)==tuple(symbols[k] for k in ('rt_depth','rt_regs','rt_lhs','rt_rhs','rt_result'))
    rows=[]
    def stream(mutation=None):
        # Construct every plane slot by REAL pushes; do not seed them through
        # the layout encoder. Compare the entire physical buffer independently.
        mem=Memory();mem[load:load+len(blob)-12]=blob[12:]
        mem[z-1:z+100]=[0xa5]*101;mem[dep]=0
        cpu=MPU(memory=mem);cpu.sp=0xf8;cpu.p=cpu.UNUSED
        if mutation=='wrong-high':
            # STX hi,Y -> STX lo,Y. Private disposable image only.
            p=symbols['rt_push']+9;assert mem[p:p+2]==[0x96,z+17];mem[p+1]=z+1
        elif mutation=='no-depth':
            p=symbols['rt_push']+14;assert mem[p:p+2]==[0xe6,z];mem[p:p+2]=[0xea,0xea]
        def call(fn):
            p=symbols[fn];mem[0xef00:0xef04]=[0x20,p&255,p>>8,0xea];cpu.pc=0xef00
            for _ in range(100):
                if cpu.pc==0xef03:return
                cpu.step()
            raise AssertionError('did not return')
        lows=bytes(3+13*i for i in range(16));highs=bytes(254-11*i for i in range(16))
        for lo,hi in zip(lows,highs):
            cpu.a=lo;cpu.x=hi;call('rt_push')
        expected=lows+highs if v=='B' else bytes(x for pair in zip(lows,highs) for x in pair)
        assert mem[dep]==16 and bytes(mem[z+1:z+33])==expected
        assert mem[z-1]==0xa5 and bytes(mem[z+33:z+100])==bytes([0xa5])*67
        for i in reversed(range(16)):
            cpu.x=i;call('rt_store_reg')
            assert mem[dep]==i and mem[reg+2*i:reg+2*i+2]==[lows[i],highs[i]]
        return (v,'physical-stream','16 pushes + 16 stores',0,0,0,'','',expected.hex())
    rows.append(stream())
    if v=='B':
        for mutation in ('wrong-high','no-depth'):
            try:stream(mutation)
            except AssertionError:pass
            else:raise AssertionError('undetected '+mutation)
    def check(name,values,op,after,*,args=(0x9e,0xab,0x98),status=0,reader=None,providers=(),expect=(),extra=None,argmem=(),mm=None):
        mem=Memory();mem[load:load+len(blob)-12]=blob[12:];cpu=MPU(memory=mem)
        # Addresses derived from published phase extent, NOT split assembler labels.
        def addresses(i):return (z+1+(2*i if v=='A' else i),z+1+(2*i+1 if v=='A' else 16+i))
        def signedbytes(a):return a&255,a>>8
        pattern=[0xc0+i for i in range(32)]
        mem[z:z+100]=[0xb1]*100;mem[z+1:z+33]=pattern;mem[z]=len(values)
        mem[z+92]=0;mem[rng:rng+2]=[0,0]
        for i,k in enumerate(values):
            a,b=addresses(i);mem[a],mem[b]=signedbytes(k)
        for a,b in argmem:mem[a]=b
        # JSR in synthetic caller, real linked entry/returns. No code patched.
        sym=symbols[op];mem[0xef00:0xef04]=[0x20,sym&255,sym>>8,0xea]
        cpu.pc=0xef00;cpu.sp=0xf8;cpu.a,cpu.x,cpu.y=args;cpu.p=cpu.UNUSED|cpu.CARRY
        baseline=bytes(mem[z:z+100]);mem.events.clear();calls=[];outs=[]
        prov=dict(providers)
        for _ in range(10000):
            if cpu.pc==0xef03 or cpu.pc==symbols['halt']:break
            port=next((k for k in ('serial_in','serial_try_in','entropy16','serial_out') if cpu.pc==symbols[k]),None)
            if port:
                calls.append(port)
                if port=='serial_out':outs.append(cpu.a)
                else:
                    assert port in prov and prov[port],(name,port)
                    cpu.a,cpu.x,c=prov[port].pop(0);cpu.p=(cpu.p&~cpu.CARRY)|c
                cpu.pc=(cpu.stPopWord()+1)&65535
            else:cpu.step()
        else:raise AssertionError((v,name,'timeout'))
        events=mem.events.copy()
        assert (cpu.a if cpu.pc==symbols['halt'] else 0)==status and (cpu.pc==symbols['halt'])==bool(status),(v,name,cpu.pc,cpu.a,status)
        assert calls==list(expect) and not cpu.p&cpu.DECIMAL,(v,name,calls)
        assert mem[dep]==len(after),(name,'depth',mem[dep])
        for i,k in enumerate(after):
            a,b=addresses(i)
            assert (mem[a],mem[b])==signedbytes(k),(v,name,i,k,mem[a],mem[b])
        if status:assert mem[z:z+33]==list(baseline[:33]),(name,'stack changed before fatal')
        if op=='rt_push' and not status:
            lo,hi=addresses(len(values))
            assert [(a,x) for k,a,x in events if k=='W' and z<=a<z+100]==[(hi,args[1]),(lo,args[0]),(dep,len(after))]
        if op=='rt_store_reg' and not status:
            ad=reg+2*args[1]
            assert [(a,x) for k,a,x in events if k=='W' and z<=a<z+100]==[(ad,values[-1]&255),(ad+1,values[-1]>>8),(dep,len(after))]
        if mm is not None:
            assert [(t,x) for t,a,x in events if a==last]==mm,(name,mm)
        if extra:extra(mem,cpu,outs)
        if reader:assert bool(cpu.p&cpu.ZERO)==reader[0]
        if op in ('rt_read_char','rt_try_read_char','rt_read_entropy') and status:
            assert mem[z+92]==baseline[92] and mem[rng:rng+2]==[0,0]
        if op=='rt_read_entropy' and not status:
            assert (mem[rng]|mem[rng+1]<<8)>>1==after[-1]
        if op not in ('rt_store_reg',):assert mem[reg:reg+52]==list(baseline[33:85])
        # Record logical assertions separately from diagnostic raw layout.
        rows.append((v,name,op,len(values),len(after),status,','.join(calls),bytes(outs).hex(),bytes(mem[z+1:z+33]).hex()))
    vals=[(17*i+3&255)+256*(29*i+0x83&255) for i in range(16)]
    def eq(a,b):assert a==b,(a,b)
    for n in (0,1,2,15,16):
        x=vals[:n]
        check('push-'+str(n),x,'rt_push',x+[0xab9e] if n<16 else x,status=2 if n==16 else 0)
        check('store-'+str(n),x,'rt_store_reg',x[:-1] if n else x,args=(0,25,4),status=0 if n else 1)
        check('pop-'+str(n),x,'rt_pop_condition',x[:-1] if n else x,status=0 if n else 1,reader=(False,) if n else None)
        check('need-one-'+str(n),x,'rt_need_one',x,status=0 if n else 1,extra=lambda mem,c,o:eq(c.x,0xab))
        check('add-'+str(n),x,'rt_add',x[:-2]+[sum(x[-2:])&65535] if n>=2 else x,status=0 if n>=2 else 1)
    for k in (0,1,256,65535):check('cond-'+str(k),[k],'rt_pop_condition',[],reader=(not k,))
    for a,b in [(255,1),(32767,1),(65535,1),(0,1),(32768,1),(256,1),(32768,65535)]:
        for fn,y in [('rt_add',a+b),('rt_sub',a-b),('rt_lt',int((a^32768)<(b^32768))),('rt_eq',int(a==b))]:
            check(f'{fn}-{a}-{b}',vals[:14]+[a,b],fn,vals[:14]+[y&65535])
        for fn,y in [('cell_add',a+b),('cell_sub',a-b),('cell_mul',a*b)]:
            inp=[(lhs,a&255),(lhs+1,a>>8),(rhs,b&255),(rhs+1,b>>8)]
            check(f'{fn}-{a}-{b}',[],fn,[],argmem=inp,extra=lambda m,c,o:eq((m[res]+256*m[res+1],c.y,[(p,m[p]) for p,_ in inp]),(y&65535,0x98,inp)))
    for i in range(256):
        a=17*i+3&255;b=29*i+0x83&255;arg=[(storage+i,a),(storage+256+i,b)]
        for k,n in [('rt_load_storage',a+256*b),('rt_load_storage_low',a),('rt_load_storage_high',b)]:
            check(k+str(i),[0xca00+i],k,[n],argmem=arg)
        check('write'+str(i),[0xca00+i,a+256*b],'rt_store_storage',[],extra=lambda m,c,o:eq((m[storage+i],m[storage+256+i]),(a,b)))
    check('raw-read',[last],'rt_peek',[0xd2],argmem=[(last,0xd2)],mm=[('R',0xd2)])
    check('raw-write',[last,0x93a4],'rt_poke',[],mm=[('W',0xa4)])
    check('raw-underflow',[last],'rt_poke',[last],status=1,mm=[])
    check('raw-empty',[],'rt_peek',[],status=1,mm=[])
    for n in (0,1,15,16):
        prefix=vals[:n];full=n==16
        for fn,port,reply,value,error in [('rt_read_char','serial_in',[(0,0,0),(255,0,0)],255,0),
              ('rt_read_char','serial_in',[(0,0,1)],65535,0),
              ('rt_try_read_char','serial_try_in',[(0x81,0,0)],129,0),
              ('rt_try_read_char','serial_try_in',[(0,1,0)],0,0),
              ('rt_try_read_char','serial_try_in',[(0,2,0)],65535,0),
              ('rt_try_read_char','serial_try_in',[(0,3,0)],0,6),
              ('rt_read_entropy','entropy16',[(0,0,1)],0,5),
              ('rt_read_entropy','entropy16',[(0x34,0x12,0)],0,0)]:
            if fn=='rt_read_entropy' and not error:
                st=0x1234;st=(st^(st<<7))&65535;st^=st>>9;st=(st^(st<<8))&65535;value=st>>1
            sticky=fn in ('rt_read_char','rt_try_read_char') and value==65535 and not full
            check(fn+f'-{n}-{value}-{error}',prefix,fn,prefix if full or error else prefix+[value],status=2 if full else error,providers=[(port,reply.copy())],expect=[] if full else [port]*len(reply),extra=lambda m,c,o:eq(m[z+92],int(sticky)))
        check('sticky-input'+str(n),prefix,'rt_read_char',prefix if full else prefix+[65535],status=2 if full else 0,argmem=[(z+92,1)])
    for fn in ('rt_print_number','rt_print_char'):
        check('out-empty'+fn,[],fn,[],status=1)
        for k in (0,256,32768,65535):
            expected=(str(k-65536 if k>=32768 else k).encode() if fn=='rt_print_number' else bytes([k&255]))
            check('out'+fn+str(k),vals[:15]+[k],fn,vals[:15],expect=['serial_out']*len(expected),extra=lambda m,c,o:eq(bytes(o),expected))
    return rows
