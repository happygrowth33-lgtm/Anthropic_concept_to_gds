# point contacts of a sloping quad with boxes, edges and other quads in KLayout
import klayout.db as db
def P(*p): return db.Polygon([db.Point(x, y) for x, y in p])
def turns(p):                       # the eight orientations
    out = []
    for m in (0, 1):
        for r in range(4):
            q = [(x, y) if not m else (x, -y) for x, y in p]
            for _ in range(r): q = [(-y, x) for x, y in q]
            out.append(q)
    return out
quad = [(0, 0), (8, 32), (16, 32), (8, 0)]                 # sides sloping, top and bottom level
cases = {
 "corner on the inside of a box side, box right of the top right corner": [(16, 10), (16, 60), (60, 60), (60, 10)],
 "same, box side only below": [(16, 10), (16, 32), (60, 32), (60, 10)],
 "same, box side only above": [(16, 32), (16, 60), (60, 60), (60, 32)],
 "box above touches top corner (box corner = quad corner)": [(16, 32), (16, 60), (60, 60), (60, 32)],
 "box above, its bottom side covers the corner from the right": [(16, 32), (16, 50), (40, 50), (40, 32)],
 "box corner on the sloping side, outside": [(12, 0), (12, 16), (40, 16), (40, 0)],
 "box below right, corner = lower right corner": [(8, -20), (8, 0), (40, 0), (40, -20)],
 "box left, side through the top left corner": [(-20, 10), (-20, 60), (8, 60), (8, 10)],
 "box left upper corner = lower left corner": [(-20, -20), (-20, 0), (0, 0), (0, -20)],
 "gap": [(20, 10), (20, 60), (60, 60), (60, 10)],
}
for n, b in cases.items():
    r = []
    for q, c in zip(turns(quad), turns(b)):
        A, B = db.Region(P(*q)), db.Region(P(*c)); r.append(f"{A.interacting(B).count()}{B.interacting(A).count()}{(A + B).merged().count()}{A.interacting(B.edges()).count()}")
    print(f"{n:75}", " ".join(r), "  (quad touches box, box touches quad, polygons when merged, quad touches box edges)")
# single edges that end at or pass the corner
for n, e in {"edge ends at corner from right": [(16, 32), (50, 32)], "edge passes corner upright": [(16, 0), (16, 60)], "edge ends at corner from above": [(16, 32), (16, 70)], "edge ends on sloping side": [(12, 16), (50, 16)], "edge crosses": [(0, 16), (50, 16)], "edge on top": [(0, 32), (50, 32)]}.items():
    print(f"{n:75}", " ".join(str(db.Region(P(*q)).interacting(db.Edges([db.Edge(db.Point(*c[0]), db.Point(*c[1]))])).count()) for q, c in zip(turns(quad), turns(e))))
q2 = {"second quad shares the corner": [(16, 32), (24, 64), (32, 64), (24, 32)], "shares the corner, other slope": [(16, 32), (10, 64), (2, 64), (8, 32)], "mirror image from the same corner": [(16, 32), (24, 0), (32, 0), (24, 32)], "crosses": [(0, 32), (8, 32), (16, 0), (8, 0)], "side on side": [(8, 0), (16, 32), (24, 32), (16, 0)], "corner on side": [(12, 16), (20, 48), (28, 48), (20, 16)]}
for n, b in q2.items(): print(f"{n:75}", " ".join(f"{(db.Region(P(*q)) + db.Region(P(*c))).merged().count()}{db.Region(P(*q)).interacting(db.Region(P(*c))).count()}" for q, c in zip(turns(quad), turns(b))))
