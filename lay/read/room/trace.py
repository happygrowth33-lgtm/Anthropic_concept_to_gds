# trace.py <dump> <places|-> f|b <cell or pin> ...: f: from this register through repeaters to every load; b: from this register's data pins back to their sources. Places in um, way in um
import sys
dump, places, mode, *want = sys.argv[1:]; C, N = [], []
for l in open(dump):
    w = l.split()
    if w[:1] == ["C"]: C.append([w[3], int(w[4]) / 1000 + int(w[1]) / 2000, int(w[5]) / 1000 + int(w[2]) / 2000, w[6]])
    elif w[:1] == ["N"]: N.append(w[1:])
if places != "-":
    for c, l, k in zip(C, open(places), (l for l in open(dump) if l.startswith("C "))): a, b = l.split(); k = k.split(); c[1], c[2] = int(a) / 1000 + int(k[1]) / 2000, int(b) / 1000 + int(k[2]) / 2000
def at(p):
    if p.lstrip("-").isdigit(): c = C[int(p)]; return c[0], c[1], c[2], c[3]
    w = p.split(":", 2); return w[2], float(w[0]) / 1000, float(w[1]) / 1000, "pin"
out, into = {}, {}
for k, n in enumerate(N):
    out.setdefault(n[0], []).append(k)
    for p in n[1:]: into.setdefault(p, []).append(k)
rep = lambda p: p.isdigit() and C[int(p)][3].startswith(("BUF", "HB", "INV")) and not C[int(p)][0].startswith("_")
ident = {c[0]: str(i) for i, c in enumerate(C)}; pins = {at(p)[0]: p for n in N for p in n if not p.isdigit()}
def show(p, way, d): n, x, y, m = at(p); print(f"{'  ' * min(d, 30)}{n[:46]:46} {m.replace('_ASAP7_75t', ''):16} x {x:6.1f} y {y:7.1f}  {way:7.1f} um")
def fwd(p, way, d):
    show(p, way, d)
    if d and not rep(p): return
    for k in out.get(p, []):
        for q in N[k][1:]: a, b = at(p), at(q); fwd(q, way + abs(a[1] - b[1]) + abs(a[2] - b[2]), d + 1)
def back(p, way, d, seen):
    show(p, way, d)
    if d and p.isdigit() and C[int(p)][3].startswith(("DFF", "DLL")) or p in seen or not p.isdigit() and d: return
    seen.add(p)
    for k in into.get(p, []): q = N[k][0]; a, b = at(p), at(q); back(q, way + abs(a[1] - b[1]) + abs(a[2] - b[2]), d + 1, seen)
for w in want: p = ident.get(w) or pins.get(w); print("==", w, "" if p else "not found"); p and (fwd(p, 0, 0) if mode == "f" else back(p, 0, 0, set()))
