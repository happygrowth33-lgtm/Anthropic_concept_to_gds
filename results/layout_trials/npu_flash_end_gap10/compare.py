"""Run with python3 compare.py <baseline run> <gap10 run> --openroad <OpenROAD binary>."""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path

BASE = Path('asap7/npu_flash_end/base')


def read_metrics(run):
    # ORFS emits metrics twice, before and after clock balancing. Verify the last set.
    metrics = json.loads((run / 'logs' / BASE / '4_1_cts.json').read_text())
    report = (run / 'reports' / BASE / '4_cts_balanced.rpt').read_text()
    result = {}
    for name, key, label in [('setup_ps', 'setup__ws', 'worst slack max'),
                             ('tns_ps', 'setup__tns', 'tns max')]:
        result[name] = metrics['cts__timing__' + key]
        value = float(re.search(r'^' + label + r' ([-.0-9]+)', report, re.M)[1])
        assert abs(value - result[name]) < 0.011, label
    result['hold_ps'] = metrics['cts__timing__hold__ws']
    result['slew_violations'] = metrics['cts__timing__drv__max_slew']
    return result


def probe(run, openroad):
    db = run / 'results' / BASE / '4_cts.odb'
    log = subprocess.check_output(
        [openroad, '-exit', '-no_init', '-no_splash', '-threads', '1',
         str(Path(__file__).with_name('probe.tcl'))],
        env=dict(os.environ, CTS_DB=str(db)), text=True)
    assert 'PLACEMENT_OK 1000' in log and 'PROBE_END' in log
    boxes = {}
    for line in log.splitlines():
        if line.startswith('MACRO '):
            _, model, instance, x, y, right, top, orient = line.split()
            boxes[instance] = (model, int(x), int(y), int(right), int(top), orient)
    lanes = [v for v in boxes.values() if v[0] == 'npu_rd_lane']
    assert len(lanes) == 4 and len(set(v[4] for v in lanes)) == 1
    edges = {'npu_rd_lane': lanes[0][4], 'npu_link_host': boxes['u_link'][2]}
    holds, valid = [], {}
    for line in log.splitlines():
        if not line.startswith('NET '):
            continue
        a, b = [pin.split(',') for pin in line[4:].split('|')]
        for (name, model, term, _, y), (other, _, _, _, other_y) in [(a, b), (b, a)]:
            if model not in edges or abs(int(y) - edges[model]) > 150:
                continue
            span = abs(int(y) - int(other_y)) / 1000
            if other.startswith('hold'):
                holds.append(span)
            if name == 'u_link' and term.startswith('r_valid['):
                valid[term] = span
    assert len(valid) == 4 and holds
    result = read_metrics(run)
    result.update(run=run.name, gap_um=(edges['npu_link_host'] - edges['npu_rd_lane']) / 1000,
                  hold_segments=len(holds), hold_over_50um=sum(d > 50 for d in holds),
                  longest_hold_dy_um=max(holds), r_valid_first_segment_dy_um=valid)
    return boxes, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('trial', type=Path)
    parser.add_argument('--openroad', default='openroad')
    args = parser.parse_args()
    for path in ('sources.json', 'results/asap7/npu_flash_end/base/1_2_yosys.v',
                 'src/flow/npu_flash_end.sdc', 'src/flow/npu_flash_end.mk'):
        assert (args.baseline / path).read_bytes() == (args.trial / path).read_bytes(), path
    old, base = probe(args.baseline, args.openroad)
    new, trial = probe(args.trial, args.openroad)
    assert set(old) == set(new)
    for key, (model, x, y, right, top, orient) in old.items():
        offset = -8640 if model == 'npu_rd_lane' else 0
        assert new[key] == (model, x, y + offset, right, top + offset, orient)
    print(json.dumps(dict(stage='balanced CTS', baseline=base, trial=trial), indent=2))


if __name__ == '__main__':
    main()
