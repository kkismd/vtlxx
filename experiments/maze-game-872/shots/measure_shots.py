"""Reuse #944's same compiled caller/empty-caller, skip/run and exact-state check."""
import csv
import hashlib
from pathlib import Path
import sys
from verify import verify,physical
from build_source import HERE,source,setup
from fixtures import scenario
from owner_runner import build,sample
from measure import word

def measure(out):
    verify(out/'check')
    image,symbols=build(out,7)
    a=symbols['cc_arena']
    procs=('tile','hit','impact','fire','advance','shots')
    with (out/'cost.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(('case','fire0','fire1','skip','run','empty_skip','empty_run','net',
                    'arena',*procs,'setup','caller','driver',*(p+'_B' for p in procs),
                    'setup_B','caller_B','arena_B','arena_sha256'))
        for name in ('idle','pass-one','sustain','wall-no-fire','wall-first','wall-second','hit-first','hit-second',
                     'spawn','spawn-hit','same-enemy','two-kills'):
            states,requests=scenario(name)
            x,y=requests[0]
            # Setup chunk executes outside measured caller in both modes.
            src=source().replace('&=shots [',setup(states[0])+'  &=shots [')
            def capture(mode,state=None):
                return sample(image,symbols,src,mode,state,nchunks=7)
            empty_skip,empty_run=[capture(n)[-1] for n in (0,1)]
            src+=f'shots={x},{y}\n'
            (out/(name+'.vtl')).write_text(src)
            expected=b''.join(n.to_bytes(2,'little') for n in physical(states[1],guard=0))
            checked=capture(2,expected)
            skip,actual=capture(0),capture(1)
            assert checked[:-1]==skip[:-1]==actual[:-1]
            code,chunks,driver,cycles=actual
            caller=chunks[-1]; call=code[caller:driver]
            for offset,value in ((0,x),(7,y)):
                assert call[offset:offset+5]==bytes([0xa9,value,0xa2,0,0x20])
                assert word(call,offset+5)==symbols['rt_push']
            assert len(call)==18 and call[14]==0x20 and call[17]==0x60
            shots=word(call,15)-a
            assert code[0]==code[227]==0x4c and code[486]==0x60
            assert (word(code,1),word(code,228))==(a+227,a+486)
            starts=[487,*(n+1 for n in chunks[1:-2]),shots]
            sizes=[e-s for e,s in zip(chunks[1:],starts)]
            assert len(sizes)==len(procs) and all(code[n-1]==0x60 for n in [*chunks[1:],shots,driver])
            (out/(name+'.arena')).write_bytes(code)
            net=cycles-skip[-1]-(empty_run-empty_skip)
            w.writerow((name,x,y,skip[-1],cycles,empty_skip,empty_run,net,
                        *(f'{a+n:04x}' for n in [0,*starts,chunks[-2],caller,driver]),
                        *sizes,shots-chunks[-2],len(call),len(code),hashlib.sha256(code).hexdigest()))
            print(name,net,sizes)
if __name__=='__main__': measure(Path(sys.argv[1]).resolve())
