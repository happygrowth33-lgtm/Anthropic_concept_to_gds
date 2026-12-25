"""Which flat cells stand over a macro: over.py <folder of look.py>. The name of a register says where it belongs to."""
import json, re, sys
from collections import Counter, defaultdict
S = "@ROOT@/lay"; P = json.load(open(f"{S}/plan/channel.json"))["blocks"]
n, tot = defaultdict(Counter), Counter()
for l in open(sys.argv[1] + "/cells.txt"):
    x, y, a, m, name = l.split(None, 4); x, y = float(x), float(y); name = name.strip().replace("\\", "")
    b = next((k for k, v in P.items() if v["x"] < x < v["x"] + v["width"] and v["y"] < y < v["y"] + v["height"]), "free")
    k = re.sub(r"\[.*|\$.*", "", name) if m.startswith("DFF") else "(buffer)" if re.match("BUF|INV|HB", m) else "(logic)"
    n[b][k] += 1; tot[b] += float(a)
for b in n: print(f"{b}: {tot[b]:.0f} um2, {sum(n[b].values())} cells; " + ", ".join(f"{k} {c}" for k, c in n[b].most_common(22)))
