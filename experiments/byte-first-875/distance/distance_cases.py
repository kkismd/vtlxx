"""Issue #1000: independent geometry/data expectations; no B-vs-C output oracle."""
from measure_state import output, execute


def stage_checks(out, body, image, depth, candidate):
    suffix = (f':({depth})', '~', f':({depth})')
    def batch(label, rows, source=body):
        # A small input per group stays within the real compiler's input and arena limits.
        for off in range(0, len(rows), 5):
            src, wants = source, []
            for action, expr, values in rows[off:off+5]:
                src += '~=$1234\n' + action + '\n' + output(*expr, *suffix)
                wants.append(','.join(str(v if v < 32768 else v-65536)
                                      for v in (*values, 2, 4660, 1)))
            execute(out, f'dist-{label}-{off//5:02}', src, wants, image)

    def enemies(slots):
        # Set all three (POS XY, DIR/live) storage pairs on every scenario.
        return ' '.join(f'@L={1+k},{x} @H={1+k},{y} @L={8+k},1 @H={8+k},{live}'
                        for k,(x,y,live) in enumerate(slots, 2))

    # The full sum, not a truncated per-candidate byte, orders the winners.
    rows=[]
    far=(255,223,1); off=(0,0,0)
    for x,y,slots in [(0,0,[(255,1,1),(254,0,1),far]),
                      (0,0,[far,(100,200,1),(200,70,1)]),
                      (0,0,[far,off,off]), (255,223,[(0,0,1),off,off]),
                      (120,40,[(116,42,1),(122,36,1),off]),
                      (120,40,[(120,40,0),(122,36,1),(116,42,1)]),
                      (255,0,[(0,223,1),(1,0,1),(254,222,1)]),
                      (1,1,[off,off,off])]:
        options = [(abs(x-p)+abs(y-q), k, p,q) for k,(p,q,live) in enumerate(slots,2) if live]
        base = enemies(slots)+f'\n A={x} B={y} C=3 H=9 K=1 R=$B5AA S=$DD22 I=$5600 J=$7800 P=$F700 Q=$A500'
        if candidate: base+=' AH=$95 BH=$88'  # Valid only for the low-coordinate contract.
        expr=['E','U','AL','BL','C','H','K']
        if options:
            dist,k,p,q=min(options)
            expr += ['IL','JL']; expected=[k,dist,x,y,3,9,1,p,q]
        else:
            expected=[7,512,x,y,3,9,1]  # No observation of undefined goal on none.
        rows.append((base+' nearest=()',expr,expected))
    batch('nearest',rows)

    # hit: points in half-open rectangles; overlap: two equal 8x8 rectangles.
    pairs=[(40+dx,40+dy,40,40) for dx,dy in
           [(0,0),(7,0),(8,0),(-7,0),(-8,0),(0,7),(0,8),(0,-7),(0,-8),
            (7,7),(-7,-7),(-8,7),(7,8)]]
    pairs += [(0,0,255,223),(255,223,0,0),(255,223,248,216),(248,216,255,223)]
    hits=[]; overlaps=[]
    for x,y,p,q in pairs:
        inside=p<=x<p+8 and q<=y<q+8
        hits.append((enemies([(p,q,1),off,off])+f'\n R=$E6A9 F=31 N=2 K=5 D=3 X={x} Y={y} hit={x},{y} Z=~',
                     ['Z','F','N','K','D','X','Y'],[2 if inside else 7,31,2,5,3,x,y]))
        prep=f'P={p} Q={q} AH=$93 BH=$E5 R=$D620 K=2 F=1 G=1'
        if candidate: prep+=' PH=$A3 QH=$B4'
        result=int(x<p+8 and p<x+8 and y<q+8 and q<y+8)
        overlaps.append((f'@L=1,{x} @H=1,{y} '+prep+' overlap=0 Z=~',
                         ['Z','PL','QL','K','F','G'],[result,p,q,2,1,1]))
    for slots,winner in [([(21,22,1),(20,20,1),(23,21,1)],2),
                         ([(21,22,0),(20,20,1),(23,21,1)],3),
                         ([off,off,off],7)]:
        hits.append((enemies(slots)+' hit=25,25 Z=~',['Z'],[winner]))
    batch('hit', hits); batch('overlap',overlaps)

    if candidate:
        # Count only in a separate sim65 probe to distinguish evaluation order.
        # A/B game bodies and NES ROMs never contain these test writes.
        tag='%=BL>=QL [ RL=BL-QL ] [ RL=QL-BL ]'
        assert body.count(tag)==1
        src=body.replace(tag,'@=90,@(90)+1 '+tag)
        batch('x-first',[
            ('@L=1,20 @H=1,20 @=90,0 P=28 Q=20 overlap=0 Z=~',['Z','@(90)'],[0,0]),
            ('@L=1,20 @H=1,20 @=90,0 P=27 Q=28 overlap=0 Z=~',['Z','@(90)'],[0,1])],src)
        tag='%=AL>=PL [ RL=AL-PL %=RL<8 [ %=BL>=QL ['
        assert body.count(tag)==1
        src=body.replace(tag,'@=90,@(90)+1 '+tag)
        batch('hit-order',[(enemies([(20,20,1)]*3)+' @=90,0 hit=21,22 Z=~',
                            ['Z','@(90)'],[2,1])],src)
        # Count the Y comparisons separately: a left-of-corner or +8 X miss
        # skips Y entirely, even though the live enemy's corner was loaded.
        tag='%=BL>=QL [ RL=BL-QL %=RL<8 ['
        assert body.count(tag)==1
        src=body.replace(tag,'@=91,@(91)+1 '+tag)
        rows=[]
        for x,y,winner,visits in [(19,20,7,0),(28,20,7,0),(27,19,7,1),(27,28,7,1),(27,27,2,1)]:
            rows.append((enemies([(20,20,1),off,off])+f' @=91,0 hit={x},{y} Z=~',
                         ['Z','@(91)'],[winner,visits]))
        batch('hit-x-first',rows,src)
