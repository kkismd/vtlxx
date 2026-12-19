"""Measure exactly one uninstrumented five-slot update; verify before timing."""
from pathlib import Path
import csv
import hashlib
import sys

from expected import CENTER,FIRST,SECOND
from source import BASE,HERE,initialize,source
from verify import verify
from measure import word
from owner_runner import build,sample

PROCS = ('tile','move','option','choose','step','nearest','actor','update')


def physical(mode,rows):
    values = [0]*35
    for k,(x,y,d,a,r) in enumerate(rows):
        if mode=='cell':
            for idx,val in [(1,x),(8,y),(15,d),(22,a)]:
                values[idx+k] = val
            if r is not None: values[29+k]=r
        else:
            values[1+k]=x+256*y; values[8+k]=d+256*a
            if r is not None: values[15+k]=r
    return b''.join(v.to_bytes(2,'little') for v in values)


def measure(out):
    verify(out/'check')
    image,symbols = build(out)
    a = symbols['cc_arena']
    with (out/'cost.csv').open('w',newline='') as f:
        w = csv.writer(f,lineterminator='\n')
        w.writerow(['mode','path','skip','run','empty_skip','empty_run','net','arena',
                    *PROCS,'setup','caller','driver',*[n+'_B' for n in PROCS],
                    'setup_B','caller_B','arena_B','arena_sha256'])
        for mode in BASE:
            for tag,initial,end in [('center',CENTER,FIRST),('inside',FIRST,SECOND)]:
                source0 = source(mode)
                setup = initialize(mode,initial)
                src = source0.replace('&=update [',setup+'  &=update [')
                empty_skip,empty_run = [sample(image,symbols,src,n)[-1] for n in (0,1)]
                src += 'update=1\n'
                (out/f'{mode}-{tag}.vtl').write_text(src)
                verified = sample(image,symbols,src,2,physical(mode,end))
                skip = sample(image,symbols,src,0)
                actual = sample(image,symbols,src,1)
                assert verified[:-1]==skip[:-1]==actual[:-1]
                code,chunks,driver,cycles = actual
                caller = chunks[-1]
                c = code[caller:driver]
                assert c[:5]==bytes.fromhex('a901a20020') and word(c,5)==symbols['rt_push']
                assert c[7]==0x20 and c[10:]==b'\x60'
                update = word(c,8)-a
                starts = [487,*(v+1 for v in chunks[1:-2]),update]
                assert code[0]==code[227]==0x4c and code[486]==0x60
                assert (word(code,1),word(code,228))==(a+227,a+486)
                ends = chunks[1:]
                assert all(code[e-1]==0x60 for e in [*ends,update,driver])
                sizes = [e-s for s,e in zip(starts,ends)]
                blob = out/f'{mode}-{tag}.arena'
                blob.write_bytes(code)
                net = cycles-skip[-1]-(empty_run-empty_skip)
                w.writerow([mode,tag,skip[-1],cycles,empty_skip,empty_run,net,
                            *(f'{a+i:04x}' for i in [0,*starts,chunks[-2],caller,driver]),
                            *sizes,update-chunks[-2],len(c),len(code),hashlib.sha256(code).hexdigest()])
                print(mode,tag,net,sizes)


if __name__=='__main__':
    measure(Path(sys.argv[1]).resolve())
