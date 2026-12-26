"""Compose G3 from the immutable G2 render/game input and the fixed sample.

Only the probe/fixture driver has address metadata. The normal driver has
neither test markers nor artificial delays. Source edits are unique and fail
closed on any change to the underlying normal G2 program.
"""
import argparse
import hashlib
import importlib.util
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("g2_source", HERE.parent / "render/source.py")
g2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g2)
NAMES = g2.NAMES + "effect hudprep player actors sight shots contacts".split()
FIXED = ROOT / "crates/vtlxx/examples/nes/maze/maze.vtl"
DRIVER = "enable=() scene=()\n^=1\ntick=() WL=@L(.PHASE) %=WL==0 [ #=1 ] idle=()\n"

def unique(text, old, new):
    if text.count(old) != 1:
        raise ValueError("source mismatch: " + old[:100])
    return text.replace(old, new)

def compose(mode="play"):
    text = g2.compose("play")
    assert hashlib.sha256(text.encode()).hexdigest() == "4d9c57a2e0768372e00c272890e6af52ea595292c287a93af55b40066100d1fa"
    assert text.endswith(DRIVER)
    text = text[:-len(DRIVER)]
    fixed = FIXED.read_text()
    assert hashlib.sha256(fixed.encode()).hexdigest() == "1d2d2fa5258d6370ba3642a7203af6265710857928862eaf1856687c82edb9da"
    def between(a,b):
        return fixed[fixed.index(a):fixed.index(b,fixed.index(a))]
    apu = between("&=apuinit,8", "; All scenes")
    effect = between("&=trigger,8", "; No scene buffer.")
    # Only the score conversion is reusable: G3 uses sprites, not the old BG
    # staging buffer. Calculate each digit once into A..E, N and F.
    digits = between("&=hudprep [", " PL=@L(.PHASE)")
    heads = "ABCDE" + "NF"
    slots = []
    for i,(value,x) in enumerate(zip(heads,[16,24,32,40,48,80,104])):
        b=0x200+4*(i+13)
        slots.append(f" :=${b:04X},231 :=${b+1:04X},{value}L :=${b+2:04X},0 :=${b+3:04X},{x}")
    hud = "&=hudwrite,8 [\n"+"\n".join(slots)+"\n]\n"+digits+""" PL=@L(.PHASE)
 %=PL==2 [ FL=34 ] [ %=PL==1 [ FL=32 ] [ FL=29 ] ]
 hudwrite=()
]
"""
    text=unique(text,"&=notify,8 [ :=$0610,1 ]",apu+effect+hud)
    text=unique(text," oamprep=()\n]"," oamprep=() hudprep=()\n]")
    text=unique(text,"resident=() oamprep=() first=()","resident=() oamprep=() hudprep=() :=$4015,3 :=$4003,0 first=()")
    text=unique(text,"game=P stage=()","game=P effect=() stage=()")
    if mode=="play":
        return text+"apuinit=() "+DRIVER
    old=g2.compose("fixture")
    fixture=old[old.index("; Finite runner only:"):]
    fixture=unique(fixture," ".join(f"{k}=()" for k in g2.NAMES)," ".join(f"{k}=()" for k in NAMES))
    setup = "apuinit=() enable=() scene=()\n"
    extra=fixture[:fixture.index("enable=() scene=()\n")]
    if mode=="fixture":
        return text+unique(fixture,"enable=() scene=()\n",setup)
    if mode=="metadata":
        return text+extra+"apuinit=() "+DRIVER
    if mode=="peak":
        shots="\n".join(f"@={32+i},{x} @={40+i},257 @={56+i},180" for i,x in enumerate((24,48,72,96,320,352,384,416)))
        # First camera transition from spawn to cam127 is legal for these
        # prepared world coordinates: both snapshots use the same resident L0.
        return text+extra+setup+"""@=1,251 @=48,180 @=8,257 @=25,260 @=26,1 @=21,128 @=22,128
"""+shots+"\nZ=0 probe=() tick=() idle=()\n"
    if mode=="collision":
        # Distinct digits disambiguate every score slot; the next real game
        # update produces death, ally death, a hit and a shot together.
        # Give the real final update a finite forced delay between staging and
        # fresh. The event has already been dispatched; it must not repeat.
        a=extra.index("&=delay [");b=extra.index("\n",a)+1
        delay=extra[a:b];extra=unique(extra,delay,"")
        text=unique(text,"&=tick [",delay+"&=tick [")
        text=unique(text,"game=P effect=() stage=() publish=()","game=P effect=() stage=() delay=() publish=()")
        return text+extra+setup+"""@=20,12345 @=22,128
@=2,20 @=49,196 @=9,259 @=16,8
@=3,20 @=50,196 @=10,257 @=17,8
@=4,20 @=51,196 @=11,257 @=18,8
Z=0 probe=() tick=() idle=()
"""
    if mode=="height":
        return text+extra+setup+"@=32,100 @=40,257 @=56,223 Z=0 probe=() idle=()\n"
    raise ValueError(mode)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",nargs="?",default="play",choices=["play","metadata","fixture","peak","height","collision"])
    print(compose(p.parse_args().mode),end="")
