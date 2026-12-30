"""Locate new slow-corner markers and compare drawn routes and extracted capacitances."""
from collections import defaultdict
from pathlib import Path
import csv
import hashlib
import json
import re
import sys
from parasitics import read_spef

out = Path(__file__).resolve().parent/'measured'
original, candidate, trial_def = map(Path, sys.argv[1:4])
with (out/'slew_endpoints.csv').open() as stream:
    rows = [r for r in csv.DictReader(stream) if r['corner']=='SS' and r['status']=='new']
assert len(rows)==7
new_pins = {r['pin']:float(r['after_over_limit_ps']) for r in rows}


def find_nets(path):
    targets = defaultdict(dict)
    for pin in new_pins:
        inst, port = pin.split('/')
        targets[inst][port] = pin
    groups = defaultdict(dict)
    with path.open() as f:
        for line in f:
            parts = line.split(maxsplit=2)
            if len(parts)!=3 or parts[1] not in targets:
                continue
            text = parts[2]
            while ';' not in text:
                text += next(f)
            pairs = dict(re.findall(r'\.(\w+)\((\S+?)\)',text))
            for key, full_pin in targets[parts[1]].items():
                netname = pairs[key]
                groups[netname][full_pin] = new_pins[full_pin]
    assert set().union(*(set(pins) for pins in groups.values())) == set(new_pins)
    return dict(groups)


def wires(path,names):
    with path.open('rb') as f:
        matches={}
        for line in f:
            if not line.startswith(b'    - '):
                continue
            net=line.split(None,2)[1].decode()
            if net not in names:
                continue
            while b';' not in line:
                line+=next(f)
            assert b' + ROUTED ' in line
            matches[net]=hashlib.sha256(line).hexdigest()
            if len(matches)==len(names): break
    assert set(matches)==names
    return matches


identical = find_nets(original/'6_final.v')
assert identical == find_nets(candidate/'6_final.v')
names = set(identical)
before_routes = wires(original/'6_final.def',names)
after_routes = wires(trial_def,names)
old=read_spef(original/'6_final.spef',names)
new=read_spef(candidate/'6_final.spef',names)
summary={}
for name,pins in sorted(identical.items()):
    a=old[name]
    b=new[name]
    assert a['loads']==b['loads'] and set(pins)<=b['loads']
    assert a['driver']==b['driver']
    summary[name]=dict(driver=b['driver'], sinks=len(b['loads']), above_limit_ps=pins,
                       same_DEF_record=before_routes[name]==after_routes[name],
                       wire_fF_before=a['wire_fF'], wire_fF_after=b['wire_fF'],
                       delta_fF=round(b['wire_fF']-a['wire_fF'],6),
                       before_DEF_sha256=before_routes[name], after_DEF_sha256=after_routes[name])
    print(name,{k:v for k,v in summary[name].items() if 'sha256' not in k})
(out/'ss_new_nets.json').write_text(json.dumps(dict(
    scope='New SS pins only. The same DEF record does not imply the same coupling to other nets.',
    nets=summary),indent=2)+'\n')
