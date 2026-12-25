"""Old and new engine: the same shapes, the same origin of shapes in random windows, also with turned and mirrored arrays; and the same places of cells."""
import ctypes, os, random, sys, time, subprocess, json
me, lib, gds, seed, n, layers = sys.argv[0], sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), [int(x) for x in sys.argv[5].split(",")]
os.environ["MDRC"] = lib; sys.path.insert(0, "lay/flow"); sys.dont_write_bytecode = True
import mdrc; E = mdrc.E
t = time.time(); dbu = mdrc.open_gds(gds); box = mdrc.extent(); rnd = random.Random(seed); import hashlib; h = hashlib.sha256(); shapes = 0; t1 = time.time()
for k in range(n):
    s = rnd.choice((2, 10, 34)) / dbu; x, y = rnd.uniform(box[0], box[2]), rnd.uniform(box[1], box[3]); w = [round(v) for v in (x, y, x + s, y + s)]
    for l in layers:
        a = mdrc.Layer(None, E.gds_layer(l, 0, *w)); q = sorted(r[:4] for r in a.read()); shapes += len(q); b = [tuple(r) for r in q[:40]]; o = mdrc.origins(l, w, b) if b else []
        h.update(repr((l, w, q, o)).encode())
print(json.dumps(dict(lib=lib.split("/")[-2], shapes=shapes, sum=h.hexdigest()[:16], open_s=round(t1 - t, 1), query_s=round(time.time() - t1, 1))))
