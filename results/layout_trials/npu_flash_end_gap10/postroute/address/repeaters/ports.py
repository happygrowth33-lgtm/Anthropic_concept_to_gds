"""Screen buffer sites on output buses with the pin name and M7 landing fixed.

This only writes a candidate. The source of each port net becomes a new short
net and the existing net name stays with the fixed terminal, including the
original endpoint extension. All coordinates are database units (nm).
"""
from pathlib import Path
from collections import Counter,defaultdict
import json,sys,re
import review
from m4_sites import Tracks, cells, extents, decode
from review import measure,root,base

def geometry(path,errors):
    cells_at={}
    slots=[]
    wanted={}
    with path.open() as f:
        for line in f:
            if line.startswith('COMPONENTS '):break
        for line in f:
            if line.startswith('END COMPONENTS'):break
            if ' + PLACED ' not in line:continue
            if ' INVx1_' not in line and ' DECAPx10_' not in line:continue
            x,y,orient=line.split(' + PLACED ( ')[1].replace(')','').split()[:3]
            x,y=int(x),int(y)
            name=line.split()[1]
            if name+'/Y' in errors:
                assert ' INVx1_ASAP7_75t_R ' in line
                cells_at[name+'/Y']=(x,y)
            elif 156000<x<332000 and 0<y<21800 and ' DECAPx10_' in line:
                slots.append((x,y,orient,name))
        for line in f:
            if line.startswith('NETS '):break
        for line in f:
            if line.startswith('END NETS'):break
            if not line.startswith('    - l_d['):continue
            pin=line.split()[1]
            terms={a+'/'+b for a,b in re.findall(r'\( (\S+) (\S+) \)',line)}
            match=terms&errors.keys()
            if not match:continue
            driver,=match
            assert terms=={driver,'PIN/'+pin}
            route=[]
            for line in f:
                r=decode(line.encode())
                if r:route.append(r)
                if ';' in line:break
            a,b=cells_at[driver]
            vx,vy=[(int(q[1]),int(q[2])) for q in route if q[3:5]==('via','VIA12')][0]
            assert a<=vx<=a+162 and b<=vy<=b+270
            assert any(r[0]=='M7' and r[3]=='wire' and int(r[2])==42 and r[6]=='0' for r in route)
            size,i=max((int(r[4])-int(r[1]),i) for i,r in enumerate(route) if r[3]=='wire')
            cut=route[i]
            assert cut[0] in ('M4','M6') and cut[2]==cut[5] and not (cut[6] or cut[7])
            wanted[pin]=dict(start=driver,end='PIN/'+pin,slack=errors[driver],route=route,cut=cut,
                             length_nm=size,source_nm=[vx,vy])
    assert len(wanted)==len(errors)==len(cells_at)==19
    return slots,wanted

class OutputTracks(Tracks):
    def add(self,layer,x,y,u,v,net):
        x,u=sorted((x,u));y,v=sorted((y,v))
        if v<0 or y>23200 or u<154000 or x>334000:return
        shape=(x,y,u,v,layer,net)
        for i in self.visit(max(x,154000),max(y,0),min(u,334000),min(v,23200)):
            self.bins[i].append(shape)

    def clear(self,layer,x,y,u,v,net):
        # Parallel through wires may be one full pitch away. Keep a larger
        # margin to corners, patches, supplies and nearby endpoints.
        margin={'M4':68,'M5':68,'M6':83}[layer]
        pitch={'M4':48,'M5':48,'M6':64}[layer]
        x,u=sorted((x,u))
        y,v=sorted((y,v))
        for idx in self.visit(x-margin,y-margin,u+margin,v+margin):
            for a,b,c,d,m,k in self.bins.get(idx,()):
                if m!=layer or k==net or c<x-margin or a>u+margin or d<y-margin or b>v+margin:continue
                if k!='POWER':
                    if layer=='M5' and a==c and b<y-margin and d>v+margin and (a<=x-pitch or a>=u+pitch):continue
                    if layer!='M5' and b==d and a<x-margin and c>u+margin and (b<=y-pitch or b>=v+pitch):continue
                return False
        return True

    def capture(self,path):
        with path.open() as f:
            for line in f:
                if line.startswith('SPECIALNETS '):break
            for line in f:
                if line.startswith('END SPECIALNETS'):break
                row=line.strip().removeprefix('+ ').split()
                if len(row)<11 or row[0] not in ('NEW','ROUTED') or row[1] not in ('M2','M3','M4','M5','M6'):continue
                x,y=int(row[7]),int(row[8])
                m=int(row[1][1])
                w=int(row[2])
                if w==0:
                    margin=144 if row[10].startswith('via') else 12
                    for k in [m,m+1]:self.add('M'+str(k),x-margin,y-margin,x+margin,y+margin,'POWER')
                else:
                    a,b=int(row[11]),int(row[12])
                    self.add(row[1],min(x,a)-w//2,min(y,b)-w//2,max(x,a)+w//2,max(y,b)+w//2,'POWER')
            for line in f:
                if line.startswith('NETS '):break
            for line in f:
                if line.startswith('END NETS'):break
                if line.startswith('    - '):
                    net=line.split()[1]
                    continue
                if not line.startswith(('      NEW M','      + ROUTED M')):continue
                r=line.split()
                j=int(r[0]=='+')
                layer=r[j+1]
                if layer=='M7':continue
                if ' TAPER ' in line:
                    line=line.replace(' TAPER ( ',' ( ')
                    r=line.split()
                if int(r[j+4])>23200 and layer not in ('M3','M5'):continue
                q=decode(line.encode())
                x,y=int(q[1]),int(q[2])
                if q[3]=='via':
                    assert q[4].startswith('VIA')
                    for k in q[4][3:5]:self.add('M'+k,x,y,x,y,net)
                elif q[3]=='wire':self.add(q[0],x,y,int(q[4]),int(q[5]),net)
                elif q[3]=='patch':self.add(q[0],x+int(q[4]),y+int(q[5]),x+int(q[6]),y+int(q[7]),net)
                else:raise ValueError(q)

def make(t,lib,out,ref=None):
    ref=ref or t
    for f in ['route.ok','check.ok']:measure.verify(t/f)
    for f in ['extract.ok','sta/TT.inputs','sta/TT.ok']:measure.verify(ref/f)
    path=base(t)/'6_final.def'
    log=ref/'sta/TT.log'
    errors=review.fails(log.read_text())
    assert len(errors)==19 and all(k.endswith('/Y') for k in errors)
    assert measure.sha(lib)==json.loads((root/'measured/clock/landing.json').read_text())['lef_sha256']
    w,h,pins=cells(lib)['BUFx16f_ASAP7_75t_R']
    assert (w,h)==(1188,270)
    slots,nets=geometry(path,errors)
    print('OUTPUT_SIGNALS',len(nets),len(slots),Counter(r['cut'][0] for r in nets.values()),flush=True)
    grid=OutputTracks()
    grid.capture(path)
    print('OUTPUT_TILES',len(grid.bins),flush=True)
    plan=[]
    skipped=[]
    used=set()
    for label,record in sorted(nets.items(),key=lambda r:r[1]['slack']):
        cut=record['cut']
        layer=cut[0]
        ytop=int(cut[2])
        left,right=extents(cut)
        route=record['route']
        options=[]
        for x,y,ori,site in slots:
            if abs(y+135-ytop)>580 or site in used:continue
            fraction=(x+594-left)/(right-left)
            if not .29<fraction<.78:continue
            if any(not (b<x-100 or a>x+w+100) for part in route if part!=cut for a,b in [extents(part)]):continue
            cost=abs(x+594-(left+.51*(right-left)))+abs(y+135-ytop)
            options.append((cost,x,y,ori,site))
        selected=None
        for _,x,y,ori,site in sorted(options):
            selected=attempt(grid,pins,x,y,ori,layer,ytop,label)
            if selected:break
        if not selected:
            skipped.append([label,layer,len(options)])
            continue
        used.add(site)
        before=[p for p in route if p!=cut and extents(p)[0]>x+w]
        after=[p for p in route if p!=cut and extents(p)[1]<x]
        assert len(before)+len(after)==len(route)-1
        for k,stack in enumerate(selected):
            xx=int(stack[-1][1])
            a,b=(xx,right) if k==0 else (left,xx)
            group=(before,after)[k]
            group.append((layer,str(a),str(ytop),'wire',str(b),str(ytop),'',''))
            group.extend(stack)
            for part in stack:
                m,ax,ay,kind=part[:4]
                ax,ay=int(ax),int(ay)
                if kind=='wire':grid.add(m,ax,ay,int(part[4]),int(part[5]),label)
                else:
                    for l in part[4][3:5]:grid.add('M'+l,ax,ay,ax,ay,label)
        name=f'portfix_{len(plan)+1:03d}'
        assert sum(p[3:5]==('via','VIA12') for p in before)==2
        assert sum(p[3:5]==('via','VIA12') for p in after)==1
        assert all(p[0]!='M7' for p in before)
        assert [p for p in after if p[0]=='M7']==[p for p in route if p[0]=='M7']
        entry={k:v for k,v in record.items() if k!='route'}
        plan.append(dict(net=label,new=name+'_n',name=name,old=site,x=x,y=y,orient=ori,
                         taps_nm=[int(a[0][2]) for a in selected],before=before,after=after,**entry))
    print('OUTPUT_SITES',len(plan),Counter(p['cut'][0] for p in plan),skipped,flush=True)
    out.mkdir(exist_ok=True)
    payload=dict(scope='Geometric site screen. No route, timing, DRC, power or equivalence credit.',
                 parent_def_sha256=measure.sha(path),log_sha256=measure.sha(log),lef_sha256=measure.sha(lib),
                 plan=plan,skipped=skipped,slots=len(slots))
    (out/'plan.json').write_text(json.dumps(payload,indent=2)+'\n')
    (out/'sites.txt').write_text(''.join(' '.join([str(p[k]) for k in ['net','new','name','old','x','y','orient','start']]+list(map(str,p['taps_nm'])))+'\n' for p in plan))
    (out/'wires.tsv').write_text(''.join('\t'.join([k,*v])+'\n' for p in plan for k,col in
                                     [(p['new'],'before'),(p['net'],'after')] for v in p[col]))

def attempt(grid,pins,x,y,ori,layer,ytop,label):
    assert ori in ('N','FS')
    # The buffer faces west. The right A access receives the driver, the
    # left Y access drives the section containing the external port.
    tops=[ytop] if layer=='M4' else sorted((v for v in range(ytop//48*48-420,ytop+435,48)
          if abs(v-ytop)>=90),key=lambda v:abs(v-y-135)+abs(v-ytop))
    assert all(a%48==12 for a in tops)
    def stack(pin,u,sign):
        for dy in (117,153,81,189,45,225):
            yp=dy if ori=='N' else 270-dy
            if not any(a<=u-9 and b<=yp-11 and c>=u+9 and d>=yp+11 for a,b,c,d in pins[pin]):continue
            y2=y+dy
            x2=x+(1188-u)
            for step in [0,36,72,108,144]:
                x3=x2+sign*((36 if x2%36==9 else 18)+step)
                assert x3%36==9
                if not grid.free('M2',x2,y2,x3,y2,35,label):continue
                if not grid.free('M2',min(x2,x3)-30,y2,max(x2,x3)+30,y2,29,label):continue
                for y4 in tops:
                    if not 40<=abs(y2-y4)<=522 or not grid.free('M3',x3,y2,x3,y4,50,label):continue
                    if layer=='M4':
                        if not grid.clear('M4',x3,y4,x3,y4,label):continue
                        x5=None
                    else:
                        if not grid.clear('M4',x3,y4,x3,y4,label):continue
                        for dx in range(70,230,48):
                            x5=(x3+sign*dx-12)//48*48+12
                            if not 72<=abs(x3-x5)<=220:continue
                            if grid.clear('M4',x3,y4,x5,y4,label) and grid.clear('M5',x5,y4,x5,ytop,label) and grid.clear('M6',x5,ytop,x5,ytop,label):break
                        else:continue
                    def via(m,a,b):return (f'M{m}',str(a),str(b),'via',f'VIA{m}{m+1}')
                    def wire(m,a,b,c,d):return (f'M{m}',str(min(a,c)),str(min(b,d)),'wire',str(max(a,c)),str(max(b,d)),'','')
                    items=[via(1,x2,y2),wire(2,x2,y2,x3,y2),via(2,x3,y2),wire(3,x3,y2,x3,y4),via(3,x3,y4)]
                    if x5 is not None:
                        items += [wire(4,x3,y4,x5,y4),via(4,x5,y4),wire(5,x5,y4,x5,ytop),via(5,x5,ytop)]
                    return items
    a=stack('A',27,-1)
    if not a:return None
    b=stack('Y',1161,1)
    if not b:return None
    assert int(a[-1][1])>int(b[-1][1])+200
    return [a,b]

if __name__=='__main__':make(*map(Path,sys.argv[1:]))
