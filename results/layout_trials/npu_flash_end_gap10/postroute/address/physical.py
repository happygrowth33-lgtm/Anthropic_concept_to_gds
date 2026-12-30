"""Compare project mdrc marker multisets and verify TritonRoute area coverage on a single ODB."""
import ast,gzip,hashlib,json,re,shutil,sys
import xml.etree.ElementTree as ET
from pathlib import Path
from collections import Counter
import measure

here=Path(__file__).resolve().parent
dest=here/'measured'
def markers(folder):
    report=json.loads((folder/'drc.json').read_text())
    assert report['top']=='npu_rd_lane' and report['rules_checked']==266 and report['windows']==170
    assert not report['upper_metals_only']
    assert not report['inside']
    md=folder/'drc.lyrdb.gz'
    allitems=Counter()
    with gzip.open(md,'rb') as stream:
        for event,item in ET.iterparse(stream):
            if item.tag!='item':continue
            owner=item.findtext('comment')
            category=item.findtext('category').strip("'")
            geometry=tuple(v.text for v in item.findall('values/value'))
            assert owner in ('wires','cells','power') and category and geometry
            assert item.findtext('cell')==report['top']
            allitems[(owner,category,geometry)]+=1
            item.clear()
    assert allitems.total()==report['violations']
    per=Counter()
    for (owner,rule,geo),count in allitems.items():per[owner,rule]+=count
    assert per==Counter({(o,k):v for o,d in report['origin'].items() for k,v in d.items()})
    return allitems,dict(sha256=measure.sha(md),count=report['violations'],owners={o:sum(d.values()) for o,d in report['origin'].items()})

def diff_gds(q,ref,dest=dest):
    ck=q/'check'
    measure.verify(ck/'drc.ok')
    measure.verify(ck/'drc.inputs')
    first,baseline=markers(ref)
    last,candidate=markers(ck)
    old=first-last
    new=last-first
    rules=ast.literal_eval(next(r for r in Path('flow/judge.py').read_text().splitlines() if r.startswith('ROUTER = ')).split('=',1)[-1].strip())
    fail=Counter()
    for (org,rule,_),n in last.items():
        if org=='power' or org=='wires' and rule not in rules:fail[org+' '+rule]+=n
    def serialize(data):
        return [dict(owner=org,rule=rule,geometry=geo,count=count) for (org,rule,geo),count in sorted(data.items())]
    assert first.total()-old.total()+new.total()==last.total()
    delta=dict(baseline=baseline,candidate=candidate,project_exceptions=sorted(rules),outside_exceptions_or_power=fail,
               additions=new.total(),removals=old.total(),added=serialize(new),removed=serialize(old))
    (dest/'drc_delta.json').write_text(json.dumps(delta,indent=2)+'\n')
    for key in ['drc.json','drc.log','drc.lyrdb.gz']:shutil.copyfile(ck/key,dest/key)
    print('mdrc',baseline['owners'],candidate['owners'],'removed',old.total(),'added',new.total(),'blocking',fail)

def check_bands(q,dest=dest,expected=None):
    ck=q/'check/bands'
    measure.verify(ck/'complete.sha')
    measure.verify(ck/'inputs')
    if expected is None:expected=json.loads((dest/'summary.json').read_text())['digests']['6_final.odb']
    assert expected in (ck/'inputs').read_text().split() and measure.sha(Path('results/layout_trials/npu_rd_lane_timing/metal_bands.tcl')) in (ck/'inputs').read_text()
    rows=[]
    text=[]
    for flag in sorted(ck.glob('*.ok')):
        measure.verify(flag)
        log=Path(flag.read_text().splitlines()[0].split('  ')[1])
        message=log.read_text()
        assert 'OPENDB_ROUTED 1' in message and 'PLACEMENT_CHECKED' in message
        assert 'NPU_COMPONENTS 142467' in message and 'AREA_DBU 0 0 158976 1021248' in message
        assert 'finished 0 peak' in message and '[ERROR' not in message
        text.append(message)
        boxes=re.findall(r'^STRIPE_BEGIN (\d+) (\d+) core=(\d+),(\d+) box=0 (\d+) 158976 (\d+)$',message,re.M)
        assert f'STRIPES_FINISHED {len(boxes)}\n' in message and boxes
        for values in boxes:
            i,n,lo,hi,lower,upper=map(int,values)
            assert (lo,hi)==(1021248*i//n,1021248*(i+1)//n)
            assert (lower,upper)==(max(0,lo-1200),min(1021248,hi+1200))
            report=log.parent/f'stripe{i:03d}.drc'
            assert str(report) in flag.read_text()
            size=report.stat().st_size
            assert f'STRIPE_COMPLETE {i} bytes={size}\n' in message
            if size:shutil.copyfile(report,dest/f'markers_{n}_{i}.drc')
            rows.append(dict(low=lo,high=hi,check_low=lower,check_high=upper,index=i,divisions=n,report_bytes=size))
    rows.sort(key=lambda r:r['low'])
    cursor=0
    for r in rows:
        assert cursor==r['low'] and r['high']>cursor
        cursor=r['high']
    assert cursor==1021248
    info=dict(odb_sha256=expected,die_nm=[0,0,158976,cursor],full_coverage=True,
              nonempty_reports=sum(r['report_bytes']!=0 for r in rows),regions=rows)
    (dest/'route_checks.json').write_text(json.dumps(info,indent=2)+'\n')
    (dest/'route_checks.log.gz').write_bytes(gzip.compress(''.join(text).encode(),mtime=0))
    print('TritonRoute',len(rows),'regions','reports with markers',info['nonempty_reports'])
if __name__=='__main__':
    task,q,ref=sys.argv[1:]
    if task in ('markers','all'):diff_gds(Path(q),Path(ref))
    if task in ('bands','all'):check_bands(Path(q))
    assert task in ('markers','all','bands')
