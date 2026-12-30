"""Compare the two-net test and timing1, with the original saved SDC held fixed."""
import json
import re
from pathlib import Path

out=Path(__file__).resolve().parent/'measured'
before=json.loads((out/'fixed_budget.json').read_text())
model=json.loads((out/'metal.json').read_text())
logs=[(out/f'tt-{k}.log').read_text() for k in ['reference','trial','metal']]
metrics=[]
for text in logs:
    assert 'FIXED_TT_COMPLETE' in text and '[ERROR' not in text
    data={}
    for group, delay, slack, count in re.findall(r'^FIXED_TT (\w+) (\w+) ([-.0-9]+) (\d+)$',text,re.M):
        paths = re.findall(rf'^NEAR {group} {delay} ([-.0-9]+) (\S+) (\S+)$',text,re.M)
        failed = [e for s,_,e in paths if float(s)<0]
        assert int(count) == len(failed) == len(set(failed))
        if float(slack)<50:
            assert min(float(s) for s,_,_ in paths)==float(slack)
        data[group+'_'+delay]=dict(slack_ps=float(slack),negative_endpoints=int(count),failures=failed)
    assert data.keys()==before['reference']['fixed_tt'].keys()
    slew = re.findall(r'^(\S+)\s+([.0-9]+)\s+([.0-9]+)\s+([-.0-9]+) \(VIOLATED\)$',text,re.M)
    gate = re.findall(r'^NEAR reg max ([-.0-9]+) \S+ _30452_/ENA$',text,re.M)
    metrics.append(dict(paths=data, slew_violations=len(slew), gate_enable_ps=float(gate[0]) if gate else None))
for label, stage in zip(['reference','trial'],metrics):
    for group, value in stage['paths'].items():
        assert before[label]['fixed_tt'][group]['slack_ps']==value['slack_ps']
    assert before[label]['slew_violations']==stage['slew_violations']
assert metrics[-1]['paths']['reg_max']['slack_ps']>0 and metrics[-1]['paths']['reg_min']['slack_ps']>0
assert metrics[-1]['slew_violations']==0 and '(VIOLATED)' not in logs[-1]
old_vias, new_vias = [sum(row[key] for row in model['nets'].values()) for key in ['old_vias','new_vias']]
assert (old_vias,new_vias)==(242,24)
result=dict(zip(['reference','timing1','timing1_M7'],metrics))
result.update(vias_removed=old_vias-new_vias, constraints=before['comparison'], sdc_sha256=before['reference']['sdc_sha256'],
              trial_spef=model['trial_spef'], scope='Fixed I/O latency at TT for all three designs. Project corner STA, geometry, connectivity, logic verification and rail drop are separate.')
(out/'metal_timing.json').write_text(json.dumps(result,indent=2)+'\n')
for row in metrics:
    print(row['paths']['reg_max']['slack_ps'],row['paths']['reg_min']['slack_ps'],row['paths']['out_max']['slack_ps'],row['slew_violations'])
