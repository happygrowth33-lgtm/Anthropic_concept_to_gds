import sys, time
sys.path.insert(0, "lay/flow")
import mdrc
from mdrc import Option
dbu = mdrc.open_gds(sys.argv[1]); s = int(float(sys.argv[2]) / dbu); d = mdrc.Deck(dbu, (40000, 40000, 40000 + s, 40000 + s)); nm = lambda v: v * 0.001
pr, eu, c2, c1 = Option("metrics", 0), Option("metrics", 1), Option("rect", 48), Option("rect", 1)
def T(name, f):
    t = time.process_time(); r = f(); print(f"{time.process_time() - t:6.2f} s  {name:28} {r.count()}", flush=True); return r
m1, v0, v1 = (T(n, lambda: d.input(l)) for n, l in (("read m1", 19), ("read v0", 18), ("read v1", 21))); print("m1 rects", mdrc.E.rect_count(m1.h), "edges", len(m1.edges().read()))
g = T("v0 sized", lambda: v0.sized(nm(5))); a = T("m1 & grown v0", lambda: m1 & g); b = T("- v0", lambda: a - v0); c = T("shrink", lambda: b.sized(-nm(2.5) + dbu)); e = T("grow", lambda: c.sized(nm(2.5) - dbu))
o = T("v0 space 27 projection poly", lambda: v0.space(nm(27), pr).polygons()); f = T("v0 edges & ovlp", lambda: v0.edges() & e); q = T("edges space eu", lambda: f.space(nm(23), eu)); p = T("polygons", lambda: q.polygons()); T("quads - region", lambda: p - o)
x = T("m1 enclosing v1 2 c2", lambda: m1.enclosing(v1, nm(2), pr, c2)); y = T("m1 enclosing v1 2 c1", lambda: m1.enclosing(v1, nm(2), pr, c1)); xe, ye = T("edges", lambda: x.edges()), T("edges", lambda: y.edges()); z = T("edges - edges", lambda: xe - ye); T("v1 interacting", lambda: v1.interacting(z))
ac = d.input(11); T("active notch 1 mm", lambda: ac.notch(1000.0, pr)); T("m1 space 20 eu", lambda: m1.space(nm(20), eu)); T("m1 width", lambda: m1.width(nm(18)))
