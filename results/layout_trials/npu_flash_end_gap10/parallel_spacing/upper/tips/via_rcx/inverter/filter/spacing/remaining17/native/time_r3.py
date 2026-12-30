"""Compare R3 against I126 with only the rebuilt ODB and SPEF substituted."""
from pathlib import Path
from collections import Counter
from decimal import Decimal
import csv,json,re,sys
if not __debug__:raise ValueError('Assertions must be enabled')
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[3]))
import audit_timing as au
from models import load,physical,model,sha
def compare_tables(path1,path2):
    """Account for every change, with identical template, arc structure and units."""
    cap=set();timed=set();diffs=Counter();largest={};pin=None;group=None
    assert 'capacitive_load_unit (1,fF);' in path2.read_text()
    assert re.search(r'time_unit\s+: "1ps";',path2.read_text())
    with path1.open() as a,path2.open() as b:
        for x,y in zip(a,b,strict=True):
            if x==y:
                if x.startswith('    pin("'):pin=x.split('"')[1]
                if x.startswith('        ') and x.endswith(' {\n'):group=x.strip().split('(')[0]
                if x=='    }\n':pin=None
                continue
            assert pin is not None
            if x.startswith('      capacitance : '):
                assert y.startswith('      capacitance : ') and pin not in cap
                cap.add(pin);key='cap_fF'
                old,new=[[Decimal(s.strip().split()[-1].strip(';'))] for s in [x,y]]
            else:
                assert x.strip().startswith('values("') and y.strip().startswith('values("'),(pin,x)
                assert x.split('"')[::2]==y.split('"')[::2]
                timed.add(pin);key=group+'_ps'
                old,new=[[Decimal(v) for v in s.split('"')[1].split(',')] for s in [x,y]]
            assert old!=new
            for index,(v,w) in enumerate(zip(old,new,strict=True)):
                if v==w:continue
                delta=abs(w-v)
                diffs[key]+=1
                if key not in largest or delta>Decimal(largest[key]['abs_delta']):
                    largest[key]=dict(pin=pin,point=index+1,old=str(v),new=str(w),abs_delta=str(delta))
    worst=max(Decimal(v['abs_delta']) for k,v in largest.items() if k.endswith('_ps'))
    return dict(cap_pins=len(cap),timing_pins=len(timed),any_pin=len(cap|timed),changed_points=diffs,
                largest=largest,max_abs_table_delta_ps=str(worst))
def main(src,dst,lef,rtl,placed,judge,folder):
    ports=physical(lef)
    conn=load(here.parent/'measured/connect.json')
    baseline=load(here.parent/'measured/verified-layout.json')
    assert conn['clean'] and conn['layout']=='98eed34a9e024020' and baseline['version']=='R3'
    sha256={s:sha(dst.parent/'full'/f'6_final.{s}') for s in ['odb','spef','def','v']}
    assert all(sha256[k]==baseline['hashes'][k] for k in ['def','v'])
    sha256.update(gds=baseline['hashes']['gds'],lef=sha(lef))
    rc=load(folder/'rc.json')
    pins=load(folder/'pin_windows.json')
    assert pins['pins']==pins['unique_pins']==conn['ports'] and pins['wrong']==pins['outside_nominal']==0
    assert rc['spef_sha256'][1]==sha256['spef'] and rc['all_connections_match']
    assert rc['spef_sha256'][0]==sha(src.parent/'full/6_final.spef')
    proofs={}
    for label,path,n in [('rtl_to_synth_reused',rtl,29660),('synth_to_routed_R3',placed,22921)]:
        p=load(path)
        assert p['equal'] and not p['difference'] and not p['decided_by'].startswith('alumacc')
        found=sum(bool(f['found']) for f in p['faults'])
        assert p['compared_functions']==n and found==len(p['faults'])==2
        proofs[label]=dict(equal=True,functions=n,detected=found,report_sha256=sha(path))
    result={};rows=[];sig=set()
    for c in ['TT','SS','FF']:
        a,inputs,log=au.read_case(src,c)
        b,outputs,latest=au.read_case(dst,c)
        assert inputs.keys()==outputs.keys()
        changes={Path(k).name:outputs[k] for k in inputs if inputs[k]!=outputs[k]}
        assert changes=={'6_final.odb':sha256['odb'],'6_final.spef':sha256['spef']}
        u,v=a['metrics'],b['metrics']
        assert u.keys()==v.keys() and a['warnings']==b['warnings']
        assert b['macro_power_complete']==(c=='TT')
        for k in u:rows.append([c,k,u[k],v[k],round(v[k]-u[k],7)])
        first,last=[root/f'views/npu_flash_end_{c}.lib' for root in [src,dst]]
        saved=model(first,c,ports,src/c/'reload.log')
        now=model(last,c,ports,dst/c/'reload.log')
        assert saved['signature']==now['signature']
        sig.add(now['signature'])
        b.update(changed_inputs=list(changes),model=now,reference_lib_sha256=sha(first),
                 lib_comparison=compare_tables(first,last),unconstrained_endpoints=16)
        if c=='SS':
            before=au.slow(log,u);after=au.slow(latest,v)
            b['slew_comparison']=dict(cleared=len(before.keys()-after.keys()),added=len(after.keys()-before.keys()),
                changed_values=sum(before[p]!=after[p] for p in before.keys()&after.keys()))
        result[c]=b
        print(c,len(u),'metrics',now['arcs_total'],'arcs',json.dumps(b['lib_comparison']))
    assert len(sig)==1
    v=result['TT']['metrics']
    t=min(v['setup_pins_rule_ps'],v['setup_reg_ps'])
    h=min(c['metrics']['hold_reg_wns_ps'] for c in result.values())
    gates=dict(standard_TT_setup_ps=t,worst_register_hold_ps=h,
        TT_slew=v['slew_violations'],TT_cap=v['cap_violations'],TT_clock_slew_ps=v['clock_slew_at_macros_ps'],
        project_timing_checks=bool(t>=0 and h>=0 and not v['slew_violations'] and not v['cap_violations'] and v['clock_slew_at_macros_ps']<=100),
        judging_code_sha256=sha(judge))
    scope=dict(block='npu_flash_end',version='R3',reference='I126',hashes=sha256,layout=conn['layout'],
        approved=False,full_drc=False,full_connectivity=True,ir_drop=False,upper_boundary=False,sta=True,
        comparable_metrics=len(rows),changed_at_reported_precision=sum(r[-1]!=0 for r in rows),
        excludes='SS and FF power incomplete. All corner activity propagation hit the iteration limit.',
        types_of_proof=proofs,subchecks=gates,corners=result)
    (folder/'timing.json').write_text(json.dumps(scope,indent=1)+'\n')
    with (folder/'comparison.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(['corner','metric','I126','R3','change']);w.writerows(rows)
    print(len(rows),scope['changed_at_reported_precision'],gates)
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
