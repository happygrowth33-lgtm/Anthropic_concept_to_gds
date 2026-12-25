"""accesses.py: accesses per cycle of each kind of memory (accesses.sh) and what that means for the energy: one access costs 1.345 pJ x bits / 128 x 1.15 (flow/ram_macro.py),
charged there in every cycle twice (rising and falling clock)"""
import os
import glob, re
S = os.environ["S"]
for f in sorted(glob.glob(f"{S}/build/lay_link_count/*.log")):
    kinds, e, full = {}, 0, 0; text = open(f, errors="replace").read(); n = 1
    for m in re.finditer(r"RAM (\S*u_dev\S*|\S*u_d\S*) (\d+) (\d+) (\d+) (\d+) (\d+)", text):
        aw, dw, n, w, r = map(int, m.groups()[1:]); n = max(n, 1); k = re.sub(r"\[\d+\]", "[]", m[1]).split("u_dev.")[-1] + f" {1 << aw}x{dw}"
        a = kinds.setdefault(k, [0, 0, 0]); a[0] += 1; a[1] += w / n; a[2] += r / n; pj = 1.345 * dw / 128 * 1.15; e += pj * (w + r) / n; full += 2 * pj
    bw = re.findall(r'"(\w*gbps\w*|\w*GB\w*)": ([\d.]+)', text)[:4]
    print(f.split("/")[-1], "cycles", n, "energy of the accesses", round(e, 2), "pJ per cycle = mW at 1 GHz; model of the outlines", round(full, 1))
    for k, (c, w, r) in kinds.items(): print(f"   {k:60s} {c:3d} memories, writes per cycle {w:6.3f}, reads per cycle {r:6.3f}")
