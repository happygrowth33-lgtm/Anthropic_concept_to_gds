"""Where the global router lacks tracks: cong.py <congestion report>. Sums the overflow by layer direction and by zones of 20 x 20 um."""
import re, sys
from collections import Counter
z, tot, n, nets = Counter(), Counter(), 0, Counter()
ty = None; src = ""; caps = Counter()
for l in open(sys.argv[1]):
    if l.startswith("violation type"): ty = l.split(":")[1].strip(); n += 1
    elif "srcs" in l: src = l
    elif "comment:" in l:
        m = re.search(r"capacity:(\d+) usage:(\d+) congestion:(\d+)", l); o = int(m[3]); caps[int(m[1])] += 1
    elif "bbox" in l:
        x0, y0, x1, y1 = map(float, re.findall(r"-?\d+\.\d+", l)[:4]); z[ty, int(x0 // 20) * 20, int(y0 // 20) * 20] += o; tot[ty] += o
        for s in re.findall(r"net:(\S+)", src): nets[re.sub(r"\[.*|\d+$", "", s)] += 1
print(n, "places,", dict(tot), "capacity there:", caps.most_common(8)); [print(f"  {t[:12]:12s} x {x:4d} y {y:5d}: {v}") for (t, x, y), v in z.most_common(25)]; print("nets there:", nets.most_common(15))
