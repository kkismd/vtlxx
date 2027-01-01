"""Independent HUD coverage and transparent marker's sprite-budget negative oracle."""
from display import *
from itertools import product
cli,agent=map(lambda s:Path(s).resolve(),sys.argv[1:3])
d=here/'fixture'
for f in ['terrain.ugk','movement.ugk','game.ugk','renderer.ugk','display.ugk']:
    shutil.copyfile(sources/f,d/f)

# Fixed renderer entry; source fixture only changes legal foreground payloads.
g=Play();initial=row(g);records=[]
blocks=[]
scores=[0,11111,22222,33333,44444,55555,6666,7777,8888,9999,60000,65535,12345,54321,9876]
# Cover all digits possible at each score position, all 4 enemy counts x 3 phase states.
cases=[(s,3,0) for s in scores]+[(54321,n,p) for n,p in product(range(4),range(3))]
for i,(score,count,phase) in enumerate(cases):
    cam=128 if i==len(scores) else 127 if i<len(scores) else 129
    g.camera=cam;g.score=score;g.phase=phase
    for j in range(3):g.actors[j+2].live=int(j<count)
    records.append(row(g))
    blocks.append('  camera_x = %d; points = %d; phase = %d; active[2] = %d; active[3] = %d; active[4] = %d; call submit;'%(cam,score,phase,*[int(j<count) for j in range(3)]))
hud='''#@import "display.ugk"
proc submit(clobber A,X,Y) {
  call stage_scroll;
  call stage_objects;
  call stage_hud;
  ready = 1;
  while ready != 0 { call wait_frame; }
}
proc hud_fixture(clobber A,X,Y) {
  call init_display;
  call wait_frame;
'''+ '\n'.join(blocks)+'''
  do { call wait_frame; } while ready == 0;
}
entry hud_fixture;
'''
(d/'hud.ugk').write_text(hud)
rom=d/'hud.nes'
subprocess.run([cli,'compile',d/'hud.ugk','--format','nes','--mirroring','vertical','--chr-bin',sources/'maze-scroll.chr','-o',rom],check=True)
assert rom.read_bytes()[-8192:]==expected
# In this fixture every record stages HUD; same row/attr/scroll/full-RGB oracle.
prefix='\n'.join(['initial='+lua(initial),'records='+lua(records),'selected={'+','.join(f'[{i}]=true' for i in range(1,len(records)+1))+'}'])
obs=(here/'run_sweep.lua').read_text().replace('eq(frame()-lastF,n==129 and 7 or 1,','eq(frame()-lastF,1,').replace("hook('write',marker,marker,function(_,v)","if marker then hook('write',marker,marker,function(_,v)").replace("end)\nlocal pictured={}","end) end\nlocal pictured={}").replace("eq(swaps,28,'sweep exchanges');eq(held,6,'held NMIs')","eq(swaps,1,'score and stripe exchange');eq(held,0,'no intentional holds')")
assert 'if marker then' in obs
text=run(agent,rom,here/'hud',prefix+'\n'+obs,57);assert 'SWEEP_PASS' in text
for i in range(5):
    digits={r[2][i]-46 for r in records}
    assert digits==set(range(7 if i==0 else 10)),(i,digits)
assert set((r[2][5],r[2][6]) for r in records)==set(product(range(46,50),range(56,59)))

# Artificial opaque test-pattern sprites (blue index1) cover each scanline of
# the 8x8 actor and isolate the otherwise transparent marker's OAM row budget.
src=(here/'sweep.ugk').read_text()
start=src.index('  down = 0;\n  call submit;')
src=src[:start]+src[start:].replace('  down = 0;\n  call submit;\n  while camera_x < 480 { camera_x = camera_x + 1; call submit; }\n  down = 1;\n  while camera_x != 0 { camera_x = camera_x - 1; call submit; }','  down = 1;',1)
src=src.replace('  call submit;\n}', '''  call stage_scroll;
  call stage_objects;
  # Test-only marker-budget control: force the eighth visible actor to tile12,
  # with a nonzero blue pattern on every row. The normal product OAM was
  # tested separately, unmodified, before constructing these controls.
  sprites[33] = 12;
  call stage_hud;
  ready = 1;
  while ready != 0 { call wait_frame; }
}''',1)
(d/'crowd.ugk').write_text(src)
rom=d/'crowd.nes'
subprocess.run([cli,'compile',d/'crowd.ugk','--format','nes','--mirroring','vertical','--chr-bin',sources/'maze-scroll.chr','-o',rom],check=True)
g=Play();initial=row(g);records=[]
for count in [3,4,8]:
    for i,a in enumerate(g.actors):a.x,a.y,a.live=i*16,0,1
    for i,a in enumerate(g.shots):a.x,a.y,a.live=96+i*16,0,int(i<count)
    r=row(g);o=bytearray.fromhex(r[1]);o[33]=12;r[1]=o.hex();records.append(r)
prefix='\n'.join(['initial='+lua(initial),'records='+lua(records),'selected={true,true,true}'])
obs=obs.replace("eq(swaps,1,'score and stripe exchange')","eq(swaps,0,'crowd stationary')")
text=run(agent,rom,here/'crowd',prefix+'\n'+obs,28);assert 'SWEEP_PASS' in text
# Pixel-level counterfactual: ignore the blank marker only in the row budget.
# In all eight rows the forced 8th actor's pattern is visible against the wall
# if it is evaluated. Rows 16..22 are hidden; y23 becomes visible.
for n in range(1,4):
    p=(here/'crowd/snaps'/f'f{n}.rgb').read_bytes()
    for y in range(16,24):
        idx=(y-16)
        # eighth actor is shot 2, x=128, tile12
        t=12*16+idx;bp=expected[t]
        different=0
        for xoff in range(8):
            if not (bp & (128>>xoff)):continue
            x=128+xoff;bg=1*16+idx
            pixel=((expected[bg]>>(7-xoff))&1)+2*((expected[bg+8]>>(7-xoff))&1)
            normal=bytes.fromhex(('000000','002a88','64b0ff','fffeff')[pixel])
            alt=bytes.fromhex('002a88')
            if normal!=alt:
                different+=1
                expect=normal if y<23 else alt
                assert p[(y*256+x)*3:(y*256+x)*3+3]==expect,(n,y,x)
        assert different,(n,y)
print('HUD digit coverage and 4 x 3 enemy/phase states; transparent marker row budget 3 x 8 lines distinguished.')
