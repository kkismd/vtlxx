"""UG05: archived geometry and independent movement rules vs the product NMOS PRG."""
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

from py65.devices.mpu6502 import MPU
from probe_compiler import compile_image
from probe_ug05_terrain import SAMPLE, Work, build, oracle

DIR = ((0,-1), (1,0), (0,1), (-1,0))
START = ((20,196,1), (228,196,1), (148,84,3), (356,84,3), (660,84,0))
BITS = (16,128,32,64)


@dataclass
class Actor:
    x: int
    y: int
    d: int
    live: int = 1
    rem: int = 0


@dataclass
class Game:
    actors: list = field(default_factory=lambda: [Actor(*a) for a in START])
    pad: int = 0
    queued: int = 4
    prev: int = 4
    moving: int = 0
    camera: int = 0

    def public(self):
        a = self.actors
        return bytes([p.x & 255 for p in a] + [p.x >> 8 for p in a]
                     + [getattr(p, key) for key in ('y','d','live','rem') for p in a]
                     + [self.pad,self.queued,self.prev,self.moving,self.camera & 255,self.camera >> 8])

    def player(self, floor):
        p = self.actors[0]
        v = {16:0,32:2}.get(self.pad & 48,4)
        h = {64:3,128:1}.get(self.pad & 192,4)
        key = v if v == p.d or h == 4 else h
        if key != self.prev and key != 4:
            self.queued = 4 if key == p.d and self.moving else key
        self.prev = key
        for d in ([self.queued] if self.queued < 4 else []) + ([p.d] if self.moving else []):
            dx, dy = DIR[d]
            if (p.d-d) % 2 and ((p.x%16,p.y%16) != (4,4)
                                 or (p.x//16+dx,p.y//16+dy) not in floor):
                continue
            nx, ny = p.x+dx, p.y+dy
            if all(((nx+i)//16,(ny+j)//16) in floor for i in (0,7) for j in (0,7)):
                p.x, p.y, p.d = nx, ny, d
                self.moving = 1
                if self.queued == d:
                    self.queued = 4
                return

    def npcs(self, floor):
        for k in range(1,5):
            a = self.actors[k]
            if not a.live:
                continue
            if not a.rem:
                def dist(b):
                    return abs(a.x-b.x) + abs(a.y-b.y)
                t = self.actors[0] if k != 1 else min(
                    (b for b in self.actors[2:] if b.live), key=dist, default=None)
                if t is None:
                    continue
                candidates = []
                for d,(dx,dy) in enumerate(DIR):
                    if (a.x//16+dx,a.y//16+dy) not in floor:
                        continue
                    near = abs(a.x+16*dx-t.x)+abs(a.y+16*dy-t.y) < dist(t)
                    candidates.append((1 if (d-a.d)%4 == 2 else 2+near,-d))
                if not candidates:
                    continue
                a.d, a.rem = -max(candidates)[1], 16
            dx,dy = DIR[a.d]
            a.x += dx
            a.y += dy
            a.rem -= 1

    def project(self):
        self.camera = max(0,min(480,self.actors[0].x-124))

    def tick(self, floor):
        self.player(floor)
        self.npcs(floor)
        self.project()


class Memory(bytearray):
    def __setitem__(self, addr, value):
        if isinstance(addr,int):
            # 72 explicitly allocated bytes, including tile arguments and all locals.
            assert 0x300 <= addr < 0x348 or 0x1f2 <= addr < 0x200, hex(addr)
        super().__setitem__(addr,value)


class Product:
    def __init__(self, prg):
        self.mem = Memory(bytes([0xa5])*65536)
        self.mem[0x8000:] = prg
        self.cpu = MPU(memory=self.mem,pc=0x8100)
        self.times = defaultdict(list)
        self.low = 255

        def jsr(at):
            assert self.mem[at] == 0x20
            return int.from_bytes(self.mem[at+1:at+3],'little')
        entry = jsr(0x8100)
        tick = jsr(entry+3)
        self.sites = dict(boot=0x8100, restart=entry, tick=entry+3,
                          player=tick, npcs=tick+3, project=tick+6)
        for at in self.sites.values():
            jsr(at)
        assert self.mem[entry+6] == self.mem[tick+9] == 0x60
        self.public = slice(0x306,0x32a)

    def run(self, name):
        c = self.cpu
        start = self.sites[name]
        c.pc, c.sp, c.a, c.x, c.y, c.p = start,255,0x5a,0x81,0x61,0x24
        before = c.processorCycles
        while c.pc != start+3 or c.sp != 255:
            c.step()
            self.low = min(self.low,c.sp)
            assert c.processorCycles-before < 100000, (name,hex(c.pc))
        self.times[name].append(c.processorCycles-before)

    def check(self,g,where):
        got = bytes(self.mem[self.public])
        assert got == g.public(), (where,got.hex(),g.public().hex())

    def fixture(self,g):
        self.mem[self.public] = g.public()

    def input_tick(self,g,floor,pad):
        g.pad = pad
        self.mem[0x324:0x325] = bytes([pad])
        g.tick(floor)
        self.run('tick')
        self.check(g,('input',pad))


def player_case(cpu,floor,actor,seq,moving=1,queued=4,prev=4):
    g = Game(moving=moving,queued=queued,prev=prev)
    g.actors[0] = Actor(*actor)
    cpu.fixture(g)
    for g.pad in seq:
        cpu.mem[0x324:0x325] = bytes([g.pad])
        g.player(floor)
        cpu.run('player')
        cpu.check(g,(actor,g.pad))
    return g


def npc_case(cpu,floor,actors):
    g = Game(actors=[Actor(*a) for a in actors])
    cpu.fixture(g)
    g.npcs(floor)
    cpu.run('npcs')
    cpu.check(g,'NPC')
    return g


def probes(cpu,floor):
    g = Game()
    cpu.run('boot')
    g.tick(floor)
    cpu.check(g,'entry from painted RAM')
    for pads in ([16]*16+[128+(i%31==0) for i in range(16,400)]+[64+(i%31==0) for i in range(400,427)],
                 [128]*233):
        cpu.run('restart')
        g = Game()
        cpu.check(g,'restart')
        for pad in pads:
            cpu.input_tick(g,floor,pad)

    print("660 input-prefix movement_tick calls:", min(cpu.times["tick"]), max(cpu.times["tick"]))

    # Legal 8x8 actor rectangles near every edge of every floor tile. Candidate
    # checks in the oracle use all four new corners, unlike the two in the port.
    for tx,ty in sorted(floor):
        for ox,oy in ((0,0),(8,0),(0,8),(8,8),(4,4)):
            for d in range(4):
                player_case(cpu,floor,(16*tx+ox,16*ty+oy,d),[0])
    for d,x,y in ((1,255,20),(3,256,20),(1,511,52),(3,512,52)):
        p = player_case(cpu,floor,(x,y,d),[0]).actors[0]
        assert p.x == x+DIR[d][0]
    # Coordinate-limit guard inputs are artificial: outermost tiles are walls.
    for d,x,y in ((3,0,20),(0,20,0),(1,728,20),(2,20,216)):
        p = player_case(cpu,floor,(x,y,d),[0]).actors[0]
        assert (p.x,p.y) == (x,y)
    for d in range(4):
        for pad in range(256):
            player_case(cpu,floor,(84,20,d),[pad])

    # Closed south at x36, next open south at x84. Release still carries it.
    a = (36,20,1)
    res = player_case(cpu,floor,a,[32]+[0]*48)
    assert (res.actors[0].x,res.actors[0].y,res.queued) == (84,21,4)
    res = player_case(cpu,floor,a,[32,0,128]+[0]*46)
    assert (res.actors[0].x,res.actors[0].y,res.queued) == (85,20,4)
    assert player_case(cpu,floor,(37,20,1),[64]).actors[0].x == 36
    # Right along row 1 ends at x712. Cancel while stalled, then reverse.
    res = player_case(cpu,floor,(712,20,1),[32,0,128,0,64])
    assert (res.actors[0].x,res.queued,res.moving) == (711,4,1)
    assert player_case(cpu,floor,a,[0,9],moving=0).actors[0].x == 36

    for x in range(729):
        g = Game()
        g.actors[0].x = x
        cpu.fixture(g)
        g.project()
        cpu.run('project')
        cpu.check(g,('camera',x))

    # Inject NPC states, including impossible isolated-center and targeting
    # conditions. These are branch tests, not natural play or level guarantees.
    dead = (700,84,1,0,9)
    for tx,ty in sorted(floor):
        for heading in range(4):
            npc_case(cpu,floor,[(100,100,1),(tx*16+4,ty*16+4,heading),
                                (668,180,1,1,1),dead,dead])
    res = npc_case(cpu,floor,[(20,20,1),(84,20,0),(68,20,1,1,1),(100,20,3,1,1),dead])
    assert res.actors[1] == Actor(83,20,3,1,15)  # lower enemy ID wins exact tie
    res = npc_case(cpu,floor,[(20,20,1),(84,20,1),dead,dead,dead])
    assert res.actors[1] == Actor(84,20,1)
    res = npc_case(cpu,floor,[(20,20,1),(0,0,1),(68,20,1,1,1),dead,dead])
    assert res.actors[1] == Actor(0,0,1)
    # Ally sees enemies before they advance: moving enemy 2 one pixel away
    # breaks the L/R tie. Conversely enemies see the player's NEW position;
    # at midpoint x92, an east step is equally far; x93 makes east preferable.
    g = Game(actors=[Actor(92,20,1),Actor(84,20,0),Actor(68,20,3,1,1),
                     Actor(100,20,3,1,1),Actor(*dead)],moving=1)
    cpu.fixture(g)
    cpu.input_tick(g,floor,128)
    assert (g.actors[0].x,g.actors[1].x) == (93,83)
    # Here UP is open and wins the old x=92 tie. Player stepping to 93
    # makes RIGHT strictly closer for the enemy choosing this tick.
    g = Game(actors=[Actor(92,84,1),Actor(*dead),Actor(*dead),Actor(*dead),
                     Actor(84,84,1)],moving=1)
    cpu.fixture(g)
    cpu.input_tick(g,floor,128)
    assert (g.actors[0].x,g.actors[4].x,g.actors[4].d) == (93,85,1)
    # Natural dead-end cell (1,12): only reverse is available.
    res = npc_case(cpu,floor,[(20,20,1),dead,(20,196,2),dead,dead])
    assert res.actors[2] == Actor(20,195,0,1,15)
    print('movement-only: 427 + 233 input updates; 6240 legal corner/heading cases; '
          '1024 pad/heading choices; 729 camera positions; 1248 NPC choices')


def main():
    cli, image, ref = map(lambda p:Path(p).resolve(),sys.argv[1:])
    floor = oracle(ref.read_bytes())
    terrain = (SAMPLE/'terrain.ugk').read_bytes()
    motion = (SAMPLE/'movement.ugk').read_bytes()
    driver = (SAMPLE/'movement-probe.ugk').read_bytes()
    flat = terrain + b'\n' + motion.partition(b'\n')[2] + b'\n' + driver.partition(b'\n')[2]
    with TemporaryDirectory() as d:
        tmp = Path(d)
        prg = build(cli,SAMPLE/'movement-probe.ugk',tmp/'base.prg')
        m = compile_image(image.read_bytes(),flat,1,Work)
        assert bytes(m[0x8000:]) == prg
        end = int.from_bytes(m[0x3f06:0x3f08],'little')
        cpu = Product(prg)
        probes(cpu,floor)
        print(f'compiler {image.stat().st_size} B, shared work writes {len(m.writes)} distinct B; '
              f'target end ${end:04x}, {end-0x8200} B, observed minimum SP ${cpu.low:02x}')
        print('JSR to matching return (cycles):', {k:(min(v),max(v)) for k,v in cpu.times.items()})
        # Distinct base-vs-mutant observations, not mere compile failures.
        (tmp/'terrain.ugk').write_bytes(terrain)
        (tmp/'movement-probe.ugk').write_bytes(driver)
        def variant(old,new):
            assert motion.count(old)==1
            (tmp/'movement.ugk').write_bytes(motion.replace(old,new))
            return Product(build(cli,tmp/'movement-probe.ugk',tmp/'wrong.prg'))
        tests = [
            (b'using X { call neighbor; }\n}',b'X = 1;\n}',
             (36,20,1),32,(37,20),(36,21)),
            (b'next_x = next_x + 1;',b'next_x = next_x + 1; next_x = next_x & 255;',
             (255,20,1),0,(256,20),(255,20))]
        for old,new,a,pad,expected,wrong in tests:
            fault = variant(old,new)
            for obj,xy in ((cpu,expected),(fault,wrong)):
                g = Game(pad=pad,moving=1)
                g.actors[0] = Actor(*a)
                obj.fixture(g)
                obj.run('player')
                x = obj.mem[0x306]+256*obj.mem[0x30b]
                assert (x,obj.mem[0x310]) == xy
        fault = variant(b'if distance < best',b'if distance <= best')
        for obj,x in ((cpu,83),(fault,85)):
            g = Game(actors=[Actor(*a) for a in ((20,20,1),(84,20,0),(68,20,1,1,1),
                                                 (100,20,3,1,1),(700,84,1,0,9))])
            obj.fixture(g)
            obj.run('npcs')
            assert obj.mem[0x307] == x
        print('3 actual-source mutants: closed turn, X wrap and nearest tie distinguished')


if __name__ == '__main__':
    main()
