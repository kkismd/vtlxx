from pathlib import Path
import shutil,os,subprocess
import sys
from column_cpu import measure
p=Path(sys.argv[1]);src=Path(__file__).resolve().parents[3]/'crates/ugk/examples/maze-scroll';r=(src/'renderer.ugk').read_text();pk=r.index('nmi proc transfer_column');pre,s=r[:pk],r[pk:]
a='  data = column_tiles[13];\n';b='  data = column_tiles[14];\n';call='      call transfer_column;'
spec=[('duplicate',a,b),('omitted',a,''),('extra',a,a+a),('swapped',a+b,b+a),('second-missing','X = nt_low; X++; addr = X;\n'+call,'X = nt_low; X++; addr = X;'),('wrong-address','X = nt_low; X++; addr = X;','X = nt_low; addr = X;'),('inverted-stripe','if stripe == 1','if stripe == 0'),('early-clear','    oaddr = 0;','    ready = 0; oaddr = 0;'),('unpublished-dma','if ready == 1 {','if ready == 0 {')]
for name,old,new in spec:
 assert s.count(old)==1
 d=p/'mutants-column'/name;shutil.copytree(src,d)
 (d/'renderer.ugk').write_text(pre+s.replace(old,new))
 rom=d/'mutant.nes';subprocess.run([os.environ['CLI'],'compile',d/'maze.ugk','--format','nes','--mirroring','vertical','--chr-bin',d/'maze-scroll.chr','-o',rom],check=True)
 try:measure("C1",rom,mutation=True)
 except AssertionError as e:
  assert e.args[0][0]=='ordered PPU/DMA/ready';print('rejected',name,'on access/value ordering')
 else:raise AssertionError('survived: '+name)
