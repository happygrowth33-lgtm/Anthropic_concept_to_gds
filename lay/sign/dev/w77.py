import json, sys
sys.path.insert(0, "lay/flow")
import drc_prove as P, mdrc, klayout.db as db, klayout_drc as kd
la = {int(k): [tuple(b) for b in v] for k, v in json.load(open("lay/sign/dev/w77.json")).items()}
k, m = P.KDeck({19: la[19]}), P.mine({19: la[19]}); K, M = k.input(19), m.input(19); nm = kd.nm
a, b = K.space(nm(31)).polygons(), M.space(nm(31)).polygons()
long_k, long_m = K.edges().with_length((nm(24), kd.mm(100))), M.edges().with_length((nm(24), kd.mm(100)))
r = a.not_interacting(long_k).data.merged(); box = r.bbox(); print("KLayout keeps", [str(p) for p in r.each()])
near = db.Region(box.enlarged(10, 10)); print("polygons there, KLayout:", [str(p) for p in a.data.merged().interacting(near).each()])
print("quads there, here:", [q for q in b.read() if db.Box(min(q[0:8:2]), min(q[1:8:2]), max(q[0:8:2]), max(q[1:8:2])).touches(box.enlarged(10, 10))])
print("pairs KLayout", [str(p) for p in K.space(nm(31)).data.each() if p.bbox().touches(box.enlarged(10, 10))])
print("pairs here", [p for p in M.space(nm(31)).read() if db.Box(min(p[0], p[2], p[5], p[7]), min(p[1], p[3], p[6], p[8]), max(p[0], p[2], p[5], p[7]), max(p[1], p[3], p[6], p[8])).touches(box.enlarged(10, 10))])
print("long edges near", [str(e) for e in long_k.data.each() if e.bbox().touches(box.enlarged(60, 60))]); print("m1 near", [str(p) for p in K.data.interacting(db.Region(box.enlarged(140, 140))).each()])
