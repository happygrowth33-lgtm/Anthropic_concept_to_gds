"""Read the original act-segment trial with the repository judge. No edits to acceptance."""
import collections,csv,hashlib,json,re,statistics,sys
from pathlib import Path

src=Path(__file__).resolve().parent
repo=src.parents[2]
sys.path.insert(0,str(repo/'flow'))
import judge,lay
n='npu_act_seg_asap7_1000_cg'
job=json.loads((lay.JOBS/f'{n}.json').read_text())
res,passed,complete=judge.judge(job,json.loads((repo/'flow/plan/judged_notes.json').read_text()))
base=src/'measured'
raw=json.loads((base/'gds_audit.json').read_text())
st=lay.rows(n)
drop=lay.drop_of(n)
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
wire=raw['origin']['wires']
details=dict(judge_sha256=sha(repo/'flow/judge.py'),judge_text=res,judge_no_failures=passed,
             judge_all_evidence=complete,global_drop_mv=drop[0] if drop else None,
             drop_budget_mv=judge.DROP,drop_open_macros=drop[2] if drop else None,
             geometry_rule_count=raw['rules_checked'],origin=raw['origin_counts'],
             wire_rules_outside_router_list=sorted(set(wire)-judge.ROUTER),
             rule=sorted(judge.ROUTER),extracted={k:st[k] for k in sorted(st) if k.startswith((
             'hold_reg_wns_ps_','hold_wns_ps_','setup_reg_ps_','setup_pins_rule_ps_',
             'setup_wns_ps_','slew_violations_','route_drc'))})
assert raw['top']=='npu_act_seg' and raw['raw_wires_reconciled']
lengths=collections.defaultdict(list)
for row in csv.DictReader((base/'wire_power_markers.csv').open()):
    rule=row['rule']
    if row['origin']!='wires' or rule not in ('M4.S.5','M5.S.5'):continue
    pts=[tuple(map(float,p)) for p in re.findall(r'([\d.]+),([\d.]+)',row['raw_shape'])]
    assert len(pts)==2
    dx,dy=[abs(q-p) for p,q in zip(*pts)]
    assert (dx==0 if rule=='M5.S.5' else dy==0)
    lengths[rule].append(round((dx+dy)*1000,4))
details['parallel_edge_nm']={}
for rule,values in lengths.items():
    assert len(values)==wire[rule]
    details['parallel_edge_nm'][rule]=dict(count=len(values),shorter_than_44=sum(x<44 for x in values),
        minimum=min(values),maximum=max(values),median=statistics.median(values))
(base/'original_assessment.json').write_text(json.dumps(details,indent=2)+'\n')
print(res[:310]);print(details['parallel_edge_nm'])
