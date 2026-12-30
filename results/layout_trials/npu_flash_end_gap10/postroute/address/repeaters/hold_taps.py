"""Select pin-access candidates on remaining link-to-lane FF hold paths.

Keep VDD, VSS, row, cell width and pin A. Move the local Y via towards the
HB2 output when the short extension on M2 has no nearby foreign metal.
This generates an experiment only, with no timing or DRC credit.
"""
from collections import Counter,defaultdict
import json,re,sys
from pathlib import Path
import review
from review import base,root,measure
from trunk import landings
from clock.sites import cells

def make(t,lib,out):
    for item in ('route.ok','check.ok','extract.ok','sta/FF.ok','sta/TT.ok','sta/SS.ok','archive.ok'):
        measure.verify(t/item)
    b=base(t)
    summary=json.loads((root/'measured/ports/summary.json').read_text())
    old=json.loads((root/'measured/trunk/ff_returns.json').read_text())
    assert measure.sha(b/'6_final.def')==summary['digests']['6_final.def']
    assert measure.sha(lib)==json.loads((root/'measured/clock/landing.json').read_text())['lef_sha256']
    m=cells(lib)
    src='BUFx2_ASAP7_75t_R'
    alt='HB2xp67_ASAP7_75t_R'
    assert m[src][:2]==m[alt][:2]==(270,270)
    for pin in ('VDD','VSS'):assert m[src][2][pin]==m[alt][2][pin]
    def values(c,kind):
        path=t/f'sta/{c}.log'
        assert measure.sha(path)==summary['corners'][c]['log_sha256']
        pts=re.findall(rf'^PAIR inbound {kind} ([-.\d]+) (\S+) (\S+)$',path.read_text(),re.M)
        assert len(pts)==2224
        return {(a,b):float(z) for z,a,b in pts}
    actual=values('FF','min')
    tt=values('TT','max')
    ss=values('SS','max')
    fails={k:v for k,v in actual.items() if v<0}
    assert len(fails)==67
    paths={(r['start'],r['end']):r for r in old['paths'] if (r['start'],r['end']) in fails}
    assert paths.keys()==fails.keys()
    rc=measure.read_spef(b/'6_final.spef',{n for r in paths.values() for n in r['nets']},'npu_flash_end')
    candidates={}
    for endpoint,r in paths.items():
        chain=r['buffers']
        for i,key in enumerate(r['nets']):
            assert rc[key]['driver']==(chain[i-1]+'/Y' if i else r['start'])
            assert rc[key]['loads']=={chain[i]+'/A' if i<len(chain) else r['end']}
            if not i:continue
            name=chain[i-1]
            if name not in old['sites']:continue
            site=old['sites'][name]
            if site['via_centres_retained']:continue
            x,y=site['position_nm']
            dx,dy=site['current_via_centres_nm']['Y'][0]
            assert dx in (153,171,189) and dy in (45,225)
            assert all(any(a<=ax<=u and b0<=ay<=v for a,b0,u,v in m[alt][2]['A']) for ax,ay in site['current_via_centres_nm']['A'])
            by=y+(dy if site['orientation']=='N' else 270-dy)
            assert key not in candidates
            candidates[key]=(name,x,y,site['orientation'],x+dx,by,dy,endpoint)
    path=b/'6_final.def'
    original=landings.sites
    try:
        landings.sites=candidates
        routes,_=landings.parse(path)
    finally:landings.sites=original
    occupied=defaultdict(list)
    insts=set(v[0] for v in candidates.values())
    byname={}
    rows={c[5] for c in candidates.values()}
    def add(y,x0,x1,net):
        if y in rows:occupied[y].append((min(x0,x1),max(x0,x1),net))
    with path.open() as f:
        for l in f:
            if l.startswith('COMPONENTS '):break
        for l in f:
            if l.startswith('END COMPONENTS'):break
            if l.startswith('    - hold') and l.split()[1] in insts:
                a,b1,c=l.split(' + PLACED ( ')[1].replace(')','').split()[:3]
                byname[l.split()[1]]=(l.split()[2],int(a),int(b1),c)
        for l in f:
            if l.startswith('NETS '):break
        for l in f:
            if l.startswith('END NETS'):break
            if l.startswith('    - '):
                net=l.split()[1]
                continue
            if ' M2 ' not in l and 'VIA12' not in l:continue
            item=landings.decode(l.replace(' TAPER ( ',' ( ').encode())
            x,y=int(item[1]),int(item[2])
            if item[3]=='via':add(y,x-14,x+14,net)
            elif item[3]=='wire':add(y,x-9,int(item[4])+9,net)
            elif item[3]=='patch':add(y,x+int(item[4]),x+int(item[6]),net)
    choices=defaultdict(list)
    examined=Counter()
    for net,(name,x,y,ori,ax,ay,dy,k) in candidates.items():
        assert byname[name]==(src,x,y,ori)
        orig=routes[net]
        via=('M1',str(ax),str(ay),'via','VIA12')
        assert orig.count(via)==1
        rightmost=max(u for a,u,label in occupied[ay] if label==net and a<=ax<=u)
        for tx in (225,243):
            nx=x+tx
            if not any(a<=tx-9 and c>=tx+9 and b0<=dy<=d for a,b0,c,d in m[alt][2]['Y']):continue
            if any(label!=net and a<=nx+14+36 and u>=ax-14-36 for a,u,label in occupied[ay]):continue
            new=[(p[0],str(nx),*p[2:]) if p==via else p for p in orig]
            if rightmost<nx+9:
                wire=('M2',str(ax),str(ay),'wire',str(nx),str(ay),'','')
                start=[p for p in new if p[0]=='M2' and p[3]=='wire' and p[4:6]==(str(ax),str(ay)) and not p[7]]
                if len(start)==1:
                    pos=new.index(start[0])
                    new[pos]=(*new[pos][:4],str(nx),*new[pos][5:])
                else:
                    if ('M2',str(ax),str(ay),'via','VIA23') not in new:continue
                    new.append(wire)
            choices[k].append(dict(cell=name,net=net,x=x,y=y,orient=ori,start=k[0],end=k[1],
                from_x=ax,to_x=nx,via_y=ay,old=src,alternate=alt,ff_ps=fails[k],tt_setup_ps=tt[k],ss_setup_ps=ss[k],
                before=orig,after=new))
            break
        examined[k]+=1
    plan=[]
    for k in sorted(choices,key=lambda key:fails[key]):
        p=min(choices[k],key=lambda v:(v['to_x']-v['from_x'],v['cell']))
        plan.append(p)
    assert len({p['cell'] for p in plan})==len(plan)
    assert len({p['net'] for p in plan})==len(plan)
    out.mkdir(exist_ok=True)
    report=dict(scope='Geometric screen only. No cell or layout has been changed by this script.',
        def_sha256=measure.sha(path),ff_sha256=measure.sha(t/'sta/FF.log'),lef_sha256=measure.sha(lib),approved=False,
        ff_negative=summary['corners']['FF']['min']['all_negative'],ff_inbound=len(fails),
        lanes=Counter(p['lane'] for p in paths.values()),direct=sum(not p['buffers'] for p in paths.values()),
        candidate_paths=len(examined),selected=len(plan),examined_cells=len(candidates),plan=plan)
    (out/'plan.json').write_text(json.dumps(report,indent=2)+'\n')
    (out/'sites.txt').write_text(''.join(' '.join(str(p[k]) for k in ('cell','old','alternate','x','y'))+'\n' for p in plan))
    (out/'wires.tsv').write_text(''.join('\t'.join([p['net'],*row])+'\n' for p in plan for row in p['after']))
    print('HOLD_PINS',len(fails),report['direct'],len(examined),len(candidates),len(plan))
if __name__=='__main__':make(*map(Path,sys.argv[1:]))
