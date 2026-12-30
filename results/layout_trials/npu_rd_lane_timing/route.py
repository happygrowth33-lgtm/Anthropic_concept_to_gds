"""Verify the last completed router iteration and the reopened trial checkpoint."""
import json
import hashlib
import re
import sys
from pathlib import Path

output = Path(__file__).resolve().parent / 'measured'
parent, trial, transcript = map(Path, sys.argv[1:4])
rel = Path('logs/asap7/npu_rd_lane/base/5_2_route.json')
baseline = json.loads((parent/rel).read_text())
routed = json.loads((trial/rel).read_text())
log = transcript.read_text()
reopened = (output/'reopen.log').read_text()
assert "ECO router's violations 0" in log and 'REOPENED 86 NETS, 23 BUFFERS, 24 SIZED' in log
assert 'LANE_REOPEN_OK changes=47 routed=86 supply=94' in reopened
count = re.search(r'^CHECKED signals=(\d+) no_wire=(\d+) ', reopened, re.M)
assert count and int(count[2]) == 0
series = list(map(int,re.findall(r'DRT-0199\]\s+Number of violations = (\d+)\.',log)))
lengths = list(map(int,re.findall(r'^Total wire length = (\d+) um\.',log,re.M)))
vias = list(map(int,re.findall(r'^Total number of vias = (\d+)\.', log,re.M)))
# The router may print the final totals again after the last iteration.
if len(lengths) == len(vias) == len(series) + 1:
    assert lengths[-1] == lengths[-2] and vias[-1] == vias[-2]
    lengths.pop()
    vias.pop()
assert len(lengths) == len(vias) == len(series) and series[-1] == routed['detailedroute__route__drc_errors'] == 0
assert routed['detailedroute__route__wirelength'] in (-1, lengths[-1])
assert re.findall(r'DRT-0501\] Runtime: ([0-9.]+)s',log)
for line in (output/'route.sha256').read_text().splitlines():
    expected,name = line.split()
    with (trial/'results/asap7/npu_rd_lane/base'/name).open('rb') as f:
        assert hashlib.file_digest(f, 'sha256').hexdigest() == expected
old = baseline['detailedroute__route__wirelength']
old_vias = baseline['detailedroute__route__vias']
summary = dict(
    parent=parent.name, router_violations=series, wire_um=lengths[-1],
    raw_length=routed['detailedroute__route__wirelength'], parent_wire_um=old,
    delta_wire_um=lengths[-1]-old, parent_vias=old_vias, vias=vias[-1],
    delta_vias=vias[-1]-old_vias, runtime_s=float(re.findall(r'DRT-0501\] Runtime: ([0-9.]+)s',log)[-1]),
    sized=24, buffers=23, power_pins=94, reopened_nets=86,
    multi_terminal_nets=int(count[1]), missing_wires=int(count[2]),
    scope='Routing and database inspection only. Post-route extraction and GDS checks pending.')
(output/'route.json').write_text(json.dumps(summary,indent=2)+'\n')
(output/'5_2_route.raw.json').write_bytes((trial/rel).read_bytes())
(output/'5_2_route.json').write_text(json.dumps(dict(routed,detailedroute__route__wirelength=lengths[-1]))+'\n')
print(summary)
