"""Propose the next spine clock plan from real routed pin timings and provisional child latencies.

Inputs are the clock plan used by the current spine, spine_model.py reports from
an extracted layout, and the seven independent CTS reports. Output is written
to the trial directory only. No parent run or production placement is edited.
"""
import argparse
import csv
import json
import re
from pathlib import Path
from statistics import fmean

CHILD = {
    's': 'npu_act_seg', 't': 'mac_tile_fp4_core', 'a': 'npu_edge_a',
    'b': 'npu_edge_b', 'm': 'npu_mid_core', 'h': 'npu_hbm_end', 'f': 'npu_flash_end'
}
CORNERS = ('TT', 'SS', 'FF')


def read_pins(path, corner):
    text = path.read_text()
    assert f'DONE {corner}' in text and 'VIOLATED' not in text and '[ERROR' not in text
    pins = {}
    for p, e, t, slew in re.findall(r'^SPINE (\S+) (rise|fall) (\S+) (\S+)$', text, re.M):
        assert (p, e) not in pins
        pins[p, e] = (float(t), float(slew))
    assert len(pins) == 56
    return pins


def latency(path, block):
    text = path.read_text()
    assert f'DONE {block}' in text and '[ERROR' not in text
    # First report includes macro internal latency. Use rising min and max,
    # as in flow/signoff.tcl. The clock is propagated to the registers.
    first = text.split('EXTERNAL')[0].split('rise -> rise')[1].split('fall -> fall')[0]
    m = re.search(r'^\s*([.0-9]+)\s+([.0-9]+) latency$', first, re.M)
    lo, hi = map(float, m.groups())
    assert 0 <= lo <= hi
    return lo, hi


def calculate(data, out, complete=True):
    lines = (data / 'original_places.txt').read_text().splitlines()
    plan = {row[0]: float(row[2]) for row in map(str.split, lines) if row and row[0].startswith('ck_')}
    ports = {row[0] for row in map(str.split, lines) if row and row[0].startswith(('ck_', 'rn_'))}
    assert len(ports) == 28 and len(plan) == 15
    times = {c: read_pins(data / (c + '.txt'), c) for c in CORNERS}
    edges = []
    for c, pins in times.items():
        assert set(pins) == {(p, e) for p in ports for e in ('rise','fall')}
        for p in sorted(ports):
            rise, rs = pins[p, 'rise']
            fall, fs = pins[p, 'fall']
            high = fall - rise if p in plan else None
            low = 1000.0 - high if high is not None else None
            if high is not None:
                assert 0 < high < 1000
            edges.append([c, p, rise, fall, rs, fs, high, low])
    out.mkdir(exist_ok=True, parents=True)
    with (out / 'edges.csv').open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['corner', 'pin', 'rise_ps', 'fall_ps', 'rise_slew_ps', 'fall_slew_ps',
                    'high_ps_1GHz', 'low_ps_1GHz'])
        for row in edges:
            w.writerow([round(x, 4) if isinstance(x, float) else x for x in row])
    arrivals = {p: times['TT'][p, 'rise'][0] + plan[p] for p in plan}
    common = fmean(arrivals.values())
    assert abs(sum(t - common for t in arrivals.values())) < 1e-6
    depths = {}
    for b in CHILD.values():
        path = data / (b + '-latency.txt')
        if not complete and (not path.exists() or f'DONE {b}' not in path.read_text()):
            continue
        depths[b] = latency(path, b)
    proposed, ticks, table = {}, {}, []
    for p, depth in plan.items():
        b = CHILD[p[3]]
        if b not in depths:
            continue
        lo, hi = depths[b]
        # Both FP4 tiles intentionally tick 150 ps later than the other blocks.
        offset = 150 if p.startswith('ck_t') else 0
        new = (lo + hi) / 2 - offset
        # The existing layout shows the net clock path error added after CTS.
        # A positive residual means less delay should be inserted on the next run.
        residual = arrivals[p] - common
        proposed[p] = round(new + residual, 1)
        assert proposed[p] > 0
        ticks[p] = times['TT'][p, 'rise'][0] + new
        table.append([p, b, depth, lo, hi, offset, round(new, 3), round(residual, 3),
                      round(ticks[p], 3), proposed[p]])
    with (out / 'branches.csv').open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['pin','child','old_plan_ps','child_min_ps','child_max_ps','target_offset_ps',
                    'adjusted_midpoint_ps','route_residual_ps','current_adjusted_tick_ps','proposed_ps'])
        w.writerows(table)
    print(f'{len(depths)} of 7 child types measured, {len(table)} of 15 branches')
    if complete:
        assert proposed.keys() == plan.keys()
        assert all(abs((ticks[p] - (proposed[p] - plan[p])) - common) <= .051 for p in plan)
        trial = []
        for line in lines:
            if line.startswith('ck_'):
                p, y, _ = line.split()
                line = f'{p} {y} {proposed[p]:.1f}'
            trial.append(line)
        assert [l.split()[:2] for l in lines] == [l.split()[:2] for l in trial]
        (out / 'npu_spine_places.txt').write_text('\n'.join(trial) + '\n')
        summary = {'stage':'trial inputs, no new route', 'branches':len(table),
                   'existing_spine_with_updated_child_estimates_ps':round(max(ticks.values())-min(ticks.values()),3),
                   'latest_pin':max(ticks,key=ticks.get), 'earliest_pin':min(ticks,key=ticks.get)}
        (out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')


if __name__ == '__main__':
    here = Path(__file__).resolve().parent
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--data', type=Path, default=here / 'data')
    args.add_argument('--out', type=Path, default=here)
    args.add_argument('--partial', action='store_true', help='only export measured rows, no timing plan')
    opts = args.parse_args()
    calculate(opts.data, opts.out, not opts.partial)
