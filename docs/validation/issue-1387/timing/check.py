from trace import *
from itertools import product,repeat
import statistics,math
p=loadprg('../products/maze.prg')
F={0x3b6:1,0x3b5:128,0x38b:129,0x3b4:99,0x38a:55,0x38e:0x24,0x38f:0x4e,0x388:6,0x389:7}
classes=[(0,0,0),(1,0,0),(1,0,1),(1,1,0),(1,1,1)]
def one(f,st,r):return trace(p,f,st,r)
def ts(t):return [e[3] for e in t['events'] if e[0]=='R'][1:]
def ports(t):return [e for e in t['events'] if e[0]=='W' and e[1] in (0x2000,0x2005)]
def samples(start):return [start]+[start+20+i*23 for i in range(254)]
summary=[];timecap=[]
for k,(ready,stripe,dirty) in enumerate(classes):
 F0=F|{0x386:ready,0x38c:stripe,0x3ac:dirty}
 for dma in ([513,514] if ready else [0]):
  a=one(F0,dma,[128,0,64]);b=one(F0,dma,[128,64,64,0,0,0,64])
  ar,br=ts(a),ts(b);first=ar[0];assert br[0:3]==samples(first)[:3] and br[3:]==samples(br[3])[:3]
  cap=one(F0,dma,[128]+[64]*255);cap2=one(F0,dma,[128]+[64]*254+[0]+[0]*255)
  assert ts(cap)==samples(first) and len(ts(cap2))==510
  for t in (a,b,cap,cap2):assert len(fmt(t)['notify'])==1
  assert ports(cap)[-1][2]==ports(cap2)[-1][2]==0 and len(ports(a))==len(ports(cap))+3==len(ports(cap2))+3
  success=ports(b)[-3:];assert [e[3]-br[-1] for e in success]==[20,28,34]
  assert [e[3]-ar[-1] for e in ports(a)[-3:]]==[17,25,31]
  bound=cap2['cycles'];timecap.append((k,dma,cap['cycles'],bound,first,samples(first)[-1]));assert bound+15<29780
  # For any PPU alignment in the previous conservative range plus ±2 dots.
  # Bus read at t cycles from entry, old flag reset at pre-render dot 1.
  rows=[]
  for entry,skip,prev in product(range(17,49),[0,1],[0,1]):
   def dot(t):return entry+3*t
   clr=20*341+1;hit=36*341-skip+65
   cr=next(i for i,t in enumerate(samples(first)) if not prev or dot(t)>=clr)
   ct=samples(first)[cr]
   h0=ct+(br[3]-br[2] if cr else ar[1]-ar[0])
   hr=next(i for i,t in enumerate(samples(h0)) if dot(t)>=hit)
   ht=samples(h0)[hr]; off=36*341-skip
   assert hr>=1
   wd=[dot(ht+i)-off for i in (20,28,34)]
   # ±2 more dot endpoint ambiguity between CPU emulator callback and physical IO.
   assert dot(ct)>=clr or not prev
   assert min(wd)>65 and wd[-1]+2<257,(k,dma,entry,skip,cr,hr,wd)
   rows.append([cr+1,hr+1,dot(ht)-off,*wd,ht+(b['cycles']-br[-1])])
  summary.append([k,dma,first,ar[1]-first,br[3]-br[2],*[f'{min(v)}..{max(v)}' for v in zip(*rows)]])
with open('static.csv','w') as f:
 w=csv.writer(f);w.writerow('class dma clear_first next_if_initial next_if_repeat nclear nhit hitdot ctrldot hdot vdot rti'.split());w.writerows(summary)
with open('bounds.csv','w') as f:
 w=csv.writer(f);w.writerow('class dma clear_timeout_rti latest_possible_rti first_clear_check last_clear_check'.split());w.writerows(timecap)
print('source-independent opcode envelopes (normal), next-frame edge 29780');print(*summary,sep='\n');print('timeout incl RTI',timecap)
groups=[]
for row in csv.reader(open('bus.csv')):
 if row[0]=='CLASS':groups.append([int(row[2]),[]])
 else:groups[-1][1].append([row[0],*map(int,row[1:])])
res=[]
for n,(k,r) in enumerate(groups):
 t0=r[0][1]; ready,stripe,dirty=classes[k];f0=F|{0x386:ready,0x38c:stripe,0x3ac:dirty}
 reads=[q for q in r if q[0]=='R']
 pps=[q for q in r if q[0]=='W' and q[6] in (0x2000,0x2005)]
 assert len(pps)>=6 and all(q[3]==15 and 65<=q[4]<257 for q in pps[-3:])
 assert [q[6] for q in pps[-3:]]==[8192,8197,8197]
 assert reads[-1][7]&64 and any(q[3] in range(15) and not q[7]&64 for q in reads[1:])
 for d in ([513,514] if ready else [0]):
  T=one(f0,d,[q[7] for q in reads])
  if [e[1]-t0 for e in reads[1:]]==ts(T): break
 else: raise AssertionError('timing disagreement')
 assert [q[1]-t0 for q in pps]==[q[3] for q in ports(T)] and r[-1][1]-t0+6==T['cycles']
 assert sum(q[0]=='NOTIFY' for q in r)==1
 assert sum(q[0]=='DMA' for q in r)==ready
 assert sum(q[0]=='AUDIO' for q in r)==2
 assert sum(q[0]=='W' and q[6]==0x2007 for q in r)==56*stripe+7*dirty
 assert len(reads)<510
 x=pps[-4];margin=((261-x[3])*341+1-x[4])//3
 res.append([n+1,k,d,r[0][2]%2,r[0][4],x[1]-t0,margin,len(reads)-1,reads[-1][4],*[w[4] for w in pps[-3:]],T['cycles']])
assert len(res)==50 and set(z[2] for z in res)=={0,513,514}
with open('bus-summary.csv','w') as f:
 w=csv.writer(f);w.writerow('case class dma odd entry_dot last_vblank margin polls hitdot ctrldot hdot vdot rti'.split());w.writerows(res)
for k in range(5):print('actual',k,[(min(v),max(v)) for v in zip(*[z[2:] for z in res if z[1]==k])])
