"""How long before or after the own Active the first flit of the partner came, for every start of a link, at both ends (from the probes)."""
import re, sys
ev = {}
for l in open(sys.argv[1], errors='replace'):
    m = re.match(r'PRB (\d+) (\d+) (\w+) (.*) (tb_die\S+)', l)
    if not m: continue
    end = 'NPU' if 'u_npu' in m[5] else 'base die'
    ch = int(re.search(r'ch\[(\d)\]' if end == 'NPU' else r'side\[(\d)\]', m[5])[1])
    t = int(m[1]); t = t / 1000 if t > 1_000_000 else t
    kv = dict(zip(m[4].split()[::2], m[4].split()[1::2]))
    e = ev.setdefault((end, ch), {'heard': None, 'act': None, 'out': []})
    if m[3] == 'lsm':
        if kv['rst_n'] == '0' or kv['st'] == '0':
            if e['heard'] and e['act']: e['out'].append(e['heard'] - e['act'])
            e['heard'] = e['act'] = None
        if kv['heard'] == '1' and e['heard'] is None: e['heard'] = t
        if kv['st'] == '6' and e['act'] is None: e['act'] = t
for (end, ch), e in sorted(ev.items()):
    if e['heard'] and e['act']: e['out'].append(e['heard'] - e['act'])
    d = sorted(e['out'])
    print(f'{end} {ch}: {len(d)} starts, good flit heard before own Active: {sum(x < 0 for x in d)}, in ns {[int(x) for x in d]}')
