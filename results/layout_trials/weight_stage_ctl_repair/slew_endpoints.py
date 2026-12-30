"""Audit each over-limit pin in the 1,000 ps signoff reports. No inference for missing corners."""
from collections import Counter
import csv
import json
from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parent
out = root/'measured'
parent, candidate = map(Path, sys.argv[1:3])
assert parent.name == 'weight_stage_ctl_asap7_900_cg_hard'
assert candidate.name == parent.name+'_slew1'
sinks = {}
targets = set()
for line in (root/'weight_stage_ctl.drivers').read_text().splitlines():
    parts = line.split()
    if parts[0] != 'SINK':
        continue
    assert parts[2] not in sinks
    sinks[parts[2]] = parts[1]
    if parts[3] == '1':
        targets.add(parts[2])
moved = set()
for line in (root/'weight_plan.tcl').read_text().splitlines():
    if not line.strip().startswith('{net'):
        continue
    name = line.strip()[1:].split()[0]
    loads = line.rsplit('{',1)[1].rstrip('}').split()
    assert all(sinks[p] == name for p in loads)
    moved.update(loads)
assert len(moved) == 91 and len(targets) == 49 and targets <= moved


def load(job, corner):
    path = job/('signoff_'+corner+'.txt')
    if not path.exists():
        return None
    data = path.read_text()
    keys = dict(re.findall(rf'^SIGNOFF asap7 weight_stage_ctl {corner} (\w+) ([-+0-9.]+)\n',data,re.M))
    if 'registers' not in keys:
        return None
    assert int(keys['check_ps']) == 1000 and int(keys['registers']) == 14297
    violations = {}
    for line in data.splitlines():
        if not line.startswith('OVER slew '):
            continue
        _, _, pin, limit, val, slack, flag = line.split()
        assert float(limit) == 320 and flag == '(VIOLATED)'
        assert pin not in violations and float(slack) <= 0
        violations[pin] = float(val)
    assert len(violations) == int(keys['slew_violations'])
    return violations


report = {}
rows = []
for corner in ('TT','SS','FF'):
    old = load(parent,corner)
    new = load(candidate,corner)
    if new is None:
        continue
    before, after = set(old), set(new)
    if corner == 'TT':
        assert before == targets
    common = before & after
    summary = dict(before=len(before), after=len(after), resolved=len(before-after), new=len(after-before),
                   persistent=len(common), target_TT_pins_before=len(targets & before),
                   target_TT_pins_after=len(targets & after), moved_before=len(moved & before),
                   moved_after=len(moved & after), all_affected_loads=len(sinks),
                   affected_loads_before=len(sinks.keys() & before),
                   affected_loads_after=len(sinks.keys() & after),
                   worst_before_ps=max(old.values(),default=None), worst_after_ps=max(new.values(),default=None),
                   resolved_on_modified_nets=len((before-after) & sinks.keys()),
                   new_on_modified_nets=len((after-before) & sinks.keys()),
                   worst_after_pin=max(new,key=new.get) if new else None,
                   new_buffer_inputs=sum(pin.startswith('eco_slew_') for pin in after))
    for pin in sorted(before|after):
        status = 'persistent' if pin in common else 'resolved' if pin in before else 'new'
        rows.append((corner,pin,status,old.get(pin),new.get(pin),sinks.get(pin),
                     int(pin in targets),int(pin in moved)))
    report[corner] = summary
    print(corner, summary)
assert 'TT' in report and 'SS' in report
fields = ['corner','pin','status','before_over_limit_ps','after_over_limit_ps','original_net_if_edited',
          'target_TT','moved_to_new_buffer']
with (out/'slew_endpoints.csv').open('w',newline='') as stream:
    writer = csv.writer(stream,lineterminator='\n')
    writer.writerow(fields)
    writer.writerows(rows)
data = dict(limit_ps=320, check_ps=1000, parent=parent.name, trial=candidate.name, corners=report,
            notes='Only over-limit pins appear in the input lists. A blank value means no violation reported, not a measured zero slew.')
(out/'slew_endpoints.json').write_text(json.dumps(data, indent=2)+'\n')
