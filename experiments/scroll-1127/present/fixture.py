"""Compose finite VTL workloads from integrated E1 and the existing #1119 signal."""
from pathlib import Path
import subprocess as sp

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
E1 = '26c351f3db955f0702e7bd69be158f6da8d74a89'
FIXED = '84df34e070ff637cdf9add34f1a609a62c153d4c'
PALETTE = [15, 1, 17, 33, 15, 6, 22, 38, 15, 9, 25, 41, 15, 12, 28, 44]*2


def pinned(rev, path):
    return sp.check_output(['git','show',f'{rev}:{path}'],cwd=ROOT)


def chr_image():
    """64 distinct geometric two-plane patterns. Tile 65: an outlined arrow."""
    data=bytearray(8192)
    for k in range(64):
        for y in range(8):
            colors=[1+(((k>>(2*(x//3)))&3)+(x+y==7)+(y==0))%3 for x in range(8)]
            if y==0: colors=[1+(k+x)%3 for x in range(8)]
            for plane in range(2):
                data[16*(k+1)+8*plane+y]=sum(((v>>plane)&1)<<(7-x) for x,v in enumerate(colors))
        data[16*(k+1)+7]=0x80|k
    assert len(set(bytes(data[n:n+16]) for n in range(16,65*16,16)))==64
    data[65*16:65*16+8]=bytes.fromhex('10387cff7c381010')
    return data


def route(name):
    if name=='round': return [0,-2]+[2]*384+[2,0]+[-2]*384+[-2,0]
    if name=='detail': return [0]+[2]*63+[2]+[2]*63+[1,1,1,-1]+[2]*127+[1,1]
    raise ValueError(name)


def fixed(name, ops):
    return f'&={name},8 [\n '+'\n '.join(ops)+'\n]\n'


def transfer():
    def addr(a): return [f':=$2006,:($06{a:02X})', f':=$2006,:($06{a+1:02X})']
    def stripe(a): return [f':=$2007,:(${a+i:04X})' for i in range(30)]
    left=addr(0xD0)+stripe(0x660)
    right=addr(0xD2)+stripe(0x680)
    attrs=[v for i in range(8) for v in (':=$2006,:($06D4)', f':=$2006,:(${0x6c0+i:04X})', f':=$2007,:(${0x6b0+i:04X})')]
    wait=[':=$0610,0','*=$0610,1,1',':=$2003,0',':=$4014,2','~=:($2002)']
    new=[':=$2000,:($06D5)',':=$2005,:($06D6)',':=$2005,0']
    old=[':=$2000,YH&1|$80',':=$2005,YL',':=$2005,0']
    s=fixed('tiles',left+right)+fixed('attrib',attrs)
    s+=fixed('pal',[':=$2000,0',':=$2001,0','~=:($2002)',':=$2006,$3F',':=$2006,0']+
             [f':=$2007,{v}' for v in PALETTE]+[':=$2000,4'])
    for name,body in [('first',[]),('plain',[]),('whole',left+right+attrs),('partial',left),('finish',right+attrs)]:
        s+=fixed(name,wait+([':=$2000,$84'] if body else [])+body+(old if name=='partial' else new)
                 +([':=$2001,$1E'] if name=='first' else [])+[':=$0611,'+('$A1' if name=='partial' else '$C3')])
    s+=fixed('shadow',[v for i in range(8) for v in
             (f'AL=:($06{0xC0+i:02X})-$C0+BL', f':=($0700,AL),:($06{0xB0+i:02X})')])
    return s


def compose(name):
    seg=[pinned(E1,'experiments/scroll-1127/prepare/'+s) for s in ('tables.vtl','prepare.vtl')]
    seg.append(pinned(FIXED,'experiments/maze-product-872/audio-periodic/periodic.vtl'))
    seg.append(transfer().encode())
    seg.append((HERE/'driver.vtl').read_bytes())
    setup='init=() apuinit=() enable=()\n'
    if name=='round':
        turns='W=0 turn=() W=-2 turn=() W=2 Z=0 *=Z<384 [ turn=() Z=Z+1 ] turn=() W=0 turn=() W=-2 Z=0 *=Z<384 [ turn=() Z=Z+1 ] turn=() W=0 turn=()'
    else:
        turns=('W=0 turn=() W=2 Z=0 *=Z<63 [ turn=() Z=Z+1 ] OL=1 turn=() OL=0 '
               'Z=0 *=Z<63 [ turn=() Z=Z+1 ] W=1 turn=() turn=() turn=() W=-1 turn=() '
               'W=2 Z=0 *=Z<127 [ %=Z==7 [ OL=2 ] turn=() OL=0 Z=Z+1 ] W=1 turn=() turn=()')
    return b''.join(seg)+(setup+turns+' idle=()\n').encode()

