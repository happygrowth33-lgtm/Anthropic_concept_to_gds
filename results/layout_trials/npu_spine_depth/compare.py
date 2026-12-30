"""Compare routed spine outputs under an identical provisional child model."""
import argparse
import csv
import json
from pathlib import Path

from balance import CORNERS, read_pins


def measure(folder, branches):
    checks = {}
    ticks = {}
    for corner in CORNERS:
        pins = read_pins(folder / (corner + '.txt'), corner)
        assert {p for p, _ in pins if p.startswith('ck_')} == branches.keys()
        high = {p: pins[p, 'fall'][0] - pins[p, 'rise'][0] for p in branches}
        assert 0 < min(high.values()) <= max(high.values()) < 1000
        checks[corner] = {
            'minimum_high_ps': round(min(high.values()), 3),
            'minimum_low_ps': round(1000 - max(high.values()), 3),
            'peak_clock_slew_ps': round(max(pins[p, e][1] for p in branches
                                            for e in ('rise', 'fall')), 3),
            'last_reset_rise_ps': round(max(t for (p, e), (t, _) in pins.items()
                                             if p.startswith('rn_') and e == 'rise'), 3),
        }
        if corner == 'TT':
            ticks = {p: pins[p, 'rise'][0] + d for p, d in branches.items()}
    checks['estimated_TT_span_ps'] = round(max(ticks.values()) - min(ticks.values()), 3)
    checks['earliest'] = min(ticks, key=ticks.get)
    checks['latest'] = max(ticks, key=ticks.get)
    return checks, ticks


def compare(before, after, table):
    with table.open() as f:
        branches = {row['pin']: float(row['adjusted_midpoint_ps']) for row in csv.DictReader(f)}
    assert len(branches) == 15
    ref, old = measure(before, branches)
    trial, new = measure(after, branches)
    summary = {
        'model': 'Extracted spine pin delays plus the same provisional TT child midpoints, FP4 offset removed',
        'reference': ref, 'trial': trial,
        'estimated_TT_span_change_ps': round(trial['estimated_TT_span_ps'] - ref['estimated_TT_span_ps'], 3),
    }
    with (after / 'ticks.csv').open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['pin', 'old_tick_ps', 'trial_tick_ps', 'delta_ps'])
        for p in branches:
            w.writerow([p, round(old[p], 3), round(new[p], 3), round(new[p] - old[p], 3)])
    (after / 'comparison.json').write_text(json.dumps(summary, indent=2) + '\n')
    return summary


if __name__ == '__main__':
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', type=Path, default=here / 'data')
    parser.add_argument('--after', type=Path, default=here / 'depth1')
    parser.add_argument('--table', type=Path, default=here / 'branches.csv')
    opts = parser.parse_args()
    print(compare(opts.before, opts.after, opts.table))
