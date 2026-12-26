"""Lengths of ring links and near links on the floor plan of npu_die.py (09:36): along the two directions of the die, from the lower end of a strip or from the inner side of a controller."""
import json, itertools
from pathlib import Path
d = json.loads((Path(__file__).resolve().parents[2] / "flow/plan/npu_die.json").read_text())
B = d["blocks"]
left = lambda n: sorted([b for b in B if b["name"] == n and b["x"] < 16.0], key=lambda b: (b["x"], b["d"]))
strips = left("strip"); hbm = left("HBM controller"); far = left("HBM port"); mesh = left("mesh port")
assert (len(strips), len(hbm), len(far), len(mesh)) == (16, 8, 8, 8)
mid = lambda b: b["d"] + b["h"] / 2
inner = lambda b: b["x"] + b["w"]
near = [mesh[p]["x"] - inner(hbm[j]) + mid(mesh[p]) - mid(hbm[j]) for p, j in ((p, p) for p in range(8))]
near_r = [mesh[p]["x"] - inner(hbm[7 - p]) + mid(mesh[p]) - mid(hbm[7 - p]) for p in range(8)]
low = strips[0]["d"] + strips[0]["h"]
ring = lambda s, b: strips[s]["x"] + strips[s]["w"] / 2 - inner(b) + abs(mid(b) - low)
def show(n, v): print(f"{n:74s} {min(v):5.1f} to {max(v):5.1f} mm, mean {sum(v) / len(v):5.1f}; registers every 0.8 mm: {round(max(v) / .8 + .499)}")
show("near link, controllers in the same order as the ports", near)
show("near link, controllers in reverse order", near_r)
for n, ns, fs in (("strips 0..7 near stack, 8..15 far stack", range(8), range(8, 16)), ("strips 8..15 near stack, 0..7 far stack", range(8, 16), range(8))):
    for o in ("same", "reverse"):
        f = (lambda k: k) if o == "same" else (lambda k: 7 - k)
        show(f"ring to near stack, {n}, {o}", [ring(s, hbm[f(k)]) for k, s in enumerate(ns)])
        show(f"ring to far stack, {n}, {o}", [ring(s, far[f(k)]) for k, s in enumerate(fs)])
for r, n in ((192, "192 GB/s"), (224, "224 GB/s (full rate of the link)")):
    print(f"FIFO of weight_stage, 512 words of 256 bytes, at {n}: {512 * 256 / r:.0f} cycles")
