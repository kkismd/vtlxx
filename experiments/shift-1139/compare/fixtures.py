"""Sources are compiled, never rewritten in ROM (except the named negative control)."""
K_VALUES = [0,15,16,111,112,127,128,255,256,496,511,512,623,624,639,640,767,768]
# (candidate K, committed Y, committed L); right, left, unchanged across the seam.
HANDOFF = [(256,255,8),(255,256,9),(257,256,9)]
DIV16 = [i//16 for i in range(256)]
PAGE16 = [0,16,32,48]
TABLES = ".DIV16 := ["+" ".join(map(str,DIV16))+"]\n.PAGE16 := [0 16 32 48]\n"
CONVERT = {"D0":"N=(K/16)-7", "W":"N=(K>>4)-7",
           "T":"NL=.DIV16(KL) TL=.PAGE16(KH) NL=NL|TL NH=0",
           "B":"NL=KL>>4 TL=KH<<4 NL=NL|TL NH=0"}
WORD_CLAMP = "%=N<0 [ N=0 ] %=N>32 [ N=32 ]"
BYTE_CLAMP = "%=NL<7 [ NL=0 ] [ NL=NL-7 %=NL>32 [ NL=32 ] ]"
CONSUMER = "%=NL!=LL [ %=NL>LL [ CL=NL+31 ] [ CL=NL ] ] X=N"


def oracle(k):
    return min(max(k//16-7,0),32)


def proof():
    for k in range(769):
        lo,hi = k%256,k//256
        qt = DIV16[lo] | PAGE16[hi]
        qb = (lo>>4) | ((hi<<4)&255)
        def bclamp(q):
            return 0 if q<7 else min((q-7)&255,32)
        assert oracle(k)==bclamp(qt)==bclamp(qb)==min(max((k>>4)-7,0),32)


def source(method,handoff):
    tables = TABLES if method=="T" else ""
    conversion = CONVERT[method]
    clamp = BYTE_CLAMP if method in ("T","B") else WORD_CLAMP
    defs = tables+f"&=calc [ {conversion} {clamp} ]\n"
    if handoff:
        defs += f"&=use [ {CONSUMER} ]\n"
    cases = HANDOFF if handoff else [(k,0x0200,9) for k in K_VALUES]
    driver = "W=$81B2 A=$C721 ~=$1357,$BEEF\n"
    for k,y,l in cases:
        driver += (f"K={k} Y={y} L={l} C=$ABEF X=$F111 "
                   "N=$FE93 T=$7D14 calc=() " + ("use=()" if handoff else "") + "\n")
    return defs+driver, cases
