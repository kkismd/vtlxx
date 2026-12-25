"""Independent expected values, CLI and sim6502 target diagnostics."""
import struct
import subprocess as sp


def success_cases():
    # A cell's high byte is left alone in each ordinary assignment.
    for src in (0,1,0x80,0xff,0x97):
        for n,literal in ((1,"1"),(4,".SHIFT"),(7,"$7")):
            for op in ("<<",">>"):
                v=((src*2**n)%256 if op=="<<" else src//2**n)
                yield f".SHIFT:=4 A=$5A33 B={src} AL=BL{op}{literal} ?=A", str(0x5a00+v)
    yield "A=$A181 AH=AL>>1+2<<1|AL ?=AH ?=AL","133129"
    yield ".SH:=4 .TB:=[233 151] I=1 @L=1,197 AL=.TB(IL)>>.SH BL=@L(IL)<<1 ?=AL ?=BL","9138"
    yield ".ADDR:=$F020 .SH:=4 I=1 J=3 :=$F021,147 &=p,8 [ :=(.ADDR,JL),:(.ADDR,IL)>>.SH CL=~<<1 :=.ADDR,~ BL=~ ] p=() ?=CL ?=BL ?=:($F023) ?=:($F020)", "1818918"
    vals=[0x1181+0x103*i for i in range(16)]
    yield ("~="+",".join(map(str,vals))+" A=$6F81 AL=AL<<1 "+
           " ".join('?=~ ?=","' for _ in vals)+" ?=A",
           "".join(str(v)+"," for v in reversed(vals))+str(0x6f02))
    yield "A=$5A01 %=AL<=1 [ BL=8>>1 ] %=A>2 [ BH=1 ] ?=B","260"


def negatives():
    for term in ("0","-0","-1","8","256","$FFFF","-","$"):
        yield f"AL=1>>{term}",131
    for term in (".XX",".TT","A","AH","~",":(0)","(1+2)","",">1","4Z","$a"):
        yield f".TT:=[1] AL=1>>{term}",131 if term=="$a" else 130
    for body in ("AL=1<<.FF .FF:=4","AL=1< >1","AL=1<1","AL=1><1","AL=1<>2",
                 "AL=1>> 1","A=2>>1","%=AL>>1 [ ]","&=p,8 [ ~=~<<1 ]",
                 "AL=8>>1 BL=~<<1","&=p,8 [ *=$2002,1>>1,0 ]"):
        yield body,130


def verify(out,cli):
    prg=out/"sim.bin"
    def run(s,status,expected,cut=0,also_native=False):
        raw=s.encode("ascii")
        r=sp.run(["sim65","-x","30000000",prg],input=struct.pack("<H",len(raw)+cut)+raw,
                 capture_output=True)
        assert (r.returncode,r.stdout)==(status,expected.encode()), (s,cut,r.returncode,r.stdout,r.stderr)
        if also_native:
            p=out/"single.vtl";p.write_bytes(raw)
            r=sp.run([cli,p,"--seed","1234","--cycle-limit","30000000"],capture_output=True)
            assert (r.returncode,r.stdout)==(status,expected.encode()),(s,r)
    good=list(success_cases())
    for i,(s,w) in enumerate(good):run(s,0,w,also_native=(i>=30 or i in (3,5,13)))
    bad=list(negatives())
    for i,(s,w) in enumerate(bad):run("?=42 "+s,w,"",also_native=i in (0,8))
    # True frame end, physical transport EOF with a declared longer payload,
    # and errors already certain before the reader reaches a later truncation.
    for src,status in (("AL=1<",130),("AL=1>>",130),("AL=1>>-",131),
                       ("AL=1>>$",131),("AL=1>>.XX",130),("AL=1>>4",0)):
        run(src,status,"");run(src,129,"",cut=1)
    for src,st in (("AL=1>>8 ",131),("AL=1><",130),("AL=1>>AH",130)):
        run(src,st,"",cut=1)
    return dict(positive=len(good),negative=len(bad),framing=15)
