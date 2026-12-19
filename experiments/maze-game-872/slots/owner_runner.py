"""#944/#945 initialized sim65 runner. The final chunk is the measured caller."""
from pathlib import Path
import re
import subprocess
from measure import COMPILER,SOURCES,run,word
HERE=Path(__file__).resolve().parent


def build(out,nchunks=9):
    objs = []
    for i,src in enumerate([HERE/'driver.s',*(COMPILER/s for s in SOURCES)]):
        obj = out/f'cost-{i}.o'
        defines = ['-D',f'SETUP_OFFSET={3*(nchunks-2)}'] if i==0 else []
        subprocess.run(['ca65',*defines,'-g','-t','sim6502',str(src),'-o',str(obj)],check=True)
        objs.append(str(obj))
    image,lbl = out/'measure.prg',out/'measure.lbl'
    subprocess.run(['ld65','-t','sim6502','-Ln',str(lbl),'-m',str(out/'measure.map'),
                    '-o',str(image),*objs,'sim6502.lib'],check=True)
    symbols = {s.split()[2][1:]:int(s.split()[1],16) for s in lbl.read_text().splitlines()}
    return image,symbols


def sample(image,symbols,src,dispatch,expected=None,nchunks=9):
    raw,count = run(image,src,dispatch)
    a = symbols['cc_arena']
    driver = word(raw,0)-a
    assert 0<driver<24576
    end = 2+driver+3*nchunks+1
    code = raw[2:end]; tail = raw[end:]
    assert code[driver::3]==b'\x20'*nchunks+b'\x60'
    chunks = [word(code,i+1)-a for i in range(driver,driver+3*nchunks,3)]
    assert chunks[0]==0 and chunks==sorted(chunks) and all(code[i]==0x60 for i in chunks[1:-2])
    if dispatch==2:
        assert expected is not None and tail[:70]==expected
        tail = tail[70:]
    if count is None: count = re.fullmatch(rb'(\d+) cycles\s*',tail)
    else: assert not tail
    assert count
    return code,chunks,driver,int(count.group(1))
