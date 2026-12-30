"""Add guides for the four SS nets after accounting for the exact 69-net plan."""
import argparse
import csv
import json
from pathlib import Path
import sys
from unittest.mock import patch
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'edge_relief'))
import route
import audit


def reservations(cache):
    capacity,used=route.load_grid(cache/'original')
    used=used.astype(np.int32)
    before,after=[route.read_rows(cache/'physical'/name) for name in ['original.tsv','trial.tsv']]
    assert set(before)==set(after) and len(after)==69
    for group,sign in [(before,-1),(after,1)]:
        for rows in group.values():
            for u in route.tracks(rows):
                used[u+route.COUNT*2]+=100*sign
    assert np.min(used)>=0 and np.max(used)<32768
    return capacity,used.astype(np.int16),before,after


def plan(cache,work,solver):
    cap,used,prev,chosen=reservations(cache)
    src=work/'original'
    ss=route.read_rows(src/'original.tsv')
    assert len(ss)==4 and not set(ss)&set(prev)
    all_pins=dict(line.split('\t') for line in (src/'slew.tsv').read_text().splitlines())
    assert len(all_pins)==6 and set(all_pins.values())==set(ss)
    assert all_pins.keys()==json.loads((cache/'timing.json').read_text())['SS']['remaining'].keys()
    order=list(dict.fromkeys([all_pins['wire15245/A'],all_pins['_096317_/A'],all_pins['place24596/A'],*ss]))
    assert len(order)==4
    # Reuse the same search with these nets and the updated capacity.
    options=[]
    with patch.object(route,'prepare',return_value=(ss,order,set())),\
         patch.object(route,'load_grid',return_value=(cap,used)):
        for price in (26,11,45,75):
            candidate=route.plan(src,work/f'v{price}',solver,'slew',price,True)
            score=[len(ss)-len(candidate),sum(route.metric(candidate.get(k,v))[0] for k,v in ss.items()),
                   sum(route.metric(candidate.get(k,v))[1] for k,v in ss.items()),price]
            options.append((score,candidate))
    scores,new=min(options,key=lambda x:x[0])
    assert new
    old_only={k:ss[k] for k in new}
    before={**prev,**old_only}
    after={**chosen,**new}
    assert all(after[k]==chosen[k] for k in chosen)
    info,rows=audit.summarize(before,after,cache/'original')
    assert info['total']['increased_excess']==0
    selected=work/'physical'
    selected.mkdir(exist_ok=True)
    route.write_rows(selected/'original.tsv',before)
    route.write_rows(selected/'trial.tsv',after)
    info.update(extra=[r for r in rows if r[0] in new],ss_pins=all_pins,options=[v[0] for v in options],selected=scores,
                old_guide_plan_sha256=route.digest(cache/'physical/trial.tsv'),
                new_guide_plan_sha256=route.digest(selected/'trial.tsv'),
                scope='CUGR grid demand only. Requires separate STA and detailed verification.')
    (work/'plan.json').write_text(json.dumps(info,indent=2)+'\n')
    print('SS_PATCH',len(new),info['extra'],info['total'])


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    plan(*map(Path,sys.argv[1:]))
