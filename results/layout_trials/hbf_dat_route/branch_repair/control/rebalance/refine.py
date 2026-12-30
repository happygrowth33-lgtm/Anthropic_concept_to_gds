"""Reject cells whose output was unreachable in OpenROAD's route RC estimator."""
from pathlib import Path
import json
import sys
import re

from changes import build, groups


def refine(src, target, log):
    lines = log.read_text().splitlines()
    warnings = [s for s in lines if 'EST-0026' in s]
    drop = {}
    for w in warnings:
        m = re.fullmatch(r'\[WARNING EST-0026\] Missing route to pin (\S+)/Y in net (\S+)\.',w)
        assert m
        drop[m[1]] = m[2]
    assert len(warnings) == 2
    assert drop == {'place24999':'net24997','place20539':'net20537'}
    base = json.loads((log.parents[2]/'pin_check.json').read_text())
    assert all(base[k]['pins']['Y']['net'] == v for k,v in drop.items())
    (target/'rejected.log').write_text('\n'.join(warnings)+'\n')
    original = dict(groups)
    try:
        for key, edits in original.items():
            groups[key] = {n:v for n,v in edits.items() if n not in drop}
        build(src, target, 'op-valid-data')
    finally:
        groups.update(original)
    keep = json.loads((target/'selected.json').read_text())
    assert set(keep) == set(base)-set(drop) and len(keep)==4


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Enable assertions')
    refine(*map(Path,sys.argv[1:]))
