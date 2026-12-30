"""Audit measured hold paths and screen physical delay-chain sites on the return bus.

All distances use DEF nanometres. A candidate preserves both original endpoints
and every wire outside the vertical section to be split. Geometry alone gives
no timing, routing or sign-off credit.
"""
import json,re,sys
from collections import Counter,defaultdict
from pathlib import Path
from review import measure,base,root
from trunk import landings
from m4_sites import Tracks,cells

def read(f):return json.loads(f.read_text())

class Grid(Tracks):
    def add(self,m,x,y,u,v,label):
        x,u=sorted((x,u));y,v=sorted((y,v))
        if u<550000 or x>646000 or v<1098500 or y>1109500:return
        for b in self.visit(x,y,u,v):self.bins[b].append((x,y,u,v,m,label))
    def absorb(self,r,name):
        m,ax,ay,kind,*rest=r
        x,y=int(ax),int(ay)
        if kind=='via':
            for k in rest[0][3:5]:self.add('M'+k,x,y,x,y,name)
        if kind=='wire':self.add(m,x,y,int(rest[0]),int(rest[1]),name)
        if kind=='patch':self.add(m,x+int(rest[0]),y+int(rest[1]),x+int(rest[2]),y+int(rest[3]),name)
    def scan(self,path):
        slots=[]
        with path.open() as stream:
            for line in stream:
                if line.startswith('COMPONENTS '):break
            for line in stream:
                if line.startswith('END COMPONENTS'):break
                if ' DECAPx10_ASAP7_75t_R ' not in line or ' + PLACED ' not in line:continue
                x,y,ori=line.split(' + PLACED ( ')[1].replace(')','').split()[:3]
                if 551000<int(x)<644000 and 1099460<int(y)<1108420:
                    slots.append((int(x),int(y),ori,line.split()[1]))
            for line in stream:
                if line.startswith('SPECIALNETS '):break
            for line in stream:
                if line.startswith('END SPECIALNETS'):break
                d=line.strip().removeprefix('+ ').split()
                if len(d)<11 or d[0] not in ('NEW','ROUTED') or d[1] not in ('M2','M3','M4','M5'):continue
                m,w,x,y=int(d[1][1]),int(d[2]),int(d[7]),int(d[8])
                if not w:
                    gap=144 if d[10].startswith('via') else 12
                    for k in [m,m+1]:self.add('M'+str(k),x-gap,y-gap,x+gap,y+gap,'SUPPLY')
                else:
                    a,b=int(d[11]),int(d[12])
                    self.add(d[1],min(x,a)-w//2,min(y,b)-w//2,max(x,a)+w//2,max(y,b)+w//2,'SUPPLY')
            for line in stream:
                if line.startswith('NETS '):break
            for line in stream:
                if line.startswith('END NETS'):break
                if line.startswith('    - '):
                    label=line.split()[1]
                    continue
                if not line.startswith(('      + ROUTED M','      NEW M')):continue
                line=line.replace(' TAPER ( ',' ( ')
                r=line.split()
                j=int(r[0]=='+')
                if r[j+1] not in ('M1','M2','M3','M4','M5'):continue
                x,y=int(r[j+3]),int(r[j+4])
                if r[j+1] not in ('M2','M4') and not 549000<x<647000:continue
                if r[j+1] not in ('M3','M5') and not 1098000<y<1110000:continue
                self.absorb(landings.decode(line.encode()),label)
        return slots

def via(m,x,y):return ('M'+str(m),str(x),str(y),'via',f'VIA{m}{m+1}')
def wire(m,x,y,u,v):
    assert (x==u) != (y==v)
    return ('M'+str(m),str(min(x,u)),str(min(y,v)),'wire',str(max(x,u)),str(max(y,v)),'','')

def partition(route,idx):
    # Split one vertical segment and require exactly two connected components.
    m,x,y,kind,u,v,lo,hi=route[idx]
    assert kind=='wire' and m in ('M3','M5') and x==u and int(v)>int(y)
    groups=[]
    for i,r in enumerate(route):
        if i==idx:continue
        a,b,c,action,*d=r
        points={(a,b,c)}
        if action=='wire':points.add((a,d[0],d[1]))
        if action=='via':points.add(('M'+d[0][4],b,c))
        bundle=[r]
        for p,q in groups[:]:
            if points&p:
                groups.remove((p,q));points.update(p);bundle.extend(q)
        groups.append((points,bundle))
    lower=[];upper=[]
    for p,q in groups:
        if ((m,x,y) in p)==((m,x,v) in p):return None
        (lower if (m,x,y) in p else upper).extend(q)
    def heights(data):
        return [int(r[2]) for r in data if r[3:5]==('via','VIA12') or r[3]=='wire' and r[6]=='0']+[int(r[5]) for r in data if r[3]=='wire' and r[7]=='0']
    l=heights(lower)+([int(y)] if lo=='0' else [])
    h=heights(upper)+([int(v)] if hi=='0' else [])
    if len(l)!=1 or len(h)!=1 or h[0]<=l[0]:return None
    if max(h[0],l[0])!=1109008 and min(h[0],l[0])!=1098992:return None
    return lower,upper

def fit(grid,slot,segment,label):
    x,y,ori,old=slot
    # Two 378 nm HB4 delay buffers and two 216 nm DECAPx1 occupy the
    # original 1188 nm DECAPx10. Rail alignment follows the same row.
    assert ori in ('N','FS')
    x0=x+216
    a1=x0+27
    z1=x0+351
    a2=x0+378+27
    z2=x0+378+351
    m,xs,yl,_,_,yh,lo,hi=segment
    xx=int(xs)
    def empty(m,x,y,u,v,margin):
        return grid.free('M'+str(m),x,y,u,v,margin,label)
    def short(ax,ay,bx):
        return abs(ax-bx)>=36 and empty(2,ax,ay,bx,ay,35)
    # The bridge connects the two delay cells. Use its own M3 column.
    bridge=None
    for x3 in sorted(range(9+36*((z1-126)//36),a2+145,36),key=lambda t:abs(t-(z1+a2)//2)):
        if abs(x3-xx)<72 and m=='M3':continue
        if not short(z1,y+225,x3) or not short(a2,y+117,x3) or not empty(3,x3,y+117,x3,y+225,54):continue
        bridge=[via(1,z1,y+225),wire(2,z1,y+225,x3,y+225),via(2,x3,y+225),
                wire(3,x3,y+117,x3,y+225),via(2,x3,y+117),wire(2,x3,y+117,a2,y+117),via(1,a2,y+117)]
        break
    if bridge is None:return
    def access(pin,dy,sign):
        y2=y+dy
        if m=='M3':
            if short(pin,y2,xx):
                return y2,[via(1,pin,y2),wire(2,pin,y2,xx,y2),via(2,xx,y2)]
            return
        for n in range(1,7):
            xc=pin-sign*((36 if pin%36==9 else 18)+36*n)
            assert xc%36==9
            if not short(pin,y2,xc) or abs(xc-xx)<96:continue
            for off in range(3,13):
                y4=(y2//48)*48+12+sign*48*off
                if not int(yl)+144<y4<int(yh)-144:continue
                if not empty(3,xc,y2,xc,y4,54):continue
                if not empty(4,xx,y4,xc,y4,68):continue
                if not empty(5,xx,y4,xx,y4,47):continue
                return y4,[via(1,pin,y2),wire(2,pin,y2,xc,y2),via(2,xc,y2),wire(3,xc,y2,xc,y4),via(3,xc,y4),wire(4,xc,y4,xx,y4),via(4,xx,y4)]
    a=access(a1,189,1)
    if not a:return
    z=access(z2,45,-1)
    if not z:return
    if not int(yl)+90<z[0]<a[0]-120<int(yh)-210:return
    low=(m,xs,yl,'wire',xs,str(z[0]),lo,'')
    high=(m,xs,str(a[0]),'wire',xs,yh,'',hi)
    return [high,*a[1]],bridge,[low,*z[1]]

def main(t,lef,folder,out):
    for f in ['inputs','route.ok','check.ok','extract.ok','sta/TT.ok','sta/FF.ok','sta/SS.ok','rules/TT.ok']:
        measure.verify(t/f)
    folder.mkdir(exist_ok=True)
    before=read(root/'measured/delay25/summary.json')
    cellspec=cells(lef)['HB4xp67_ASAP7_75t_R']
    assert measure.sha(lef)==read(root/'measured/hold_taps/plan.json')['lef_sha256']
    assert cellspec[:2]==(378,270)
    for key,xx,ys in [('A',27,[117,189]),('Y',351,[225,45])]:
        for yy in ys:
            for y in (yy,270-yy):
                assert any(l<=xx-9 and r>=xx+9 and b<=y<=u for l,b,r,u in cellspec[2][key])
    for master,width in [('DECAPx10',1188),('DECAPx1',216)]:
        assert re.search(r'^MACRO '+master+r'_ASAP7_75t_R\n(?:(?!^END ).)*?SIZE '+str(width/1000)+r' BY 0\.27 ',lef.read_text(),re.M|re.S)
    assert sum([216,378,378,216])==1188
    assert before['corners']['FF']['min']['all_negative']==55
    layout=base(t);path=layout/'6_final.def'
    for ext in ('def','odb','spef','v','sdc'):
        assert before['digests']['6_final.'+ext]==measure.sha(layout/('6_final.'+ext))
    def log(c):
        p=t/f'sta/{c}.log';assert measure.sha(p)==before['corners'][c]['log_sha256']
        return p.read_text()
    def pairs(c,k):
        records=re.findall('^PAIR inbound '+k+r' ([-.\d]+) (\S+) (\S+)$',log(c),re.M)
        assert len(records)==2224
        return {(s,e):float(v) for v,s,e in records}
    tt,ss,ff=pairs('TT','max'),pairs('SS','max'),pairs('FF','min')
    neg={(s,e):float(v) for v,s,e in re.findall(r'^NEG min ([-.\d]+) (\S+) (\S+)$',log('FF'),re.M)}
    targets={(p['start'],p['end']):p for p in read(root/'measured/trunk/ff_returns.json')['paths'] if (p['start'],p['end']) in neg}
    assert len(neg)==55 and len(targets)==44 and {k for k,v in ff.items() if v<0}==targets.keys()
    assert all(ff[k]==neg[k] and tt[k]>700 and ss[k]>500 and p['lane']==3 for k,p in targets.items())
    paths={n:k for k,r in targets.items() for n in r['nets']}
    assert len(paths)==sum(len(p['nets']) for p in targets.values())
    rc=measure.read_spef(layout/'6_final.spef',set(paths),'npu_flash_end')
    for k,p in targets.items():
        for i,n in enumerate(p['nets']):
            chain=p['buffers']
            assert rc[n]['driver']==(chain[i-1]+'/Y' if i else k[0])
            assert rc[n]['loads']=={chain[i]+'/A' if i<len(chain) else k[1]}
    old=landings.sites
    try:
        landings.sites=paths
        nets,_=landings.parse(path)
    finally:landings.sites=old
    grid=Grid()
    slots=grid.scan(path)
    plan=[];used=set();rows=[]
    print('RETURNS',len(targets),'SLOTS',len(slots),flush=True)
    for k in sorted(neg,key=neg.get):
        r=targets.get(k)
        if not r:
            rows.append([*k,neg[k],'레지스터' if k[0].startswith('u_rd.') else '설정 신호','','','',''])
            continue
        found=False
        choice=[]
        for net in r['nets']:
            for idx,s in enumerate(nets[net]):
                if s[3]!='wire' or s[0] not in ('M5','M3') or int(s[5])-int(s[2])<1600:continue
                if not partition(nets[net],idx):continue
                choice.append((int(s[5])-int(s[2]),net,idx))
        for length,net,idx in sorted(choice,reverse=True):
            original=nets[net]
            cut=original[idx]
            m,x0,yl,_,_,yh,_,_=cut
            xx=int(x0)
            lower,upper=partition(original,idx)
            if r['buffers']:
                if net not in (r['nets'][0],r['nets'][-1]):continue
                launch,load=(k[0],r['buffers'][0]+'/A') if net==r['nets'][0] else (r['buffers'][-1]+'/Y',k[1])
            else:launch,load=k
            assert rc[net]['driver']==launch and rc[net]['loads']=={load}
            ymid=(int(yl)+int(yh))//2
            options=[p for p in slots if p[3] not in used and abs(p[0]+594-xx)<(1200 if m=='M3' else 2600)
                     and int(yl)+215<p[1]<int(yh)-485]
            options.sort(key=lambda p:abs(p[0]+594-xx)+abs(p[1]-ymid)//15)
            for slot in options:
                result=fit(grid,slot,cut,net)
                if result is None:continue
                high,bridge,low=result
                x,y,ori,filler=slot
                assert filler not in used
                used.add(filler)
                key=f'rdelay_{len(plan):03d}'
                for geom in [*high,*bridge,*low]:grid.absorb(geom,key)
                plan.append(dict(start=k[0],end=k[1],launch=launch,load=load,ff_ps=neg[k],tt_ps=tt[k],ss_ps=ss[k],net=net,
                    name=key,filler=filler,x=x,y=y,orient=ori,original=original,split=cut,
                    source=upper+high,middle=bridge,sink=lower+low))
                found=True
                break
            if found:break
        rows.append([*k,neg[k],'직결' if not r['buffers'] else '버퍼 경유',tt[k],ss[k],m if found else '',key if found else ''])
    classes=Counter(row[3] for row in rows)
    assert classes=={'직결':35,'버퍼 경유':9,'레지스터':3,'설정 신호':8}
    measure.writecsv(out/'NPU-flash-return-paths-KO.csv',['출발 핀','도착 핀','교체 후 FF 홀드 (ps)','분류','TT 셋업 (ps)','SS 셋업 (ps)','후보 층','배치 후보'],rows)
    report=dict(scope='Geometric candidates only. Requires OpenDB placement, routing, DRC, fresh extraction and STA.',
                def_sha256=before['digests']['6_final.def'],odb_sha256=before['digests']['6_final.odb'],remaining=55,
                classes=classes,selected=len(plan),slots=len(slots),plan=plan)
    (folder/'plan.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    (folder/'sites.txt').write_text(''.join(' '.join(str(p[key]).replace('\\','') for key in ('net','name','filler','x','y','orient','launch','load'))+'\n' for p in plan))
    (folder/'wires.tsv').write_text(''.join('\t'.join([p['name']+'_'+role,*g])+'\n' for p in plan for role in ('source','middle','sink') for g in p[role]))
    print('RETURN_SITES',len(plan),Counter(p['split'][0] for p in plan),min((p['ff_ps'] for p in plan),default=None),flush=True)
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
