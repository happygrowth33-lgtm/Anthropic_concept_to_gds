"""seams.py: whole length of each wire over the seams adapter / link / route: inside the driver, across the gap (with the offset of the pins), inside the receiver (pins_load.sh)"""
import os
import re, collections
T = os.environ["S"] + "/lay/link/tmp/"; P = {}
for b in ("ucie_adapter_wrap", "hbf_route", "hbf_link_dev"):
    P[b] = {}
    for l in open(T + f"pins_{b}.txt"): n, io, x, y, k, hp, far, *c = l.split(); P[b][n] = (io, float(x), float(hp), " ".join(re.sub("_ASAP7_75t_\\w+", "", q) for q in c))
for other, gap in (("ucie_adapter_wrap", 8.64), ("hbf_route", 8.208)):
    g = collections.defaultdict(list)
    for n in P[other].keys() & P["hbf_link_dev"].keys():
        a, b = P[other][n], P["hbf_link_dev"][n]
        if a[0] == b[0]: continue                                         # not between the two
        out, inp = (a, b) if a[0] == "OUTPUT" else (b, a); g[re.sub(r"\[\d+\]", "", n), "to link" if b[0] == "INPUT" else "from link"].append((out[2] + gap + abs(a[1] - b[1]) + inp[2], abs(a[1] - b[1]), out[3], n))
    print("==", other)
    for k, v in sorted(g.items(), key=lambda t: -max(t[1])[0]):
        v.sort(); print(f"  {k[0]:16s} {k[1]:9s} {len(v):5d} wires, um: half {v[len(v)//2][0]:6.1f} 95% {v[int(.95*(len(v)-1))][0]:6.1f} longest {v[-1][0]:6.1f} (driver {v[-1][2]}, offset of the pins {max(q[1] for q in v):.1f}); over 160 um: {sum(q[0] > 160 for q in v)}")
