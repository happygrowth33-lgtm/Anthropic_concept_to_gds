"""Compare three DRC-repaired channel routes against an identical reference.

Take the directories containing compare.py output in order (546 repairs,
54 track moves, selected moves). Never infer STA improvements from wire RC.
"""
import csv
import hashlib
import json
from pathlib import Path
from statistics import fmean
import sys


def load(folder):
    doc = json.loads((folder / 'comparison.json').read_text())
    source = folder / 'paths.csv'
    assert hashlib.sha256(source.read_bytes()).hexdigest() == doc['paths_sha256']
    with source.open() as f:
        rows = list(csv.DictReader(f))
    table = {r['net']: r for r in rows}
    assert len(table) == len(rows) == 2230
    return doc['input_sha256'], table


def compare(first, alternate, selected, dest):
    inputs, tables = zip(*(load(p) for p in (first, alternate, selected)))
    for k in ('original.spef', 'pairs.tsv', 'npu_flash_end.lef', 'npu_strip.lef'):
        assert len({row[k] for row in inputs}) == 1
    base, proposed, final = tables
    assert base.keys() == proposed.keys() == final.keys()
    measures = ('r_ohm', 'total_fF', 'ground_fF', 'mutual_fF')
    rows = []
    for net, old in base.items():
        a, b = proposed[net], final[net]
        for k in ('driver', 'kind', 'x_strip_nm', 'x_flash_nm', 'via_x_nm',
                  *('old_'+m for m in measures)):
            assert old[k] == a[k] == b[k]
        row = dict(net=net, kind=old['kind'], driver=old['driver'])
        for stage, entry in zip(('repair', 'short', 'select'), (old, a, b)):
            for k in ('upper_track_nm', 'lower_track_nm'):
                row[stage+'_'+k] = int(entry[k])
            row[stage+'_m5_nm'] = int(entry['upper_track_nm'])-int(entry['lower_track_nm'])
            for m in measures:
                row[stage+'_'+m] = round(float(entry['new_'+m]), 9)
        for k in ('upper_track_nm','lower_track_nm'):
            assert b[k] == (a if row['select_m5_nm'] != row['repair_m5_nm'] else old)[k]
        for stage in ('short','select'):
            changed = row[stage+'_m5_nm'] != row['repair_m5_nm']
            if changed:
                assert row['kind'] == 'bridge' and 128 <= row[stage+'_m5_nm'] < row['repair_m5_nm']
            row[stage+'_changed'] = changed
            for m in measures:
                row[stage+'_delta_'+m] = round(row[stage+'_'+m]-row['repair_'+m], 9)
            if not changed:
                assert row[stage+'_delta_r_ohm'] == 0
        assert row['select_changed'] == (row['short_changed'] and
            row['short_delta_r_ohm'] < 0 and row['short_delta_total_fF'] < 0)
        rows.append(row)
    report = {'accepted': False, 'scope': 'Signal seam relative to the repaired channel, no cell pins, loads, timing or child internal shapes.',
              'inputs': dict(zip(('repair','short','select'),inputs))}
    for stage in ('short','select'):
        changed = [v for v in rows if v[stage+'_changed']]
        others = [v for v in rows if not v[stage+'_changed']]
        report[stage] = dict(m5_saved_nm=sum(v['repair_m5_nm']-v[stage+'_m5_nm'] for v in changed))
        for group, subset in (('changed',changed), ('others',others), ('all',rows),
                              ('bridges',[v for v in rows if v['kind']=='bridge'])):
            stats = {'count':len(subset)}
            for m in measures:
                before = fmean(v['repair_'+m] for v in subset)
                after = fmean(v[stage+'_'+m] for v in subset)
                delta = [v[stage+'_delta_'+m] for v in subset]
                stats[m] = dict(before=round(before,9), after=round(after,9),
                    percent=round(100*(after-before)/before,6) if before else None,
                    lower=sum(d<0 for d in delta), higher=sum(d>0 for d in delta),
                    same=delta.count(0), minimum=min(delta), maximum=max(delta),
                    max_net=subset[delta.index(max(delta))]['net'])
            report[stage][group]=stats
    dest.mkdir(exist_ok=True,parents=True)
    with (dest/'choices.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    (dest/'choices.json').write_text(json.dumps(report,indent=2)+'\n')
    print('CHANNEL_CANDIDATES', len(rows), *(report[k]['changed']['count'] for k in ('short','select')))


if __name__ == '__main__':
    compare(*map(Path,sys.argv[1:]))
