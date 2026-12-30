"""Trace extracted capacitance changes on the worst internal path of the routed lane."""
import csv
import json
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
out = root / 'measured'
sys.path.insert(0, str(root.parent / 'weight_stage_ctl_repair'))
from parasitics import read_spef


def compare(baseline, trial):
    rpt = (trial / 'reports/asap7/npu_rd_lane/base/6_finish.rpt').read_text()
    path = next(p for p in rpt.split("Startpoint: ")[1:]
                if p.startswith('u_ctl.rq_act$') and '\nEndpoint: _30452_ ' in p
                and 'Path Type: max' in p and 'slack (VIOLATED)' in p)
    data = path.split('u_ctl.rq_act$_DFFE_PN0P_/QN ', 1)[1].split('data arrival time', 1)[0]
    nets = re.findall(r'^\s+(\S+) \(net\)$', data, re.M)
    assert len(nets) == len(set(nets)) == 17 and nets[-1] == 'net21271'
    delay = float(re.search(r'([-0-9.]+)\s+slack \(VIOLATED\)', path)[1])
    before, after = [read_spef(d / "results/asap7/npu_rd_lane/base/6_final.spef",
                              set(nets), "npu_rd_lane") for d in (baseline, trial)]
    changed = {x['instance_or_sink'] for x in csv.DictReader((root / 'changes.csv').open()) if x['change']=='size'}
    rows = []
    for net in nets:
        a, b = before[net], after[net]
        assert a['driver'] == b['driver'] and a['loads'] == b['loads']
        rows.append(dict(net=net, driver=a['driver'], sized=int(a['driver'].split('/')[0] in changed),
                         original_fF=a['wire_fF'], trial_fF=b['wire_fF'],
                         delta_fF=round(b['wire_fF'] - a['wire_fF'], 6),
                         original_resistors=a['resistors'], trial_resistors=b['resistors']))
    assert after[nets[-1]]['loads'] == {'_30452_/ENA'}
    summary = dict(start='u_ctl.rq_act$_DFFE_PN0P_/QN', end='_30452_/ENA', setup_ps=delay,
                   nets=len(rows), sized_drivers=sum(row['sized'] for row in rows),
                   delta_wire_fF=round(sum(row['delta_fF'] for row in rows),6),
                   largest_increase=max(rows,key=lambda row:row['delta_fF']),
                   scope='ORFS finish report, internal setup. SPEF totals exclude pin capacitance. Resistance counts are network sizes, not series resistance.')
    with (out / 'gate_path.csv').open('w') as f:
        w=csv.DictWriter(f, fieldnames=rows[0].keys(),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    (out / 'gate_path.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(summary)


if __name__ == '__main__':
    compare(*map(Path,sys.argv[1:]))
