# what "width != d" and corner pairs do in KLayout, on the smallest cases that differed
import sys, random
sys.path.insert(0, "lay/flow")
import drc_prove as P, mdrc, klayout.db as db, klayout_drc as kd
def show(la, f, title):
    k, m = P.KDeck(la), P.mine(la); a, b = f(k, 0), f(m, 1)
    t = P.differ(a.data, b); print("==", title, "|", t or "same")
    print("  KLayout", type(a.data).__name__, "; ".join(str(x) for x, _ in zip(a.data.each(), range(12))))
    print("  here   ", mdrc.E.kind(b.h), b.read()[:12])
pr = (kd.projection, mdrc.Option("metrics", 0)); eu = (kd.euclidian, mdrc.Option("metrics", 1)); W = (kd.width, mdrc.Width)
ne = lambda d, i: W[i](pr[i]) != d
for t, r in {"wide": [(0, 0, 40, 100)], "exact": [(0, 0, 16, 100)], "narrow": [(0, 0, 10, 100)], "both": [(0, 0, 16, 100), (0, 0, 40, 30)], "L": [(0, 0, 16, 100), (0, 0, 60, 16)]}.items():
    show({1: r}, lambda k, i: k.input(1).drc(ne(16, i)), "width != 16 " + t)
# random search for the smallest difference of an operation
def smallest(name, f, layers=2, tries=3000):
    rnd = random.Random(7); best = None
    for _ in range(tries):
        n = rnd.randrange(1, 5); la = {i + 1: P.shapes(rnd, rnd.randrange(1, n + 1)) for i in range(layers)}
        if best and sum(map(len, la.values())) >= sum(map(len, best.values())): continue
        k, m = P.KDeck(la), P.mine(la)
        if P.differ(f(k, 0).data, f(m, 1)): best = la
    print("####", name, best)
    if best: show(best, f, name)
smallest("space eu", lambda k, i: k.input(1).space(33, eu[i]), 1)
smallest("separation eu", lambda k, i: k.input(1).separation(k.input(2), 33, eu[i]))
smallest("enclosing eu", lambda k, i: k.input(1).enclosing(k.input(2), 33, eu[i]))
smallest("width eu", lambda k, i: k.input(1).width(33, eu[i]), 1)
