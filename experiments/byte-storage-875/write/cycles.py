"""Same-image calibrated run/skip, empty pair removes external JSR/RTS."""
from measure import build,run

def measure(tree,d,new):
    orig=(tree/'docs/experiments/issue-883/cycle_runner.s').read_text()
    s=orig[:orig.index('\ninit_case:')].replace('.import cc_arena','.import cc_arena, rt_storage\n.importzp rt_depth, rt_stack')
    s=s.replace('    cmp #0\n    beq @done','    ldx #$6d\n    ldy #$a7\n    cmp #0\n    beq @done')
    # The saved A/X/Y are observed before any serial call. Measurements compare
    # the same observer path; no memory write is assumed to preserve registers.
    obs='    pha\n    txa\n    pha\n    tya\n    jsr serial_out\n    pla\n    jsr serial_out\n    pla\n    jsr serial_out\n'
    obs+=''.join('    lda '+addr+'\n    jsr serial_out\n' for addr in
                 ['rt_storage','rt_storage+255','rt_storage+256','rt_storage+511','rt_depth','rt_stack','rt_stack+1'])
    s=s.replace('@done:\n    lda #0','@done:\n'+obs+'    lda #0',1)
    s=s.replace('    jmp (driver)','    lda cycle_case\n    and #1\n    beq :+\n    jmp cc_arena+1\n:\n    jmp cc_arena')
    s+='''
init_case:
    lda #$34
    sta rt_storage
    lda #$ef
    sta rt_storage+255
    lda #$12
    sta rt_storage+256
    lda #$be
    sta rt_storage+511
    lda #$56
    sta rt_regs+1
    lda cycle_case
    and #2
    beq :+
    lda #255
:
    sta rt_regs+2
    rts
'''
    runner=d/'runner.s';runner.write_text(s);img,m=build(tree,d,runner)
    rows=[]
    for fixed in ([0,1] if new else [0]):
        def wrap(body):return '&=p,8 [ '+body+' ] p=()' if fixed else body
        for ix in (0,255):
            case=fixed+2*(ix==255)
            def both(body):
                outs=[]
                for mode in (0,1):
                    rc,bs,t=run(img,wrap(body),bytes([case,mode]))
                    assert rc==0 and len(bs)>10,(rc,bs)
                    outs.append((bs[:-10],bs[-10:],t))
                (chunk,skip,t0),(same,got,t1)=outs
                assert chunk==same and skip==bytes.fromhex('a76d0034ef12be015713')
                return chunk,got,t0,t1
            _,_,e0,e1=both('')
            for dyn in (False,True):
                for sel in (False,True):
                    src='@H='+('BL' if dyn else str(ix))+','+('AH' if sel else '$56')
                    chunk,got,t0,t1=both(src)
                    plane=m['rt_storage']+256
                    target=plane if dyn else plane+ix
                    expected=bytes(([164,m['rt_regs']+2] if dyn else [])+
                                   ([165,m['rt_regs']+1] if sel else [169,86])+
                                   [153 if dyn else 141,target&255,target>>8])
                    if not fixed: assert chunk.endswith(bytes([96]));chunk=chunk[:-1]
                    else:
                        assert chunk[0]==96 and chunk[1+len(expected)]==96
                        chunk=chunk[1:1+len(expected)]
                    assert got[3:]==bytes([52,239,18 if ix else 86,86 if ix else 190,1,87,19]),(got,src)
                    cost=t1-t0-(e1-e0)
                    if new:
                        assert chunk==expected and got[:3]==bytes([ix if dyn else 167,109,86])
                        assert cost==6+sel+4*dyn,(cost,src)
                    rows.append(['write' if new else 'C1+read','fixed' if fixed else 'ordinary',ix,wrap(src),
                                 len(chunk),cost,t0,t1,e0,e1,chunk.hex(),got.hex()])
    return rows

