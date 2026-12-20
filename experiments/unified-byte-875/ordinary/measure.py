"""Rerun the pinned #883 formal fixture; sample the same image on separate runs."""
import csv,io,os,re,struct,subprocess,sys,tarfile
from pathlib import Path
from native import labels

HERE=Path(__file__).resolve().parent

def tracer(out):
    root=Path(os.environ['CC65_HOME'])
    sha=subprocess.check_output(['git','rev-parse','V2.19^{commit}'],cwd=root,text=True).strip()
    assert sha=='555282497c3ecf8b313d87d5973093af19c35bd5'
    copy=out/'observer'; copy.mkdir()
    data=subprocess.check_output(['git','archive',sha,'src'],cwd=root)
    with tarfile.open(fileobj=io.BytesIO(data)) as t: t.extractall(copy,filter='data')
    p=copy/'src/sim65/6502.c'
    src=p.read_text(); anchor='    /* If we have an NMI request, handle it */'
    assert src.count(anchor)==1
    p.write_text('#include <stdio.h>\n#include <stdlib.h>\n'+src.replace(anchor,(HERE/'trace.c').read_text()+'\n'+anchor))
    subprocess.run(['make','-s','-C',copy/'src','-j4','sim65'],check=True,stdout=subprocess.DEVNULL)
    return copy/'bin/sim65'

def measure(tree,out,trace,version):
    doc=tree/'docs/experiments/issue-883'
    t=out/'cycles'
    log=subprocess.check_output([sys.executable,doc/'measure.py',t],cwd=tree,text=True)
    (out/'measure.log').write_text(log)
    cal=re.search(r'empty skip=(\d+) run=(\d+) calibration=(\d+)',log)
    image=t/'measure.prg'; copy=t/'labels.prg'
    objects=sorted(t.glob('*.o'),key=lambda p:int(p.stem))
    subprocess.run(['ld65','-t','sim6502','-Ln',t/'labels','-o',copy,*objects,'sim6502.lib'],check=True)
    assert copy.read_bytes()==image.read_bytes() and cal
    m=labels(t/'labels'); rows=[]; body=t/'results.csv'
    for idx,r in enumerate(csv.DictReader(body.open())):
        # Old 16-bit rewrites were also executed by the original script.
        if r['form']!='new': continue
        case=idx//2
        chunk=bytes.fromhex(r['chunk_hex']); src=r['source'].encode()
        frame=struct.pack('<H',len(src))+src+bytes([case,1])
        def sample(a,b):
            env=dict(os.environ,VTL963_WINDOW=f'{a:x},{b:x},{m["rt_depth"]:x}')
            obs=subprocess.run([trace,'-c','-x','200000000',image],input=frame,capture_output=True,env=env,check=True)
            assert obs.stdout==(t/f'{case}-new-run.stdout').read_bytes()
            hit=re.fullmatch(rb'WINDOW (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)\n',obs.stderr)
            assert hit,obs.stderr
            return list(map(int,hit.groups()))
        cc,cs,cmin,*_=sample(m['_main'],m['_main']+3) # exact JSR fe_compile_only window
        rc,sp,smin,d,peak,end=sample(m['cc_arena'],m['cc_arena']+len(chunk)-1)
        assert rc==int(r['body_cycles']) and d==end==1
        rows.append([version,r['source'],len(chunk)-1,rc,cc,cs,cmin,sp,smin,d,peak,end,
                     r['skip_total'],r['run_total'],cal[1],cal[2],cal[3],r['chunk_hex']])
    assert len(rows)==7
    return rows
