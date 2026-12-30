"""Plot comparable post-timing-repair congestion markers on the same coordinates."""
from pathlib import Path
import re,gzip,json,sys
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt,font_manager as fm
from matplotlib.patches import Rectangle
from matplotlib.lines import Line2D
d=Path(__file__).resolve().parent/'measured'
v=json.loads((d/'cugr.json').read_text())
floor=json.loads((d/'comparison.json').read_text())
font=fm.FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
bold=fm.FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc')
ink='#102941';note='#465e71';red='#BF3915';blue='#2b5aa1';green='#00796b';rule='#c1d2e0'
fig=plt.figure(figsize=(14,8.55),facecolor='white')
def label(x,y,t,size=11,c=ink,strong=False,**kw):
    fig.text(x,y,t,color=c,fontsize=size,fontproperties=bold if strong else font,**kw)
label(.044,.939,'npu_hbm_end    /    ASAP7    /    1 GHz                         타이밍 보정 후 전역 배선 비교',12,green,True)
label(.044,.877,'오른쪽 경계의 혼잡은 줄고, 안쪽 수평 배선의 혼잡은 늘었습니다',20,ink,True)
label(.044,.826,'원본과 대안의 외부 핀 10,058개는 동일합니다. 회색 사각형은 SRAM입니다.',11.5,note)
label(.679,.826,'●  M4 혼잡 지점',11.5,red,True)
label(.814,.826,'●  다른 층의 혼잡 지점',11.5,blue,True)
for k,y0,label0 in [('stagger',.479,'기존 배치'),('inset',.135,'오른쪽 여유 확대안')]:
    a=floor[k]
    data=gzip.open(d/(k+'-congestion_post_repair_timing.rpt.gz'),'rt').read()
    pts=[((float(x)+float(p))/2,(float(y)+float(q))/2,ly) for x,y,p,q,ly in re.findall(r'bbox = \(([-\d.]+), ([-\d.]+)\) - \(([-\d.]+), ([-\d.]+)\) on Layer (M[1-7])',data)]
    assert len(pts)==v[k]['post_repair_markers']['positions']
    label(.05,y0+.25,f"{label0}     ·     오른쪽 여유 {a['east_um']:.2f} µm",12,ink,True)
    ax=fig.add_axes([.049,y0,.562,.238])
    ax.set_xlim(0,243.648);ax.set_ylim(0,64.8);ax.set_aspect('equal')
    ax.set_facecolor('#f9fbfd')
    for box in a['srams']:
        x,y,p,q=box['bounds']
        ax.add_patch(Rectangle((x,y),p-x,q-y,facecolor='#dbe6ee',edgecolor='#b4c9d9',lw=.45))
    ax.axvspan(239.648,243.648,color='#96d9c7')
    for m4,c in [(False,blue),(True,red)]:
        dots=[(x,y) for x,y,layer in pts if (layer=='M4')==m4]
        ax.scatter(*zip(*dots),s=2.6,linewidth=0,color=c,alpha=.48)
    ax.axvspan(140,180,facecolor='none',edgecolor=ink,ls='--',lw=1)
    ax.set_xticks([0,40,80,120,140,180,200,240]);ax.set_yticks([0,30,60]);ax.tick_params(labelsize=9,colors=note,length=3)
    if k=='inset':ax.set_xlabel('x  (µm)',color=note,fontsize=9,labelpad=1)
    ax.set_ylabel('y  (µm)',color=note,fontsize=9)
    for edge in ax.spines.values():edge.set_color(rule)
def cells(k):
    m=v[k]['post_repair_markers'];h=v[k]['after_repair']
    return [m['east_4um'],sum(m['m4_x_20um'][q] for q in ('140','160')),m['positions'],h['peak'],h['total']]
s,t=cells('stagger'),cells('inset')
for i,n in enumerate(['비교 항목','오른쪽 끝 4 µm','점선 안 M4','전체 혼잡 지점','단일 최대 초과량','전체 초과량']):
    y=.733-i*.066
    label(.645,y,n,11.5,ink if not i else note,not i)
    for arr,caption,x in [(s,'기존',.873),(t,'대안',.96)]:
        val=caption if i==0 else (f'{arr[i-1]:,}' if i<4 else f'{arr[i-1]:,.2f}')
        c=ink if arr is s or i==0 else (red if t[i-1]>s[i-1] else green)
        label(x,y,val,11.5,c,not i or arr is t,ha='right')
fig.add_artist(Line2D([.646,.959],[.371,.371],transform=fig.transFigure,color=rule,lw=1))
label(.645,.306,'점선 영역은 x = 140~180 µm입니다.',11,note)
label(.645,.25,'대안은 수직 초과량이 50.9% 줄고',11.5,green,True)
label(.645,.203,'수평 초과량이 26.1% 늘었습니다.',11.5,red,True)
label(.645,.136,'전체 초과량은 13.7% 증가했습니다.',11.5,ink,True)
label(.044,.029,'혼잡 지점은 전역 배선 보고서의 위치 표식입니다. 초과량은 CUGR의 배선과 비아 수요가 용량을 넘은 양입니다. 상세 배선 위반은 별도로 검사합니다.',10,note)
fig.savefig(sys.argv[1],dpi=int(sys.argv[2]))
