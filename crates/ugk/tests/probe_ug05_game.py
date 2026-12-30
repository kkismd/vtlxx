"""Compare the product game PRG on py65 to archived geometry and integer rules."""
import csv
from hashlib import sha256
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory

from py65.devices.mpu6502 import MPU
from py65.disassembler import Disassembler
from probe_compiler import compile_image
from probe_ug05_terrain import SAMPLE, Work, build, oracle
from probe_ug05_movement import Actor, DIR, Game


@dataclass
class Shot:
    x: int = 0
    y: int = 0
    d: int = 0
    live: int = 0


@dataclass
class Play(Game):
    shots: list = field(default_factory=lambda: [Shot() for _ in range(8)])
    score: int = 0
    phase: int = 0
    events: int = 0
    oldpad: int = 0

    def extra(self):
        s = self.shots
        return bytes([b.x % 256 for b in s] + [b.x // 256 for b in s]
                     + [getattr(b,k) for k in ('y','d','live') for b in s]
                     + [self.score % 256,self.score // 256,self.phase,self.events,self.oldpad])

    def enemies(self):
        return [a for a in self.actors[2:] if a.live]

    def sight(self):
        a = self.actors[1]
        dx,dy = DIR[a.d]
        return a.live and any((b.x-a.x)*dy == (b.y-a.y)*dx
                              and (b.x-a.x)*dx+(b.y-a.y)*dy > 0 for b in self.enemies())

    def hit(self,s):
        for a in self.enemies():
            if a.x <= s.x < a.x+8 and a.y <= s.y < a.y+8:
                a.live = s.live = 0
                self.score += 100
                self.events |= 4
                return

    def fire(self,owner,floor):
        a = self.actors[owner]
        pool = self.shots[4*owner:4*owner+4]
        s = next((s for s in pool if not s.live),None)
        x,y = a.x+4,a.y+4
        if a.live and s is not None and (x//16,y//16) in floor:
            s.x,s.y,s.d,s.live = x,y,a.d,1
            self.events |= 1 << owner
            self.hit(s)

    def advance(self,s,floor):
        dx,dy = DIR[s.d]
        for _ in range(2):
            if not s.live:
                break
            x,y = s.x+dx,s.y+dy
            if (x//16,y//16) not in floor:
                s.live = 0
                break
            s.x,s.y = x,y
            self.hit(s)

    def contacts(self):
        def touching(friend):
            a = self.actors[friend]
            return any(abs(a.x-b.x)<8 and abs(a.y-b.y)<8 for b in self.enemies())
        if self.actors[1].live and touching(1):
            self.actors[1].live = 0
            self.events |= 8
        if touching(0):
            self.actors[0].live = 0
            self.phase = 2
            self.events |= 16
        elif not self.enemies():
            self.phase = 1
            self.events |= 32

    def tick(self,floor):
        if self.phase:
            return
        rising = self.pad & ~self.oldpad
        self.events,self.oldpad = 0,self.pad
        self.player(floor)
        self.npcs(floor)
        ally = self.sight()
        if rising & 1:
            self.fire(0,floor)
        if ally:
            self.fire(1,floor)
        for s in self.shots:
            self.advance(s,floor)
        self.contacts()
        self.project()


class Memory(bytearray):
    def __setitem__(self,addr,v):
        if isinstance(addr,int):
            assert 0x300 <= addr < 0x386 or 0x1f2 <= addr < 0x200, hex(addr)
        super().__setitem__(addr,v)


class Product:
    """Use real call sites. No opcode patch, test-only compiler or symbol export."""
    def __init__(self,prg):
        self.mem = Memory(bytes([0xa5])*65536)
        self.mem[0x8000:] = prg
        self.cpu = MPU(memory=self.mem)
        decode = Disassembler(self.cpu)
        def jsr(pc):
            assert self.mem[pc] == 0x20
            return int.from_bytes(self.mem[pc+1:pc+3],'little')
        def calls(start,end):
            sites = []
            while start < end:
                length,_ = decode.instruction_at(start)
                if self.mem[start] == 0x20:
                    sites.append(start)
                start += length
            assert start == end
            return sites
        main = jsr(0x8100)
        reset,tick = calls(main,main+11)
        _,_,_,fire,fire_ally,advance,contacts,_ = calls(jsr(tick),main)
        assert jsr(fire) == jsr(fire_ally)
        _,_,resolve = calls(jsr(contacts),jsr(tick))
        self.sites = dict(boot=0x8100,reset=reset,tick=tick,fire=fire,
                          advance=advance,contacts=contacts,resolve=resolve)
        self.low = 255

    def run(self,name):
        pc = self.sites[name]
        c = self.cpu
        c.pc,c.sp,c.a,c.x,c.y,c.p = pc,255,0xa5,0xf1,0x57,0x24
        start = c.processorCycles
        while c.pc != pc+3 or c.sp != 255:
            c.step()
            self.low = min(self.low,c.sp)
            assert c.processorCycles-start < 100000, (name,hex(c.pc))
        return c.processorCycles-start

    def fixture(self,g):
        self.mem[0x306:0x32a] = g.public()
        self.mem[0x348:0x375] = g.extra()

    def check(self,g,where):
        for start,want in ((0x306,g.public()),(0x348,g.extra())):
            got = self.mem[start:start+len(want)]
            assert got == want, (where,hex(start),got.hex(),want.hex())

    def tick(self,g,pad,floor):
        g.pad = self.mem[0x324] = pad
        g.tick(floor)
        cycles = self.run('tick')
        self.check(g,('tick',pad,g.phase,g.score))
        return cycles


def natural(cpu,floor):
    g = Play()
    g.tick(floor)
    cpu.run('boot')
    cpu.check(g,'boot from poisoned RAM')
    for label,pads,final in [
        ('win',[16]*16+[128+int(i%31==0) for i in range(16,400)]
               +[64+int(i%31==0) for i in range(400,427)],(1,300)),
        ('loss',[128]*233,(2,0))]:
        g = Play()
        cpu.mem[0x324] = 0
        cpu.run('reset')
        cpu.check(g,'restarted')
        ledger = (Path(__file__).resolve().parents[3]/'docs/validation/issue-1305'/f'{label}.csv').read_bytes()
        assert sha256(ledger).hexdigest() == {
            'win':'e740b47306deb268149425cde759655f814aa147a4e50b914125b3b148d67575',
            'loss':'8c6b758b9268478a5996b18a1587589e5cd9b363bfdb6710f3c5aed3498b2333'}[label]
        cameras = [(int(row['tick']),int(row['camera'])) for row in csv.DictReader(ledger.decode().splitlines())
                   if row['game'] == '1']
        assert len(cameras) == len(pads)
        times = []
        for i,pad in enumerate(pads):
            assert not g.phase, (label,'early end',i)
            times.append(cpu.tick(g,pad,floor))
            assert (i+1,g.camera) == cameras[i]
        assert (g.phase,g.score) == final
        print(label,len(times),'game ticks JSR through RTS: min/median/max',
              min(times),median(times),max(times),'peak ordinal (1-based)',times.index(max(times))+1)
        cpu.tick(g,pads[-1],floor)  # terminal update keeps last event


def injections(cpu,floor):
    def fire(g,owner):
        cpu.fixture(g)
        cpu.mem[0x376] = owner
        g.fire(owner,floor)
        cpu.run('fire')
        cpu.check(g,('fire',owner))
    def advance(g,i):
        cpu.fixture(g)
        cpu.mem[0x375] = i
        g.advance(g.shots[i],floor)
        cpu.run('advance')
        cpu.check(g,('advance',i))
    def contacts(g):
        cpu.fixture(g)
        g.contacts()
        cpu.run('contacts')
        cpu.check(g,'contacts')
    # Held A across restart is not a fresh edge; release then press is.
    g = Play(pad=9,oldpad=9)
    cpu.mem[0x324] = 9
    cpu.run('reset')
    cpu.check(g,'initial pad')
    for pad,edge in ((9,0),(9,0),(0,0),(1,1),(1,0)):
        cpu.tick(g,pad,floor)
        assert bool(g.events & 1) == bool(edge)

    for owner in (0,1):
        for mask in range(16):
            g = Play()
            for j in range(4):
                g.shots[owner*4+j].live = (mask>>j)&1
            fire(g,owner)
        g = Play()
        g.actors[owner].live = 0
        fire(g,owner)
        g.actors[owner] = Actor(0,0,1)
        fire(g,owner)
    # Prioritize by ID, compare full X, include only 0..7 on both axes.
    for dx in (-8,-7,0,1,256,-256):
        for dy in (-8,-7,0,1):
            g = Play()
            g.actors[0] = Actor(356,84,1)
            g.actors[2] = Actor(360+dx,88+dy,3)
            g.actors[3] = Actor(360+dx,88+dy,3)
            fire(g,0)
    for direction,x,y in ((1,254,20),(3,257,20),(1,510,52),(3,513,52),
                           (3,17,20),(1,735,20),(3,0,20),(0,20,0),(2,20,223)):
        g = Play()
        g.shots[4] = Shot(x,y,direction,1)
        advance(g,4)
    g = Play()
    g.actors[2] = Actor(259,20,2)
    g.shots[0] = Shot(257,20,1,1)
    advance(g,0)
    assert (g.score,g.shots[0].x,g.shots[0].live) == (100,259,0)
    for dx in (-256,-8,-7,0,7,8,256):
        for dy in (-8,-7,0,7,8):
            g = Play()
            g.actors[0] = Actor(356,84,1)
            g.actors[1] = Actor(356,84,1)
            g.actors[2] = Actor(356+dx,84+dy,2)
            g.actors[3].live = g.actors[4].live = 0
            contacts(g)
    # Deliberately impossible simultaneous death and no live enemies.
    g = Play()
    cpu.fixture(g)
    cpu.mem[0x382:0x384] = bytes([1,1])
    cpu.run('resolve')
    g.actors[0].live,g.phase,g.events = 0,2,16
    cpu.check(g,'injected priorities')
    # At request capture, ally sees enemy 2. Player removes it at birth;
    # ally still fires. Another projectile kills enemy 3 before contacts.
    g = Play()
    g.actors = [Actor(40,20,1),Actor(20,24,1,1,1),Actor(43,24,1,1,1),
                Actor(80,20,1,1,1),Actor(660,84,0,1,1)]
    g.shots[1] = Shot(80,20,1,1)
    cpu.fixture(g)
    cpu.tick(g,1,floor)
    assert (g.events,g.score,g.actors[0].live,g.shots[4].live) == (7,200,1,1)
    g = Play()
    for j in range(8):
        g.shots[j] = Shot(260+2*j,20,1,1)
    cpu.fixture(g)
    print('injected 4 active NPC centers + 8 live shots, game cycles:',cpu.tick(g,129,floor))


def main():
    cli,image,ref = (Path(x).resolve() for x in sys.argv[1:])
    floor = oracle(ref.read_bytes())
    files = ['terrain.ugk','movement.ugk','game.ugk','game-probe.ugk']
    source = [(SAMPLE/name).read_bytes() for name in files]
    flat = b'\n'.join([source[0]]+[s.partition(b'\n')[2] for s in source[1:]])
    with TemporaryDirectory() as td:
        tmp = Path(td)
        prg = build(cli,SAMPLE/files[-1],tmp/'game.prg')
        m = compile_image(image.read_bytes(),flat,1,Work)
        assert bytes(m[0x8000:]) == prg
        end = int.from_bytes(m[0x3f06:0x3f08],'little')
        cpu = Product(prg)
        natural(cpu,floor)
        injections(cpu,floor)
        print('game: PRG end (exclusive)',hex(end),'used',end-0x8200,
              'min SP',hex(cpu.low),'compiler work distinct bytes',len(m.writes))
        for name,data in zip(files,source):
            (tmp/name).write_bytes(data)
        def mutant(old,new):
            assert source[2].count(old) == 1
            (tmp/files[2]).write_bytes(source[2].replace(old,new))
            return Product(build(cli,tmp/files[-1],tmp/'fault.prg'))
        def fresh(cpu,g):
            cpu.fixture(g)
            cpu.mem[0x376] = 0
            cpu.run('fire')
        g = Play()
        for s in g.shots[:4]:
            s.live = 1
        fault = mutant(b'limit = 4;',b'limit = 8;')
        for c,expected in ((cpu,0),(fault,1)):
            fresh(c,g)
            assert c.mem[0x36c] == expected  # live[4]
        g = Play()
        g.actors[2] = Actor(280,200,1)
        fault = mutant(b'if dx < 8 {',b'dx = dx & 255; if dx < 8 {')
        for c,expected in ((cpu,0),(fault,100)):
            fresh(c,g)
            assert c.mem[0x370] == expected
        g = Play(pad=1,oldpad=1)
        fault = mutant(b'player_request = pad ^ previous_pad;',b'player_request = pad;')
        for c,expected in ((cpu,0),(fault,1)):
            c.fixture(g)
            c.run('tick')
            assert c.mem[0x373]&1 == expected
        # Reverse the target scan: two enemies occupy the same pixels.
        _,body = source[2].split(b'proc record_hit',1)
        part,_ = body.split(b'proc create_shot',1)
        reverse = part.replace(b'Y = 2;',b'Y = 4;').replace(b'Y < 5',b'Y >= 2').replace(b'Y++;',b'Y--;')
        fault = mutant(part,reverse)
        g = Play()
        g.actors[2] = Actor(24,200,1)
        g.actors[3] = Actor(24,200,1)
        for c,expected in ((cpu,[0,1]),(fault,[1,0])):
            fresh(c,g)
            assert list(c.mem[0x31c:0x31e]) == expected  # active[2:4]
        print('4 compiled negative controls: pool, distance width, held A, target priority')


if __name__ == '__main__':
    main()
