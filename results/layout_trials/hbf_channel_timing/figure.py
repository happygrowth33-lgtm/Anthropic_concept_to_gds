"""Plot placed gate centres and logical connections. No fabricated physical wires."""
import csv,json,sys
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt,font_manager
from matplotlib.patches import Rectangle
from matplotlib.ticker import MultipleLocator
d=Path(__file__).resolve().parent/'measured'
x=json.loads((d/'comparison.json').read_text())
assert x['move']['placement_checked']
font=font_manager.FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
text='#152D43';muted='#455d70';blue='#205aa4';teal='#087b72'
fig=plt.figure(figsize=(13.6,8.2),facecolor='white')
def label(x,y,s,sz,color=text,**style):
 fig.text(x,y,s,fontsize=sz,color=color,fontproperties=font,**style)
label(.06,.94,'HBF  /  hbf_base_die_ch     ·     1 GHz     ·     TT',12,blue)
label(.06,.878,'패리티 게이트 9개의 배치와 타이밍',22)
label(.06,.832,'같은 회로와 타이밍 제약에서 게이트 위치와 방향만 변경했습니다. 오른쪽은 이동 후 영역을 5배 확대한 그림입니다.',12,muted)
pts=list(csv.reader((d/'placement.tsv').open(),delimiter='\t'))
edges=[(1,3),(2,3)]+[(i,i+1) for i in range(3,9)]
for i,(key,base,color,ox,oy,step) in enumerate([('placed',.064,blue,480,2397,20),('move',.554,teal,522,2423,4)]):
 row=x[key]; var='상세 배치' if i==0 else '위치 조정 후  ·  5배 확대'
 label(base,.765,var,15,color)
 label(base,.718,'패리티 셋업 여유  {:+.2f} ps'.format(row['parity']['slack_ps']),13)
 label(base,.678,'내부 8개 연결의 HPWL 합계  {:,.2f} µm'.format(row['hpwl']['internal_8_nm']/1000),12,muted)
 ax=fig.add_axes([base+.024,.192,.348,.444])
 ax.set_xlim(ox,ox+4.5*step);ax.set_ylim(oy,oy+4*step);ax.set_aspect('equal')
 ax.xaxis.set_major_locator(MultipleLocator(step));ax.yaxis.set_major_locator(MultipleLocator(step))
 ax.set_xlabel('X (µm)',fontsize=10,color=muted);ax.set_ylabel('Y (µm)',fontsize=10,color=muted)
 ax.set_facecolor('#f5f8fc')
 for sp in ax.spines.values():sp.set_visible(False)
 ax.tick_params(axis='both',which='both',length=0,pad=7,labelsize=9,colors=muted)
 ax.grid(True,color='#dde6ee',linewidth=.75)
 coords={}
 for name,m,x1,y1,ori,m2,x2,y2,ori2 in pts:
  k=int(name[-2]); assert m==m2
  xx,yy=(x1,y1) if i==0 else (x2,y2)
  coords[k]=(int(xx)/1000+(.27 if k==8 else .324),int(yy)/1000+.135)
 if not i:ax.add_patch(Rectangle((522,2423),18,16,edgecolor=teal,lw=1.25,ls='--',facecolor='#c0e2db',alpha=.65))
 for p,q in edges:
  ax.plot(*zip(coords[p],coords[q]),lw=1.65,color=color,alpha=.7,zorder=2)
 for k,(px,py) in coords.items():
  ax.plot(px,py,'o',color=color,markersize=5.4,markeredgewidth=.55,markeredgecolor='white',zorder=3)
  off=({1:(12,4),2:(-12,-4),3:(10,8),4:(12,-5),5:(5,14),6:(-12,-6),7:(-7,11),8:(-13,-6),9:(-5,9)} if not i else {1:(4,12),2:(0,11),3:(4,-12),4:(1,12),5:(1,-12),6:(-2,11),7:(-5,-11),8:(0,10),9:(-4,-12)})[k]
  ax.annotate(str(k),(px,py),xytext=off,textcoords='offset points',ha='center',va='center',fontsize=9,color=color,weight='bold')
label(.06,.074,'점은 셀 중심이고 선은 논리 연결입니다. HPWL은 핀을 둘러싼 사각형의 가로와 세로를 합산한 배선 길이 추정치입니다.',11,muted)
label(.06,.035,'클록 트리 합성 전의 추정값입니다. 이동 후 채널 전체 최악 셋업 여유는 {:.2f} ps이며 하위 블록 2개는 임시 모델을 사용했습니다.'.format(x['move']['setup']['worst_ps']),11,muted)
fig.savefig(sys.argv[1],dpi=145)
