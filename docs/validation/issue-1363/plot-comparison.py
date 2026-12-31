from pathlib import Path
import argparse, csv, json, math, statistics
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ticker import FuncFormatter
from matplotlib.patches import Rectangle

ap=argparse.ArgumentParser()
ap.add_argument('--old-win',required=True)
ap.add_argument('--old-loss',required=True)
ap.add_argument('--new-win',required=True)
ap.add_argument('--new-loss',required=True)
ap.add_argument('--old-peak',required=True)
ap.add_argument('--new-peak',required=True)
ap.add_argument('--old-right',required=True)
ap.add_argument('--new-right',required=True)
ap.add_argument('--out',required=True)
args=ap.parse_args()
out=Path(args.out); out.mkdir(exist_ok=True)
jp='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
font_manager.fontManager.addfont(jp)
f=font_manager.FontProperties(fname=jp)
plt.rcParams.update({'font.family':f.get_name(),'axes.unicode_minus':False,'font.size':13,
 'figure.facecolor':'#f8fafc','axes.facecolor':'white','axes.spines.top':False,
 'axes.spines.right':False,'axes.edgecolor':'#b6c1ce','axes.labelcolor':'#34465a',
 'xtick.color':'#42546a','ytick.color':'#42546a','text.color':'#182c41',
 'grid.color':'#e1e8ef','grid.linewidth':0.8,'axes.axisbelow':True,'axes.titlepad':12})
OLD='#73849d'; NEW='#187c80'; linec='#b54845'
def rows(path):
  with open(path,encoding='utf-8',newline='') as f:
    return [{k:int(v) if v.lstrip('-').isdigit() else v for k,v in r.items()} for r in csv.DictReader(f)]
def pair(old_path,new_path,n):
  oo=rows(old_path); nn=rows(new_path)
  o=[r for r in oo if r['game']==1]; s=[r for r in nn if r['scene']==2]
  assert len(o)==n and len(s)==n and len(oo)==n+6 and len(nn)==n+6
  assert [r['tick'] for r in o]==list(range(1,n+1))==[r['tick'] for r in s]
  assert [int(r['pad']) for r in o]==[int(r['pad']) for r in s]
  assert [int(r['prev']) for r in o]==[int(r['prev']) for r in s]
  assert [r['camera'] for r in o]==[r['camera'] for r in s]
  assert [r['window'] for r in o]==[r['window'] for r in s]
  assert all(r['nmi_during_game']==0 for r in s)
  # Both implementations exclude camera and any interrupt interruption.
  a=np.array([r['game_cycles']-r['game_nmi_cycles'] for r in o])
  b=np.array([r['world'] for r in s])
  # Exclude first update from steady-state summary; still plot and report separately.
  return dict(old=o,new=s,a=a,b=b,replayOld=[r for r in oo if r['game']==2],
              replayNew=[r for r in nn if r['scene']==5])
sets=[pair(args.old_win,args.new_win,427),pair(args.old_loss,args.new_loss,233)]
for p in sets:
  ro,rn=p['replayOld'],p['replayNew']
  assert [r['tick'] for r in ro]==[r['tick'] for r in rn]==list(range(1,7))
  assert [(r['pad'],r['prev'],r['camera']) for r in ro]==[(r['pad'],r['prev'],r['camera']) for r in rn]
def stats(ar):
  return {'n':len(ar),'mean':float(np.mean(ar)),'median':float(np.median(ar)),
          'p95':float(np.percentile(ar,95,method='linear')),'max':int(np.max(ar))}
def val(a,*keys):
  return next(a[k] for k in keys if k in a)
def stress(o,n):
  p=rows(o)[0]; q=rows(n)[0]
  assert p['pad']==q['pad'] and p['camera']==q['camera']
  return {'world_old':p['game_cycles']-p['game_nmi_cycles'],'world_new':q['world'],
          'vblank_old':p['vblank_remaining'],'vblank_new':q['vblank'],
          'frame_old':p['interval'],'frame_new':q['interval'],'wall_old':p['wall_cycles'],'wall_new':q['wall']}
synth=[stress(args.old_peak,args.new_peak),stress(args.old_right,args.new_right)]
summary={}
for name,d in zip(('win','loss'),sets):
  oo,nn=d['old'],d['new']
  x,y=stats(d['a']),stats(d['b']); sx,sy=stats(d['a'][1:]),stats(d['b'][1:])
  summary[name]={'all':{'old':x,'new':y},'steady':{'old':sx,'new':sy},'first_world':[int(d['a'][0]),int(d['b'][0])],
        'ratio_steady_mean':sx['mean']/sy['mean'],
        'first_interval':[oo[0]['interval'],nn[0]['frame_delta']],
        'steady_intervals':[[r['interval'] for r in oo[1:]],[r['frame_delta'] for r in nn[1:]]],
        'vblank':[min(r['vblank_remaining'] for r in oo),min(r['vblank'] for r in nn)],
        'replay_first_interval':[d['replayOld'][0]['interval'],d['replayNew'][0]['frame_delta']],
        'replay_steady_intervals':[[r['interval'] for r in d['replayOld'][1:]],[r['frame_delta'] for r in d['replayNew'][1:]]]}
summary['stress']={'peak':synth[0],'right':synth[1]}
(out/'performance-summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
def finish(fig,title,subtitle,footer,path):
  fig.text(.052,.955,title,size=22,weight='bold',ha='left')
  fig.text(.052,.919,subtitle,size=12,ha='left',color='#50657c')
  fig.text(.052,.025,footer,size=10,ha='left',color='#50657c')
  fig.savefig(out/path,dpi=165,facecolor=fig.get_facecolor())
  plt.close(fig)
fmt=FuncFormatter(lambda x,pos:f'{x:,.0f}')
fig=plt.figure(figsize=(14,10))
gs=fig.add_gridspec(2,2,left=.075,right=.975,top=.865,bottom=.11,wspace=.28,hspace=.55,height_ratios=[1.6,1])
for j,(d,t) in enumerate(zip(sets,('自然勝利｜426定常更新','自然敗北｜232定常更新'))):
  ax=fig.add_subplot(gs[0,j]);xx=np.arange(2,len(d['a'])+1)
  ax.plot(xx,d['a'][1:],color=OLD,lw=1.1,label='VTLXX')
  ax.plot(xx,d['b'][1:],color=NEW,lw=1.25,label='UGK!')
  ax.set_title(t+'（第2更新以降）',loc='left',weight='bold')
  ax.set_xlim(2,len(d['a']));ax.set_ylim(0,20000)
  ax.grid(axis='y');ax.set_xlabel('同じ消費入力の更新番号');ax.set_ylabel('世界更新 CPU cycles')
  ax.yaxis.set_major_formatter(fmt);ax.legend(loc='upper right',frameon=False,ncol=2)
  b=fig.add_subplot(gs[1,j]); sx=stats(d['a'][1:]);sy=stats(d['b'][1:])
  keys=['mean','median','p95','max']; lab=['平均','中央値','95%点','最大']
  y=np.arange(4)
  b.barh(y-.18,[sx[k] for k in keys],height=.30,color=OLD)
  b.barh(y+.18,[sy[k] for k in keys],height=.30,color=NEW)
  b.set_yticks(y,lab);b.invert_yaxis();b.set_xlim(0,23500)
  b.xaxis.set_major_formatter(fmt);b.grid(axis='x')
  for i,k in enumerate(keys):
    for off,val in ((-.18,sx[k]),(.18,sy[k])):
      b.text(val+max(sx['max'],sy['max'])*.018,i+off,f'{val:,.0f}',size=11,va='center')
  ratio=sx['mean']/sy['mean']
  b.set_title(f'定常の世界更新平均：VTLXX / UGK! = {ratio:.2f}倍',loc='left',size=13,weight='bold')
finish(fig,'世界更新の実行費用  |  VTLXX vs UGK!','正式NES ROM・共通の消費入力/更新番号・NTSC固定Mesen実測。描画とカメラ計算は除外。',
'世界のみ：VTLXX game JSR→RTS（NMI中断分除外）、UGK! game_tick JSR→RTSからproject_camera分を除外。95%点は線形補間。初回/再開は別。','ug05-world-cycles.png')

fig=plt.figure(figsize=(14,8.5))
gs=fig.add_gridspec(2,2,left=.125,right=.97,top=.865,bottom=.135,wspace=.30,hspace=.60,height_ratios=[1,1.1])
# Frame cadence: startup vs steady, labeled rows. Separate the synthetic rates.
ax=fig.add_subplot(gs[0,:]);ax.axis('off')
cols=['版','勝利 第1更新','勝利 定常426','敗北 第1更新','敗北 定常232','再プレイ初回','再プレイ定常']
# main/replay frame counts must be read from data, not hardcoded.
for i,(d,k) in enumerate(zip(sets,('win','loss'))):
  so=summary[k]['steady_intervals']
  r=summary[k]['replay_steady_intervals']
  ri=summary[k]['replay_first_interval']
  print(k,summary[k]['first_interval'],{z:so[0].count(z) for z in set(so[0])},{z:so[1].count(z) for z in set(so[1])},ri)
def cadence_text(vals):
  vs=set(vals)
  return f'全{next(iter(vs))}f' if len(vs)==1 else ' / '.join(f'{v}f×{vals.count(v)}' for v in sorted(vs))
cell=[]
for side in range(2):
  q=[]
  for k in ('win','loss'):
    ss=summary[k]
    q+=[f'{ss["first_interval"][side]}f',cadence_text(ss['steady_intervals'][side])]
  ri=[summary[k]['replay_first_interval'][side] for k in ('win','loss')]
  q+=[f'{ri[0]}f / {ri[1]}f',cadence_text(sum([summary[k]['replay_steady_intervals'][side] for k in ('win','loss')],[]))]
  cell.append([('VTLXX','UGK!')[side]]+q)
tab=ax.table(cellText=cell,colLabels=cols,cellLoc='center',bbox=[0,.05,1,.76],colWidths=[.095,.14,.14,.14,.14,.17,.175])
tab.auto_set_font_size(False);tab.set_fontsize(13)
for (r,c),cellx in tab.get_celld().items():
  cellx.set_edgecolor('#dce4ec')
  if r==0: cellx.set_facecolor('#e9eff4')
  elif c==0: cellx.set_facecolor(OLD if r==1 else NEW);cellx.get_text().set_color('white')
  else: cellx.set_facecolor('white')
ax.set_title('実画面の公開間隔（初期画面→第1更新だけは同期を含む）',loc='left',weight='bold')
# VBlank: same observed last PPU write to boundary, including natural and synthetic separately.
b=fig.add_subplot(gs[1,0]);groups=['自然勝利','自然敗北','人工同時負荷','人工右面敗北']
old=[summary['win']['vblank'][0],summary['loss']['vblank'][0],synth[0]['vblank_old'],synth[1]['vblank_old']]
new=[summary['win']['vblank'][1],summary['loss']['vblank'][1],synth[0]['vblank_new'],synth[1]['vblank_new']]
y=np.arange(4)
b.barh(y-.17,old,.30,color=OLD,label='VTLXX');b.barh(y+.17,new,.30,color=NEW,label='UGK!')
b.axhline(1.5,color='#bac4d0',linestyle='dashed',lw=1);b.set_yticks(y,groups);b.invert_yaxis()
b.set_xlim(0,max(old+new)*1.22);b.grid(axis='x');b.xaxis.set_major_formatter(fmt)
for i,(a,z) in enumerate(zip(old,new)):
  b.text(a+max(old+new)*.016,i-.17,f'{a:,}',va='center',size=11)
  b.text(z+max(old+new)*.016,i+.17,f'{z:,}',va='center',size=11)
b.set_title('VBlank最小余裕（cycles）',loc='left',weight='bold')
b.set_xlabel('最後のPPU書込みから終了まで（cycles）',size=11)
c=fig.add_subplot(gs[1,1]);ss=['同時負荷','右面敗北'];yy=np.arange(2);a=[v['world_old'] for v in synth];z=[v['world_new'] for v in synth]
c.barh(yy-.18,a,.30,color=OLD);c.barh(yy+.18,z,.30,color=NEW)
c.set_yticks(yy,ss);c.invert_yaxis();c.set_xlim(0,max(a+z)*1.32);c.grid(axis='x');c.xaxis.set_major_formatter(fmt)
for i,(p,q) in enumerate(zip(a,z)):
  c.text(p+max(a+z)*.017,i-.18,f'{p:,}',va='center',size=12)
  c.text(q+max(a+z)*.017,i+.18,f'{q:,}',va='center',size=12)
c.set_xlabel('同じ限定状態の世界更新 CPU cycles',size=11)
c.set_title('人工条件（世界更新のみ）',loc='left',weight='bold')
fig.text(.78,.90,'● VTLXX',color=OLD,weight='bold');fig.text(.895,.90,'● UGK!',color=NEW,weight='bold')
finish(fig,'画面公開と描画期限  |  VTLXX vs UGK!','固定NTSC、正式NES ROMの実測。初回同期、定常公開、自然入力、人工状態を分離。',
'注：初回は表示初期化から更新までの同期を含む。人工限定の公開間隔は別報告。余裕はPPU期限の共通測定点で、旧commit余裕とは異なる。','ug05-frame-vblank.png')
