"""Repeat all 44 physical windows on R4 and compare marker geometry to the R3 integrated stream."""
from pathlib import Path
from collections import Counter
import csv,hashlib,json,sys
if not __debug__:raise RuntimeError()
def read(p):
    return json.loads(p.read_bytes())
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def counts(row):
    return Counter((k,owner,tuple(box),geom) for k,owner,box,geom in row['markers'])
def main(original,rerun,candidate,report):
    a,b=[read(f/'checks.json') for f in (original,rerun)]
    for key in set(a)-{'order','input_sha256'}:assert a[key]==b[key]
    assert len(a['order'])==len(b['order'])==44 and len(a['rules'])==265
    assert b['input_sha256']==read(candidate/'crop.json')['combined']
    assert a['input_sha256']==read(candidate/'crop.json')['combined_before']
    rows=[]
    extra=[]
    lost=[]
    for (name,h),(f,h2) in zip(a['order'],b['order'],strict=True):
        assert name==f and sha(original/f)==h and sha(rerun/f)==h2
        p,q=[read(d/f) for d in (original,rerun)]
        for k in ('label','index','bbox','areas'):assert p[k]==q[k]
        old,new=counts(p),counts(q)
        rows.append([p['label'],p['index'],old.total(),new.total(),(new-old).total(),(old-new).total()])
        lost+=list((old-new).elements());extra+=list((new-old).elements())
        if name=='north-04.json':
            assert not new-old and (old-new).total()==2
            assert counts(read(candidate/'combined-after.json'))==new
        else:assert new==old
    assert not extra and {k[0] for k in lost}=={'OWN.M5.S.3','OWN.M5.S.4'}
    assert len(lost)==2 and sum(r[3] for r in rows)==2686
    with (report/'windows-r4.csv').open('w',newline='') as fp:
        w=csv.writer(fp)
        w.writerow(['band','index','R3','R4','added','removed']);w.writerows(rows)
    metrics=dict(sha256=read(candidate/'crop.json')['joined'],reference=read(candidate/'crop.json')['previous'],
                 windows=44,rule_count=265,halo_nm=2000,remaining=2686,added=extra,removed=lost,
                 unchanged_metal_areas=396,full_drc=False,approved=False,latchup=False)
    (report/'bands-r4.json').write_text(json.dumps(metrics,indent=2)+'\n')
    print('R4_REGIONAL',len(rows),metrics['remaining'],len(lost),len(extra))
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
