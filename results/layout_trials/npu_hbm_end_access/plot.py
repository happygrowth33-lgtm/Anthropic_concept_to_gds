"""Draw two independent CTS layouts. Markers are shown ONLY on the routed candidate."""
from pathlib import Path
import json,sys,re,gzip
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt, font_manager as fm
from matplotlib.patches import Rectangle
from matplotlib.lines import Line2D
d=Path(__file__).resolve().parent/'measured'
m=json.loads((d/'comparison.json').read_text());a=m['stagger'];b=m['inset']
assert m['all_io_identical'] and a['placement_checked'] and b['placement_checked']
report=m['stagger_marker_snapshots']['6']
with gzip.open(d/'5_route_drc.rpt-5.rpt.gz','rt') as f:
    dots=[((float(l)+float(r))*.5,(float(d)+float(u))*.5) for l,d,r,u in re.findall(r'bbox = \(([\d.]+), ([\d.]+)\) - \(([\d.]+), ([\d.]+)\)',f.read())]
assert len(dots)==report['markers']==3226
ink='#102941';note='#4B6377';blue='#4061A0';green='#00796B';red='#CA4828';rule='#C8D6E1'
kr=fm.FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
bold=fm.FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc')
fig=plt.figure(figsize=(14,8.1),facecolor='white')
def label(x,y,s,size=12,c=ink,b=False,**kw):
    fig.text(x,y,s,color=c,fontsize=size,fontproperties=bold if b else kr,**kw)
label(.04,.935,'npu_hbm_end    /    ASAP7    /    1 GHz                            클록 트리 완료 시점의 배치 비교',12,green,True)
label(.04,.867,'오른쪽 경계와 SRAM 사이의 여유를 11.66 µm 늘린 배치안',22,ink,True)
label(.04,.818,'두 안 모두 배치 검사를 통과했습니다. 외부 핀 10,058개의 위치와 층은 동일합니다.',12,note)
for i,(data,bottom,caption) in enumerate([(a,.482,'기존 배치   ·   6차 상세 배선 위반 위치'),(b,.113,'대안 배치   ·   SRAM 위치 조정')]):
    label(.046,bottom+.269,caption,13,ink,True)
    ax=fig.add_axes([.045,bottom,.56,.24])
    ax.set_xlim(0,243.648);ax.set_ylim(0,64.8);ax.set_aspect('equal')
    ax.set_facecolor('#FAFCFE')
    for box in data['srams']:
        x,y,u,v=box['bounds']
        col='#BFD3E3' if y>30 else '#9FBCCD'
        ax.add_patch(Rectangle((x,y),u-x,v-y,fc=col,ec='#6A8FA7',lw=.65))
    right=243.648-data['east_um']
    ax.axvspan(right,243.648,color='#C6E8DF',alpha=1)
    if not i:
        ax.scatter(*zip(*dots),color=red,edgecolors='none',s=3.1,alpha=.50,zorder=5)
    else:
        ax.annotate('',xy=(243.648,46),xytext=(right,46),arrowprops=dict(arrowstyle='<->',color=green,lw=1.2))
        ax.text(236.5,32,'14.26',color=green,ha='center',va='center',fontsize=8,weight=600,rotation=90)
    ax.set_xticks([0,40,80,120,160,200,240]);ax.set_yticks([0,30,60])
    ax.tick_params(labelsize=9,colors=note,length=3)
    for side in ax.spines.values():side.set_color(rule)
    ax.set_xlabel('x  (µm)',color=note,fontsize=9,labelpad=1.5)
label(.656,.75,'오른쪽 끝 4 µm에서 발생한 위반',13,ink,True)
label(.656,.682,f"{report['last_4um']:,}건  /  {report['markers']:,}건",19,red,True)
label(.656,.635,'6차 상세 배선의 중간 집계입니다.',11,note)
fig.add_artist(Line2D([.656,.962],[.588,.588],transform=fig.transFigure,color=rule,lw=1))
for j,(name,u,v) in enumerate([('항목','기존','대안'),('여유 폭 (µm)',f"{a['east_um']:.2f}",f"{b['east_um']:.2f}"),('셋업 여유 (ps)',f"{a['cts_worst_max_ps']:+.2f}",f"{b['cts_worst_max_ps']:+.2f}"),('배선 길이 추정 (mm)',f"{a['hpwl']['all_um']*.001:.1f}",f"{b['hpwl']['all_um']*.001:.1f}"),('홀드 위반 (건)','0','0')]):
    h=.533-j*.063;label(.656,h,name,11.5,ink if not j else note,j==0)
    label(.883,h,u,11.5,ink,j==0,ha='right');label(.958,h,v,11.5,green,True,ha='right')
label(.656,.178,'대안의 전체 예상 배선 길이는 2.1% 늘고,',11.5,note)
label(.656,.131,'오른쪽 핀 연결망은 5.0% 늘어납니다.',11.5,note)
label(.04,.027,'파란색은 SRAM, 녹색은 오른쪽 여유 공간입니다. 배선 길이는 핀을 감싸는 사각형의 가로와 세로 길이를 더한 추정치입니다. 대안의 상세 배선 결과는 아직 없습니다.',10,note)
fig.savefig(sys.argv[1],dpi=int(sys.argv[2]))
