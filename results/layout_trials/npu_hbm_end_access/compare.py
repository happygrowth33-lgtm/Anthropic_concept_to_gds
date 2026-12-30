"""Use measured CTS geometry and DRT reports, keeping pre-route predictions separate."""
from collections import Counter
from pathlib import Path
import gzip, json,re
base=Path(__file__).resolve().parent/'measured'
def text(f):
    with gzip.open(f,'rt') as handle: return handle.read()
def stats(key):
    data=text(base/(key+'.tsv.gz'))
    assert 'PLACEMENT_OK' in data and data.endswith('DONE\n') and 'DBU 1000\n' in data
    io=sorted(x for x in data.splitlines() if x.startswith('IO '))
    count=int(re.search(r'^PORTS (\d+)',data,re.M)[1])
    assert len({s.split()[1] for s in io})==count
    boxes=[]
    for l in data.splitlines():
        if not l.startswith('SRAM '):continue
        _,inst,kind,orient,*bounds=l.split()
        boxes.append(dict(name=inst.replace('\\',''),kind=kind,orient=orient,bounds=[int(v)/1000 for v in bounds]))
    die=[int(v)/1000 for v in re.search('^DIE (.*)$',data,re.M)[1].split()]
    east=round(die[2]-max(b['bounds'][2] for b in boxes),3)
    hpwl=Counter()
    for row in data.splitlines():
        if not row.startswith('WIRE '):continue
        on_right,macro,x,y=map(int,row.split()[1:])
        for name,flag in [('all',1),('east_io',on_right),('macro',macro)]:
            if flag:hpwl[name+'_nets']+=1;hpwl[name+'_um']+=x+y
    for k in hpwl:
        if k.endswith('_um'):hpwl[k]/=1000
    raw=(base/(key+'-cts.txt')).read_text()
    checks={a:int(b) for a,b in re.findall('^(.+?) violation count (\\d+)$',raw,re.M)}
    assert 'hold' in checks and 'setup' in checks and len(boxes)==24
    reports={}
    for f in sorted(base.glob(key+'-congestion*.rpt.gz')):
        content=text(f)
        reports[f.name.split('-',1)[1].split('.')[0]]=dict(markers=content.count('violation type: '),overflow=sum(float(v) for v in re.findall(r'congestion:([\d.]+)',content)))
    return dict(port_count=count,srams=boxes,die_um=die,east_um=east,placement_checked=True,
        hpwl=hpwl,cts_worst_max_ps=float(re.search('worst slack max (.*)',raw)[1]),cts_violations=checks,global_reports=reports),io
def sample(f,expected,edge):
    xs=[]
    for desc in text(f).split('violation type: ')[1:]:
        mt=re.search(r'bbox = \(([-\d.]+), ([-\d.]+)\) - \(([-\d.]+), ([-\d.]+)\) on Layer (\S+)',desc)
        x1,y1,x2,y2=map(float,mt.groups()[:4])
        xs.append(((x1+x2)/2,(y1+y2)/2,desc.splitlines()[0],mt[5]))
    assert len(xs)==expected,(f,len(xs),expected)
    return dict(markers=len(xs),last_4um=sum(x>=edge-4 for x,y,t,l in xs),
       last_14um=sum(x>=edge-14 for x,y,t,l in xs),
       types=dict(Counter(t for x,y,t,l in xs).most_common()),
       layers=dict(Counter(l for x,y,t,l in xs).most_common()))
def main():
    a,io1=stats('stagger');b,io2=stats('inset')
    assert io1==io2 and a['die_um']==b['die_um']
    log=(base/'detail.log').read_text()
    iterations=list(map(int,re.findall(r'Number of violations = (\d+)',log)))
    s=dict(stagger=a,inset=b,all_io_identical=True,completed_detail_iterations=iterations,
           delta_hpwl_pct={k:round((b['hpwl'][k]/v-1)*100,3) for k,v in a['hpwl'].items() if k.endswith('_um')},
           stagger_marker_snapshots={})
    for f in sorted(base.glob('5_route_drc.rpt-*.rpt.gz')):
        index=int(re.search(r'rpt-(\d+)',f.name)[1])
        s['stagger_marker_snapshots'][str(index+1)]=sample(f,iterations[index],a['die_um'][2])
    (base/'comparison.json').write_text(json.dumps(s,indent=2)+'\n')
    print(s['delta_hpwl_pct'],s['stagger_marker_snapshots'])
    print('Reference GRT',a['global_reports'])
if __name__=='__main__':main()
