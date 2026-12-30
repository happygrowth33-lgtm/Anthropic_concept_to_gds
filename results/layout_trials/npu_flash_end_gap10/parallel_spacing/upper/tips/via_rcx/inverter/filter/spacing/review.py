"""Compare each rule, object class and marker rectangle, preserving multiplicities."""
from pathlib import Path
from collections import Counter
import csv,json,sys
if not __debug__:raise RuntimeError('Enable checks')
def evaluate(path):
    def get(k):return json.loads((path/(k+'.json')).read_text())
    plan=get('plan')
    versions=[get(k) for k in ('original','I126')]
    def keys(d):
        assert len(d['rules'])==265 and d['rules']==versions[0]['rules']
        assert [r['core_nm'] for r in d['rows']]==plan['cores_nm']
        assert d['source_sha256']==plan['views'][d['tag']] and d['halo_nm']==2000
        return Counter((t,w,*b) for r in d['rows'] for t,w,b,_ in r['markers'])
    before,after=map(keys,versions)
    targets=Counter((r,'wires',*b) for r,*b in plan['parent'])
    vias=Counter((r,'wires',*b) for r,*b in plan['prior_vias'])
    assert not targets-before and not vias-targets
    def counts(c):return dict(Counter(k[0] for k in c.elements()))
    result=dict(parent_coverage=plan['coverage']['checked'],original=plan['coverage']['original_layout'],trial='00aa9fada5fa2697',
        windows=len(plan['cores_nm']),rules=265,halo_nm=2000,source_sha256=plan['views'],projected_sha256=[d['sha256'] for d in versions],
        before=counts(before),after=counts(after),extra_original=counts(before-targets),removed=counts(before-after),
        same=counts(before&after),introduced=counts(after-before),unresolved=counts(targets&after),targets=counts(targets),
        cleared_at_v53_sites=counts(vias-after),remaining_at_v53_sites=counts(vias&after),full_drc=False,approved=False)
    with (path/'sites.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('rule origin xmin_dbu ymin_dbu xmax_dbu ymax_dbu original I126 target V53_site'.split())
        for k in sorted(before|after):w.writerow([*k,before[k],after[k],targets[k],vias[k]])
    (path/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    print('Windows',result['windows'],'resolved',result['removed'],'unresolved',result['unresolved'],'new',result['introduced'])
if __name__=='__main__':evaluate(Path(sys.argv[1]))
