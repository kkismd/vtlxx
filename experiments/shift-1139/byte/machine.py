"""Observe the linked NMOS compiler without patching any instructions."""
import hashlib
from pathlib import Path
import re
import struct
import subprocess as sp
from py65.devices.mpu6502 import MPU


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def link(tree, out):
    out.mkdir()
    # Same no-entropy raw and NES host/target products as the repo's audit.
    sp.run(["python3", "docs/experiments/issue-883/link.py", out], cwd=tree,
           check=True, stdout=(out / "links.txt").open("w"))
    core = ["target/sim65_cli", "frontend/basic", "frontend/source", "compiler/session",
            "compiler/arena", "compiler/emitter", "compiler/owner", "compiler/binding",
            "target/zp_layout", "runtime/state", "runtime/primitives", "runtime/arithmetic",
            "target/sim65_adapter"]
    objs = []
    for i, name in enumerate(core):
        obj = out / f"sim{i}.o"
        sp.run(["ca65", "-t", "sim6502", tree / f"crates/vtlxx/6502/{name}.s", "-o", obj], check=True)
        objs.append(obj)
    sp.run(["ld65", "-t", "sim6502", "-o", out/"sim.bin", "-Ln", out/"sim.lbl",
            "-m", out/"sim.map", *objs, "sim6502.lib"], check=True)


def symbols(out, mode):
    return {key:int(value, 16) for value,key in
            re.findall(r"^al (\w+) \.(\S+)$", (out / f"{mode}.lbl").read_text(), re.M)}


def segments(out, mode):
    data = (out / f"{mode}.map").read_text().split("Segment list:")[1].split("Exports list")[0]
    return {n:[int(a,16),int(z,16)] for n,a,z in
            re.findall(r"^(\w+)\s+(\w{6})\s+\w{6}\s+(\w{6})\s+",data,re.M)}


def load(out, mode):
    img=(out/f"{mode}.bin").read_bytes()
    mpu=MPU()
    tab=segments(out,mode)
    for seg in (["HOST_ENTRY","HOST_CODE","HOST_RODATA","TARGET_CODE","TARGET_RODATA"]
                if mode=="cross" else ["ENTRY","CODE","RODATA"]):
        a,n=tab[seg]
        assert len(img)>=n
        mpu.memory[a:a+n]=img[:n]; img=img[n:]
    assert not img and len(mpu.memory)==65536
    return mpu,symbols(out,mode)


def timeline(out,mode,source):
    cpu,sym=load(out,mode)
    data=source.encode("ascii")
    data=iter(struct.pack("<H",len(data))+data)
    cross=mode=="cross"
    cpu.pc=sym["nes_cross_entry" if cross else "fe_compile_only"]
    cpu.sp=255
    if not cross:
        # Invoke fe_compile_only through the ordinary caller's RTS convention.
        cpu.stPushWord(0x7fef)  # synthetic return to $7ff0, no instruction charged
    entry_sp=low=cpu.sp
    while cpu.processorCycles<10_000_000:
        low=min(low,cpu.sp)
        if cpu.pc==(0x7ff0 if cross else 0xfff0):
            val=next(data,None)
            cpu.x=2 if val is None else 0
            if val is not None: cpu.a=val
            cpu.pc=(cpu.stPopWord()+1)&65535
        elif cpu.pc==(0x7ff1 if cross else 0x7ff0):
            assert cpu.memory[sym["fe_compile_status"]]==0
            if cross: assert cpu.a==0 and cpu.memory[sym["nes_cross_result"]+6]==1
            a=sym["cc_arena"]
            p=sym["cc_cursor"]
            end=cpu.memory[p]+256*cpu.memory[p+1]
            return dict(cycles=cpu.processorCycles,entry_sp=entry_sp,min_sp=low,
                        hw_used=entry_sp-low,arena_bytes=end-a),bytes(cpu.memory[a:end])
        else: cpu.step()
    raise AssertionError("compiler did not finish")


def backend(out):
    class ArenaBus(list):
        watching=False
        def __setitem__(self,addr,value):
            if self.watching and self.arena<=addr<=self.end:
                self.events.append(("write",addr))
            super().__setitem__(addr,value)

    # Each case starts a new session. A budget includes only the shift; RTS is separate.
    rows=[]
    for direction,count,room,owner in ([(d,n,n+delta,True) for d,n in ((0,1),(1,7))
                                       for delta in (-1,0,1)] +
                                     [(0,1,2,False),(2,1,8,True),(1,0,8,True),(0,8,9,True)]):
        cpu,s=load(out,"cross")
        end=s["cc_arena"]+24576
        bus=ArenaBus(cpu.memory)
        cpu.memory=bus
        bus.arena=s["cc_arena"];bus.end=end;bus.events=[]
        cpu.memory[end]=0x93
        cpu.sp=255
        def call(name,a=0,x=0):
            cpu.a=a;cpu.x=x
            cpu.stPushWord(0x7100-1)
            # Emulate the compiler's saved stack return on the normal or fatal exit.
            cpu.memory[s["session_entry_sp"]]=cpu.sp
            cpu.pc=s[name]
            while cpu.pc!=0x7100 and cpu.processorCycles<100000:
                if bus.watching and cpu.pc==s["cc_reserve"]:
                    bus.events.append(("reserve",cpu.a))
                cpu.step()
            assert cpu.pc==0x7100 and cpu.sp==255
            return cpu.memory[s["cc_status"]]
        assert call("cc_init")==0
        if owner: assert call("cc_begin_owner")==0
        pos=end-room
        cpu.memory[s["cc_cursor"]:s["cc_cursor"]+2]=struct.pack("<H",pos)
        bus.watching=True
        result=call("cc_byte_shift",direction,count)
        bus.watching=False
        want=3 if not owner or direction>1 or not 1<=count<=7 else int(room<count)
        assert result==want and cpu.memory[end]==0x93
        expected_events=[] if want==3 else [("reserve",count)]
        if not want:expected_events.extend(("write",i) for i in range(pos,pos+count))
        assert bus.events==expected_events,(bus.events,expected_events)
        if not result:
            assert bytes(cpu.memory[pos:pos+count])==bytes([0x4a if direction else 0xa])*count
            assert call("cc_complete_owner")==int(room==count)
            if room>count: assert cpu.memory[pos+count]==0x60
        assert cpu.memory[end]==0x93
        rows.append([direction,count,room,owner,result])
    return rows
