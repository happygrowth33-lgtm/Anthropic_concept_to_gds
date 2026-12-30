"""Reconcile timing reports and reloaded parent tables against the original R3."""
import sys
from pathlib import Path
from collections import Counter
import json,csv
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from time_r3 import au,physical,model,load,sha,compare_tables
from paths import extract
if not __debug__:raise RuntimeError()
def run(source,dest,lef,folder):
    pins=physical(lef)
    r4=load(folder/'r4.json')
    rc=load(folder/'rc.json')
    conn=load(folder/'connect.json')
    assert conn['layout']=='e717a83772e00ba4' and conn['clean'] and not conn['faults']
    hashes={s:sha(dest.parent/'full'/f'6_final.{s}') for s in ('def','odb','v','spef')}
    for k in r4['files']:assert r4['files'][k]==hashes[k]
    assert hashes['v']==sha(source.parent/'full/6_final.v')
    assert hashes['spef']==rc['spef'][1] and rc['spef'][0]==sha(source.parent/'full/6_final.spef')
    rows=[];result={};sig=set()
    for c in ('TT','SS','FF'):
        before,old,raw=au.read_case(source,c)
        after,new,log=au.read_case(dest,c)
        assert old.keys()==new.keys()
        delta={Path(k).name:v for k,v in new.items() if v!=old[k]}
        assert delta=={'6_final.odb':hashes['odb'],'6_final.spef':hashes['spef']}
        u,v=before['metrics'],after['metrics']
        assert u.keys()==v.keys() and before['warnings']==after['warnings']
        assert after['macro_power_complete']==(c=='TT')
        for k in u:rows.append([c,k,u[k],v[k],round(v[k]-u[k],7)])
        first,last=[root/f'views/npu_flash_end_{c}.lib' for root in (source,dest)]
        saved=model(first,c,pins,source/c/'reload.log')
        now=model(last,c,pins,dest/c/'reload.log')
        assert saved['signature']==now['signature'] and now['arcs_total']==8680
        sig.add(now['signature'])
        after.update(changed_inputs=list(delta),model=now,reference_lib_sha256=sha(first),
                     lib_comparison=compare_tables(first,last),unconstrained_endpoints=16)
        if c=='SS':
            x,y=au.slow(raw,u),au.slow(log,v)
            after['slew_comparison']=dict(cleared=len(x.keys()-y.keys()),added=len(y.keys()-x.keys()),
                  changed_values=sum(x[p]!=y[p] for p in x.keys()&y.keys()))
        result[c]=after
        print('CORNER',c,now['arcs_total'],len(u),after['lib_comparison']['max_abs_table_delta_ps'])
    assert len(sig)==1
    hashes.update(gds=r4['layout'],lef=sha(lef))
    h=dict(version='R4',reference='R3',layout=conn['layout'],hashes=hashes,corners=result,
           comparable_metrics=len(rows),changed_at_reported_precision=sum(row[-1]!=0 for row in rows),
           full_drc=False,ir_drop=False,upper_timing=False,approved=False)
    with (folder/'timing.json').open('w') as f:json.dump(h,f,indent=2);f.write('\n')
    with (folder/'comparison.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['corner','metric','R3','R4','change'])
        w.writerows(rows)
    extract(dest,folder)
    print('CHECKED_TIMING',len(rows),h['changed_at_reported_precision'])
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
