import sys, random
sys.path.insert(0, "lay/flow"); sys.path.insert(0, "lay/sign/dev")
import drc_prove as P, mdrc, klayout.db as db, klayout_drc as kd
eu = (kd.euclidian, mdrc.Option("metrics", 1)); rnd = random.Random(5); best = {}
for _ in range(6000):
    n = rnd.randrange(2, 6); la = {1: P.shapes(rnd, n), 3: P.shapes(rnd, rnd.randrange(1, 3))}; d = rnd.choice((8, 9, 16, 17, 20, 24, 33, 40)); k, m = P.KDeck(la), P.mine(la)
    a, b = k.input(1).space(d, eu[0]).polygons().not_interacting(k.input(3)), m.input(1).space(d, eu[1]).polygons().not_interacting(m.input(3))
    t = P.differ(a.data, b)
    if t and (not best or n < len(best[1])): best = la; bd = d; print(n, d, t, flush=True)
if best:
    k, m = P.KDeck(best), P.mine(best); print(best, bd); q = k.input(1).space(bd, eu[0]); print("pairs", "; ".join(map(str, q.data.each())))
    print("polygons", "; ".join(map(str, q.polygons().data.merged().each()))); print("after", "; ".join(map(str, q.polygons().not_interacting(k.input(3)).data.merged().each())))
    r = m.input(1).space(bd, eu[1]).polygons(); print("mine", r.read()); print("mine after", r.not_interacting(m.input(3)).read())
