"""Plot the two routed DEF paths at the original M4 marker and measured SPEF loads."""
from pathlib import Path
from sys import argv
import csv
import json
import mmap
import re
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt,font_manager as fm
from matplotlib.patches import Rectangle
from matplotlib.lines import Line2D

data=Path(__file__).resolve().parent/'measured'
ref=json.loads((data/'rc.json').read_text())
rows=list(csv.DictReader((data/'rc.csv').open()))
assert len(rows)==10 and ref['source_wire_cap_lower']==10
def check(def_file,original):
    with open(def_file,'rb') as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as m:
        assert m.find(b'NEW M4 24 + SHAPE DRCFILL ( 22914 67230 ) ( 22998 67230 )')>=0
        i=m.find(b'    - net326 ( ')
        assert i>0
        wire=m[i:m.find(b';\n',i)].decode()
        x=22833 if original else 22761
        assert f'M3 ( {x} 67116 ) ( * 67260 )' in wire
        assert f'M4 ( {x} 67116 )' in wire
        assert all(f'M3 ( {x} {y} ) VIA34' in wire for y in (67116,67260))
        assert re.search(r'M4 \( \d+ 67260 \) \( '+str(x)+r' \* \)',wire)
        ends=[int(v) for v in re.findall(r'M4 \( '+str(x)+r' 67260 \) RECT \( \d+ -12 (\d+) 12 \)',wire)]
        assert ends==([53,82] if original else [])
        assert ('M3 ( 22761 67260 ) ( * 69003 )' in wire)==original
        return x, x+max(ends+[20])
old,new=check(argv[1],True),check(argv[2],False)
reg=fm.FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
bold=fm.FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc')
ink='#132c46';hint='#405972';rule='#d2dee9';teal='#087e72';blue='#2d64a9';red='#c23f2a';violet='#6b51b3';gold='#dc8d20'
fig=plt.figure(figsize=(13.8,8.55),facecolor='white')
def label(x,y,text,size=11,color=ink,strong=False,**kw):
    fig.text(x,y,text,fontsize=size,color=color,fontproperties=bold if strong else reg,**kw)
label(.04,.945,'weight_stage_ctl     /     ASAP7     /     10개 버퍼를 추가한 재배선 결과',12,teal,True)
label(.04,.886,'신호선과 전원선의 간격을 확보하고 기존 구동단의 부하를 나눴습니다',21,ink,True)
label(.04,.844,'net326의 동일한 영역을 같은 축척으로 표시했습니다. 비교에 필요한 배선과 VDD 연결부만 표시합니다.',11.5,hint)
for j,(xx,end) in enumerate([old,new]):
    x0=.04+.487*j
    label(x0,.782,('기존 배선    ·    M4 세로 간격 6 nm' if not j else '재배선    ·    M4 가로 간격 133 nm'),14,red if not j else teal,True)
    ax=fig.add_axes([x0,.531,.432,.225])
    ax.set_xlim(22668,23046);ax.set_ylim(67083,67330)
    ax.set_aspect('equal',adjustable='datalim')
    ax.set_xlim(22668,23046)
    ax.set_ylim(67078,67325)
    ax.set_xticks([]);ax.set_yticks([])
    ax.set_facecolor('#f1f6fa')
    for spine in ax.spines.values():spine.set_color(rule)
    def box(l,b,r,t,c):
        ax.add_patch(Rectangle((l,b),r-l,t-b,facecolor=c,edgecolor='none'))
    box(22914,67218,22998,67242,gold)
    box(xx-9,67099,xx+9,67277,violet)
    box(xx-20,67104,23500,67128,blue)
    box(22000,67248,end,67272,blue)
    def via(x,y):box(x-9,y-12,x+9,y+12,ink)
    if not j:
        box(22752,67272,22770,67500,violet)
        via(22761,67260)
    for y in (67116,67260):via(xx,y)
    ax.text(22956,67230,'VDD',ha='center',va='center',color=ink,size=9,weight='bold')
    if not j:
        ax.add_patch(plt.Circle((22914.5,67245),21,fc='none',ec=red,lw=2))
        ax.annotate('6 nm',(22915,67268),(22970,67295),color=red,weight='bold',ha='center',arrowprops={'arrowstyle':'-','color':red})
    else:
        ax.plot([end,end],[67245,67190],color=teal,lw=.9)
        ax.plot([22914,22914],[67211,67190],color=teal,lw=.9)
        ax.annotate('',(22914,67194),(end,67194),arrowprops={'arrowstyle':'<->','color':teal,'linewidth':1.5,'shrinkA':0,'shrinkB':0})
        ax.text((22914+end)/2,67167,'133 nm',ha='center',color=teal,weight='bold')
    ax.plot([22628,22678],[67145,67145],color=ink,lw=1.5)
    ax.text(22653,67160,'50 nm',color=hint,size=8,ha='center')
    ax.text(xx,67292,'M3',color=violet,ha='center',weight='bold',fontsize=9)
for x,txt,c in [(.04,'M3 신호',violet),(.145,'M4 신호',blue),(.25,'V3 비아',ink),(.355,'M4 전원',gold)]:
    fig.add_artist(Rectangle((x,.493),.011,.014,transform=fig.transFigure,color=c))
    label(x+.016,.491,txt,10,hint)
label(.527,.491,'M3 위치    22.833 → 22.761 µm      /      왼쪽으로 72 nm 이동',10,hint)
fig.add_artist(Line2D([.04,.959],[.463,.463],transform=fig.transFigure,color=rule))
label(.04,.411,'기존 구동단 10개의 배선 용량',15,ink,True)
label(.04,.365,'343.02 → 225.85 fF    (−34.2%)',16,teal,True)
label(.04,.304,'버퍼의 출력 분기    144.73 fF',11.5,hint)
label(.04,.257,'전체 20개 연결망    370.58 fF    (+8.0%)',11.5,ink,True)
label(.04,.196,'상세 배선 위반    959 → 91 → 55 → 7 → 7 → 0건',10.5,hint)
label(.04,.150,'추출 회로에서 부하 91개 연결 확인',10.5,hint)
ax=fig.add_axes([.409,.174,.545,.239])
for n,(k,c,lbl) in enumerate([('original_fF','#a2b5c7','기존'),('source_fF',teal,'수정 후')]):
    ax.bar([i+(n-.5)*.36 for i in range(10)],[float(r[k]) for r in rows],width=.34,color=c,label=lbl)
ax.spines[['top','left','right']].set_visible(False);ax.spines['bottom'].set_color(rule)
ax.set_xticks(range(10),[r['net'][3:] for r in rows],fontsize=9)
ax.set_ylim(0,47);ax.set_yticks([0,10,20,30,40])
ax.tick_params(colors=hint,length=0,pad=5)
ax.grid(axis='y',color=rule,alpha=.7);ax.set_axisbelow(True)
ax.set_ylabel('fF',color=hint,rotation=0,labelpad=12)
ax.legend(loc='upper right',bbox_to_anchor=(1.01,1.19),ncols=2,frameon=False,prop=reg)
label(.628,.107,'신호망 번호',10,hint)
label(.04,.04,'자료    OpenROAD DEF 및 OpenRCX SPEF    |    핀 자체 용량 제외    |    전이 시간과 최종 승인 여부는 별도 검사 필요',10,hint)
fig.savefig(argv[3],dpi=150)
