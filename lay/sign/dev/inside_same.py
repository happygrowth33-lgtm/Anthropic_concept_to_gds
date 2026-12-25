"""Rule check with a checked macro inside: every marker of the full check is either in the new report or, moved to its place, in the macro's own report."""
import collections, ctypes, gzip, json, os, re, sys
sys.path.insert(0, "lay/sign/dev"); sys.dont_write_bytecode = True
import mdrc
full, new, own, gds, macro = sys.argv[1:6]
num = re.compile(r"-?[\d.]+(?:e-?\d+)?")
def read(p, move=None):
    out = collections.Counter(); t = gzip.open(p, "rt").read()
    for c, v in re.findall(r"<category>'([^']+)'</category>.*?<value>([^<]+)</value>", t):
        k, _, pts = v.partition(": "); n = [round(float(x), 5) for x in num.findall(pts)]; pt = list(zip(n[::2], n[1::2]))
        if move: pt = [move(*q) for q in pt]
        out[(c, k, tuple(sorted(pt)))] += 1
    return out
u = mdrc.open_gds(gds); n = mdrc.E.instances(None); b = (ctypes.c_int32 * (6 * n))(); mdrc.E.instances(b); at = [b[6 * i:6 * i + 6] for i in range(n)]
c = next(i for i in range(mdrc.E.gds_cells()) if mdrc.E.gds_cell_name(i).decode() == macro); (q,) = [a for a in at if a[0] == c]; print("placed at", q[2] * u, q[3] * u, "turned", q[4], "mirrored", q[5])
def move(x, y):
    if q[5]: y = -y
    for _ in range(q[4]): x, y = -y, x
    return (round(x + q[2] * u, 5), round(y + q[3] * u, 5))
f, w, o = read(full), read(new), read(own, move); left = f - w; extra = w - f; unknown = left - o
print(json.dumps(dict(full=sum(f.values()), new=sum(w.values()), only_in_the_new=sum(extra.values()), left_out=sum(left.values()), of_them_in_the_macros_own_report=sum((left & o).values()), nowhere=sum(unknown.values()), own_report=sum(o.values()))))
# the rest: same rule, boxes that overlap (a marker of a corner has other corners when the macro is turned), one partner each
box = lambda k: (min(x for x, _ in k[2]), min(y for _, y in k[2]), max(x for x, _ in k[2]), max(y for _, y in k[2]))
free = collections.defaultdict(list)
for k, m in (o - left).items():
    b = box(k); free[(k[0], round(b[0] * 5), round(b[1] * 5))] += [b] * m
lone, far = [], 0.0
for k, m in unknown.items():
    a = box(k)
    for _ in range(m):
        best = None
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for b in free.get((k[0], round(a[0] * 5) + i, round(a[1] * 5) + j), ()):
                    if b[0] <= a[2] + .001 and b[2] >= a[0] - .001 and b[1] <= a[3] + .001 and b[3] >= a[1] - .001:
                        d = max(abs(p - q) for p, q in zip(a, b)); best = min(best or (9, None, None), (d, b, (k[0], round(a[0] * 5) + i, round(a[1] * 5) + j)), key=lambda x: x[0])
        if best is None: lone.append(k)
        else: far = max(far, best[0]); free[best[2]].remove(best[1])
print("without a partner:", len(lone), collections.Counter(k[0] for k in lone), "farthest corner of a pair, um:", round(far, 5)); print(lone[:3])
