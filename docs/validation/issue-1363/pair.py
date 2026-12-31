"""Join real ROM observations by play and consumed update, not by emulator frame number.

Usage: pair.py VTLXX-WIN VTLXX-LOSS UGK-WIN UGK-LOSS OUTPUT_DIR MODEL-CHECKOUT
Each argument is a directory; regenerate observations with old-observe.py / new-natural.py.
"""
from pathlib import Path
import csv
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ow,ol,nw,nl,out,modelroot=map(lambda p:Path(p).resolve(),sys.argv[1:])
assert subprocess.check_output(['git','-C',modelroot,'rev-parse','HEAD'],text=True).strip()=='ee778d7cccb27154140a8dc79bae83db88ec8b9a'
sys.path[:0]=[str(ROOT/'crates/ugk/tests'),str(modelroot/'experiments/maze-scroll-1156/game')]
from probe_ug05_game import Play
import model

world=[r[:16]+r[17:32]+r[33:] for r in model.WORLD]
floor={(x,y) for y,r in enumerate(world) for x,v in enumerate(r) if v=='1'}
model.tile=lambda x,y:0<=x<736 and 0<=y<224 and (x//16,y//16) in floor
FIELDS = ('route','episode','tick','seed','pad','prev','camera','window','vt_frames','ug_frames',
          'vt_wall','ug_wall','vt_world','ug_world','vt_lastppu_margin','ug_lastppu_margin',
          'vt_world_irq','ug_world_irq','vt_project','ug_project','vt_net','ug_fg',
          'vt_commit_margin','ug_nmi_lastppu','ug_nmi_rti','vt_lastppu_scanline','vt_lastppu_dot',
          'ug_lastppu_scanline','ug_lastppu_dot')
def load(path):
    with path.open() as f:
        return list(csv.DictReader(f))
def same_state(s,g):
    assert [(a.x,a.y,a.d,a.live,a.rem) for a in g.actors]==[
        (s[1+i],s[48+i],s[8+i]&255,s[8+i]>>8,s[15+i]) for i in range(5)]
    assert [(a.x,a.y,a.d,a.live) for a in g.shots]==[
        (s[32+i],s[56+i],s[40+i]&255,s[40+i]>>8) for i in range(8)]
    assert [g.pad,g.oldpad,g.queued,g.moving,g.prev,g.score,g.phase,g.events,g.camera]==[
        s[21],s[22],s[25]&255,s[25]>>8,s[26],s[20],s[23],s[24],max(0,min(480,s[1]-124))]
out.mkdir(parents=True,exist_ok=True)
rows=[]; blank=[]
for route,vdir,udir in [('win',ow,nw),('loss',ol,nl)]:
    v=load(vdir/'paired.csv');u=load(udir/'observations.csv')
    assert len(v)==len(u)==(433 if route=='win' else 239)
    for a,b in zip(v,u):
        gi=lambda key:int(a[key])
        si=lambda key:int(b[key])
        tick=gi('tick')
        assert gi('game')==({2:1,5:2}[si('scene')]) and a['mode']==route
        assert tick==si('tick') and gi('pad')==si('pad') and gi('prev')==si('prev')
        assert gi('camera')==si('camera') and gi('window')==si('window')
        replay=gi('game')==2
        seed=137 if replay else 24 if route=='win' else 136
        if tick==1:
            s=model.spawn(seed);s[4],s[5]=356,660
            g=Play(pad=seed,oldpad=seed)
            same_state(s,g)
        assert gi('prev')==g.oldpad
        g.pad=gi('pad');model.tick(s,g.pad);g.tick(floor);same_state(s,g)
        assert g.camera==gi('camera') and max(0,min(14,g.camera//16-7))==gi('window')
        assert gi('game_nmi_cycles')==si('nmi_during_game')==0
        rows.append([route,'replay' if replay else 'natural',tick,seed,g.pad,gi('prev'),g.camera,
                     gi('window'),gi('interval'),si('frame_delta'),gi('wall_cycles'),si('wall_last_ppu'),
                     gi('game_cycles'),si('world'),gi('vblank_remaining'),si('vblank'),
                     gi('game_nmi_cycles'),si('nmi_during_game'),gi('project_cycles'),si('camera_part'),
                     gi('old_net'),si('fg'),gi('old_commit_margin'),si('nmi_last_ppu'),si('nmi_rti'),
                     gi('last_ppu_scanline'),gi('last_ppu_dot'),si('ppu_line'),si('ppu_dot')])
    base=load(vdir/'blank.csv')
    marks={int(i):int(c) for i,c in re.findall(r'^BLANK (\d+),(\d+)$',(udir/'observed.log').read_text(),re.M)}
    assert len(base)==5 and set(marks)=={2,3,4,5}
    for k,name in enumerate(['play','result','title-return','replay'],2):
        blank.append([route,name,base[k-1]['blank_cycles'],marks[k]])
for name,fields,d in [('paired.csv',FIELDS,rows),('blank.csv',('route','scene','vt_ppumask_off_on','ug_ppumask_off_on'),blank)]:
    with (out/name).open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(fields);w.writerows(d)
print(f'{len(rows)} matched game updates; {len(blank)} paired scene changes')
