"""Compares the bit positions printed in the brief with records.py.   python chk_text.py <brief>"""
import re, sys
import records as R
t = open(sys.argv[1]).read()
L = t.splitlines()
i0 = next(i for i, l in enumerate(L) if l.startswith("tile_mat: "))
i1 = next(i for i, l in enumerate(L) if l.startswith("request table: "))
recs, cur = {}, None
for l in L[i0:i1 + 1]:
    m = re.match(r"^([a-z_ ]+): (.*)$", l)
    if m and not l.startswith(" "): cur = m.group(1); recs[cur] = m.group(2)
    else: recs[cur] += " " + l.strip()
bad = 0
common = {n: (b, k) for n, b, k, _ in R.COMMON}
def parse(s):
    out, w = {}, 0
    for part in s.split(";"):
        m = re.match(r"\s*w(\d+)\s*(.*)$", part, re.S)
        w = int(m.group(1)); 
        for f in m.group(2).split(","):
            n, p = f.split()
            b, k = p.split("+"); out[n] = (32 * w + int(b), int(k))
    return out
want = {**{k: v for k, v in R.REC.items()}, "table entry": R.ENTRY, "request table": R.REQTAB}
for k, f in want.items():
    f = {n: (b, w) for n, b, w, _ in f}
    if k in R.REC:
        for n in common: assert f.pop(n) == common[n]
        assert f.pop("op") == (0, 2) and f.pop("tag") == (24, 8)
    if k == "table entry": f.pop("record")
    g = parse(recs[k])
    if f != g:
        bad += 1; print("DIFFERENT", k, {n: (f.get(n), g.get(n)) for n in set(f) | set(g) if f.get(n) != g.get(n)})
    else: print("same", k, len(f), "fields")
# header, addresses, extras: every "name lowest+width" of the kinds table must be in records.py
row = {re.match(r"^\| ([A-Z]{3}) \|", l).group(1): l for l in L[::-1] if re.match(r"^\| (BLK|OPR|HWR|VEC|REQ|ADD|ACK|REC|REG|HWQ|HRD|ACT|CHO) \|", l)}
def nums(s): return sorted({(int(a), int(b)) for a, b in re.findall(r"(?<![\d.])(\d+)\+(\d+)", s)})
for k, l in row.items():
    exp = {(b, w) for _, b, w, _ in R.ADDR[k]} | {(b, w) for _, b, w, _ in R.EXTRA.get(k, [])}
    if k == "REQ": exp |= {(b, w) for n, b, w, _ in R.FIELD64["REQ field, one per port column"]}
    if k == "CHO": exp |= {(b, w) for n, b, w, _ in R.FIELD64["CHO choice"]}
    g = set(nums(l)); m1 = {x for x in exp - g if x[1] > 1}; m2 = {x for x in g - exp}
    print(k, "missing", sorted(exp - g), "unknown", sorted(m2))
for k, f in (("host_cmd", R.HOST_CMD), ("host_ans", R.HOST_ANS)):
    q = re.search(r"`" + k + r"` \(64 bytes\): (.*?)\.(?: `host_ans`|$)", t, re.M).group(1); print(k, q); print("   ", [(n, b // 32, b % 32, w) for n, b, w, _ in f])
    g, w = set(), 0
    for part in q.split(";"):
        w = int(re.match(r"\s*w(\d+)", part).group(1)); g |= {(32 * w + int(b), int(c)) for b, c in re.findall(r"(?<![\d.])(\d+)\+(\d+)", part)}
    miss = g - {(b, w) for n, b, w, _ in f}; bad += bool(miss); print("    in the text only:", sorted(miss))
print("event", next(l for l in L if l.startswith("- Event (queue 0"))[:460]); print("   ", [(n, b // 32, b % 32, w) for n, b, w, _ in R.EVENT])
print("records different:", bad)
