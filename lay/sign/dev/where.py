"""Which shapes stand under the markers of a rule: name, layer and size, counted. python3 where.py <gds> <lyrdb.gz> <rule> [n]"""
import sys, re, gzip, collections
import klayout.db as db
g, rep, rule = sys.argv[1:4]; ly = db.Layout(); ly.read(g); top = ly.top_cell(); t = gzip.open(rep, "rt").read()
it = re.findall(r"<category>'" + re.escape(rule) + r"'</category><cell>[^<]*</cell><comment>(\w+)</comment><values><value>([^<]*)</value>", t)
print(rule, len(it), collections.Counter(o for o, _ in it)); L = {"V4.M5": (40, 45, 50), "V2.M3": (20, 25, 30), "V1.S.4": (19, 20, 21), "M4.S": (40,), "V0.S": (18, 19), "M1.S": (19,)}
layers = next(v for k, v in L.items() if rule.startswith(k)); c = collections.Counter(); ex = {}
for o, v in it[:: max(1, len(it) // int(sys.argv[4] if len(sys.argv) > 4 else 300))]:
    n = [float(x) for x in re.findall(r"-?[\d.]+", v)]; b = db.DBox(min(n[::2]), min(n[1::2]), max(n[::2]), max(n[1::2])); q = b.to_itype(ly.dbu).enlarged(1, 1); k = [o]
    for l in layers:
        r = top.begin_shapes_rec_touching(ly.layer(l, 0), q); s = set()
        while not r.at_end():
            x = (r.trans() * r.shape().bbox()).to_dtype(ly.dbu); w, h = round(x.width() * 1000), round(x.height() * 1000); p = r.shape().property(1); s.add(f"{ {18:'V0',19:'M1',20:'M2',21:'V1',25:'V2',30:'M3',40:'M4',45:'V4',50:'M5'}[l]} {w if w < 400 else 'long'}x{h if h < 400 else 'long'} {'supply' if p in ('VDD', 'VSS') else 'signal' if p else 'no name, in ' + r.path()[-1].cell().name[:22] if r.path() and hasattr(r.path()[-1], 'cell') else 'no name'}"); r.next()
        k += sorted(s)
    k = "; ".join(k); c[k] += 1; ex.setdefault(k, v)
for k, n in c.most_common(9): print(f"{n:5}  {k}\n       {ex[k][:150]}")
