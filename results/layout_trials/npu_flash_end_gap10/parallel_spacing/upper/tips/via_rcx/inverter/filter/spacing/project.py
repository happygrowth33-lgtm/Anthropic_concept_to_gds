"""Group markers by coordinate, then project all top-level shapes reaching the core halos."""
import hashlib,csv,json,sys
from pathlib import Path
from collections import Counter
from itertools import combinations
if not __debug__:raise ValueError('Enable checks')
here=Path(__file__).resolve().parent
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load(p):return json.loads(p.read_text())
def select(cur,where):
    data=load(cur/'coverage.json')
    assert data['original_layout']=='bd84fc7ab05eb7d9' and not data['full_candidate_verified']
    vias=here.parents[3]/'via_array'
    source=vias/'local.c'
    previous=load(vias/'measured/base.json')['sites']
    fixed=load(vias/'measured/joint.json')['sites']
    assert previous.keys()==fixed.keys() and not any(f['markers'] for f in fixed.values())
    old=Counter((rule,*b) for site in previous.values() for rule,w,b,_ in site['markers'] if w=='wires')
    assert sum(old.values())==53
    with (cur/'coverage.csv').open() as f:
        hits=Counter((r,*map(int,b)) for n,z,m,r,*b in list(csv.reader(f))[1:] if m=='0')
    assert sum(hits.values())==data['unmatched'] and set(x[0] for x in hits)=={'M1.S.2','M1.S.6','V1.S.4'}
    assert max(hits.values())==1
    cores=[]
    for name,x,y,u,v in sorted(hits):
        assert x<=u and y<=v
        a,b=(x+u)//8,(y+v)//8
        box=[a-140,b-140,a+140,b+140]
        while True:
            for i,t in enumerate(cores):
                if box[0]<=t[2] and t[0]<=box[2] and box[1]<=t[3] and t[1]<=box[3]:
                    box=[min(box[0],t[0]),min(box[1],t[1]),max(box[2],t[2]),max(box[3],t[3])]
                    del cores[i]
                    break
            else:break
        cores.append(box)
    for r,x,y,u,v in hits:
        assert sum(a*8<=x+u<b*8 and c*8<=y+v<d*8 for a,c,b,d in cores)==1
    border=[min(c[0] for c in cores)-2200,min(c[1] for c in cores)-2200,
            max(c[2] for c in cores)+2200,max(c[3] for c in cores)+2200]
    assert border[0]>543900 and border[1]>1247277
    code=source.read_text()
    orig='static const Box keep = {545500*4,1264500*4,606000*4,1340000*4};'
    assert code.count(orig)==1
    updated='static const Box keep = {'+','.join(str(4*t) for t in border)+'};'
    (where/'local.c').write_text(code.replace(orig,updated).replace('OR3 output neighborhoods','upper M1 and V1 neighborhoods'))
    plan=dict(coverage=data,coverage_csv_sha256=sha(cur/'coverage.csv'),source_sha256=sha(source),
        views={'original':data['gds'],'I126':load(here.parent/'measured/verified.json')['edits']['gds']['sha256']},
        dbu_nm=.25,halo_nm=2000,border_nm=border,cores_nm=sorted(cores),parent=sorted(hits),
        prior_vias=sorted(hits&old),additional=sorted(hits-old),full_drc=False)
    (where/'plan.json').write_text(json.dumps(plan,indent=1)+'\n')
    print('Projected',len(cores),len(hits),len(hits&old),len(hits-old),border)
if __name__=='__main__':select(*map(Path,sys.argv[1:]))
