"""Render the natural-play ledgers; pass the #1305 evidence directory or an equivalent export."""
import csv
import sys
from pathlib import Path

evidence,output=map(Path,sys.argv[1:3])
def line(x1,y1,x2,y2,color,style=''):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" {style}/>'
def text(x,y,s,size=13,fill='#263740'):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}">{s}</text>'
svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 810 410" role="img" aria-labelledby="title desc">',
     '<title id="title">自然入力による勝利・敗北の全更新</title><desc id="desc">横軸は更新番号、縦軸は待機を除いたCPU cycles。自然勝利427、敗北233更新で公開間隔はすべて1フレーム。</desc>',
     '<rect width="810" height="410" rx="12" fill="#fafaf8"/>','<g font-family="system-ui, sans-serif">',
     text(25,30,'横長 MAZE WARS ｜ 自然入力の全更新',22),text(25,54,'横軸：ゲーム更新番号　縦軸：待機を除くCPU cycles　　破線：NTSC 1フレームの目安（29,780）',13)]
for mode,label,top,color in [('win','勝利',85,'#067664'),('loss','敗北',245,'#8651a6')]:
    with (evidence/(mode+'.csv')).open() as f:
        rows=[r for r in csv.DictReader(f) if r['game']=='1']
    n=len(rows);m=max(int(r['net']) for r in rows)
    assert all(r['interval']=='1' for r in rows)
    svg.append(text(25,top,label+'　'+str(n)+' / '+str(n)+' 更新が1フレーム　　最大 '+f'{m:,}'+' cycles',15,color))
    x=lambda t:70+(t-1)*700/426
    y=lambda cy:top+92-cy*76/30000
    for cy in [0,15000,29780]:
        svg.append(line(70,y(cy),770,y(cy),'#a4afb2','stroke-dasharray="4 4"' if cy==29780 else 'stroke-opacity=".42"'))
        svg.append(text(12,y(cy)+4,f'{cy:,}',11))
    pts=' '.join(f"{x(int(r['tick'])):.1f},{y(int(r['net'])):.1f}" for r in rows)
    svg.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.7" stroke-linejoin="round"/>')
    for t in [1,100,200,300,400,427]:
        svg.append(text(x(t)-5,top+110,str(t),10))
    svg.append(text(70,top+127,'上（16更新）→ 右、更新番号400から左（0始まり）（右・左区間は31更新ごとにA）' if mode=='win' else '右を保持。233更新目で終了。',12))
svg.extend([text(25,400,'限定同時負荷は別条件：36,842 cycles・2フレーム。自然経路の結果は全入力での保証ではありません。',13),'</g></svg>'])
output.write_text('\n'.join(svg)+'\n')
