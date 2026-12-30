"""Create the offline Korean comparison from GDS readbacks and actual markers."""
from collections import defaultdict
from pathlib import Path
import sys,json,csv
from trial import TRIMS

def regions(route):
    changes=[]
    limited=route.name=='c3'
    file=route.parent/'band/limited.json' if limited else route/'band/v3.json'
    for m in json.loads(file.read_text()):
        x,y,r,t=m['box']
        if m['layer']==40:
            if m['side']=='left':r=m['old_end']
            else:x=m['old_end']
        else:
            if m['side']=='left':t=m['old_end']
            else:y=m['old_end']
        changes.append([m['net'],m['layer']//10,m['extension'],x,y,r,t])
    for net,a,b in TRIMS:changes.append([net,4,-1,a+52,b-12,a+53,b+12])
    changes.sort(key=lambda e:(e[0]!='l_d[56]',e[0],*e[1:]))
    assert len(changes)==(513 if limited else 512)
    return changes

def map_shapes(tsv,targets):
    index=defaultdict(list)
    groups=[[] for _ in targets]
    for i,(key,k,d,a,b,c,f) in enumerate(targets):
        cx,cy=(a+c)//2,(b+f)//2
        for x in range((cx-170)//500,(cx+170)//500+1):
            for y in range((cy-110)//500,(cy+110)//500+1):index[k,x,y].append((i,cx,cy))
    with tsv.open() as src:
        for line in src:
            n,x,y,r,t,name,kind=line.split()
            n,x,y,r,t=map(int,(n,x,y,r,t))
            seen=set()
            for i in range(x//500,r//500+1):
                for j in range(y//500,t//500+1):
                    for idx,cx,cy in index.get((n//10,i,j),()):
                        if idx in seen:continue
                        seen.add(idx)
                        a,b,c,d=max(-170,x-cx),max(-110,y-cy),min(170,r-cx),min(110,t-cy)
                        if a>=c or b>=d:continue
                        cat=2 if name==targets[idx][0] else 0 if name in ('VSS','VDD') else 1 if name=='.' else 3
                        groups[idx].append([a,-d,c-a,d-b,cat])
    assert all(groups)
    return groups

def create(root,out):
    here=Path(__file__).resolve().parent
    changes=regions(root)
    limited=root.name=='c3'
    band=(root.parent if limited else root)/'band'
    measured=here/'measured'/('limited' if limited else '.')
    summary=json.loads((measured/'summary.json').read_text())
    n=summary['changed_nets']
    clocks=[m['net'] for m in json.loads((measured/'clock_edits.json').read_text())]
    assert len(clocks)==summary['clock_changes']
    table=measured/'changes.csv'
    with table.open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['net','layer','length_delta_nm','xmin_nm','ymin_nm','xmax_nm','ymax_nm','def_use'])
        for net,k,*v in changes:w.writerow([net,'M'+str(k),*v,'CLOCK' if net in clocks else 'SIGNAL'])
    assert sum(m[2] for m in changes)==summary['extensions_nm']-2
    assert len({m[0] for m in changes})==n
    markers=[json.loads((band/(m['stage']+'.json')).read_text())['markers'] for m in summary['markers']]
    shapes=[map_shapes(band/'lower.tsv',changes),map_shapes(root/'reload/lower.tsv',changes)]
    assert all(shapes[0][i]!=shapes[1][i] for i in range(len(changes)))
    model=dict(clocks=clocks,steps=markers,changes=changes,shapes=shapes)
    txt=json.dumps(model,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    html=(here/'viewer.html').read_text()
    if limited:
        for before,after in [('512곳','513곳'),('454개','453개'),('510곳','511곳'),('1,618개','1,574개'),
                             ('1,044 → 58 → 4 → 0건','원본 1,044건, 모든 클록 고정 시 6건, 클록 3개 변경 시 0건'),
                             ('448개','450개'),('클록망 6개','클록망 3개'),('171 nm','92 nm'),
                             ("'2차 연장','끝점 보정'","'클록 고정','클록 3개 수정'"),
                             ('수정 단계별 표식 위치','배선안별 표식 위치'),('단계를 선택하면 해당 시점의','배선안을 선택하면 해당 설계의'),
                             ('ASAP7　 /　시험 배선','ASAP7　 /　클록 3개 수정안')]:
            assert before in html,before
            html=html.replace(before,after)
    out.write_text(html.replace('@@DATA@@',txt))
    print('Viewer',out.stat().st_size,'bytes',len(changes),'geometry changes')
if __name__=='__main__':create(*map(Path,sys.argv[1:]))
