# cone.py <dump> <places>: which cells belong to the sense unit alone (gates and repeaters whose every way ends in its registers), and where do they stand?
import re, sys, collections
C, N = [], []
for l in open(sys.argv[1]):
    w = l.split()
    if w[:1] == ["C"]: C.append((w[3], w[6], int(w[1]) * int(w[2]) / 1e6, int(w[2]) / 2000))
    elif w[:1] == ["N"]: N.append(w[1:])
Y = [int(l.split()[1]) / 1000 for l in open(sys.argv[2])]; pat = re.compile(r"^u_sense\.(sn_|nc_|u_sn|gap|thr_gap)"); seq = [m.startswith(("DFF", "DLL")) for _, m, _, _ in C]
loads = collections.defaultdict(list); drive = collections.defaultdict(list)
for n in N:
    for q in n[1:]: loads[n[0]].append(q); drive[q].append(n[0])
own = {str(i) for i, c in enumerate(C) if pat.search(c[0])}; regs = {i for i in own if seq[int(i)]}
S = set(own); grow = True
while grow:
    grow = False
    for i in list(S):
        for d in drive[i]:
            if d.isdigit() and d not in S and not seq[int(d)] and all(q in S for q in loads[d]): S.add(d); grow = True
print(len(regs), "registers", len(S), "cells in the cone", f"{sum(C[int(i)][2] for i in S):.1f} um2")
h = collections.Counter(int(Y[int(i)] // 50) * 50 for i in S); print("heights", dict(sorted(h.items())))
print("into it from", collections.Counter(re.sub(r"[\d\[\]]+", "#", (C[int(d)][0] if d.isdigit() else d.split(":")[2])).split("$")[0][:30] for i in S for d in drive[i] if d not in S).most_common(14))
print("out of it to", collections.Counter(re.sub(r"[\d\[\]]+", "#", (C[int(q)][0] if q.isdigit() else q.split(":")[2])).split("$")[0][:30] for i in S for q in loads[i] if q not in S).most_common(14))
