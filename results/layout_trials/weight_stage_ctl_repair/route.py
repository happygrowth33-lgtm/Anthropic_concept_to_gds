"""Check the router transcript against the reopened ECO database and its job metrics."""
import csv
import json
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
dest = root/'measured'
rel = Path('logs/asap7/weight_stage_ctl/base/5_2_route.json')


def numbers(text, key):
    return list(map(int,re.findall(key+r'(\d+)',text,re.MULTILINE)))


def audit(original, trial, log):
    rows=list(csv.DictReader((root/'buffers.csv').open()))
    transcript=log.read_text()
    counts=numbers(transcript, r'Number of violations = ')
    assert counts==[959,91,55,7,7,0]
    assert "ECO router's violations 0" in transcript
    lengths=numbers(transcript,r'^Total wire length = ')
    vias=numbers(transcript,r'^Total number of vias = ')
    assert lengths[-2:]==[557114,557114] and vias[-2:]==[1023314,1023314]
    reopened=(dest/'reopen.log').read_text()
    matches=re.findall(r'^REOPENED (\S+) (\S+) (\S+) (\d+) (\d+) (\d+)',reopened,re.M)
    assert len(matches)==len(rows)==10
    for (net,branch,inst,x,y,n),row in zip(matches,rows):
        assert (net,branch,x,y,n)==tuple(row[k] for k in ('net','branch','x_nm','y_nm','moved_loads'))
        assert inst.startswith('eco_slew_')
    assert 'ECO_REOPEN_OK nets=21 cells=10 sinks=91 power_pins=20' in reopened
    assert 'CHECKED signals=81793 no_wire=0' in reopened
    before,after=(json.loads((path/rel).read_text()) for path in (original,trial))
    prefix='detailedroute__route__'
    assert after[prefix+'drc_errors']==before[prefix+'drc_errors']==0
    assert after[prefix+'wirelength']==lengths[-1]
    assert (trial/rel.with_name('5_2_route.external.log')).read_bytes()==log.read_bytes()
    ref_len, ref_vias=(before[prefix+k] for k in ('wirelength','vias'))
    summary=dict(parent=original.name,trial=trial.name,router_violations_by_iteration=counts,
                 parent_wire_um=ref_len, rerouted_um=lengths[-1], delta_wire_um=lengths[-1]-ref_len,
                 parent_vias=ref_vias, rerouted_vias=vias[-1], delta_vias=vias[-1]-ref_vias,
                 total_route_runtime_s=float(re.search(r'DRT-0501\] Runtime: ([0-9.]+)s',transcript)[1]),
                 signal_nets_with_multiple_terminals=81793,missing_wires=0,changed_nets=21,
                 power_pins_connected=20,retargeted_loads=91,added_buffers=10,
                 scope='Detailed route and ODB reopening. No extracted timing, independent GDS DRC or functional approval implied.')
    (dest/'route.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(summary)


if __name__=='__main__':
    audit(*map(Path,sys.argv[1:]))
