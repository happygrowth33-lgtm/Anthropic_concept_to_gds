"""Where KLayout finds a pair of edges and the engine none: miss.py <window.json> <layer> <distance nm> <euclidian 0/1> <from nm> <to nm> (edges with a length from..to touching the pair switch it off)"""
import json, sys
import klayout.db as db
w, layer, d, eu, lo, hi = sys.argv[1], sys.argv[2], *map(int, sys.argv[3:7]); la = json.load(open(w)); u = 4
r = db.Region([db.Box(*b) for b in la[layer]]); r.merge()
m = db.Region.Euclidian if eu else db.Region.Projection
for metrics, name in ((db.Region.Euclidian, "euclidian"), (db.Region.Projection, "projection")):
    p = r.space_check(d * u, False, metrics); q = p.polygons(0); e = r.edges().with_length(lo * u, min(hi, 10**6) * u, False)
    keep = q.not_interacting(e); raw = q.dup(); raw.merged_semantics = False; keep_raw = raw.not_interacting(e)
    print(name, "pairs", p.count(), "polygons", q.count(), "left", keep.count(), "left without merging", keep_raw.count())
    for k in keep.each():
        print("  left:", k.to_s(), "area", k.area())
        near = db.Region(k.bbox().enlarged(8, 8))
        for s in r.interacting(near).each(): print("     shape", s.to_s()[:300])
        for x in p.each():
            if x.polygon(0).bbox().touches(k.bbox()): print("     pair", x.to_s(), "len", round(x.first.length() / u, 2), round(x.second.length() / u, 2), "polygon", x.polygon(0).to_s(), "touches a long edge:", db.Region(x.polygon(0)).interacting(e).count())
        for x in e.interacting(near).each(): print("     long edge", x.to_s(), round(x.length() / u, 2))
