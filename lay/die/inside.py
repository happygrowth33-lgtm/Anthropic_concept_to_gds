"""What exists of the blocks inside a strip as long as the strip itself has no layout: used by build.py.

inside.json  block of the floor plan -> its run. A routed block comes with its wires from M4 up (its cells and M1 to M3 stand in the GDS of
the run: 16 strips with everything would be a file of 50 MB); of a block that is not routed yet: outline, stage it has reached, and its
macros at the places the run has given them, with their wires if they are routed themselves, else (memories) as outlines."""
import json
import re
from pathlib import Path
import klayout.db as db
import geo

KEEP = (40, 45, 50, 55, 60, 65, 70, 75, 80, 235)            # M4 to M8 with the cuts between them, outline
STAGE = (("6_final.odb", "routed"), ("5_1_grt.odb", "global routing"), ("4_1_cts.odb", "clock tree"), ("3_5_place_dp.odb", "placed"), ("1_synth.odb", "netlist"))


def base(run): return next((geo.LAY / f"runs/{run}/results/asap7").glob("*/base"), Path("none"))
def stage(run): return next((s for f, s in STAGE if (base(run) / f).exists()), "plan") if run else "plan"
def size(lef): return tuple(map(float, re.search(r"SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", lef.read_text()).groups()))


class Inside:
    def __init__(self, ly): self.ly, self.seen, self.what = ly, {}, []

    def routed(self, run):
        """cell with the wires of a routed run, and its size"""
        if run not in self.seen:
            src, m, o = db.Layout(), db.LayerMap(), db.LoadLayoutOptions()
            for k, l in enumerate(KEEP): m.map(db.LayerInfo(l, 0), k, db.LayerInfo(l, 0))
            o.set_layer_map(m, False); src.read(str(next((geo.LAY / f"runs/{run}").glob("*.gds.gz"))), o); assert src.dbu == self.ly.dbu
            src.delete_cells([c.cell_index() for c in src.each_cell() if c.bbox().empty()])
            top = src.top_cell(); b = top.dbbox_per_layer(src.layer(235, 0)); c = self.ly.create_cell(top.name + "_M4_up"); c.copy_tree(top)
            self.seen[run] = c, b.width(), b.height(); print("with its wires:", run, round(b.width(), 3), round(b.height(), 3))
        return self.seen[run]

    def put(self, into, name, run, x, y, w, h, frame):
        s = stage(run); self.what.append([name, round(x, 3), round(y, 3), w, h, s, run])
        if s == "routed":
            c, cw, ch = self.routed(run); assert abs(cw - w) < .01 and abs(ch - h) < .01, (name, cw, ch, w, h)
            into.insert(db.DCellInstArray(c.cell_index(), db.DTrans(x, y))); return
        frame(x, y, w, h, f"{name}: {s}")
        tcl = base(run) / "2_2_floorplan_macro.tcl" if run else Path("none")
        if not tcl.exists(): return
        kv = json.loads((geo.LAY / f"jobs/{run}.json").read_text())["kv"]; runs = {r.split("_asap7")[0]: r for r in kv.get("MACROS", "").split()}
        kind = {n.replace("\\", ""): k for k, n in re.findall(r"^\s*(\w+)\s+\\?(\S+)\s+\(", (base(run) / "1_2_yosys.v").read_text(), re.M) if k in runs or k.startswith("ram")}
        for n, a, b, o in re.findall(r"-macro_name \{(\S+)\} -location \{(\S+) (\S+)\} -orientation (\w+)", tcl.read_text()):
            k = kind.get(n.replace("\\", "")); a, b = x + float(a), y + float(b)
            if k in runs and o == "R0" and stage(runs[k]) == "routed":
                c, cw, ch = self.routed(runs[k]); into.insert(db.DCellInstArray(c.cell_index(), db.DTrans(a, b))); self.what.append([k, round(a, 3), round(b, 3), cw, ch, "routed", runs[k]])
            elif k and (Path(kv["RAMS"]) / f"{k}.lef").exists(): cw, ch = size(Path(kv["RAMS"]) / f"{k}.lef"); frame(a, b, cw, ch, "", 3)
