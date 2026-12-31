"""Compile on a second CPU; execute the shipped effect call for every event bitmask."""
import sys
from pathlib import Path
from py65.devices.mpu6502 import MPU
from probe_compiler import compile_image
from probe_ug05_terrain import SAMPLE, Work


class Bus(bytearray):
    def __setitem__(self, a, v):
        if isinstance(a,int) and 0x4000<=a<=0x4017: self.sound.append((a,v))
        super().__setitem__(a,v)


def main():
    compiler, rom = map(Path,sys.argv[1:3])
    source = [(SAMPLE/n).read_bytes() for n in ('terrain.ugk','movement.ugk','game.ugk','renderer.ugk','maze.ugk')]
    flat = b'\n'.join([source[0]]+[s.partition(b'\n')[2] for s in source[1:]])
    m = compile_image(compiler.read_bytes(),flat,1,Work)
    prg = rom.read_bytes()[16:32784]
    assert bytes(m[0x8000:])==prg
    end = int.from_bytes(m[0x3f06:0x3f08],'little')
    print('PRG end(exclusive):',hex(end),'user B:',end-0x8200,'compiler work distinct writes:',len(m.writes))
    if len(sys.argv)>3:
        symbols={s.split()[2]:int(s.split()[1],16) for s in Path(sys.argv[3]).read_text().splitlines() if s.startswith('al ')}
        def word(k):
            p=symbols[k]
            return int.from_bytes(m[p:p+2],'little')
        print('RAM: exclusive end/used',hex(word('.ram_next')),word('.ram_next')-0x300,
              'ZP used',word('.zp_next')-2,'OAM flag',m[symbols['.oam_used']],
              'F/N',m[symbols['.entry_depth']],m[symbols['.nmi_depth']])
    # Both the controller sample and game_tick execute in the foreground.
    # The emitted sample JSR precedes the pad snapshot; effect is the next JSR.
    pat=bytes.fromhex('ad87038d240320')
    assert prg.count(pat)==1
    snapshot=prg.index(pat)
    assert prg[snapshot-3]==0x20
    sample=int.from_bytes(prg[snapshot-2:snapshot],'little')-0x8000
    assert prg[sample:sample+10]==bytes.fromhex('a9018d1640a9008d1640')
    call=0x8000+snapshot+9;assert prg[call-0x8000]==0x20
    for events in range(64):
        b=Bus(65536);b.sound=[];b[0x8000:]=prg;b[0x373]=events
        c=MPU(memory=b,pc=call)
        for _ in range(160):
            c.step()
            if c.pc==call+3 and c.sp==255: break
        else: raise AssertionError('effect did not return')
        choices=[(16,192,72),(32,80,72),(8,160,56),(4,128,56),(1,64,40),(2,96,40)]
        expect=next(([(0x4006,lo),(0x4007,hi)] for bit,lo,hi in choices if events&bit),[])
        assert b.sound==expect,(events,b.sound,expect)
    print('PASS all 64 isolated event masks (normal ROM, injected state; not natural gameplay)')


if __name__=='__main__': main()
