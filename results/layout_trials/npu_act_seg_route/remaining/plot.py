"""Plot the verified alternative placement, with coordinates in microns."""
from pathlib import Path
import csv,sys,json
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt,font_manager
from matplotlib.patches import Rectangle
root=Path(__file__).resolve().parent
src=root.parent/'measured'
assert 'COVERAGE_OK cells=3107 supplies=6214 loads=3133 reroute=6205 detached=3098 native_check=passed' in (root/'placement.log').read_text()
ram=json.loads((src/'geometry.json').read_text())['sram_locs_nm']
site=[[],[],[]]
pins=set()
for row in csv.reader((src/'expanded.tsv').open(),delimiter='\t'):
    site[0].append(((int(row[5])+270)/1000,(int(row[6])+135)/1000));pins.add(row[1])
width={'BUFx4':378,'BUFx5':432,'BUFx6f':540}
add=list(csv.DictReader((root/'candidate.tsv').open(),delimiter='\t'))
for r in add:
    i=2 if int(r['extra_nm'])>12000 else 1
    w=width[r['master'].split('_')[0]]
    site[i].append(((int(r['x'])+w/2)/1000,(int(r['y'])+135)/1000))
    pins.update(r['loads'].split(','))
assert len(pins)==3133 and [len(v) for v in site]==[2786,155,166] and len(ram)==32
font=font_manager.FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
fig=plt.figure(figsize=(13.5,8.4),facecolor='white')
ink='#112e45';note='#465e71';green='#007669';blue='#385bba';orange='#c34216'
def label(x,y,t,size,c=ink,**kw):fig.text(x,y,t,color=c,fontsize=size,fontproperties=font,**kw)
label(.047,.94,'npu_act_seg    /    ASAP7    /    TT    /    1 GHz',12,green)
label(.047,.883,'전이 위반 3,133개 핀에 대응하는 버퍼 3,107개 배치안',22)
label(.047,.839,'점은 버퍼 중심, 회색 사각형은 SRAM 외곽입니다. 확대도에서 SRAM 사이의 좁은 통로에 모인 버퍼를 볼 수 있습니다.',12,note)
box=(39,168,154,120)
for i,rect in enumerate([[.035,.139,.194,.619],[.281,.281,.365,.464]]):
    ax=fig.add_axes(rect)
    ax.set_facecolor('#f9fbfd')
    for spine in ax.spines.values():spine.set_color('#b8cbd8')
    ax.set_aspect('equal')
    if i:
        ax.set_xlim(box[0],box[0]+box[2]);ax.set_ylim(box[1],box[1]+box[3])
        ax.set_xticks([40,80,120,160,190]);ax.set_yticks([180,210,240,270])
    else:
        ax.set_xlim(0,243.648);ax.set_ylim(0,743.04)
        ax.set_xticks([0,120,240]);ax.set_yticks([0,180,360,540,720])
        ax.add_patch(Rectangle(box[:2],*box[2:],facecolor='none',edgecolor=ink,lw=1.1,ls='--',zorder=8))
    ax.tick_params(labelsize=9,colors=note)
    for x,y in ram:
        ax.add_patch(Rectangle((x/1000,y/1000),53.136,88.128,facecolor='#e2eaf2',edgecolor='#c1d4e4',lw=.65))
    for j,(cells,color) in enumerate(zip(site,(green,blue,orange))):
        xs,ys=zip(*cells)
        ax.scatter(xs,ys,c=color,s=([1,4,4],[6,15,15])[i][j],zorder=3+j,linewidth=0,alpha=(.7 if not j else .95))
    ax.set_xlabel('x  (µm)',fontsize=9,color=note);ax.set_ylabel('y  (µm)',fontsize=9,color=note)
label(.28,.785,'확대 구간',13)
label(.28,.17,'분기망 26개는 가까운 두 핀에 버퍼 하나를 공유합니다.',11,note)
label(.28,.127,'추가한 321개 중 166개는 우회 길이가 12 µm를 넘습니다.',11,note)
label(.688,.754,'버퍼별 배치 위치',14)
for y,c,t,u in [(.69,green,'2,786개','이전 배치안에서 유지'),(.61,blue,'155개','추가 배치, 우회 12 µm 이하'),(.53,orange,'166개','추가 배치, 우회 12 µm 초과')]:
    fig.add_artist(plt.Circle((.694,y+.006),.005,color=c,transform=fig.transFigure))
    label(.712,y,t,12,c);label(.712,y-.035,u,10.5,note)
label(.688,.403,'OpenROAD 검사 결과',14)
label(.688,.346,'셀 겹침과 배치 오류 0건',11,green)
label(.688,.298,'전원 핀 6,214개 연결 확인',11,green)
label(.688,.235,'변경된 신호망 6,205개',11)
label(.688,.185,'상세 배선과 전이 시간 재검증 필요',11,orange)
label(.048,.042,'우회 길이는 버퍼를 거치는 직각 거리와 원래 직각 거리의 차이입니다. 실제 배선 길이와 전이 시간은 배선 후 추출합니다.',10,note)
fig.savefig(sys.argv[1],dpi=int(sys.argv[2]))
