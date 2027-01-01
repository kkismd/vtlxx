"""UG05 complete scene ROM. Expected values come from archived input, map, tile IDs and the independent model."""
import argparse
import csv
import json
import re
import shutil
import subprocess
from pathlib import Path
from probe_ug05_display import FILES, HERE, WINS, compile_nes, display_state, table
from probe_ug05_game import Play
from probe_ug05_terrain import SAMPLE, oracle

RESTART_SEED = 137
REPLAY = [129, 129, 128, 129, 16, 128]
ARCHIVE = HERE.parents[2] / 'docs/validation/issue-1305'


def expected(f, pads, seed, terminal_camera=None):
    g = Play(pad=seed, oldpad=seed)
    def row():
        o,h = display_state(g)
        return table([str(g.camera), json.dumps(o), json.dumps(g.public().hex()),
                      json.dumps(g.extra().hex()), str(g.events),h])
    result = [row()]
    for p in pads:
        g.pad = p
        g.tick(f)
        if g.phase and terminal_camera is not None: g.camera = terminal_camera
        result.append(row())
    return result, g


def run(cli, agent, source, dest, mode, reference, negative=None, limit=None):
    dest.mkdir()
    (dest/'home').mkdir()
    rom = compile_nes(cli, source, dest/'maze.nes')
    prg = rom[16:32784]
    main = int.from_bytes(prg[257:259],'little') - 0x8000
    pat = bytes.fromhex('ad87038d240320')
    if negative == 'pad actually consumed':
        # This negative intentionally loads the Start seed, not buttons.
        # Find the second LDA start_pad / STA pad / JSR in main.
        head = bytes.fromhex('8d240320')
        hits = [i for i in range(main+3,len(prg)-6) if prg[i:i+4]==head and prg[i-3]==0xad]
        assert len(hits)==2 and prg[hits[0]-3:hits[0]]==prg[hits[1]-3:hits[1]]
        tickpc = 0x8000 + hits[1] + 3
    else:
        assert prg.count(pat, main) == 1
        tickpc = 0x8000 + prg.index(pat, main) + 6
    floor = oracle(reference)
    injected = mode=='right'
    mode = 'win' if injected else mode
    pads = list(WINS if mode=='win' else [128]*233)
    # Hold Start across the terminal publication and insert Start during play.
    for n in [50, *range(len(pads)-4,len(pads))]: pads[n] |= 8
    seed = 24 if mode == 'win' else 136
    rec, game = expected(floor,pads,seed,257 if injected else None)
    assert (game.phase,game.score)==((1,300) if mode=='win' else (2,0))
    again, _ = expected(floor,REPLAY,RESTART_SEED)
    ledger = [int(r['camera']) for r in csv.DictReader((ARCHIVE/f'{mode}.csv').open()) if r['game']=='1']
    assert len(ledger)==len(pads)
    if injected: assert ledger[-1]==253; ledger[-1]=257
    assert ledger == [int(r.split(',')[0][1:]) for r in rec[1:]]
    rows = [''.join('1' if (x,y) in floor else '0' for x in range(46)) for y in range(14)]
    # Archived constant, not the new implementation. Preserve variable lengths.
    data = reference.split(b'.WORDS := [',1)[1].split(b']',1)[0]
    wordlist = [table(x.split()) for x in data.decode().split('255') if x.strip()]
    assert len(wordlist)==5
    prefix = ['guardtile=45','rows='+table(map(json.dumps,rows)), 'mode='+json.dumps(mode), 'forcedRight='+str(injected).lower(),
              'pads='+table(map(str,pads)), 'replaypads='+table(map(str,REPLAY)),
              'startseed='+str(seed),'restartseed='+str(RESTART_SEED),'rec='+table(rec),'again='+table(again),'words='+table(wordlist),'tickpc='+str(tickpc)]
    (dest/'run.lua').write_text('\n'.join(prefix)+'\n'+(HERE/'ug05_top_video.lua').read_text()+(HERE/'ug05_scenes.lua').read_text())
    cmd = [agent,dest/'maze.nes','--home',dest/'home','--frames',str(limit or len(pads)+100),
           '--lua',dest/'run.lua','--lua-timeout','120','--timeout','600']
    proc = subprocess.run(cmd,capture_output=True,timeout=615)
    (dest/'log.jsonl').write_bytes(proc.stdout)
    logs = [json.loads(l) for l in proc.stdout.splitlines() if l]
    d = next(x for x in logs if x.get('event')=='lua_log')
    if negative is not None:
        assert d['error_count'] and negative in d['text'],(negative,d['text'][-1800:])
        print('Rejected',dest.name,negative,flush=True);return
    assert not proc.returncode and logs[-1]['ok'] and not d['error_count'] and 'PASS' in d['text'],[l for l in d['text'].splitlines() if not l.startswith('PIC ')][-8:]
    print(d['text'].split('PASS')[-1],flush=True)
    from PIL import Image
    for match in re.finditer(r'PIC (\w+) ([0-9,:;]+)',d['text']):
        name, encoded = match.groups()
        # Pixel RLE (fixed emulator palette; exact RGB, not indexed CHR rendering).
        pixels = b''.join(bytes.fromhex(('000000','002a88','64b0ff','fffeff')[int(c)])*int(n)
                          for c,n in (i.split(':') for i in encoded.split(';')))
        img=Image.frombytes('RGB',(256,240),pixels)
        img.save(dest/f'{name}-full.png')
        img.crop((0,8,256,232)).save(dest/f'{name}-crop.png')
        if name in ['title','clear','over','returned']:
            orig = 'title' if name=='returned' else name
            assert img.tobytes()==Image.open(ARCHIVE/f'{orig}-full.png').convert('RGB').tobytes(),name
    assert all((dest/f'{name}-full.png').exists() for name in ['title','start0','start1','play','clear' if mode=='win' else 'over','returned','restart0','restart1','replay'])


def main():
    p=argparse.ArgumentParser(__doc__)
    for name in ['cli','agent','reference','out']: p.add_argument(name,type=Path)
    p.add_argument('--mode',choices=['win','loss','right','negatives','all'],default='all')
    a=p.parse_args();cli,agent,ref,out=(v.resolve() for v in (a.cli,a.agent,a.reference,a.out))
    out.mkdir(exist_ok=True);src=out/'src';src.mkdir(exist_ok=True)
    for s in [*FILES,'maze.ugk']: shutil.copyfile(SAMPLE/s,src/s)
    for mode in ['win','loss']:
        if a.mode in [mode,'all']: run(cli,agent,src/'maze.ugk',out/mode,mode,ref.read_bytes())
    if a.mode in ['right','all']:
        original=(src/'maze.ugk').read_text();site='      call game_tick;'
        assert original.count(site)==1
        # Isolated variant; do not inject into, or count it as, a natural ROM.
        right=src/'right.ugk'
        right.write_text(original.replace(site,site+'\n      if phase == 1 { camera_x = 257; }'))
        run(cli,agent,right,out/'right','right',ref.read_bytes())
    if a.mode not in ['negatives','all']: return
    for name,file,old,new,msg,mode,limit in [
        ('pad-seed','maze','pad = start_pad;', 'pad = 0;', 'initial state', 'win',40),
        ('start-held','maze','} while down != 0;', '} while down == 255;', 'Start release/press', 'win',30),
        ('one-table','renderer','Y = 8;', 'Y = 4;', 'full nametable initialization','win',510),
        ('static-oam','maze','call hide_objects;', '# skip', 'static shadow','loss',300),
        ('static-scroll','renderer','scroll = 0; scroll = 0;', 'scroll = 1; scroll = 0;', 'scene scroll','win',20),
        ('early-show','maze','call clear_screen;', 'mask = $0a; call clear_screen;', 'before scene complete','win',20),
        ('late-sound','maze','    call prepare_play;\n    channels = 3; pulse_high = 0;', '    channels = 3; pulse_high = 0;\n    call prepare_play;', 'pulse before play is prepared','win',40),
        ('effect-priority','maze','kind = events & $20;', 'kind = events & 0;', 'effect priority','win',510),
        ('start-pad-instead-of-sample','maze','      pad = buttons;', '      pad = start_pad;', 'pad actually consumed','loss',30),
        ('double-sample','maze','      call sample_pad;', '      call sample_pad; call sample_pad;', 'extra/missing sample per tick','win',30),
        ('early-ready','maze','      call stage_objects;', '      ready = 1; call stage_objects;', 'incorrect ready','win',30),
        ('hide-last-play','maze','    }\n    call blank;\n    X = phase;', '    }\n    mask = 0; ctrl = 0;\n    X = phase;', 'last play frame hidden','loss',300),
        ('effect-repeat','maze','call static_screen;\n    call get_start;\n    call blank;\n  }','call static_screen;\n    call effect;\n    call get_start;\n    call blank;\n  }','effect outside tick','loss',300),
    ]:
        path=src/f'{file}.ugk';base=path.read_text();assert base.count(old)==1
        try:
            path.write_text(base.replace(old,new))
            run(cli,agent,src/'maze.ugk',out/name,mode,ref.read_bytes(),msg,limit)
        finally: path.write_text(base)

if __name__=='__main__': main()
