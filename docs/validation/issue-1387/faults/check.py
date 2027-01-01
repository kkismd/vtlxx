import csv,collections
from pathlib import Path
c={};reps=collections.Counter()
for r in csv.reader((Path(__file__).parent/'trace.csv').open()):
 a=r[0];i=int(r[1])
 if a=='CASE':c[i]=dict(kind=r[2],heavy=int(r[3]),Q=[],W=[])
 elif a in ['Q','W']:c[i][a].append(list(map(int,r[2:])))
 elif a=='DONE':c[i]['done']=list(map(int,r[2:]))
 elif a in ['PIX','WORLDRGB']:c[i].setdefault(a,r[2])
assert len(c)==31
for i,d in c.items():
 k=d['kind'];ok=k in ('normal','front'); q,split,notify,clear,hit,got,first,rti,last=d['done']
 assert 1<=clear<=255 and hit<=255 and notify==1 and rti<=13134
 assert len(d['Q'])==q
 if ok:
  assert split==3 and got==1 and hit<255
  assert [w[:2] for w in d['W']]==[[8192,128],[8197,25],[8197,0]] and all(65<=w[-1]<257 for w in d['W'])
  assert d['Q'][-1][2]==64
 else:
  assert split==got==0 and hit==255 and all(not q[2] for q in d['Q'])
  if k=='transparent':assert all(q[4:6]==[0,0] for q in d['Q'])
  if k=='missing':assert d['Q'][-1][6]==255
  nxt=c[i+1];assert nxt['kind']=='normal' and nxt['done'][-1]==0 and nxt['done'][3]==1 and nxt['done'][1]==3
 assert d['PIX']==('fffeff' if k in ('front','transparent') else '000000')
 off=25 if ok else 0;want=''.join('002a88' if (x+off)%4==0 else '000000' for x in range(8,256))
 assert d['WORLDRGB']==want,(k,i)
 if k!='normal':reps[k,d['heavy']]+=1
print('pass',len(c),'NMI, 1 notification each; fixed x64 marker/true-transparent/forced-clip/sprite-off absence timeout (255 hit polls) + next normal recovery, or front-priority diagnostic.')
print('faults',dict(reps),'actual absent RTI',sorted({x['done'][-2] for x in c.values() if x['kind'] not in ('normal','front')}))
