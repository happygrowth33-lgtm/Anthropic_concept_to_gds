"""Use the frozen signoff constraints and timing checks up to and including the 200 ps pin rule."""
import hashlib
import json
from pathlib import Path
import re
import sys


def sha(p):
    with p.open('rb') as data:
        return hashlib.file_digest(data, 'sha256').hexdigest()


def record(dest, corner, odb, spef, proof, flow):
    raw = (dest/'run.log').read_text()
    assert raw.count('CORNER_DONE') == 1 and raw.count('END_INTERNAL_PATHS') == 1
    metrics = {k:float(v) for k,v in re.findall('^SIGNOFF asap7 hbf_dat '+corner+r' (\S+) ([-.\d]+)$',raw,re.M)}
    expected = {'check_ps','setup_reg_ps','setup_pins_rule_ps','hold_reg_wns_ps','slew_violations','cap_violations'}
    assert expected <= metrics.keys(), metrics
    assert metrics['check_ps'] == 1000 and metrics['clock_slew_at_macros_ps'] > 0
    # The project's is_macro filter counts zero here. Count physical RAMs independently.
    geometry = Path(__file__).parent/'measured/geometry.json'
    fill = json.loads((geometry.parent/'fill.json').read_text())
    assert fill['source_odb'] == json.loads(proof.read_text())['trial_odb']
    cells = json.loads(geometry.read_text())['ram_boxes']
    types = sorted({c['master'] for c in cells})
    assert len(cells)==11 and len(types)==4 and all(name.startswith('ram2p_') for name in types)
    inputs = {Path(line[66:]).name:line[:64] for line in (dest/'inputs.sha').read_text().splitlines()}
    models = {n:inputs[n+'_'+corner+'.lib'] for n in types}
    assert raw.count('Found 0 partially unannotated drivers.')==1
    assert raw.count('Found 805 unannotated drivers.')==1
    assert sha(odb) == json.loads(proof.read_text())['trial_odb']
    paths = raw.split('NEGATIVE_INTERNAL_PATHS\n')[1].split('END_INTERNAL_PATHS')[0]
    endpoints = []
    for path in paths.split('Startpoint: ')[1:]:
        endpoint = re.search(r'Endpoint: (.*)',path)[1].split(' (')[0]
        slack = re.search(r'([-\d.]+) +slack \((VIOLATED|MET)\)',path)
        if slack and float(slack[1]) < 0:
            match = re.findall(r'[\^v] (\S+) \((\S+)\)\s*\n[ \d.-]+data arrival time',path)
            pin, master = match[0] if match else (None,None)
            if pin and master in models:
                assert any(pin.rsplit('/',1)[0]==x['name'] and master==x['master'] for x in cells)
            endpoints.append(dict(pin=pin, master=master, start=path.splitlines()[0].split(' (')[0], endpoint=endpoint,
                                  delay=re.search(r'Path Type: (\S+)',path)[1], slack_ps=float(slack[1])))
    for delay,key in [('min','hold_reg_wns_ps'),('max','setup_reg_ps')]:
        data = [v['slack_ps'] for v in endpoints if v['delay']==delay]
        if metrics[key]<0:
            assert data and abs(min(data)-metrics[key])<=0.051, (data,metrics[key])
    record = dict(physical_sram_count=len(cells), sram_libraries=models,
        macro_count_note='metrics.macros is the original is_macro filter value. Physical SRAMs counted from verified DEF/GDS, not via this filter.',
        unannotated_drivers=805, partially_unannotated_drivers=0, corner=corner, approved=False, metrics=metrics, example_failing_paths=endpoints,
        scope='Selected DRT trial pre-fill ODB and OpenRCX SPEF. Project signoff timing section through 200 ps pin rule. No power or strict derates.',
        sha256={p.name:sha(p) for p in [flow/'signoff.tcl',flow/'constraint.sdc',flow/'hbf_dat.sdc',flow/'hbf_wr_cores.sdc',
                                        flow/'busy.tcl',dest/'check.tcl',dest/'run.log',odb,spef]})
    (dest/'report.json').write_text(json.dumps(record,indent=2)+'\n')
    print(corner, {k:metrics[k] for k in sorted(expected)},len(endpoints))


if __name__ == '__main__':
    action, flow, dest, *args = sys.argv[1:]
    assert action == 'record'
    record(Path(dest),args[0],*map(Path,args[1:]),Path(flow))
