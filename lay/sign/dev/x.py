import json, sys
sys.path.insert(0, "lay/flow")
import drc_prove as P, mdrc, klayout.db as db, klayout_drc as kd
D = "lay/sign/dev/"; nm = kd.nm
def load(f, n): la = {int(k): [tuple(b) for b in v] for k, v in json.load(open(D + f)).items()}; k, m = P.KDeck(la), P.mine(la); return k.input(n), m.input(n)
K, M = load("x6.json", 20); box = db.Box(464, 1171, 540, 1213)
def quads(l): return [q for q in l.read() if db.Box(min(q[0:8:2]), min(q[1:8:2]), max(q[0:8:2]), max(q[1:8:2])).touches(box.enlarged(4, 4))]
lk = K.space(nm(20), kd.projection).polygons().interacting(K.edges().with_length((nm(36), kd.mm(100)))); lm = M.space(nm(20), mdrc.Option("metrics", 0)).polygons().interacting(M.edges().with_length((nm(36), kd.mm(100))))
print("long, KLayout", [str(p) for p in lk.data.each() if p.bbox().touches(box.enlarged(4, 4))]); print("long, here", [r for r in lm.read() if db.Box(*r[:4]).touches(box.enlarged(4, 4))])
a, b = K.space(nm(20), kd.euclidian).polygons(), M.space(nm(20), mdrc.Option("metrics", 1)).polygons()
print("quads KLayout", [str(p) for p in a.data.merged().each() if p.bbox().touches(box.enlarged(4, 4))]); print("quads here", quads(b)); print("kept KLayout", [str(p) for p in a.not_interacting(lk).data.merged().each() if p.bbox().touches(box.enlarged(4, 4))]); print("kept here", quads(b.not_interacting(lm)))
