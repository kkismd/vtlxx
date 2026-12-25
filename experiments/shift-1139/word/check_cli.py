"""Black-box tests: sim65 framed stdin and the native product CLI."""
import struct
import subprocess as sp


def signed(x):
    return str((x + 32768) % 65536 - 32768)


def check(product, cli):
    stats = dict(sim=0, native=0, positives=0, rejected=0, runtime_failures=0, framing=0)
    def run(src, expected="", status=0, extra=0, stdin=b"", native=False):
        raw=src.encode("ascii")
        p=sp.run(["sim65", "-x", "30000000", product/"sim.bin"],
                 input=struct.pack("<H",len(raw)+extra)+raw+stdin, capture_output=True)
        assert (p.returncode,p.stdout)==(status,expected.encode()),(src,extra,p)
        stats["sim"]+=1
        if native:
            path=product/"single.vtl"; path.write_bytes(raw)
            inp=product/"input.bin";inp.write_bytes(stdin)
            p=sp.run([cli,path,"--seed","1234","--cycle-limit","30000000","--runtime-input",inp],capture_output=True)
            assert (p.returncode,p.stdout)==(status,expected.encode()),(src,p)
            stats["native"]+=1

    for v in (0,1,0xff,0x8000,0xffff,0x81a7):
        for n,t in ((1,"1"),(4,".FOUR"),(8,"$8"),(15,"$F")):
            for op in ("<<",">>"):
                expect=signed(v*2**n if op=="<<" else v//2**n)
                run(f".FOUR:=4 B=${v:04X} A=B{op}{t} ?=A",expect,native=v==0x81a7)
                stats["positives"]+=1
    prefix=[0x1180+i*0x101 for i in range(15)]+[0x81a7]
    for src,w in [
        ("?=-1/16 ?=$FFFF>>4","04095"),
        ("?=1+2<<4+5>>1 ?=(3<<4)+5","2653"),
        ("~=3,4<<8,5>>1 ?=~ ?=~ ?=~","210243"),
        ("~=255 A=~<<1 ?=A","510"),
        ("A=8 ?=A<9 ?=A<=8 ?=A>9 ?=A>=8 ?=A!=8 ?=A==8","110101"),
        (".TT:=[1 129] &=p [ A=.TT(1)>>1 ] p=() ?=A","64"),
        ("A=$5A97 AL=AL>>4 &=p,8 [ BH=1<<7 BL=~>>7 ] p=() ?=A ?=B","23049-32767"),
        ("~="+",".join("$%04X"%v for v in prefix)+" ~=~>>8 "+
         " ".join('?=~ ?=","' for _ in prefix),",".join(map(signed,[0x81]+prefix[-2::-1]))+","),
    ]:
        run(src,w,native=True);stats["positives"]+=1
    run("?=$<<1 ?=$","13066",stdin=b"AB",native=True);stats["positives"]+=1
    for src,status in [("~=~>>1",1),("~="+",".join(["99"]*16)+" A=B>>1",2)]:
        run(src,status=status,native=True);stats["runtime_failures"]+=1
    for t in ("0","-0","-1","16","256","$FFFF","$","-","$ab"):
        run("?=42 A=1>>"+t,status=131,native=t=="-0");stats["rejected"]+=1
    for stmt in ("A=1>>.FF .FF:=4",".ST:=[3] A=1>>.ST","A=1>>.ZZ","A=1>>A","A=1>>AH",
                 "A=1>>~","A=1>>:(0)","A=1>>(1+2)","A=1><2","A=1<>2","A=1>>",
                 "A=1>>>1","A=1>>1Z","A=1>> 1","%=AL>>1 [ ]",".NN:=1<<2"):
        run("?=42 "+stmt,status=130,native="(1+2)" in stmt);stats["rejected"]+=1
    for body in ("AL=1>>8","&=p,8 [ AL=1>>8 ]"):
        run("?=42 "+body,status=131);stats["rejected"]+=1
    for src,st in (("A=B>>",130),("A=B>>.NAME",130),("A=B>>-",131),("A=B>>$",131),
                   ("A=B>>4",0),("A=B>",130),("A=B<",130),("A=B>=",130),("A=B<=",130)):
        run(src,status=st);run(src,status=129,extra=1);stats["framing"]+=2
    for src,st in (("A=B>>16 ",131),("A=B>>AH",130),("A=B>>(1",130)):
        run(src,status=st,extra=1);stats["framing"]+=1
    return stats
