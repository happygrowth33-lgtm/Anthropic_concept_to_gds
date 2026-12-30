"""Match the 126 low-metal windows in the original, I126 and AND20 by rule, object origin and box."""
from collections import Counter
from pathlib import Path
import csv,json,sys
if not __debug__:raise RuntimeError('Enable assertions')
def load(p):return json.loads(p.read_text())
def compare(base,trial,out):
    plans=[load(p/'plan.json') for p in (base,trial)]
    assert plans[0]['coverage']['checked']==990
    assert plans[0]['cores_nm']==plans[1]['cores_nm'] and len(plans[0]['cores_nm'])==126
    views=[load(x) for x in [base/'original.json',base/'I126.json',trial/'AND20.json']]
    for tag,v in zip(('original','I126','AND20'),views,strict=True):
        assert v['tag']==tag and v['source_sha256']==plans[1]['views'][tag]
        assert v['rules']==views[0]['rules'] and len(v['rules'])==265 and v['halo_nm']==2000
        assert [r['core_nm'] for r in v['rows']]==plans[0]['cores_nm']
    assert views[2]['source_sha256']=='b43b96430a82d47d337039c591247a2210568e6af8d8934e08f7138766a5b633'
    pilot=load(Path(__file__).resolve().parent/'measured/sites.json')
    keys=Counter(('M1.S.2','wires',*r['marker']) for r in pilot.values())
    assert len(keys)==20
    targets=Counter((rule,'wires',*b) for rule,*b in plans[0]['parent'])
    assert len(targets)==133
    a,b,c=(Counter((t,w,*box) for r in v['rows'] for t,w,box,_ in r['markers']) for v in views)
    assert not targets-a and not keys-b
    assert sum((targets&b).values())==80 and not b-a
    def fold(x):
        return dict(Counter(v[0] for v in x.elements()))
    info=dict(coverage='126 windows covering 133 original M1/V1 markers, 2 um halo, 265 rules each',global_check=False,
        files={r['tag']:r['source_sha256'] for r in views},original_targets=fold(targets),
        remaining_I126=fold(b&targets),remaining_AND20=fold(c&targets),
        results_at_shifted_vias=fold(keys&c),removed_from_I126=fold(b-c),introduced_since_I126=fold(c-b),
        other_baseline=fold(a-targets),other_final=fold(c-targets),full_connectivity=False,approval=False)
    out.mkdir(exist_ok=True,parents=True)
    (out/'comparison990.json').write_text(json.dumps(info,indent=2)+'\n')
    with (out/'comparison990.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('rule origin xmin_dbu ymin_dbu xmax_dbu ymax_dbu original I126 AND20 target AND3_site'.split())
        for k in sorted(a|b|c):w.writerow([*k,a[k],b[k],c[k],targets[k],keys[k]])
    print('Remaining',info['remaining_AND20'],'removed',info['removed_from_I126'],'added',info['introduced_since_I126'])
    assert b-c==keys and not c-b
if __name__=='__main__':compare(*map(Path,sys.argv[1:]))
