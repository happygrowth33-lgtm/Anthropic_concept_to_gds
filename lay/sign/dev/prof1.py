"""CPU time per statement of the deck in one window: which rules cost what."""
import sys, time, importlib.util, os
os.environ["ORFS_FLOW"] = "lay/sign/kit"
sp = importlib.util.spec_from_file_location("d", "lay/flow/drc_asap7.py"); d = importlib.util.module_from_spec(sp); sp.loader.exec_module(d)
f, size = sys.argv[1], float(sys.argv[2]); T = time.process_time
t0 = T(); d.open_layout(f); print("read", T() - t0); u = d.LY.dbu
class P(d.Deck):
    def output(self, data, name, description=None):
        n = data.count() if hasattr(data, "count") else 0
        super().output(data, name, description); t = T(); P.cost.append((t - P.last, name)); P.last = t
P.cost = []; d.Deck = P
o = d.LY.top_cell().bbox(); x = int(40 / u) + o.left; y = int(40 / u) + o.bottom; s = int(size / u)
t = T(); P.last = t; r = d.metal_window((x, y, x + s, y + s)); el = T() - t
print("window", size, "um:", round(el, 1), "s, markers", len(r[0]), " per 100 um2:", round(el * 100 / size**2, 1), "s")
print(" ".join(f"{n}:{c:.2f}" for c, n in sorted(P.cost, reverse=True)[:40]))
