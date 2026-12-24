"""Export the actual observer ledger in diffable form (no emulator log boilerplate)."""
import csv
import json
from pathlib import Path

CATEGORIES='driver camera terrain attrs headers e1 oam wait nmi dma transfer commit delay'.split()

def export(out,mode):
    log=(out/'results.log').read_text().splitlines()
    assert log.count('SCROLL_PRESENT_OK')==1
    report=[s for s in log if s.startswith(('INIT ','INITSTACK ','RESULT ','SAMPLE ','PREP '))]
    counts={}
    for label,name,columns,nmeta in [
        ('ROWS','updates',['turn','path','candidate_x','ppu_frame','wall',*CATEGORIES,'remaining_marker','remaining_rts','nmi_to_rts'],5),
        ('PERIOD','periods',['period','turn_at_end','wall',*CATEGORIES],3)]:
        rows=[line.split(',') for group in log if group.startswith(label+' ') for line in group.split(' ',1)[1].split(';')]
        assert rows and all(len(row)==len(columns) and int(row[nmeta-1])==sum(map(int,row[nmeta:nmeta+len(CATEGORIES)])) for row in rows)
        with (out/(name+'.csv')).open('w',newline='') as f:
            writer=csv.writer(f,lineterminator='\n');writer.writerow(columns);writer.writerows(rows)
        counts[name]=len(rows)
    assert counts['updates']==(774 if mode=='round' else 262)
    report+=[' '.join(k+'='+str(v) for k,v in counts.items())]
    (out/'summary.txt').write_text('\n'.join(report)+'\n')

