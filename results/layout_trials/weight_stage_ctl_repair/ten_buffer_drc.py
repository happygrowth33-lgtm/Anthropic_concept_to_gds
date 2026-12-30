"""Audit all serialized rule markers on the ten-buffer stream and its unmodified parent."""
from pathlib import Path
import csv
import hashlib
import json
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'npu_rd_lane_timing'))
from metal_full import load, project_rules, delta


def run(reference, candidate, gds, judge):
    dest=here/'measured/ten'
    with gds.open('rb') as f:
        sha=hashlib.file_digest(f,'sha256').hexdigest()
    assert sha==json.loads((dest/'lineage.json').read_text())['gds_sha256']
    assert (dest/'drc.json').read_bytes()==(candidate/'drc.json').read_bytes()
    old,before=load(reference,'weight_stage_ctl',18)
    new,after=load(candidate,'weight_stage_ctl',18)
    rules, digest=project_rules(judge)
    assert before['origin']['wires']['M4.S.1']==2
    rows=delta(old,new)
    totals={k:{field:sum(r[field] for r in rows if r['origin']==k)
               for field in ('original','trial','matched','removed','added')}
            for k in ('cells','wires','power')}
    assert totals['wires']['original']==10655
    outside={k:n for k,n in after['origin']['wires'].items() if k not in rules}
    out=dict(parent=before,trial=after,comparison=totals,project_router_rules=sorted(rules),
             outside_router_rules=outside,comparison_by_rule=rows,judge_sha256=digest,
             gds_sha256=sha,scope='Exact serialized marker and occurrence counts on the parent and ten-buffer GDS. No net326-only trial data.')
    (dest/'drc_delta.json').write_text(json.dumps(out,indent=2)+'\n')
    with (dest/'drc_delta.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print('Wire markers',totals['wires'],'power',totals['power'],'outside',outside)
    print('Cells',totals['cells'],'M4.S.1',after['origin']['wires'].get('M4.S.1',0))


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
