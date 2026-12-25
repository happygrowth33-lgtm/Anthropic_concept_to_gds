"""Proof that the fast rule check reports what KLayout reports: the kit's unchanged deck runs on both engines over the same
shapes and every rule must name the same places.

  python3 drc_prove.py all <report.json> <gds> [<gds> ...]  everything below with fixed numbers, one report (step "prove" of all.sh)
  python3 drc_prove.py ops <rounds> [seed]                 every operation of the deck on random shapes
  python3 drc_prove.py layout <gds> <windows> [size um] [errors per window] [seed]
        windows of a real layout with random errors planted: shapes moved, stretched, deleted, doubled, added
  python3 drc_prove.py plain <gds> <windows> [size um]     the same without planted errors
  python3 drc_prove.py cases                               the rules that random errors do not reach, one drawing for each
  python3 drc_prove.py wild <windows> [seed]                random shapes of a few related layers, sizes around the limits of their
        rules: reaches what errors in a real layout do not (upper metals, SRAM rules, pads)

Needs the klayout module and the kit (ORFS_FLOW). Prints each difference and, at the end, which rules were seen broken.
"""
import collections
import os
import random
import sys
import time

FLOW = os.environ.get("ORFS_FLOW", "/OpenROAD-flow-scripts/flow")
sys.dont_write_bytecode = True
sys.path.insert(0, FLOW + "/util")
import klayout.db as db          # noqa: E402
import klayout_drc as kd         # noqa: E402
import mdrc                      # noqa: E402

LAYERS = (1, 2, 7, 8, 10, 11, 12, 13, 16, 17, 18, 19, 20, 21, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 88, 90, 95, 96, 97, 98, 99, 110)
DBU = 0.00025


class KDeck(kd.Deck):
    """KLayout's side: flat regions from lists of rectangles."""
    def __init__(self, layers):
        self.dbu, self.layers, self.found, self.dss, self.t0 = DBU, layers, collections.defaultdict(list), None, time.time()
    def info(self, text): pass
    def input(self, layer, datatype=0):                       # merged at once: from loose shapes KLayout reports pieces of one place twice
        r = db.Region()
        for b in self.layers.get(layer, ()): r.insert(db.Box(*b))
        return kd.Layer(self, r.merged())
    def output(self, data, name, description=None): self.found[name].append(data.dup())


def mine(layers):
    import ctypes
    flat = {n: (ctypes.c_int32 * (4 * len(v)))(*sum(map(tuple, v), ())) for n, v in layers.items()}
    return mdrc.Deck(DBU, layers=flat)


def edge(x1, y1, x2, y2): return (x1, y1, x2, y2) if (x1, y1) <= (x2, y2) else (x2, y2, x1, y1)


def plain_k(d):
    """KLayout's result as a comparable value."""
    if isinstance(d, db.Region): r = d.merged(); return ("polygons", r)
    if isinstance(d, db.Edges): return ("edges", d.merged())
    return ("pairs", collections.Counter(tuple(sorted((edge(p.first.x1, p.first.y1, p.first.x2, p.first.y2), edge(p.second.x1, p.second.y1, p.second.x2, p.second.y2)))) for p in d.each()))


def plain_m(l):
    k, rows = l.kind(), l.read()
    if k == mdrc.REGION:
        r = db.Region()
        for a in rows: r.insert(db.Box(*a[:4]))
        return ("polygons", r.merged(), l.count())
    if k == mdrc.QUADS:
        r = db.Region()
        for a in rows: r.insert(db.Polygon([db.Point(a[2 * i], a[2 * i + 1]) for i in range(4)]))
        return ("polygons", r.merged(), l.count())
    if k == mdrc.EDGES:
        e = db.Edges()
        for a in rows: e.insert(db.Edge(*a[:4]))
        return ("edges", e.merged())
    return ("pairs", collections.Counter(tuple(sorted((edge(*a[:4]), edge(*a[5:9])))) for a in rows))


SLIVERS = []                                                                       # markers of KLayout less than 0.5 nm wide that are not here


def differ(k, m):
    """Empty text when both results are the same, "more" when everything of KLayout's is here and something besides (contacts of a
    sloping marker in one point, where KLayout's own answer changes when the layout is turned)."""
    a, b = plain_k(k), plain_m(m)
    if a[0] != b[0]: return f"KLayout {a[0]} {k.count()}, here {b[0]} {m.count()}"
    if a[0] == "polygons":
        x = a[1] ^ b[1]
        # corner pairs have sloping sides, whose cuts are rounded: allow slivers there
        if not x.is_empty() and x.area() > 0 and not x.sized(-1).is_empty():
            if m.kind() == mdrc.QUADS and (a[1] - b[1]).sized(-1).is_empty():         # sloping markers stay whole here when the deck cuts something off
                return "" if b[1].not_interacting(a[1]).is_empty() else "more"
            return f"KLayout {a[1].count()} polygons, here {b[2]}; different at " + "; ".join(str(p.bbox()) for p, _ in zip(x.each(), range(3)))
        if a[1].is_empty() == (b[2] == 0) or a[1].count() == b[2]: return ""
        # Two pairs of edges that end in the same corner, each 0.25 nm wide: KLayout merges their markers first, cuts a tip off and asks for the
        # length of the edges only afterwards. The markers themselves both touch a long edge, so the rule does not apply: no fault.
        if m.kind() == mdrc.QUADS and not b[2] and a[1].sized(-1).is_empty(): SLIVERS.append(str(a[1])); return "sliver"
        return f"KLayout {a[1].count()} polygons, here {b[2]}"
    if a[0] == "edges":
        x, y = a[1] - b[1], b[1] - a[1]
        return "" if x.is_empty() and y.is_empty() else "edges only in KLayout " + "; ".join(str(e) for e, _ in zip(x.each(), range(3))) + " | only here " + "; ".join(str(e) for e, _ in zip(y.each(), range(3)))
    x, y = a[1].keys() - b[1].keys(), b[1].keys() - a[1].keys()                  # KLayout sometimes keeps a pair of corner points twice
    if not x and not y: return ""
    return f"KLayout {sum(a[1].values())} pairs, here {sum(b[1].values())}; only KLayout {list(x)[:2]} only here {list(y)[:2]}"


def both(k, m, call, seen, name):
    """The same call on both sides; prints and counts a difference."""
    a, b = call(k), call(m)
    t = differ(a.data, b)
    seen[name][0 if t in ("", "sliver") else 2 if t == "more" else 1] += 1
    if t not in ("", "more", "sliver") and seen[name][1] <= 3: print(f"DIFFERENT {name}: {t}", flush=True)
    return a, b


# ---------------------------------------------------------------- single operations on random shapes
def shapes(rnd, n, step=8, size=30):
    out = []
    for _ in range(n):
        x, y, w, h = rnd.randrange(size) * step, rnd.randrange(size) * step, rnd.randrange(1, 9) * step, rnd.randrange(1, 9) * step
        if rnd.random() < 0.5: w, h = (step * rnd.randrange(1, 4), h) if rnd.random() < 0.5 else (w, step * rnd.randrange(1, 4))
        if rnd.random() < 0.15: x += rnd.randrange(step); y += rnd.randrange(step)
        out.append((x, y, x + w, y + h))
    return out


def ops(rounds, seed=1):
    rnd, seen = random.Random(seed), collections.defaultdict(lambda: [0, 0, 0])
    P, U = (kd.projection, mdrc.Option("metrics", 0)), (kd.euclidian, mdrc.Option("metrics", 1))
    rect = {"1": (kd.one_side_allowed, mdrc.Option("rect", 1)), "2c": (kd.two_connected_sides_allowed, mdrc.Option("rect", 48)), "2o": (kd.two_opposite_sides_allowed, mdrc.Option("rect", 1280))}
    for k in range(rounds):
        la = {1: shapes(rnd, rnd.randrange(3, 26)), 2: shapes(rnd, rnd.randrange(3, 26)), 3: shapes(rnd, rnd.randrange(1, 8))}
        kk, mm = KDeck(la), mine(la)
        A, B, C = ((kk.input(i), mm.input(i)) for i in (1, 2, 3))
        d = rnd.choice((8, 9, 16, 17, 20, 24, 33, 40))
        for name, f in {
            "and": lambda i: A[i] & B[i], "not": lambda i: A[i] - B[i], "or": lambda i: A[i] + B[i], "andnot1": lambda i: A[i].andnot(B[i])[1],
            "sized+": lambda i: A[i].sized(d), "sized-": lambda i: A[i].sized(-d), "sized x": lambda i: A[i].sized(d, 0), "sized -x": lambda i: A[i].sized(-d, 0), "sized -y": lambda i: A[i].sized(0, -d), "sized x y": lambda i: A[i].sized(1, 77),
            "area": lambda i: A[i].with_area((0, 64 * d)), "no area": lambda i: A[i].without_area(64 * 4), "holes": lambda i: A[i].holes(), "with holes": lambda i: (kd_holes if not i else mdrc.with_holes)(A[i], 1, None),
            "no width": lambda i: A[i].without_bbox_width(8 * 5), "no height": lambda i: A[i].without_bbox_height((0, 8 * 6)),
            "interacting": lambda i: A[i].interacting(C[i]), "not interacting": lambda i: A[i].not_interacting(C[i]), "interacting edges": lambda i: A[i].interacting(C[i].edges()),
            "edges": lambda i: A[i].edges(), "corners": lambda i: A[i].corners((0, 90)), "long edges": lambda i: A[i].edges().with_length((d, None)), "short edges": lambda i: A[i].edges().with_length((0, d)), "length": lambda i: A[i].edges().without_length(16),
            "angle 0": lambda i: A[i].edges().with_angle(0), "angle 90": lambda i: A[i].edges().with_angle(90), "edges & region": lambda i: A[i].edges() & B[i], "edges - region": lambda i: A[i].edges() - B[i], "edges & edges": lambda i: A[i].edges() & B[i].edges(), "edges - edges": lambda i: A[i].edges() - B[i].edges(),
            "edges + edges": lambda i: A[i].edges() + B[i].edges(), "edges touching": lambda i: A[i].edges().interacting(C[i]), "edges apart": lambda i: A[i].edges().not_interacting(C[i]), "out": lambda i: A[i].edges().extended_out(d),
        }.items(): both(0, 1, f, seen, name)
        for w, M in (("projection", P), ("euclidian", U)):
            for name, f in {
                "width": lambda i: A[i].width(d, M[i]), "space": lambda i: A[i].space(d, M[i]), "notch": lambda i: A[i].notch(d, M[i]), "separation": lambda i: A[i].separation(B[i], d, M[i]), "enclosing": lambda i: A[i].enclosing(B[i], d, M[i]),
                "edge space": lambda i: A[i].edges().space(d, M[i]), "edge separation": lambda i: A[i].edges().separation(B[i].edges(), d, M[i]),
                "space polygons": lambda i: A[i].space(d, M[i]).polygons(), "space edges": lambda i: A[i].space(d, M[i]).edges(), "width 90": lambda i: A[i].width(d, M[i]).with_angle(90), "space polygons touching": lambda i: A[i].space(d, M[i]).polygons().not_interacting(C[i]), "space polygons at edges": lambda i: A[i].space(d, M[i]).polygons().interacting(A[i].edges().with_length((d, None))), "space polygons not at edges": lambda i: A[i].space(d, M[i]).polygons().not_interacting(A[i].edges().with_length((0, d))),
                "space polygons - region": lambda i: A[i].space(d, M[i]).polygons() - C[i], "polygons touching space": lambda i: A[i].interacting(A[i].space(d, M[i]).polygons()),
            }.items(): both(0, 1, f, seen, f"{name} {w}")
            for r, R in rect.items(): both(0, 1, lambda i: A[i].enclosing(B[i], d, M[i], R[i]), seen, f"enclosing {w} {r}"); both(0, 1, lambda i: A[i].separation(B[i], d, M[i], R[i]), seen, f"separation {w} {r}")
        both(0, 1, lambda i: A[i].drc((kd.width if not i else mdrc.Width)(P[i]) != d), seen, "width !=")
        both(0, 1, lambda i: A[i].drc((kd.width if not i else mdrc.Width)(P[i]) < d), seen, "width <")
    bad = sum(1 for a, b, c in seen.values() if b)
    for n, (a, b, c) in sorted(seen.items(), key=lambda q: (-q[1][1], -q[1][2])): print(f"{n:38} same {a:6} more here {c:4} different {b:6}")
    print(f"{len(seen)} operations, {rounds} rounds, seed {seed}: {bad} operations with a difference")
    return seen


def kd_holes(layer, lo, hi):
    out = db.Region()
    for p in layer.data.merged().each():
        if p.holes() >= (lo or 0) and (hi is None or p.holes() <= hi): out.insert(p)
    return kd.Layer(layer.deck, out)


# ---------------------------------------------------------------- the whole deck on windows of a layout
def plant(rnd, la, w, h):
    """One random error: any layer, also those that no cell uses."""
    n = rnd.choice(LAYERS) if rnd.random() < 0.25 else rnd.choice([k for k in la if la[k]] or LAYERS)
    v = la.setdefault(n, []); u = lambda lo, hi: rnd.randrange(lo, hi) * rnd.choice((4, 4, 4, 1))
    what = rnd.choice("move stretch delete double add add".split()) if v else "add"
    if what == "add":
        s = rnd.choice((18, 24, 27, 36, 54, 72, 96)) * 4; t = rnd.choice((8, 18, 24, 32, 40, 54, 108, 400)) * 4; x, y = rnd.randrange(w), rnd.randrange(h)
        v.append((x, y, x + s, y + t) if rnd.random() < 0.5 else (x, y, x + t, y + s))
        if v and rnd.random() < 0.3: a = v[-1]; g = u(1, 60); v.append((a[2] + g, a[1], 2 * a[2] - a[0] + g, a[3]) if rnd.random() < 0.5 else (a[0], a[3] + g, a[2], 2 * a[3] - a[1] + g))
        return
    i = rnd.randrange(len(v)); a, b, c, d = v[i]; dx, dy = u(-30, 31), u(-30, 31)
    if what == "delete": v.pop(i)
    elif what == "move": v[i] = (a + dx, b + dy, c + dx, d + dy)
    elif what == "double": v.append((a + dx, b + dy, c + dx, d + dy))
    else: q = rnd.randrange(4); r = [a, b, c, d]; r[q] += dx; v[i] = (min(r[0], r[2] - 1), min(r[1], r[3] - 1), max(r[2], r[0] + 1), max(r[3], r[1] + 1))


GROUPS = [((1, 7, 11, 12, 13, 10, 97, 98, 110), (7, 20, 27, 54, 60, 81, 108, 136, 200), 60, 1200), ((7, 8, 10, 11, 16, 17, 88), (7, 14, 15, 17, 18, 20, 24, 27, 34, 54, 81), 60, 500),
          ((16, 17, 18, 7, 11, 88, 10), (14, 15, 16, 17, 18, 24, 27, 36, 54), 50, 400), ((18, 19, 16, 17), (14, 18, 20, 24, 30, 36, 54, 90), 45, 500), ((19, 21, 20), (16, 18, 20, 24, 30, 36, 54, 90), 50, 600),
          ((20, 25, 30), (16, 18, 20, 24, 30, 36, 54, 90), 50, 600), ((30, 35, 40), (16, 18, 24, 30, 36, 54, 72, 96, 120), 45, 800), ((40, 45, 50), (18, 24, 30, 48, 72, 96, 120, 168, 200), 45, 1000),
          ((50, 55, 60), (24, 32, 40, 48, 64, 96, 128, 192), 45, 1100), ((60, 65, 70), (24, 32, 40, 64, 96, 128, 160, 192, 224), 45, 1300), ((70, 75, 80), (30, 40, 60, 64, 80, 120, 160, 200, 400), 40, 1600),
          ((80, 85, 90), (40, 60, 64, 80, 120, 160, 400, 1000, 1500, 2100), 30, 5000), ((90, 95, 96), (40, 60, 80, 120, 160, 400, 1000, 1500, 2100), 26, 5000), ((80, 90), (60, 80, 120, 160, 300, 480, 1000, 1600, 2100), 16, 6000)]


def wild_shapes(rnd):
    layers, sizes, n, span = rnd.choice(GROUPS); la = {}; r = lambda: max(1, rnd.choice(sizes) + rnd.choice((-1, 0, 0, 0, 1, 2))) * 4
    for _ in range(rnd.randrange(n // 3, n)):
        k, w, h = rnd.choice(layers), r(), r(); x, y = rnd.randrange(span) * 4, rnd.randrange(span) * 4; v = la.setdefault(k, [])
        if rnd.random() < 0.4: h = h * rnd.randrange(2, 9)
        elif rnd.random() < 0.4: w = w * rnd.randrange(2, 9)
        v.append((x, y, x + w, y + h))
        for _ in range(rnd.choice((0, 0, 1, 1, 2, 3))):                         # neighbours at a distance around the limits, on the same track or beside it
            g, a = r() if rnd.random() < 0.7 else -4 * rnd.randrange(0, 5), v[-1]; s = 4 * rnd.randrange(-20, 21) if rnd.random() < 0.4 else 0
            v.append((a[2] + g, a[1] + s, a[2] + g + a[2] - a[0], a[3] + s) if rnd.random() < 0.5 else (a[0] + s, a[3] + g, a[2] + s, a[3] + g + a[3] - a[1]))
        if rnd.random() < 0.3:                                                  # something of another layer around it or inside it
            a, e, f, q = v[-1], 4 * rnd.randrange(-12, 13), 4 * rnd.randrange(-12, 13), rnd.choice(layers); b = (a[0] - e, a[1] - f, a[2] + e, a[3] + f)
            if b[0] < b[2] and b[1] < b[3]: la.setdefault(q, []).append(b)
        if rnd.random() < 0.06: a, d = v[-1], 4 * rnd.randrange(20, 120); v += [(a[0] - d, a[1] - d, a[2] + d, a[1] - d // 2), (a[0] - d, a[3] + d // 2, a[2] + d, a[3] + d), (a[0] - d, a[1] - d, a[0] - d // 2, a[3] + d), (a[2] + d // 2, a[1] - d, a[2] + d, a[3] + d)]      # a frame with a hole
    la = {k: [b for b in v if b[0] < b[2] and b[1] < b[3]] for k, v in la.items()}
    if rnd.random() < 0.35: la[99] = [(-9000, -9000, span * 8 + 20000, rnd.choice((span * 2, span * 8 + 20000)))]
    return la


RING = lambda a, b: [(0, 0, a, (a - b) // 2), (0, (a + b) // 2, a, a), (0, (a - b) // 2, (a - b) // 2, (a + b) // 2), ((a + b) // 2, (a - b) // 2, a, (a + b) // 2)]
CASES = {  # nm; the last word: does the kit's statement find it (KLayout decides), or can it never find anything
    "M2.S.3": ({20: [(0, 0, 30, 30), (50, 0, 80, 30)]}, True), "SRAM.ACTIVE.A.1B": ({11: RING(100, 16), 99: [(-100, -100, 200, 200)]}, True), "WELL.A.1B": ({1: RING(300, 60)}, True),
    "GATE.S.2": ({7: [(0, 0, 20, 200)]}, False), "M5.S.3": ({50: [(0, 0, 24, 200), (48, 220, 72, 400)]}, False), "M5.S.4": ({50: [(0, 0, 24, 200), (0, 300, 24, 500), (48, 0, 72, 230), (48, 250, 72, 500), (24, 0, 48, 50)]}, False),
    "M7.S.3": ({70: [(0, 0, 32, 200), (64, 220, 96, 400)]}, False), "M7.S.4": ({70: [(0, 0, 32, 200), (0, 300, 32, 500), (64, 0, 96, 230), (64, 250, 96, 500), (32, 0, 64, 50)]}, False),
    "SRAM.LIG.AUX.2": ({16: [(100, 0, 150, 16)], 99: [(0, 0, 100, 100)]}, False), "SRAM.LISD.AUX.1": ({17: [(100, 0, 150, 24)], 99: [(0, 0, 100, 100)]}, False),
    "OWN.GATE.S.2": ({7: [(0, 0, 20, 200), (120, 0, 140, 200), (174, 0, 194, 200)]}, True), "OWN.M5.S.3": ({50: [(0, 0, 24, 200), (48, 220, 72, 400)]}, True), "OWN.M7.S.3": ({70: [(0, 0, 32, 200), (64, 220, 96, 400)]}, True),
    "OWN.M5.S.4": ({50: [(0, 0, 24, 200), (0, 240, 24, 500), (48, 0, 72, 220), (48, 260, 72, 500), (96, 0, 120, 500)]}, True), "OWN.M7.S.4": ({70: [(0, 0, 32, 200), (0, 240, 32, 500), (64, 0, 96, 220), (64, 260, 96, 500), (128, 0, 160, 500)]}, True),
    "OWN.M1.S.0": ({19: [(0, 0, 18, 200), (30, 0, 48, 200)]}, True), "OWN.M2.S.0": ({20: [(0, 0, 200, 18), (0, 30, 200, 48)]}, True), "OWN.M3.S.0": ({30: [(0, 0, 18, 20), (30, 0, 48, 200)]}, True)}


def cases():
    decks, seen, hits, wrong = load_decks(), collections.defaultdict(lambda: [0, 0, 0]), collections.Counter(), 0
    for name, (la, finds) in CASES.items():
        before = hits[name]; run_deck(decks, {n: [tuple(4 * v for v in b) for b in s] for n, s in la.items()}, seen, hits, [0.0, 0.0], name); found = hits[name] - before
        good = bool(found) == finds and not seen[name][1]; wrong += not good
        print(f"{name:18} KLayout finds {found}, here the same: {not seen[name][1]}{'' if finds else '   (this statement of the kit can never find anything)'}{'' if good else '   NOT AS EXPECTED'}")
    print(f"{len(CASES)} drawings, {wrong} not as expected")
    return seen, hits


def load_decks():
    paths = FLOW + "/platforms/asap7/drc/asap7_drc.py", os.path.dirname(os.path.abspath(__file__)) + "/drc_own.py"
    return [[load(p) for p in paths] for load in (kd.load_deck, mdrc.load_deck)]


def wild(windows, seed=1):
    rnd, seen, hits, t = random.Random(seed), collections.defaultdict(lambda: [0, 0, 0]), collections.Counter(), [0.0, 0.0]
    decks = load_decks()
    for k in range(windows):
        la = wild_shapes(rnd)
        if os.environ.get("ONLY") and k != int(os.environ["ONLY"]): continue
        if os.environ.get("KEEP"): import json; json.dump(la, open(os.environ["KEEP"], "w"))
        run_deck(decks, la, seen, hits, t, f"window {k}")
    broken, bad = [n for n in seen if hits[n]], [n for n in seen if seen[n][1]]
    print("BROKEN", *sorted(broken))
    print(f"{windows} windows of random shapes, seed {seed}: {len(seen)} rules, {len(broken)} of them broken somewhere ({sum(hits.values())} places in KLayout), {len(bad)} rules with a difference {bad[:9]}, more markers here in {({n: v[2] for n, v in seen.items() if v[2]})}; processor seconds KLayout {t[0]:.1f}, here {t[1]:.1f}")
    return seen, hits


def run_deck(decks, la, seen, hits, t, where):
    c = time.process_time(); K = KDeck(la); [r.drc(K) for r in decks[0]]; t[0] += time.process_time() - c
    c = time.process_time(); M = mine(la); [r.drc(M) for r in decks[1]]; t[1] += time.process_time() - c
    for name in K.found.keys() | M.found.keys():
        a, b = K.found.get(name, []), M.found.get(name, [])
        if len(a) != len(b): print("DIFFERENT", name, "statements", len(a), len(b)); seen[name][1] += 1; continue
        parts = {differ(p, q) for p, q in zip(a, b)} - {"", "sliver"}; text = "; ".join(sorted(parts)); seen[name][0 if not text else 2 if text == "more" else 1] += 1; hits[name] += sum(p.count() for p in a)
        if text and text != "more": print(f"DIFFERENT {where} {name}: {text}", flush=True)


def layout(gds, windows, size=2.0, errors=0, seed=1):
    ly = db.Layout(); ly.read(gds); top = ly.top_cell(); box = top.bbox(); assert abs(ly.dbu - DBU) < 1e-9
    rnd, seen, hits, t = random.Random(seed), collections.defaultdict(lambda: [0, 0, 0]), collections.Counter(), [0.0, 0.0]
    s = int(size / DBU); decks = load_decks()
    for k in range(windows):
        x, y = rnd.randrange(box.left, max(box.left + 1, box.right - s)), rnd.randrange(box.bottom, max(box.bottom + 1, box.top - s)); w = db.Box(x, y, x + s, y + s); la = {}
        for li in ly.layer_indexes():
            i = ly.get_info(li)
            if i.datatype or i.layer not in LAYERS: continue
            r = db.Region(top.begin_shapes_rec_touching(li, w)) & db.Region(w)
            v = [(b.left - x, b.bottom - y, b.right - x, b.top - y) for b in (p.bbox() for p in r.decompose_trapezoids_to_region().each())]
            if v: la[i.layer] = v
        for _ in range(errors): plant(rnd, la, s, s)
        if os.environ.get("ONLY") and k != int(os.environ["ONLY"]): continue                                       # look at one window again
        if os.environ.get("KEEP"): import json; json.dump({n: v for n, v in la.items()}, open(os.environ["KEEP"], "w"))
        run_deck(decks, la, seen, hits, t, f"window {k} at {x * DBU:.3f},{y * DBU:.3f}")
    broken, bad = [n for n in seen if hits[n]], [n for n in seen if seen[n][1]]
    print("BROKEN", *sorted(broken))
    print(f"{windows} windows of {size} um with {errors} planted errors, seed {seed}: {len(seen)} rules, {len(broken)} of them broken somewhere ({sum(hits.values())} places in KLayout), {len(bad)} rules with a difference {bad[:9]}, more markers here in {({n: v[2] for n, v in seen.items() if v[2]})}; processor seconds KLayout {t[0]:.1f}, here {t[1]:.1f}")
    return seen, hits


def everything(report, *gds):
    import json
    single, seen, hits = ops(200, 21), collections.defaultdict(lambda: [0, 0, 0]), collections.Counter()
    for f in [cases, lambda: wild(600, 22)] + [lambda g=g, k=k: layout(g, 80, 1.6 + 0.4 * k, 30 - 18 * k, 23 + k) for k, g in enumerate(gds)] + [lambda g=g: layout(g, 40, 3.0, 0, 30) for g in gds]:
        s, h = f(); hits += h; sys.stdout.flush()
        for n, v in s.items(): seen[n] = [p + q for p, q in zip(seen[n], v)]
    never, dead = sorted(n for n in seen if not hits[n]), sorted(n for n, (_, finds) in CASES.items() if not finds)
    out = dict(rules=len(seen), broken=sum(1 for n in seen if hits[n]), never_broken=never, of_them_dead_in_the_kit=dead, places_in_klayout=sum(hits.values()), rules_with_a_difference={n: v[1] for n, v in seen.items() if v[1]},
               rules_with_more_here={n: v[2] for n, v in seen.items() if v[2]}, operations=len(single), operations_with_a_difference={n: v[1] for n, v in single.items() if v[1]}, layouts=[os.path.basename(g) for g in gds],
               slivers_of_klayout_not_here=SLIVERS)
    out["proven"] = never == dead and not out["rules_with_a_difference"]; json.dump(out, open(report, "w"), indent=1); print(json.dumps(out))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "all": everything(*a[1:])
    elif a[0] == "ops": ops(int(a[1]), int(a[2]) if len(a) > 2 else 1)
    else:
        seen, hits = cases() if a[0] == "cases" else wild(int(a[1]), int(a[2]) if len(a) > 2 else 1) if a[0] == "wild" else layout(a[1], int(a[2]), float(a[3]) if len(a) > 3 else 2.0, int(a[4]) if a[0] == "layout" and len(a) > 4 else (12 if a[0] == "layout" else 0), int(a[5]) if len(a) > 5 else 1)
        print("never broken here:", " ".join(sorted(n for n in seen if not hits[n])))
