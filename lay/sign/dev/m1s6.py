import sys, collections
sys.path.insert(0, "lay/flow")
import drc_prove as P, mdrc, klayout.db as db, klayout_drc as kd
S = "$S"; nm = kd.nm
dbu = mdrc.open_gds(S + "/pnr_ref/gcd/results/asap7/gcd/base/6_final.gds"); d = mdrc.Deck(dbu); M = d.input(19)
pr, eu = mdrc.Option("metrics", 0), mdrc.Option("metrics", 1)
lm = M.space(nm(20), pr).polygons().interacting(M.edges().with_length((nm(36), kd.mm(100)))); b = M.space(nm(20), eu).polygons(); r = b.not_interacting(lm)
box = lambda q: db.Box(min(q[0:8:2]), min(q[1:8:2]), max(q[0:8:2]), max(q[1:8:2]))
longs = [db.Box(*q[:4]) for q in lm.read()]; al = [(box(q), q) for q in b.read()]
c = collections.defaultdict(list)
for q in r.read(): c[q[8]].append(q)
for k, v in list(c.items())[:12]:
    B = sum((box(q) for q in v[1:]), box(v[0])); print(k, "kept", [q[:8] for q in v], "| long", [str(x) for x in longs if x.touches(B)], "| quads around", [q[:8] for x, q in al if x.touches(B) and q[:8] not in [z[:8] for z in v]])
