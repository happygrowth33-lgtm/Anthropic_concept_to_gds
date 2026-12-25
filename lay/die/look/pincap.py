"""Input pins of a macro as its neighbour sees them: capacitance (its wire inside up to the first cell included), and what the outputs can drive.
pincap.py <lib> [<lib> ...]"""
import re, sys, collections
for f in sys.argv[1:]:
    t = open(f).read(); d = collections.defaultdict(list); o = collections.defaultdict(list)
    for m in re.finditer(r'pin\("([^"]+)"\) \{(.*?)(?=\n    pin\("|\n    \}\n    bus|\Z)', t, re.S):
        b = m[2]; g = m[1].split("[")[0]; c = re.search(r"capacitance : ([\d.]+)", b)
        if "direction : input" in b: d[g].append(float(c[1]))
        elif "direction : output" in b:
            x = re.search(r'rise_transition\(\w+\) \{\s+index_1\("([^"]+)"\);\s+values\("([^"]+)"', b)
            if x:
                i = [float(v) for v in x[1].split(",")]; v = [float(v) for v in x[2].split(",")]
                k = max(j for j in range(len(i)) if i[j] <= 50 or j == 0); o[g].append(v[k] + (v[min(k + 1, len(v) - 1)] - v[k]) * (30 - i[k]) / max(1, i[min(k + 1, len(v) - 1)] - i[k]))
    print(f.split("/")[-1])
    for g, v in sorted(d.items()): print(f"   in  {g:12s} {len(v):5d} pins, fF {min(v):5.1f} .. {max(v):5.1f}, over 10 fF: {sum(x > 10 for x in v)}")
    for g, v in sorted(o.items()): print(f"   out {g:12s} {len(v):5d} pins, slew with 30 fF {min(v):5.0f} .. {max(v):5.0f} ps")
