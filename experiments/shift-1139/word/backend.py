"""Observe the actual linked compiler's allocator and template outputs."""
import struct
from py65.devices.mpu6502 import MPU
from machine import load, symbols


def template(sym,direction,n):
    lo,hi=sym["rt_stack_lo"]-1,sym["rt_stack_hi"]-1
    assert 0<=lo<=239 and 0<=hi<=239 and 0<=sym["rt_depth"]<256
    return (bytes([0xa6,sym["rt_depth"],0xd0,3,0x4c])+struct.pack("<H",sym["rt_underflow"])+
            bytes([0x56,hi,0x76,lo] if direction else [0x16,lo,0x36,hi])*n)


def verify(out):
    class Bus(list):
        recording=False
        def __setitem__(self,addr,v):
            if self.recording and self.start<=addr<=self.end:
                self.events.append(("write",addr))
            super().__setitem__(addr,v)
    rows=[]
    for mode in ("raw","sim","cross"):
        for direction,n,room,owner in ([(d,n,7+4*n+delta,1)
                                       for d,n in ((0,1),(1,15)) for delta in (-1,0,1)]
                                      +[(2,4,24,1),(1,0,24,1),(0,16,72,1),(0,4,24,0)]):
            if mode=="sim":
                contents=(out/"sim.bin").read_bytes()
                assert contents[:5]==b"sim65"
                cpu=MPU();origin=struct.unpack_from("<H",contents,8)[0]
                cpu.memory[origin:origin+len(contents)-12]=contents[12:]
                s=symbols(out,mode)
            else:cpu,s=load(out,mode)
            bus=Bus(cpu.memory);cpu.memory=bus
            bus.start=s["cc_arena"];bus.end=bus.start+24576;bus.events=[]
            pos=bus.end-room;bus[bus.end]=0xd9
            cpu.sp=255
            def call(name,a=0,x=0):
                cpu.a=a;cpu.x=x;cpu.stPushWord(0x7100-1);cpu.pc=s[name]
                bus[s["session_entry_sp"]]=cpu.sp
                while cpu.pc!=0x7100 and cpu.processorCycles<100000:
                    if bus.recording and cpu.pc==s["cc_reserve"]:bus.events.append(("reserve",cpu.a))
                    cpu.step()
                assert cpu.pc==0x7100 and cpu.sp==255
                return bus[s["cc_status"]]
            assert call("cc_init")==0
            if owner:assert call("cc_begin_owner")==0
            bus[s["cc_cursor"]:s["cc_cursor"]+2]=struct.pack("<H",pos)
            bus.recording=True;status=call("cc_word_shift",direction,n);bus.recording=False
            size=7+n*4
            want=3 if not owner or direction>1 or not 1<=n<=15 else int(room<size)
            assert status==want
            expected=[] if want==3 else [("reserve",size)]
            if status==0:
                expected.extend(("write",i) for i in range(pos,pos+size))
                assert bytes(bus[pos:pos+size])==template(s,direction,n)
                assert call("cc_complete_owner")==int(room==size)
                if room>size:assert bus[pos+size]==0x60
            assert expected==bus.events and bus[bus.end]==0xd9
            rows.append([mode,direction,n,room,owner,status])
    return rows
