"""CPU time per statement of the deck in one window, printed as it goes."""
import sys, time, importlib.util, os
os.environ["ORFS_FLOW"] = "lay/sign/kit"
sp = importlib.util.spec_from_file_location("d", "lay/flow/drc_asap7.py"); d = importlib.util.module_from_spec(sp); sp.loader.exec_module(d)
f, size = sys.argv[1], float(sys.argv[2]); T = time.process_time
d.open_layout(f); u = d.LY.dbu
class P(d.Deck):
    def output(self, data, name, description=None):
        super().output(data, name, description); t = T(); print(f"{t-P.last:.3f} {name}", file=out, flush=True); P.last = t
out = open(sys.argv[3], "w"); d.Deck = P
o = d.LY.top_cell().bbox(); x = int(40 / u) + o.left; y = int(40 / u) + o.bottom; s = int(size / u)
t = T(); P.last = t; r = d.metal_window((x, y, x + s, y + s)); el = T() - t
print("window", size, "um:", round(el, 1), "s, markers", len(r[0]), " per 100 um2:", round(el * 100 / size**2, 1), "s")
