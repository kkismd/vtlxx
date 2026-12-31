#!/usr/bin/env python3
"""Plot #1377 against the frozen #1363 paired observations.
Natural join is strict on episode/ordinal/consumed input/world comparison.
Artificial conditions are reported separately, never in natural summaries.
"""
import argparse, csv
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ticker import StrMethodFormatter

here = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("--old", type=Path, default=here.parent/"issue-1363"/"paired.csv")
ap.add_argument("--win", type=Path, default=here/"natural-win.csv")
ap.add_argument("--loss", type=Path, default=here/"natural-loss.csv")
ap.add_argument("--out", type=Path, default=here)
ap.add_argument("--font", default="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
a=ap.parse_args()
def read(p):
    with p.open(newline="",encoding="utf8") as f:
        return [{k:int(v) if v.lstrip("-").isdigit() else v for k,v in r.items()}
                for r in csv.DictReader(f)]
old=read(a.old)
assert len(old)==672
pairs={}
for route,path,count in (("win",a.win,427),("loss",a.loss,233)):
    new=read(path)
    assert len(new)==count+6
    for ep,scene,n in (("natural",2,count),("replay",5,6)):
        b=[r for r in old if r["route"]==route and r["episode"]==ep]
        c=[r for r in new if r["scene"]==scene]
        assert len(b)==len(c)==n
        assert [r["tick"] for r in b]==[r["tick"] for r in c]==list(range(1,n+1))
        for o,z in zip(b,c):
            assert all(o[k]==z[k] for k in ("pad","prev","camera","window"))
            assert o["vt_world_irq"]==o["ug_world_irq"]==z["nmi_during_game"]==0
            assert o["ug_world"]==z["world"]
            assert z["frame_delta"]==1 and z["vblank"]>=0
        pairs[route,ep]=(b,c)
def arr(rows,k): return np.asarray([r[k] for r in rows],dtype=int)
def stats(v): return np.mean(v),np.median(v),np.percentile(v,95),np.max(v)
def nat(r): return pairs[r,"natural"]
def combined(): return tuple(sum([v[i] for v in pairs.values()],[]) for i in range(2))
font_manager.fontManager.addfont(a.font)
jp=font_manager.FontProperties(fname=a.font)
plt.rcParams.update({"font.family":jp.get_name(),"font.size":12,"axes.unicode_minus":False,
"figure.facecolor":"#f7fafc","axes.facecolor":"white","axes.spines.top":False,
"axes.spines.right":False,"axes.edgecolor":"#b8c4cf","text.color":"#192f46",
"grid.color":"#e2e8f0","axes.axisbelow":True,"savefig.facecolor":"#f7fafc"})
VT="#687d99";UG="#d99739";C1="#128681"
COLORS=(VT,UG,C1);LABELS=("VTLXX 保存版","UGK! 改善前","UGK! C1")
def finish(fig,name,title,sub,footer):
    fig.text(.055,.952,title,fontsize=23,fontweight="bold")
    fig.text(.055,.917,sub,fontsize=12,color="#49627d")
    fig.text(.055,.025,footer,fontsize=10,color="#49627d")
    fig.savefig(a.out/name,dpi=165)
    plt.close(fig)
a.out.mkdir(parents=True,exist_ok=True)
fig=plt.figure(figsize=(14,9))
gs=fig.add_gridspec(2,2,left=.085,right=.97,top=.86,bottom=.11,wspace=.28,hspace=.48,height_ratios=[1.25,1])
for j,(route,name) in enumerate((("win","自然勝利"),("loss","自然敗北"))):
    o,n=nat(route);v0=arr(o,"vt_world");v2=arr(n,"world")
    ax=fig.add_subplot(gs[0,j]);xx=np.arange(1,len(o)+1)
    ax.plot(xx,v0,color=VT,label=LABELS[0],lw=1.2)
    ax.plot(xx,v2,color=C1,label="UGK! C1（改善前と一致）",lw=1.4)
    ax.set_ylim(0,20000);ax.set_xlim(1,len(o));ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.grid(axis="y");ax.set_xlabel("同じ消費入力の更新番号");ax.set_ylabel("世界更新 CPU cycles")
    ax.set_title(f"{name}｜{len(o)}更新",loc="left",fontweight="bold")
    ax.legend(loc="upper right",fontsize=10,frameon=False)
    b=fig.add_subplot(gs[1,j]);keys=("平均","中央値","95%点","最大"); aa=stats(v0);bb=stats(v2);y=np.arange(4)
    b.barh(y-.18,aa,height=.30,color=VT);b.barh(y+.18,bb,height=.30,color=C1)
    b.set_yticks(y,keys);b.invert_yaxis();m=max(aa[3],bb[3]);b.set_xlim(0,m*1.23)
    b.grid(axis="x");b.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    for i,(v,w) in enumerate(zip(aa,bb)):
        b.text(v+m*.019,i-.18,f"{v:,.0f}",va="center",fontsize=10)
        b.text(w+m*.019,i+.18,f"{w:,.0f}",va="center",fontsize=10)
    b.set_title(f"世界更新平均：VTLXX/C1 = {aa[0]/bb[0]:.2f}倍",loc="left",fontweight="bold")
finish(fig,"ug05-c1-world.png","世界更新の実行費用｜改善前の高速性を維持",
"VTLXX保存版とC1を同一消費入力で比較。自然660＋再プレイ12更新で、UGK!世界更新費用は改善前と全件一致。",
"共通区間：game JSR→RTS / game_tick JSR→RTSからproject_cameraを除外。NMI中断0。カメラ・描画・待機は別。")
fig=plt.figure(figsize=(14,9.5))
gs=fig.add_gridspec(2,2,left=.135,right=.96,top=.87,bottom=.17,wspace=.32,hspace=.50,height_ratios=[1,1.2])
ax=fig.add_subplot(gs[0,:]);x=np.array([0,1]);width=.23
for j,(label,col) in enumerate(zip(LABELS,COLORS)):
    values=[]
    for route in ("win","loss"):
        o,c=nat(route)
        values.append(int([arr(o,"vt_lastppu_margin"),arr(o,"ug_lastppu_margin"),arr(c,"vblank")][j].min()))
    pos=x+(j-1)*width;ax.bar(pos,values,width*.85,color=col,label=label)
    for xx,y in zip(pos,values):ax.text(xx,y+36,f"{y:,}",ha="center",fontweight="bold")
ax.set_xticks(x,["自然勝利（427更新）","自然敗北（233更新）"]);ax.set_ylim(0,2040)
ax.set_ylabel("VBlank残り最小 (cycles)");ax.grid(axis="y")
ax.set_title("描画期限：VBlankの最小余裕",loc="left",fontweight="bold")
ax.legend(ncol=3,loc="upper center",frameon=False)
o,n=combined();b=fig.add_subplot(gs[1,0])
vals=[arr(o,"ug_nmi_lastppu").max(),arr(n,"nmi_last_ppu").max(),arr(o,"ug_nmi_rti").max(),arr(n,"nmi_rti").max()]
y=np.arange(4);b.barh(y,vals,color=[UG,C1,UG,C1],height=.62)
b.set_yticks(y,["旧UGK→最後PPU","C1→最後PPU","旧UGK→RTI","C1→RTI"]);b.invert_yaxis()
b.set_xlim(0,max(vals)*1.21);b.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
b.grid(axis="x");b.set_xlabel("CPU cycles（NMI先頭起点）")
b.set_title("UGK! NMI最長時間",loc="left",fontweight="bold")
for i,v in enumerate(vals):b.text(v+max(vals)*.019,i,f"{v:,}",va="center")
c=fig.add_subplot(gs[1,1]);c.axis("off");cells=[]
for j,key in enumerate(("vt_frames","ug_frames","frame_delta")):
    row=[]
    for route in ("win","loss"):
        b,d=nat(route);v=arr(d if j==2 else b,key);assert all(v[1:]==1)
        row.append(f"{v[0]}f / {len(v)-1}件×1f")
    rr=[arr(pairs[r,"replay"][1 if j==2 else 0],key) for r in ("win","loss")]
    assert all(np.all(x[1:]==1) for x in rr)
    row.append(f"{rr[0][0]}f・{rr[1][0]}f / 10件×1f")
    cells.append([LABELS[j],*row])
tab=c.table(cellText=cells,colLabels=["版","勝利","敗北","再開"],loc="center",cellLoc="center",colWidths=[.25,.25,.25,.30])
tab.auto_set_font_size(False);tab.set_fontsize(10);tab.scale(1,2.2)
for (row,col),cell in tab.get_celld().items():
    cell.set_edgecolor("#d6e3eb")
    if row==0:cell.set_facecolor("#e8f0f5")
    elif col==0:cell.set_facecolor(COLORS[row-1]);cell.get_text().set_color("white")
    elif row==3:cell.set_facecolor("#e2f6f2")
c.set_title("公開間隔：初回 / 定常（実PPU境界）",loc="left",fontweight="bold")
c.text(.04,.05,"C1：全672更新が1フレーム",color=C1,fontsize=15,fontweight="bold",transform=c.transAxes)
fig.text(.135,.095,"列転送：1,020 → 504 cycles（2列、call/return含む）｜ NMIの短縮と初回公開の短縮は別の効果",
         fontsize=12,fontweight="bold",color="#24576b")
finish(fig,"ug05-c1-display.png","描画の余裕を回復し、初回公開も1フレームに",
"同一条件の実測。世界更新の費用は前図と同じ。VBlankの余裕とNMI全体・公開間隔を区別。",
"VBlank余裕は最後の期限付きPPU操作→VBlank終端。旧VTLXXは前景転送のためNMI時間を直接比較しない。人工条件は自然に合算しない。")
print("PASS strict paired 672; two PNGs")
