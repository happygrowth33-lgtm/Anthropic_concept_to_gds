"""Draw real before/after DEF paths and measured wire capacitance on a rotated coordinate grid."""
import json
import re
from pathlib import Path
import sys
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt, font_manager as fm
from matplotlib.collections import LineCollection

data = Path(__file__).resolve().parent / 'measured'
report = json.loads((data / "metal.json").read_text())
regular = fm.FontProperties(fname="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
bold = fm.FontProperties(fname="/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")
ink,gray,teal,old,grid = "#102e47","#435e75","#00796c","#c45330","#d8e5ec"


def lines(route):
    segments, vias = [], []
    for part in re.split(r'\+ ROUTED |NEW ',route)[1:]:
        part = re.sub(r'RECT\s+\([^)]+\)', '', part)
        pts = re.findall(r'\( ([\d*]+) ([\d*]+)(?: \d+)? \)|(VIA\d+)',part)
        prev = None
        for x,y,via in pts:
            if via:
                vias.append(prev)
                continue
            pt = (float(y)/1000 if y != '*' else prev[0], float(x)/1000 if x != '*' else prev[1])
            if prev is not None:
                assert prev[0]==pt[0] or prev[1]==pt[1]
                segments.append((prev,pt))
            prev = pt
    return segments, vias


sources = {}
with Path(sys.argv[1]).open() as f:
    for line in f:
        if line.startswith(('    - net13768 ', r'    - u_dp.r1\[298\] ')):
            net = line.split()[1]
            while ';' not in line:
                line += next(f)
            sources[net] = line
            if len(sources) == 2:
                break

fig=plt.figure(figsize=(13.2,8.4), facecolor="white")
def label(x,y,text,size=11,c=ink,strong=False):
    fig.text(x,y,text,color=c,fontproperties=bold if strong else regular,fontsize=size)
label(.045,.943,"npu_rd_lane     /     ASAP7     /     배선 변경 시험",12,teal,True)
label(.045,.887,"두 신호를 상층 금속으로 옮겨 비아 218개를 줄였습니다",21,ink,True)
label(.045,.844,"1차 수정본과 M7 재배선 경로를 같은 좌표에 표시했습니다. 가로축은 칩의 Y 좌표, 세로축은 X 좌표이며 두 축의 축척은 다릅니다.",11,gray)
label(.685,.943,"●  1차 수정본",11,old,True)
label(.792,.943,"●  M7 경유 시험",11,teal,True)
for i,(net,v) in enumerate(report["nets"].items()):
    coords = (lines(sources[net]), lines(v["trial_wire"]))
    assert [len(cuts) for _,cuts in coords] == [v['old_vias'],v['new_vias']]
    title = ['클록 게이트 제어', 'SRAM 쓰기 데이터'][i]+'    ·    '+net.replace('\\','')
    top = .780 - .348*i
    label(.045,top,title,14,ink,True)
    change=100*(1-v['trial_fF']/v['original_fF'])
    label(.457,top,f"비아   {v['old_vias']} → {v['new_vias']}개",12,ink,True)
    label(.612,top,f"배선 용량   {v['original_fF']:.2f} → {v['trial_fF']:.2f} fF    (−{change:.1f}%)",12,teal,True)
    ax=fig.add_axes([.081,top-.248,.86,.215])
    ax.set_xlim([(328,433),(670,803)][i])
    ax.set_ylim([(.2,6.7),(1,17.6)][i])
    ax.set_yticks([[1,2,3,4,5,6],[3,6,9,12,15]][i])
    ax.set_facecolor('#f7fafc')
    ax.set_axisbelow(True)
    ax.grid(True, color=grid,lw=.65)
    ax.tick_params(colors=gray,labelsize=9,length=0,pad=5)
    for side in ax.spines.values():side.set_color(grid)
    ax.set_ylabel("X  (µm)",fontsize=9,color=gray)
    if i:
        for a,b in [(670,778.464),(781.920,803)]:
            ax.fill_between([a,b],7.344,17.6,color="#e6f1fa",edgecolor="none",zorder=0)
        ax.text(736.5,10.15,"SRAM 영역  ·  M1~M4 배선 제한",fontproperties=regular,ha="center",color=gray,fontsize=11)
        ax.text(736.5,13.35,"M7   /   X = 15.248 µm",ha='center',color=teal,fontsize=10)
    else:
        ax.text(380,1.94,"M7   /   X = 1.360 µm",ha='center',color=teal,fontsize=10)
    for j,(parts,cuts) in enumerate(coords):
        col=(old,teal)[j]
        ax.add_collection(LineCollection(parts,colors=col,linewidths=1.8,zorder=2+j))
        x,y=zip(*cuts)
        ax.scatter(x,y,s=10 if not j else 19, color=col,lw=.3,edgecolors="white",zorder=4+j)
    ax.text(1.008,-.09,"Y (µm)",fontsize=9,color=gray,transform=ax.transAxes)
label(.045,.066,"점은 비아 위치입니다. 겹친 비아는 한 점으로 보입니다. 배선 용량은 OpenRCX로 추출한 값이며 핀 자체 용량을 제외했습니다.",10,gray)
label(.045,.031,"단자 연결은 동일합니다. M7 수정본의 1 GHz 내부 셋업 여유는 TT +2.2 ps, FF +174.6 ps, SS −507.6 ps입니다.",10,gray)
fig.savefig(sys.argv[2], dpi=126)
