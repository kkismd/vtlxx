"""Render a small SVG from measured CSV. Keep CPU work and elapsed time separate."""
import csv, sys
from pathlib import Path
rows=list(csv.DictReader(Path(sys.argv[1]).open()))
out=['<svg xmlns="http://www.w3.org/2000/svg" width="740" height="305" viewBox="0 0 740 305" role="img"><title>Measured steady foreground work and publication interval</title>','<rect width="740" height="305" fill="#fafbfe"/><g font-family="sans-serif" fill="#1d2940">','<text x="18" y="30" font-size="19">Steady artificial workload: controller sample to ready</text>','<text x="18" y="54" font-size="13">CPU cycles, NMI overlap removed. Right edge: actual sample-frame to publication.</text>']
for x,label in [(0,'0'),(10000,'10k'),(20000,'20k'),(30000,'30k')]:
    px=170+x/68
    out += [f'<path d="M{px} 74v166" stroke="#dce1eb"/>',f'<text x="{px}" y="256" text-anchor="middle" font-size="12">{label}</text>']
for i,r in enumerate(rows):
    y=82+39*i
    val=int(r['foreground'])
    color={'C':'#176e73','C1':'#5577b6'}[r['variant']]
    out.extend([f'<text x="18" y="{y+15}">{r["case"]} · {r["variant"]}</text>',
                f'<rect x="170" y="{y}" width="{val/68}" height="20" fill="{color}"/>',
                f'<text x="{177+val/68}" y="{y+15}" font-size="13">{val:,}</text>',
                f'<text x="685" y="{y+15}" font-size="16">{r["interval_from_sample"]}f</text>'])
out.append('<text x="18" y="286" font-size="13">Measured at a common verified playfield epoch, not the initial show and not natural gameplay.</text></g></svg>')
Path(sys.argv[2]).write_text('\n'.join(out)+'\n')
