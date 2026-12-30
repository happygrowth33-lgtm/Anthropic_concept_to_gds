"""Compare the physical E4 and V53 SPEF runs without changing any timing view."""
from pathlib import Path
import sys
import json
import csv
import re

src = Path(__file__).resolve().parent
sys.path.insert(0, str(src.parent / 'enable'))
from review import analyze, read, sha

if not __debug__:
    raise ValueError("Assertions are required")


def compare(pre, post, out):
    rc = read(out / 'rc.json')
    assert rc['total'] == 29402 and rc['count']['moved'] + rc['count']['stack'] == 53
    result, deltas, summary = {}, [], []
    for c in ('TT', 'FF', 'SS'):
        left, p, m = analyze(pre, c)
        right, q, n = analyze(post, c)
        a, b = left['inputs'], right['inputs']
        assert a[:5] == b[:5] and a[7:] == b[7:] and a[5] != b[5]
        assert rc['input_sha'] == [a[6], b[6]]
        assert p.keys() == q.keys()
        for folder in (pre, post):
            raw = (folder / (c + '.log')).read_text()
            assert len(re.findall('^PAIR ', raw, re.M)) == len(p)
            stamps = (folder / (c + '.inputs')).read_text().splitlines()
            assert all(re.match('[a-f0-9]{64}  ', line) for line in stamps)
        def warn(folder):
            return [s for s in (folder / (c + '.log')).read_text().splitlines()
                    if s.startswith('[WARNING')]
        assert warn(pre) == warn(post)
        diff = [k for k in p if p[k] != q[k]]
        shared = [k for k in sorted(n.keys() & m.keys()) if m[k][0] == n[k][0]]
        changed = [k for k in shared if n[k] != m[k]]
        result[c] = dict(before=left, after=right, pairs=len(q), pair_differences=len(diff),
                         closed=sorted(m.keys()-n.keys()), new_negative=sorted(n.keys()-m.keys()),
                         changed_launch=sorted((n.keys() & m.keys())-set(shared)),
                         changed_negative=len(changed), warnings=len(warn(post)))
        for k in sorted(diff):
            deltas.append([c, *k, p[k], q[k], round(q[k]-p[k], 6)])
        for k in changed:
            deltas.append([c, 'internal_negative', 'max', m[k][0], k, m[k][1], n[k][1],
                           round(n[k][1]-m[k][1], 6)])
        for role, rec in [('E4',left), ('E4-V53',right)]:
            w, g = rec['worst'], rec['metrics']
            summary.append([c, role, w['max']['slack_ps'], w['min']['slack_ps'],
                            g['negative_max'], g['negative_min'], g['setup_in_ps'],
                            g['setup_out_ps'], int(g['slew_violations']), int(g['cap_violations']),
                            w['max']['src'], w['max']['dst']])
        print(c,summary[-1][2:8],len(diff),'of',len(p),'pairs changed,',len(changed),
              'negative setup changes, opened',len(n.keys()-m.keys()),'closed',len(m.keys()-n.keys()))
    (out/'timing.json').write_text(json.dumps(result, indent=2)+'\n')
    for name, header, data in [
        ('slack', 'corner version setup_reg_ps hold_reg_ps setup_negative hold_negative setup_in_local_ps setup_out_local_ps slew cap launch endpoint',summary),
        ('delta', 'corner group mode launch endpoint before_ps after_ps change_ps',deltas)]:
        with (out / (name + '.csv')).open('w',newline='') as f:
            fcsv = csv.writer(f, lineterminator='\n')
            fcsv.writerow(header.split())
            fcsv.writerows(data)


if __name__ == '__main__':
    compare(*map(Path,sys.argv[1:]))
