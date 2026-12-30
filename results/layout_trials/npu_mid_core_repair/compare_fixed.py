"""Check both five-iteration runs and the exact split between guided and fixed nets."""
from collections import Counter
from pathlib import Path
import csv
import hashlib
import json
import re
import sys

from compare_retry import snapshot, totals

root = Path(__file__).resolve().parent
out = root / 'bypass_screen'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def inspect(base):
    log = (base / 'route.log').read_text()
    assert 'MID_MEASURED' in log and '[ERROR' not in log and 'GRT-0115' in log
    assert re.findall(r'Start extra iteration (\d+)/5', log) == list('12345')
    nets = int(re.findall(r'Routed nets: (\d+)', log)[-1])
    names = set()
    with (base / 'trial.guide').open() as f:
        for line in f:
            name = line.strip()
            assert name and name not in names and next(f).strip() == '('
            shapes = 0
            for row in f:
                if row.strip() == ')':
                    break
                assert len(row.split()) == 5
                shapes += 1
            assert shapes
            names.add(name)
    assert len(names) == nets
    capacity = {k: int(v) for k, v in re.findall(r'^(M[1-7]|Total)\s+(\d+)\s+\d+\s+[0-9.]+%', log.rsplit('Final congestion report:', 1)[1], re.M)}
    assert len(capacity) == 8 and sum(capacity['M'+str(i)] for i in range(1,8)) == capacity['Total']
    snap = snapshot(base / 'congestion.rpt')
    counts = Counter()
    names_seen = Counter()
    with (base / 'congestion.rpt').open() as f:
        for line in f:
            for n in set(re.findall(r'net:([^\s]+)', next(f))):
                family = n.partition('[')[0]
                if family.startswith(('net', '_')):
                    continue
                names_seen[family] += 1
            usage = next(f)
            x1,y1,x2,y2 = map(float,re.findall(r'\d+\.\d+',next(f)))
            x, y = int((x1+x2)/2//20)*20, int((y1+y2)/2//20)*20
            counts[(x,y)] += int(usage.strip().split(':')[-1])
    return names, dict(routed_nets=nets, layer_overflow=totals(log), capacity=capacity,
                       guided_wire_um=int(re.findall(r'Total wirelength: (\d+) um',log)[-1]),
                       guide_sha256=sha(base / 'trial.guide'), log_sha256=sha(base/'route.log'),
                       reported_sample=snap, top_named_buses_by_net_mentions=names_seen.most_common(7),
                       peak_sampled_20um_tiles=[dict(x_um=x, y_um=y, overflow=v) for (x,y),v in counts.most_common(8)])


def compare(a,b):
    inputs = {}
    for name in ('terminals.tsv','macros.tsv','source.sha256'):
        inputs[name] = sha(a / name)
        assert inputs[name] == sha(b / name)
    old, standard = inspect(a)
    new, fixed = inspect(b)
    assert new < old and old - new == {f'by_i[{i}]' for i in range(2048)}
    assert 'fixed=2048 other=73836' in (b / 'route.log').read_text()
    g = json.loads((out / 'geometry.json').read_text())
    d = json.loads((out / 'through_drc.json').read_text())
    assert g['signals'] == 2048 and g['signal_vias'] == 120 and d['violations'] == 0
    delta = {}
    for k, prior in standard['layer_overflow'].items():
        current = fixed['layer_overflow'][k]
        delta[k] = dict(before=prior, after=current, delta=current-prior,
                        reduction_pct=round(100*(1-current/prior),3) if prior else None)
    info = dict(input_hashes=inputs, iterations=5, original=standard, fixed=fixed,
                fixed_feedthroughs=len(old-new), fixed_length_um=g['metal_nm']/1000,
                combined_length_estimate_um=fixed['guided_wire_um']+g['metal_nm']/1000, overflow=delta,
                scope="Same CTS source, terminals and macros. The fixed trial separately routes 2,048 through nets. "
                      "Counts are excess track demand in the global router. Congestion remains in both. "
                      "Samples are capped per direction and are not the full layer totals.")
    (out / 'fixed_comparison.json').write_text(json.dumps(info, indent=2) + '\n')
    with (out / 'fixed_overflow.csv').open('w') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(['layer','original_capacity','fixed_capacity','before','after','change','reduction_pct'])
        for k, stat in delta.items():
            writer.writerow([k,standard['capacity'][k],fixed['capacity'][k],*stat.values()])
    print(delta['Total'],delta['M7'])
    print(fixed['top_named_buses_by_net_mentions'],fixed['peak_sampled_20um_tiles'][:3])


if __name__ == "__main__":
    compare(*map(Path,sys.argv[1:]))
