"""#943 only: measure the uninstrumented generated step caller after verification."""
import csv
from pathlib import Path
import re
import subprocess
import sys

from verify import HERE, MODES, check, source
from measure import COMPILER, SOURCES, run, word

# All three center-step measurements use four inspected neighbors. The degree-3
# fixture exercises two best updates (fallback right, reducing left) and an
# in-bounds wall; no four-way fork exists on this fixed map.
CASES = (
    ("center", (20,20,1,0,36,36,0), (21,20,1,15,1), 2),
    ("fork", (84,20,2,0,60,20,0), (83,20,3,15,1), 3),
    ("dead", (52,52,1,0,36,36,0), (51,52,3,15,1), 1),
    ("inside", (25,20,1,11,36,36,0), (26,20,1,10,1), 0),
    ("reverse", (25,20,1,11,36,36,1), (24,20,3,4,1), 0),
)


def build(out):
    objs = []
    for i, src in enumerate([HERE/"driver.s", *(COMPILER/s for s in SOURCES)]):
        obj = out / f"{i}.o"
        subprocess.run(["ca65","-g","-t","sim6502",str(src),"-o",str(obj)],check=True)
        objs.append(str(obj))
    image = out/"measure.prg"; lbl = out/"measure.lbl"
    subprocess.run(["ld65","-t","sim6502","-Ln",str(lbl),"-m",str(out/"measure.map"),
                    "-o",str(image),*objs,"sim6502.lib"],check=True)
    arena = next(int(s.split()[1],16) for s in lbl.read_text().splitlines()
                 if s.endswith(" .cc_arena"))
    return image, arena


def decode(raw, count, arena, expected=None):
    driver = word(raw,0)-arena
    assert 0<driver<24576
    end = 2+driver+19
    code = raw[2:end]; tail = raw[end:]
    if expected is not None:
        assert tail[:5]==bytes(expected)
        tail = tail[5:]
    if count is None:
        count = re.fullmatch(rb"(\d+) cycles\s*",tail)
    else:
        assert not tail
    assert count
    # Driver JSR operands identify inter-definition chunks and final caller.
    assert code[driver::3]==b"\x20"*6+b"\x60"
    chunks = [word(code,i+1)-arena for i in range(driver,driver+18,3)]
    assert chunks[0]==0 and chunks==sorted(chunks)
    assert all(code[i]==0x60 for i in chunks[1:-1])  # intervening empty chunks
    caller = chunks[-1]
    assert code[0]==code[227]==0x4c
    assert (word(code,1),word(code,228))==(arena+227,arena+486)
    assert code[486]==0x60
    starts = [487,*(s+1 for s in chunks[1:-1])]
    ends = chunks[1:]
    assert all(code[e-1]==0x60 for e in [*ends,driver])
    sizes = [e-s for s,e in zip(starts,ends)]
    # Caller is straight-line: seven literals, JSR step, five result stores.
    i=caller; callees=[]
    while i<driver-1:
        if code[i]==0x20:
            addr=word(code,i+1)
            if arena<=addr<arena+driver: callees.append(addr-arena)
            i+=3
        else:
            assert code[i] in (0xa9,0xa2); i+=2
    assert i==driver-1 and callees==([] if i==caller else [starts[-1]])
    return code, starts, sizes, caller, driver, int(count.group(1))


def cost(out):
    check(out/"check")
    image,arena = build(out)
    with (out/"cost.csv").open("w",newline="") as f:
        w = csv.writer(f,lineterminator="\n")
        w.writerow(("mode path legal choose_calls tile_calls move_calls skip run empty_skip "
                    "empty_run net arena tile move option choose step caller driver "
                    "tile_B move_B option_B choose_B step_B caller_B").split())
        for mode in MODES:
            fixed = source(mode)
            def sample(s,dispatch,expected=None):
                return decode(*run(image,s,dispatch),arena,expected)
            es,er = [sample(fixed,n)[-1] for n in (0,1)]
            for path,args,expected,degree in CASES:
                s = fixed+"step="+','.join(map(str,args))+" G=~ H=~ C=~ B=~ A=~\n"
                (out/f"{mode}-{path}.vtl").write_text(s)
                verified = sample(s,2,expected)
                skip,actual = sample(s,0),sample(s,1)
                assert verified[:-1]==skip[:-1]==actual[:-1]
                code,starts,sizes,caller,driver,cycles = actual
                (out/f"{mode}-{path}.arena").write_bytes(code)
                net = cycles-skip[-1]-(er-es)
                chooses = int(args[3]==0); moves = int(mode=="control")
                w.writerow([mode,path,degree if chooses else "-",chooses,4*chooses+2*moves,moves,
                            skip[-1],cycles,es,er,net,
                            *(f"{arena+i:04x}" for i in [0,*starts,caller,driver]),*sizes,driver-caller])
                print(mode,path,net,sizes)


if __name__=="__main__":
    cost(Path(sys.argv[1]).resolve())
