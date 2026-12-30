"""Cut long M2 data trunks at existing filler sites with two legal pin accesses.

The buffer replaces one DECAPx10 of equal width. Keep each original endpoint and
every jog outside the gap. No clock or port changes are permitted.
"""
import hashlib,json,re,sys
from pathlib import Path
from collections import defaultdict,Counter
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import measure
from clock.sites import cells
from trunk.landings import decode
def scan(log,design):
    fail={p:float(v) for p,v in re.findall(r'^OVER slew (\S+)\s+[\d.]+\s+[\d.]+\s+([-\d.]+)',log,re.M)}
    assert len(fail)==112
    names={}
    plots=defaultdict(list)
    xy={}
    with design.open() as stream:
        for line in stream:
            if line.startswith('COMPONENTS '):break
        for line in stream:
            if line.startswith('END COMPONENTS'):break
            if not line.startswith('    - ') or ' + PLACED ' not in line:continue
            name,typ=line.split()[1:3]
            if not (typ.startswith(('DECAPx10_','BUFx16f_','DFFHQNx1_','INVx'))):continue
            a,b,ori=line.split(' + PLACED ( ')[1].replace(')','').split()[:3]
            x,y=int(a),int(b)
            if typ.startswith('DECAPx10_'):
                assert ori in ('N','FS')
                plots[y].append((x,name,ori))
            else:xy[name.replace('\\','')]=[x,y]
        for line in stream:
            if line.startswith('NETS '):break
        for line in stream:
            if line.startswith('END NETS'):break
            if not line.startswith('    - '):continue
            pins=[a+'/'+b for a,b in re.findall(r'\( (\S+) (\S+) \)',line.replace('\\',''))]
            hit=[p for p in pins if p in fail]
            if not hit:continue
            p,=hit
            assert len(pins)==2
            if p.endswith('/Y'):continue
            src,=[q for q in pins if q!=p]
            assert (src.rsplit('/',1)[1],p.rsplit('/',1)[1]) in [('QN','A'),('Y','D')]
            route=[]
            for row in stream:
                f=decode(row.encode())
                if f:route.append(f)
                if ';' in row:break
            net=line.split()[1]
            names[net]=dict(start=src,end=p,slack=fail[p],segments=route)
    assert len(names)==93
    return names,plots,xy
def extents(r):
    x,y=int(r[1]),int(r[2])
    if r[3]=='wire':
        return sorted([x,int(r[4])])
    if r[3]=='patch':
        return [x+int(r[4]),x+int(r[6])]
    return [x,x]
def make(t,prior,lib,folder):
    for i in ['route.ok','check.ok','extract.ok','inputs']:measure.verify(t/i)
    for i in ['sta/TT.ok','sta/TT.inputs']:measure.verify(prior/i)
    ref=json.loads((root/'measured/clock/landing.json').read_text())
    assert measure.sha(lib)==ref['lef_sha256']
    w,h,term=cells(lib)['BUFx16f_ASAP7_75t_R']
    assert (w,h)==(1188,270)
    assert re.search(r'^MACRO DECAPx10_ASAP7_75t_R\n(?:(?!^END ).)*SIZE 1\.188 BY 0\.27 ',lib.read_text(),re.S|re.M)
    board=Path((t/'stage').read_text().strip())/'results/asap7/npu_flash_end/base'
    design=board/'6_final.def'
    log=prior/'sta/TT.log'
    inputs,plots,xy=scan(log.read_text(),design)
    assigned=set()
    plan=[]
    blocked=[]
    bygroup=Counter()
    for net,v in sorted(inputs.items(),key=lambda item:item[1]['slack']):
        src=v['start'].split('/')[0]
        sink=v['end'].split('/')[0]
        route=v['segments']
        vias=[(int(r[1]),int(r[2])) for r in route if r[3]=='via' and r[4]=='VIA12']
        assert len(vias)==2
        left,right=sorted(vias)
        if not (xy[src][0]<=right[0]<=xy[src][0]+1200 and xy[sink][0]<=left[0]<=xy[sink][0]+1200):
            blocked.append((net,'direction'))
            continue
        assert xy[src][1]<=right[1]<=xy[src][1]+h and xy[sink][1]<=left[1]<=xy[sink][1]+h
        port=v['end'].split('/')[-1]
        desired=left[0]+(right[0]-left[0])*(.70 if port=='A' else .48)
        best=None
        for idx,r in enumerate(route):
            if r[0]!='M2' or r[3]!='wire' or r[2]!=r[5] or r[6] or r[7]:continue
            a,b=extents(r)
            if b-a<w+2000:continue
            yy=int(r[2])
            y=yy//h*h
            oy=yy-y
            if not 38<=oy<=232:continue
            for x,name,ori in plots[y]:
                if name in assigned or not a+700<x<x+w+700<b:continue
                cost=abs(desired-(x+w//2))
                if best and cost>=best[0]:continue
                ain=x+w-27
                yout=x+27
                if x<left[0]+16000 or x+w>right[0]-11000:continue
                if not .25<(x+w//2-left[0])/(right[0]-left[0])<.85:continue
                if any(not (d<=yout-100 or c>=ain+100) for j,s in enumerate(route) if j!=idx for c,d in [extents(s)]):continue
                # Reflect horizontally so Y goes west. Keep each cut fully on the M1 pin.
                py=oy if ori=='N' else h-oy
                if not all(any(q<=u-9 and r0<=py-11 and s>=u+9 and t0>=py+11 for q,r0,s,t0 in term[p]) for p,u in [('A',27),('Y',w-27)]):continue
                best=(cost,x,y,yy,ori,name,idx)
        if not best:
            blocked.append((net,'no eligible M2 cut'));continue
        _,x,y,yy,ori,site,i=best
        assigned.add(site)
        before,after=[],[]
        for j,r in enumerate(route):
            if i==j:continue
            lo,hi=extents(r)
            assert hi<=x+27-100 or lo>=x+w-27+100
            (after if hi<x+27 else before).append(r)
        cut=route[i]
        a,b=extents(cut)
        for op,l,r,u in [(before,x+w-27,b,x+w-27),(after,a,x+27,x+27)]:
            op.insert(0,('M2',str(l),str(yy),'wire',str(r),str(yy),'',''))
            op.append(('M1',str(u),str(yy),'via','VIA12'))
            assert len([j for j in op if j[3]=='via' and j[4]=='VIA12'])==2
        label=f'west_{len(plan)+1:03d}'
        plan.append(dict(net=net,new=label+'_n',name=label,old=site,x=x,y=y,orient=ori,track=yy,before=before,after=after,cut=cut,start=v['start'],end=v['end'],slack=v['slack']))
        bygroup[port]+=1
    print('Westward cuts',len(plan),bygroup,'blocked',len(blocked))
    assert len(plan)==len(assigned)
    summary=dict(parent_def_sha256=measure.sha(design),lef_sha256=measure.sha(lib),log_sha256=measure.sha(log),counts=bygroup,plan=plan,skipped=blocked)
    records={'plan.json':json.dumps(summary,indent=2)+'\n',
        'sites.txt':''.join(' '.join(str(p[k]) for k in ['net','new','name','old','x','y','orient','track'])+'\n' for p in plan),
        'wires.tsv':''.join('\t'.join([k,*v])+'\n' for p in plan for k,col in [(p['net'],'before'),(p['new'],'after')] for v in p[col])}
    for key,text in records.items():
        f=folder/key
        if f.exists():assert f.read_text()==text
        else:f.write_text(text)
if __name__=='__main__':make(*map(Path,sys.argv[1:]))
