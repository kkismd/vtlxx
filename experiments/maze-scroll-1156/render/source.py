"""Compose G2 from the unedited G1b interface, fixed controller and local renderer.

No emulator features or markers in the reusable fragment or normal play driver.
The small directory of JSRs in finite fixtures is unreachable (for measurement).
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SAMPLE = ROOT / "crates/vtlxx/examples/nes/maze"
NAMES = """notify enable scene blank restart clearnts resident sample game camera
prepare stage oamprep fresh dma stripes transfer scroll commit first maskon
publish tick probe delay idle""".split()

def fixed(name, ops):
    return "&=" + name + ",8 [\n " + "\n ".join(ops) + "\n]\n"

def helpers():
    # These fixed VBlank transfers are intentionally not interpreter loops.
    out = []
    for lowbit, start in enumerate((0x660, 0x680)):
        out.extend((":=$2006,:($06D0)", ":=$2006,:($06D1)" + ("+1" if lowbit else "")))
        out.extend(f":=$2007,:(${start+i:04X})" for i in range(30))
    sample = (SAMPLE / "maze.vtl").read_text()
    pad = sample[sample.index("&=sample,8"):sample.index("; Called once per game update")]
    return pad + fixed("zeroline", [":=$2007,0"] * 32) + fixed("transfer", out)

def fixture_setup():
    text = []
    for j, x in enumerate((124, 128, 255, 256, 383)):
        # Keep sprites away from the edge color checkpoints at y=16,80,176.
        text.append(f"@={1+j},{x} @={48+j},{118+j*8} @={8+j},{256+j%4}")
    for j,x in enumerate((129,132,135,138,141,144,147,150)):
        text.append(f"@={32+j},{x} @={56+j},{184+3*j} @={40+j},{256+j%4}")
    return "\n".join(text)+"\n"

def fragment():
    """Only G2 procedures and declarations, after G1b; no metadata/test/driver."""
    return helpers() + (HERE/"render.vtl").read_text()

def compose(mode="play"):
    g = subprocess.check_output([sys.executable,HERE.parent/"game/verify.py","--source"],
                                env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1")).decode()
    text = ";@target nes-nrom\n;@mirroring vertical\n;@chr maze.chr\n;@nmi notify\n" + g + fragment()
    if mode=="play":
        return text + "enable=() scene=()\n^=1\ntick=() WL=@L(.PHASE) %=WL==0 [ #=1 ] idle=()\n"
    if mode not in ("natural","fixture"):raise ValueError(mode)
    text+="""
; Finite runner only: delay occurs once, before fresh, on the outgoing pass.
&=delay [ I=0 *=I<600 [ I=I+1 ] ]
&=probe [
 stage=() K=@(.NEXT_CAMERA)
 %=K==128 [ %=ZL==1 [ delay=() ] ]
 publish=()
]
&=entries [ """+" ".join(f"{k}=()" for k in NAMES)+" ]\n"
    if mode=="natural":
        return text+"""enable=() scene=()
^=1
tick=() WL=@L(.PHASE) %=WL==0 [ #=1 ] idle=()
"""
    return text + "enable=() scene=()\n"+fixture_setup()+"""Z=1 probe=()
^=1
P=@(.PLAYER_X)+1 @=.PLAYER_X,P probe=() P=@(.PLAYER_X) %=P<637 [ #=1 ]
Z=0
^=2
P=@(.PLAYER_X)-1 @=.PLAYER_X,P probe=() P=@(.PLAYER_X) %=P>123 [ #=2 ]
scene=() idle=()
"""

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",nargs="?",choices=("play","natural","fixture","fragment"),default="play")
    mode=ap.parse_args().mode
    print(fragment() if mode=="fragment" else compose(mode),end="")
