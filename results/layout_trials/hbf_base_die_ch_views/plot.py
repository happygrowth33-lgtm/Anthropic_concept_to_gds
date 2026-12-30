"""Render a to-scale crop from the captured pin and PDN tables."""
from pathlib import Path
import csv,sys,json
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt, font_manager
from matplotlib.patches import Rectangle
from matplotlib.lines import Line2D

def load(root,file):
    with (root/file).open() as f:return list(csv.DictReader(f,delimiter='\t'))

root=Path(__file__).resolve().parent/'measured'
before={r['pin']:int(r['y_nm']) for r in load(root,'routes.tsv')}
after={r['pin']:int(r['y_nm']) for r in load(root,'guarded/routes.tsv')}
pads=[tuple(int(p[k]) for k in ('x1','y1','x2','y2')) for p in load(root,'parent_m4.tsv') if p['kind']=='wire']
py=sorted((b+d)//2 for a,b,c,d in pads)
assert len(py)==887
# Pick an illustrative slice with both types of conflict and identical net names on the two sides.
candidates=[]
for idx,y in enumerate(py[:-8]):
    low=y-100;high=py[idx+7]+100
    pins=[p for p,v in before.items() if low<v<high]
    if set(pins)!={p for p,v in after.items() if low<v<high}:continue
    if not all(p.startswith('fw_data[') and low+28<=before[p]<=high-28 and low+28<=after[p]<=high-28 for p in pins):continue
    clear=[min(abs(before[p]-r) for r in py[idx:idx+8]) for p in pins]
    overlap=sum(v<24 for v in clear)
    spacing=sum(24<=v<48 for v in clear)
    if overlap and spacing:candidates.append((overlap+spacing,overlap,low,high,pins))
total,shorts,lo,hi,labels=max(candidates)
left,right=431052,432948
font=font_manager.FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
fig=plt.figure(figsize=(12.8,9.65),facecolor='#f6f8fb')
def text(x,y,s,size,color='#182b41',w='normal',align='left'):
    fig.text(x,y,s,fontsize=size,color=color,ha=align,va='center',fontproperties=font,weight=w)
text(.057,.949,'HBF    /    BASE DIE CHANNEL                                      M4    ·    ASAP7',11,'#12616c','bold')
text(.057,.894,'전원 접점을 피해 다시 정렬한 신호선',23,w='bold')
text(.057,.841,'1,425개 직선 연결의 전원 간섭이 276건에서 0건으로 줄었습니다. 두 그림은 같은 구간을 같은 축척으로 보여 줍니다.',12)
colors=['#cd4934','#007968']
for i,(locations,title) in enumerate(((before,'첫 정렬안'),(after,'전원망을 반영한 정렬안'))):
    x=.069+.485*i
    text(x,.78,title,15,w='bold')
    text(x+.381,.78,('표시 구간  %d건'%total) if not i else '표시 구간  0건',13,colors[i],align='right')
    ax=fig.add_axes([x,.199,.381,.552])
    ax.set(xlim=(left-190,right+90),ylim=(lo,hi),aspect='equal')
    ax.set_xticks([]);ax.set_yticks([]);ax.set_facecolor('white')
    for s in ax.spines.values():s.set_color('#ccd5df')
    for l,u in [(left,left+84),(right-84,right)]:
        ax.axvspan(l,u,color='#e8eef4')
    for a,b,c,d in pads:
        if lo>b or d>hi:continue
        ax.add_patch(Rectangle((a-24,b-24),c-a+48,d-b+48,facecolor='#f4e0b6',alpha=.68))
    count=0
    for name in labels:
        y=locations[name]
        near=min(abs(y-r) for r in py)<48
        color=colors[0] if near else '#17648b'
        count+=int(near)
        ax.add_patch(Rectangle((left,y-12),1896,24,facecolor=color,edgecolor='none'))
        ax.text(left-23,y,name[8:-1],va='center',ha='right',fontsize=9,color=color)
    for a,b,c,d in pads:
        if lo<=b and d<=hi:
            ax.add_patch(Rectangle((a,b),c-a,d-b,facecolor='#a46609',edgecolor='#8f5a0e',lw=.3))
    assert count==(0 if i else total)
    text(x,.177,'hbf_rd_core',10,'#475972')
    text(x+.381,.177,'hbf_dat',10,'#475972',align='right')
    text(x+.1905,.177,'간격 1.728 µm',10,'#475972',align='center')
for x,color,label in ((.057,'#17648b','신호선'),(.191,colors[0],'간섭 신호선'),(.359,'#a46609','M4 전원 접점'),(.541,'#f4e0b6','최소 간격 영역')):
    fig.patches.append(Rectangle((x,.117),.020,.011,transform=fig.transFigure,facecolor=color))
    text(x+.026,.122,label,10)
text(.057,.076,f'왼쪽 숫자는 fw_data 비트 번호입니다. 표시 범위는 Y = {lo/1000:.3f}–{hi/1000:.3f} µm이며, M4 폭은 24 nm입니다.',10,'#526580')
text(.057,.043,'M4 연결부 시험용 GDS와 동일한 좌표를 사용했습니다. 하위 블록 내부 배선과 전체 채널 검증은 별도로 진행합니다.',10,'#526580')
fig.savefig(sys.argv[1],dpi=150)
print('M4 crop',lo,hi,len(labels),'before',total,'after 0')
