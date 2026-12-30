"""Find long M4 runs where both M1–M4 access paths fit on existing tracks.

This is a geometric screen. Only a saved routed database, DRC and extraction
can establish which candidates work. The planned slots never change a clock.
"""
from pathlib import Path
import json, re, sys
from collections import Counter, defaultdict
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import measure
from clock.sites import cells
from trunk.landings import decode
from trunk.pad_review import base
from repeaters.plan import extents
from repeaters.review import fails

def find_targets(path,errors):
    slots=[]
    conductors={}
    with path.open() as f:
        for line in f:
            if line.startswith('COMPONENTS '):break
        for line in f:
            if line.startswith('END COMPONENTS'):break
            if ' DECAPx10_ASAP7_75t_R ' not in line:continue
            name=line.split()[1]
            x,y,orient=line.split(' + PLACED ( ')[1].replace(')','').split()[:3]
            if 220000<int(x)<600000 and 17500<int(y)<85000:
                slots.append((int(x),int(y),orient,name))
        for line in f:
            if line.startswith('NETS '):break
        for line in f:
            if line.startswith('END NETS'):break
            if not line.startswith('    - '):continue
            pins=[a+'/'+b for a,b in re.findall(r'\( (\S+) (\S+) \)',line.replace('\\',''))]
            match=errors.keys()&set(pins)
            if not match:continue
            dst,=match
            src,=set(pins)-{dst}
            seg=[]
            for row in f:
                v=decode(row.encode())
                if v:seg.append(v)
                if ';' in row:break
            longest=max((abs(int(q[4])-int(q[1])),q[0]) for q in seg if q[3]=='wire')
            conductors[line.split()[1]]=dict(start=src,end=dst,slack=errors[dst],route=seg,longest=longest)
    assert len(conductors)==len(errors)==20
    return slots,conductors

# Rectangle keepouts with a 1 µm bin to limit memory. Avoid all candidate
# vias close to other vias, including stacked vias on supply and clock nets.
class Tracks:
    def __init__(self):
        self.bins=defaultdict(list)
    def visit(self,x,y,u,v):
        for i in range(x//1000,u//1000+1):
            for j in range(y//1000,v//1000+1):yield i,j
    def add(self,layer,x,y,u,v,net):
        x,u=sorted((x,u));y,v=sorted((y,v))
        if v<17000 or y>86000 or u<218000 or x>603000:return
        for index in self.visit(x,y,u,v):self.bins[index].append((x,y,u,v,layer,net))
    def free(self,layer,x,y,u,v,margin,net):
        x,u=min(x,u)-margin,max(x,u)+margin
        y,v=min(y,v)-margin,max(y,v)+margin
        for index in self.visit(x,y,u,v):
            for a,b,c,d,k,sig in self.bins.get(index,()):
                if k==layer and sig!=net and not (c<x or a>u or d<y or b>v):return False
        return True
    def load(self,path):
        with path.open() as f:
            for line in f:
                if line.startswith('SPECIALNETS '):break
            for line in f:
                if line.startswith('END SPECIALNETS'):break
                val=line.strip().removeprefix('+ ').split()
                if not val or val[0] not in ('NEW','ROUTED') or val[1] not in ('M2','M3','M4'):continue
                x,y=int(val[7]),int(val[8])
                if not 17000<=y<=86000:continue
                if val[2]=='0':
                    self.add(val[1],x,y,x,y,'PWR')
                    if val[1] in ('M3','M4'):self.add('cut4',x,y,x,y,'PWR')
                    if val[1]!='M4':self.add('M'+str(int(val[1][1])+1),x,y,x,y,'PWR')
                else:
                    assert val[5] in ('DRCFILL','FOLLOWPIN')
                    self.add(val[1],x,y,int(val[11]),int(val[12]),'PWR')
            for line in f:
                if line.startswith('NETS '):break
            for line in f:
                if line.startswith('END NETS'):break
                if line.startswith('    - '):
                    net=line.split()[1]
                    continue
                if not line.startswith(('      NEW M','      + ROUTED M')):continue
                line=line.replace(' TAPER ( ',' ( ')
                r=line.split()
                j=int(r[0]=='+')
                if r[1+j] not in ('M1','M2','M3','M4'):continue
                if not (17000<int(r[4+j])<86000) and r[1+j]!='M3':continue
                try:q=decode(line.encode())
                except (AttributeError,ValueError):raise ValueError((net,line[:150])) from None
                x,y=int(q[1]),int(q[2])
                if q[3]=='via':
                    assert q[4].startswith('VIA')
                    for k in q[4][3:5]:self.add('M'+k,x,y,x,y,net)
                    if '4' in q[4][3:5]:self.add('cut4',x,y,x,y,net)
                elif q[3]=='wire':self.add(q[0],x,y,int(q[4]),int(q[5]),net)
                elif q[3]=='patch':self.add(q[0],x+int(q[4]),y+int(q[5]),x+int(q[6]),y+int(q[7]),net)
                else:raise ValueError(q)

def make(t,lib,out):
    for f in ['route.ok','extract.ok','sta/TT.inputs','sta/TT.ok']:measure.verify(t/f)
    path=base(t)/'6_final.def'
    log=t/'sta/TT.log'
    tt=fails(log.read_text())
    assert Counter(k[-1] for k in tt)=={'A':11,'D':9,'Y':19}
    targets={k:v for k,v in tt.items() if k.endswith(('/A','/D'))}
    slots,nets=find_targets(path,targets)
    assert measure.sha(lib)==json.loads((root/'measured/clock/landing.json').read_text())['lef_sha256']
    w,h,pins=cells(lib)['BUFx16f_ASAP7_75t_R']
    assert w==1188 and h==270
    tracks=Tracks()
    tracks.load(path)
    blocked=[]
    chosen=[]
    used=set()
    for net,r in sorted(nets.items(),key=lambda p:p[1]['slack']):
        route=r.pop('route')
        ends=sorted((int(q[1]),int(q[2])) for q in route if q[3]=='via' and q[4]=='VIA12')
        assert len(ends)==2 and r['longest'][1]=='M4'
        left,right=ends[0][0],ends[1][0]
        frac=.70 if r['end'].endswith('/A') else .48
        goal=left+(right-left)*frac
        options=[]
        for i,q in enumerate(route):
            if q[0]!='M4' or q[3]!='wire' or q[2]!=q[5] or q[6] or q[7]:continue
            x0,x1=extents(q)
            if x1-x0<5000:continue
            y4=int(q[2])
            assert y4%48==12
            for x,y,ori,site in slots:
                if site in used or abs(y+135-y4)>540 or not x0+800<x<x+w+800<x1:continue
                if not .27<(x+594-left)/(right-left)<.84:continue
                if any(not (end<x-100 or start>x+w+100) for j,p in enumerate(route) if j!=i for start,end in [extents(p)]):continue
                options.append((abs(goal-x-594),x,y,ori,site,y4,i))
        pick=None
        for cost,x,y,ori,site,y4,i in sorted(options):
            if pick and cost>=pick[0]:break
            for dy in (117,153,81,189,45,225):
                y2=y+dy
                if not 40<=abs(y2-y4)<=525:continue
                py=dy if ori=='N' else h-dy
                assert ori in ('N','FS')
                if not all(any(a<=u-9 and b<=py-11 and c>=u+9 and d>=py+11 for a,b,c,d in pins[p]) for p,u in [('A',27),('Y',1161)]):continue
                via=[]
                for u,sign in [(x+1161,-1),(x+27,1)]:
                    for delta in (0,36,72,108):
                        v=u+((36 if u%36==9 else 18)+delta)*sign
                        assert v%36==9
                        if (tracks.free('M2',u,y2,v,y2,43,net) and tracks.free('M3',v,y2,v,y4,54,net)
                                and tracks.free('M4',v,y4,v,y4,47,net) and tracks.free('cut4',v,y4,v,y4,68,net)):
                            via.append((u,v))
                            break
                    else:break
                if len(via)==2:
                    score=cost+4*abs(y2-y4)+sum(abs(a-b) for a,b in via)
                    if not pick or score<pick[0]:pick=(score,x,y,ori,site,y4,i,y2,via)
        if not pick:
            blocked.append([net,len(options)])
            continue
        _,x,y,ori,site,y4,i,y2,via=pick
        used.add(site)
        cut=route[i]
        before=[];after=[]
        for j,p in enumerate(route):
            if j==i:continue
            (after if extents(p)[1]<x else before).append(p)
        for num,(u,v) in enumerate(via):
            group=(before,after)[num]
            l,rgt=(v,int(cut[4])) if not num else (int(cut[1]),v)
            assert l<rgt
            group.insert(0,('M4',str(l),str(y4),'wire',str(rgt),str(y4),'',''))
            group.extend([('M3',str(v),str(y4),'via','VIA34'),
                ('M3',str(v),str(min(y2,y4)),'wire',str(v),str(max(y2,y4)),'',''),
                ('M2',str(v),str(y2),'via','VIA23'),
                ('M2',str(min(u,v)),str(y2),'wire',str(max(u,v)),str(y2),'',''),
                ('M1',str(u),str(y2),'via','VIA12')])
            tracks.add('M2',u,y2,v,y2,net);tracks.add('M3',v,y2,v,y4,net);tracks.add('M4',v,y4,v,y4,net);tracks.add('cut4',v,y4,v,y4,net)
        name=f'upper_{len(chosen)+1:03d}'
        chosen.append(dict(net=net,new=name+'_n',name=name,old=site,x=x,y=y,orient=ori,track=y2,m4=y4,
                           before=before,after=after,cut=cut,**r))
    print('M4_SITES',len(chosen),len(slots),'blocked',blocked)
    payload=dict(scope='Site feasibility only. Local wire keepouts are estimates. No timing or DRC credit.',
                 parent_def_sha256=measure.sha(path),log_sha256=measure.sha(log),lef_sha256=measure.sha(lib),
                 plan=chosen,skipped=blocked)
    out.mkdir(exist_ok=True)
    files={'plan.json':json.dumps(payload,indent=2)+'\n',
           'sites.txt':''.join(' '.join(str(p[k]) for k in ['net','new','name','old','x','y','orient','track'])+'\n' for p in chosen),
           'wires.tsv':''.join('\t'.join([k,*v])+'\n' for p in chosen for k,col in [(p['net'],'before'),(p['new'],'after')] for v in p[col])}
    for name,text in files.items():
        if (out/name).is_file():assert (out/name).read_text()==text
        else:(out/name).write_text(text)

if __name__=='__main__':make(*map(Path,sys.argv[1:]))
