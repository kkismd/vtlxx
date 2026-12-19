"""Independent hand-set changes by slot, not a simulation of the owner.
Unmentioned slots and fields must remain unchanged. Fields: X,Y,DIR,LIVE,REM.
"""
BASE = [(32,20,1,1,0),(84,20,3,1,7),(40,20,3,0,11),(80,52,2,0,9),
        (20,52,0,0,3),(77,44,0,0,None),(199,60,2,0,None)]
def shot(x,y,d=1,a=1): return (x,y,d,a,None)
E=(40,20,3,1,11)
E0=(40,20,3,0,11)
# score 37 initially (a second case crosses a byte); each update gives
# (fire0,fire1,changed whole rows,absolute final score).
CASES = {
 'idle': ({},[(0,0,{},37)]),
 'spawn': ({},[(1,0,{5:shot(38,24)},37)]),
 'both-fire': ({},[(1,1,{5:shot(38,24),6:shot(86,24,3)},37)]),
 'full': ({5:shot(60,24)},[(1,0,{5:shot(62,24)},37)]),
 'inactive-shooter': ({0:(32,20,1,0,0)},[(1,0,{},37)]),
 'spawn-wall': ({0:(0,20,1,1,0)},[(1,0,{},37)]),
 'spawn-outside': ({0:(254,20,1,1,0)},[(1,0,{},37)]),
 'spawn-hit': ({2:(36,20,3,1,11)},[(1,0,{2:(36,20,3,0,11),5:shot(36,24,a=0)},137)]),
 'wall-first': ({5:shot(239,24)},[(1,0,{5:shot(239,24,a=0)},37),
                                    (1,0,{5:shot(38,24)},37)]),
 'outside': ({5:shot(255,24)},[(0,0,{5:shot(255,24,a=0)},37)]),
 'wall-no-fire': ({5:shot(239,24)},[(0,0,{5:shot(239,24,a=0)},37)]),
 'negative-x': ({5:shot(0,24,3)},[(0,0,{5:shot(0,24,3,0)},37)]),
 'dual-spawn-hit': ({1:(32,20,3,1,7),2:(36,20,3,1,11)},[
     (1,1,{2:(36,20,3,0,11),5:shot(36,24,a=0),6:shot(34,24,3)},137)]),
 'wall-second': ({5:shot(238,24)},[(0,0,{5:shot(239,24,a=0)},37)]),
 'hit-first': ({2:E,5:shot(39,24)},[(0,0,{2:E0,5:shot(40,24,a=0)},137)]),
 'hit-second': ({2:E,5:shot(38,24)},[(0,0,{2:E0,5:shot(40,24,a=0)},137)]),
 'inclusive': ({2:E,5:shot(39,20)},[(0,0,{2:E0,5:shot(40,20,a=0)},137)]),
 'exclusive-bottom': ({2:E,5:shot(39,28)},[(0,0,{5:shot(41,28)},37)]),
 'exclusive-right': ({2:E,5:shot(47,24)},[(0,0,{5:shot(49,24)},37)]),
 'low-slot': ({2:E,3:(40,20,2,1,9),5:shot(38,24)},[(0,0,{2:E0,5:shot(40,24,a=0)},137)]),
 'same-enemy': ({2:E,5:shot(38,24),6:shot(38,24)},[(0,0,{2:E0,5:shot(40,24,a=0),6:shot(40,24)},137)]),
 'ally-hit': ({2:E,6:shot(38,24)},[(0,0,{2:E0,6:shot(40,24,a=0)},137)]),
 # Fire6 hits immediately, BEFORE old moving bullet5. Slot4 and slot3 differ.
 'phase-order': ({1:(36,20,2,1,7),4:(40,20,0,1,3),5:shot(39,24)},
                 [(0,1,{4:(40,20,0,0,3),5:shot(41,24),6:shot(40,24,2,0)},137)]),
 # Both kills count against current Cell; 237+200=437 (not low byte 181).
 'two-kills': ({2:E,3:(80,20,2,1,9),5:shot(39,24),6:shot(80,19,2)},
               [(0,0,{2:E0,3:(80,20,2,0,9),5:shot(40,24,a=0),6:shot(80,20,2,0)},437)]),
 'vertical': ({5:shot(20,24,0),6:shot(100,24,2)},[(0,0,{5:shot(20,22,0),6:shot(100,26,2)},37)]),
}
OTHERS={2:(20,52,3,1,11),3:(84,52,2,1,9),4:(148,52,0,1,3)}
CASES.update({
 'pass-one': ({**OTHERS,5:shot(40,24)},[(0,0,{5:shot(42,24)},37)]),
 'sustain': ({**OTHERS,5:shot(40,24),6:shot(100,24)},[
     (0,0,{5:shot(42,24),6:shot(102,24)},37),
     (0,0,{5:shot(44,24),6:shot(104,24)},37),
     (0,0,{5:shot(46,24),6:shot(106,24)},37)]),
})
def scenario(name):
    start,changes=CASES[name]
    rows=BASE.copy()
    for k,row in start.items(): rows[k]=row
    score=237 if name=='two-kills' else 37
    states=[(rows,score)]
    for f,g,delta,total in changes:
        rows=rows.copy()
        for k,row in delta.items(): rows[k]=row
        states.append((rows,total))
    return states,[(f,g) for f,g,_,_ in changes]
