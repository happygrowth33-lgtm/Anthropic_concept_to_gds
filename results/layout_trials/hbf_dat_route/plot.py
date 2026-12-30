"""Plot post-repair global-route markers on the measured SRAM outlines."""
from pathlib import Path
import json,csv,sys
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt, font_manager as fm
from matplotlib.patches import Rectangle
from matplotlib.lines import Line2D
d=Path(__file__).resolve().parent/'measured'
m=json.loads((d/'summary.json').read_text())
rows=list(csv.DictReader((d/'cells.csv').open()))
r=m['stages'][-1]
z=m['by_location']
assert r['markers']==len(rows)==969 and z['right']['markers']==731
ink='#0F2941';note='#4D6474';teal='#00736D';blue='#345DB7';red='#CB4B2D';grey='#E3ECF2';line='#B8C9D5'
kr=fm.FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
bold=fm.FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc')
fig=plt.figure(figsize=(14,8),facecolor='white')
def label(x,y,s,size=12,c=ink,b=False,**kw):
    fig.text(x,y,s,color=c,fontsize=size,fontproperties=bold if b else kr,**kw)
label(.042,.936,'hbf_dat    /    ASAP7    /    1 GHz                            전역 배선  ·  보정 4회 후',12,teal,True)
label(.042,.866,'혼잡 지점 969개 중 731개가 오른쪽 첫 SRAM 영역에 있습니다',22,ink,True)
label(.042,.82,'회색은 SRAM 경계입니다. 점은 각 혼잡 격자의 중심이며 실제 배선의 폭을 나타내지 않습니다.',12,note)
label(.048,.749,'블록 전체',13,ink,True)
label(.234,.749,'첫 번째 SRAM 쌍의 안쪽 경계',13,ink,True)
label(.603,.749,'혼잡 지점의 분포',13,ink,True)
for i,(rect,xlim,ylim) in enumerate([([.035,.16,.13,.55],(0,209.952),(0,803.52)),([.234,.16,.297,.55],(83,134),(150,273))]):
    ax=fig.add_axes(rect)
    ax.set_aspect('equal' if i==0 else 'auto')
    ax.set_xlim(*xlim);ax.set_ylim(*ylim);ax.set_facecolor('#FCFDFE')
    for macro in m['macros']:
        x,y,u,v=macro['bbox_um']
        ax.add_patch(Rectangle((x,y),u-x,v-y,fc=grey,ec=line,lw=.85))
    if not i:
        ax.add_patch(Rectangle((83,150),51,123,fc='none',ec=teal,lw=1.7,zorder=5));ax.set_xticks([0,210]);ax.set_yticks([0,200,400,600,800])
        ax.set_xlim(.0,210)
    else:
        ax.set_xticks([85,95,105,115,125]);ax.set_yticks([150,175,200,225,250,270])
        ax.axvspan(101.52,108.432,color='#E4F4EF',alpha=1)
        ax.text(104.976,161,'6.912\nµm',color=teal,ha='center',va='center',fontsize=10,weight=600)
    for region,color in [('left',blue),('right',red),('gap',teal),('other',note)]:
        part=[y for y in rows if y['region']==region]
        ax.scatter([float(y['x_um']) for y in part],[float(y['y_um']) for y in part],color=color,edgecolors='none',alpha=.72,s=3.5 if not i else 10)
    ax.tick_params(labelsize=9,colors=note,length=3)
    for side in ax.spines.values():side.set_color(line)
    ax.set_xlabel('x  (µm)',color=note,fontsize=10)
    if i:ax.set_ylabel('y  (µm)',color=note,fontsize=10)
for i,(region,name,color) in enumerate([('right','오른쪽 SRAM',red),('left','왼쪽 SRAM',blue),('gap','두 SRAM 사이',teal),('other','그 외 영역',note)]):
    n=z[region]['markers'];x=.606;y=.678-.059*i
    label(x,y,name,11.5,note)
    width=.135
    fig.add_artist(Rectangle((.734,y+.001),width,.015,transform=fig.transFigure,fc='#E9EFF2'))
    fig.add_artist(Rectangle((.734,y+.001),width*n/731,.015,transform=fig.transFigure,fc=color))
    label(.952,y,f'{n:,}개',11.6,color,True,ha='right')
fig.add_artist(Line2D([.605,.952],[.452,.452],transform=fig.transFigure,color=line,lw=.9))
label(.605,.39,'보정 후 배선 여유',13,ink,True)
for i,(k,v) in enumerate([('셋업','+63.0 ps'),('홀드','+35.5 ps'),('신호 전이 시간 위반','50건')]):
    label(.605,.333-i*.051,k,11.5,note)
    label(.952,.333-i*.051,v,12,teal if i!=2 else red,True,ha='right')
label(.605,.156,'M6에서 격자별 초과량의 73.6%가 관측됐습니다.',11.4,ink)
label(.042,.031,'OpenROAD 5_1_grt   ·   0.57 µm 격자   ·   보고서 초과량 1,099개, 같은 위치의 데이터베이스 초과량 1,097개   ·   상세 배선 검사 별도',10.5,note)
fig.savefig(sys.argv[1],dpi=int(sys.argv[2]))
