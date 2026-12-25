"""Resistance and capacitance per um and layer as the extraction sees them: least squares over all nets of a finished layout (DEF + SPEF)."""
import collections, re, sys
import numpy as np
b = sys.argv[1]; LAY = ["M1", "M2", "M3", "M4", "M5", "M6", "M7"]; VIA = ["VIA12", "VIA23", "VIA34", "VIA45", "VIA56", "VIA67"]
idx = {n: k for k, n in enumerate(LAY + VIA)}
net = {}; on = False; cur = None; row = None
pt = re.compile(r"\( (\S+) (\S+)(?: \d+)? \)")
for l in open(b + "/6_final.def"):
    if l.startswith("NETS"): on = True; continue
    if not on: continue
    if l.startswith("END NETS"): break
    if l.startswith("    - "): cur = l.split()[1]; row = np.zeros(len(idx)); net[cur] = row; continue
    m = re.match(r"\s+(?:\+ ROUTED|NEW) (M\d) (?:TAPER )?(.*)", l)
    if not m or row is None: continue
    p = pt.findall(m[2]); 
    for k in range(1, len(p)):
        x0, y0 = p[k - 1]; x1, y1 = p[k]; x1 = x0 if x1 == "*" else x1; y1 = y0 if y1 == "*" else y1; p[k] = (x1, y1)
        row[idx[m[1]]] += (abs(int(x1) - int(x0)) + abs(int(y1) - int(y0))) / 4000
    for v in re.findall(r"VIA\d\d", m[2]): row[idx[v]] += 1
names, R, C = {}, collections.defaultdict(float), {}
sec = None
for l in open(b + "/6_final.spef"):
    if l.startswith("*NAME_MAP"): sec = "map"; continue
    if l.startswith("*D_NET"): _, i, c = l.split(); cur = names.get(i, i); C[cur] = float(c) * 1000; sec = None; continue
    if sec == "map" and l.startswith("*") and len(l.split()) == 2: a, n = l.split(); names[a] = n.replace("\\", ""); continue
    if l.startswith("*RES"): sec = "res"; continue
    if l.startswith("*END"): sec = None; continue
    if sec == "res": R[cur] += float(l.split()[3])
k = [n for n in net if n.replace("\\", "") in R and net[n].sum()]; A = np.array([net[n] for n in k]); q = [n.replace("\\", "") for n in k]
r = np.linalg.lstsq(A, np.array([R[n] for n in q]), rcond=None)[0]; c = np.linalg.lstsq(A[:, :7], np.array([C[n] for n in q]), rcond=None)[0]
tot = A.sum(0); print(len(k), "nets")
for n, i in idx.items(): print(f"{n:6s} {tot[i]:12.0f} {'um' if n in LAY else 'pcs'}  {r[i]:8.2f} ohm" + (f"/um {c[i]:7.3f} fF/um" if n in LAY else ""))
long = {n: [q for q in k if net[q][idx[n]] > 20] for n in ("M2", "M3")}
print("nets with more than 20 um on M2, M3:", {n: len(v) for n, v in long.items()})
