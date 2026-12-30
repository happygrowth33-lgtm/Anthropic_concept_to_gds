"""Plot a real path from the placed and routed database. SRAM footprints come from LEF."""
from pathlib import Path
import json,sys
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt,font_manager
from matplotlib.patches import Rectangle
from matplotlib.lines import Line2D
f=Path(__file__).resolve().parent/'measured'
m=json.loads((f/'geometry.json').read_text())
r=m['target']
assert r['net']=='net70663' and r['endpoint']=='dl_d_o[913]'
fig=plt.figure(figsize=(13.4,8.25),facecolor='white')
font=font_manager.FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
ink='#102c43';note='#435c71';green='#007b70';purple='#7040ad';teal='#08747a'
palette={'M2':'#996009','M3':'#c14f7a','M4':'#2453a8','M5':'#be4625','M6':purple,'M7':teal}
def label(a,b,t,size,col=ink,**kw):
 fig.text(a,b,t,color=col,fontsize=size,fontproperties=font,**kw)
label(.045,.943,'npu_act_seg    /    ASAP7    /    TT    /    1 GHz',12,green)
label(.045,.889,'데이터 입력 913번의 마지막 배선 구간',22)
label(.045,.846,'배선 완료본의 net70663을 확대했습니다. 회색 사각형은 LEF에서 읽은 SRAM 외곽입니다.',12,note)
for i,(anchor,xx,yy) in enumerate([([.038,.153,.189,.61],(0,243.648),(0,743.04)),([.283,.153,.335,.61],(70,241),(350,576))]):
 ax=fig.add_axes(anchor);ax.set_xlim(*xx);ax.set_ylim(*yy);ax.set_aspect('equal')
 ax.set_facecolor('#f9fbfd')
 for v in ax.spines.values():v.set_color('#b8cbd8')
 for x,y in m['sram_locs_nm']:
  ax.add_patch(Rectangle((x/1e3,y/1e3),53.136,88.128,facecolor='#e2eaf2',edgecolor='#c7d8e8',lw=.6))
 for l,x,y,u,v in m['route_nm']:
  ax.plot([x/1e3,u/1e3],[y/1e3,v/1e3],color=palette[l],lw=2.4 if i else 1.5,solid_capstyle='round',zorder=4)
 if not i:
  ax.add_patch(Rectangle((70,350),171,226,facecolor='none',edgecolor='#243c51',lw=1.2,ls='--'))
  ax.set_xticks([0,120,240]);ax.set_yticks([0,180,360,540,720])
 else:
  ax.set_xticks([80,120,160,200,240]);ax.set_yticks([360,400,440,480,520,560])
  for (x,y),s,off in [(r['src_nm'],'wire70663',(-18,-19)),(r['dst_nm'],'dl_d_o[913]',(23,-14))]:
   ax.plot(x/1e3,y/1e3,'o',color=ink,markersize=7,markeredgecolor='white',zorder=6)
   ax.annotate(s,(x/1e3,y/1e3),xytext=off,textcoords='offset points',fontsize=10,color=ink,ha='center',weight='bold')
  u,v=m['candidate_nm']
  ax.plot(u/1000,v/1000,marker='D',ms=8,color='#ffffff',mec=teal,mew=2,zorder=6)
  ax.annotate('버퍼 후보지',(u/1e3,v/1e3),xytext=(0,12),textcoords='offset points',fontsize=10,ha='center',fontproperties=font,color=teal)
 ax.tick_params(length=0,labelsize=8.8,pad=6,colors=note);ax.set_xlabel('X  (µm)',fontsize=9,color=note,labelpad=5)
label(.075,.783,'전체 배치',13);label(.33,.783,'선택 구간 확대',13)
label(.66,.766,'배선 길이',11,note);label(.66,.711,'368.79 µm',22)
label(.66,.663,'셀 원점 간 직각 거리   233.23 µm',11,note)
label(.66,.622,'추가 거리   +135.56 µm',12,'#aa3f1c')
label(.66,.551,'비아 139개    ·    추출 용량 69.65 fF',11,ink)
label(.66,.501,'신호 전환 시간   776.8 ps',12,ink)
label(.66,.461,'허용 한도   320.0 ps',11,note)
label(.66,.397,'금속층별 배선 길이',12)
for i,k in enumerate(['M5','M4','M7','M6','M2','M3']):
 x=.666+.151*(i%2);y=.351-.047*(i//2)
 fig.add_artist(Line2D([x,x+.015],[y,y],lw=3.2,color=palette[k],transform=fig.transFigure))
 label(x+.022,y-.006,k+'   {:.2f} µm'.format(r['layers_nm'][k]/1000),10,note)
label(.66,.179,'◇  버퍼 후보지  (126.25, 469.53) µm',10.5,teal)
label(.045,.041,'좌표 단위는 µm입니다. 실선은 현재 배선입니다. 후보지는 변경 전 GDS와 구분해 표시했으며 새 배선의 길이와 타이밍은 아직 확정되지 않았습니다.',10,note)
fig.savefig(sys.argv[1],dpi=int(sys.argv[2]))
