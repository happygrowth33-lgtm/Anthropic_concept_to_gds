import re, sys
f, ch, a, b = sys.argv[1], int(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
last, n = {}, 0
for l in open(f, errors='replace'):
    m = re.match(r'PRB (\d+) (\d+) (\w+) (.*) (tb_die\S+)', l)
    if not m: continue
    t = int(m[1]); t = t / 1000 if t > 1_000_000 else t
    if (f'ch[{ch}].u_npu' if 'u_npu' in m[5] else f'side[{ch}]') not in m[5]: continue
    who = 'NPU ' if 'u_npu' in m[5] else 'BASE'
    kv = dict(zip(m[4].split()[::2], m[4].split()[1::2]))
    key = (who, m[3])
    d = {k: v for k, v in kv.items() if last.get(key, {}).get(k) != v}
    last[key] = kv
    if a < t < b:
        print(f'{t:10.1f} {who} {m[3]:4s} ' + ' '.join(f'{k}={v}' for k, v in d.items())); n += 1
print(n)
