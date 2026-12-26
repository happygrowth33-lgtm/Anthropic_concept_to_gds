"""python dump_places.py <repository> <folder of the dumps>: dumps of layouts of which only the places of their macros are known (flow/<block>_place.txt), not their cells.

Their databases are not in the repository; the pictures made from these dumps show the outline, the macros at their places and, inside every macro that has a layout of its own, that layout. Where gds/ has the file of a joint
(attn_tile, npu_channel), its signal wires on M4 to M7 are read from it, too; that needs the Python package klayout."""
import re, sys
from pathlib import Path
R, OUT = Path(sys.argv[1]), Path(sys.argv[2])
def size(lef): return next((float(l.split()[1]), float(l.split()[3])) for l in lef.read_text().splitlines() if l.split()[:1] == ["SIZE"])
def ram(name, x): return size(R / f"lay/npu_rams/{name}/{x}.lef")
def wires(b, w, h):
    """Signal wires that a script has drawn between the blocks: boxes in µm, from the GDS file."""
    p = R / f"gds/{b}_7nm_asap7.gds.gz"
    if not p.exists(): return []
    import klayout.db as db
    ly = db.Layout(); ly.read(str(p)); t = ly.top_cell(); f = w / t.bbox().width(); out = []; assert abs(t.bbox().height() * f - h) < 0.01, f"{b}: the file is not {w} x {h} um"
    for k in (40, 50, 60, 70):
        for s in t.shapes(ly.layer(k, 0)).each(): q = s.bbox(); out.append((q.left * f, q.bottom * f, q.right * f, q.top * f))
    return out
def block(x): return size(R / f"lay/npu/outl/{x}/results/asap7/{x}/base/{x}.lef")
# block: (macro of an instance, by a part of its name), width and height of the die where the place file gives the core only
KIND = {"hbm_ctrl_ram": [("u_wb.", "ram2p_128x128", "hbm_ctrl"), ("u_rb.", "ram2p_16x128", "hbm_ctrl"), ("u_kb.", "ram2p_16x128", "hbm_ctrl")],
        "router_unit": [("u_bias.", "ram2p_64x96", "router"), ("u_table.", "ram2p_1024x35", "router"), ("u_next.", "ram2p_8192x12", "router"), ("u_gate.", "ram2p_8192x16", "router")],
        "npu_channel": [("u_strip", "npu_strip", ""), ("u_flash", "npu_flash_end", "")],
        "attn_tile": [(".u_grp", "attn_group", ""), ("u_head", "attn_head", ""), (".u_turn", "attn_turn", ""), (".u_spine", "attn_spine", ""), ("u_trunk", "attn_trunk", "")]}
if __name__ == "__main__":
    for b, kinds in KIND.items():
        t = (R / f"flow/{b}_place.txt").read_text().splitlines(); w, h = (float(v) for v in re.search(r"([\d.]+) x ([\d.]+) um", t[0]).groups()); m = []; seen = {}
        for l in t[1:]:
            q = l.split()
            if len(q) != 4 or l.startswith("#"): continue
            k = [x for x in kinds if x[0] in q[0]]; assert len(k) == 1, (b, l)
            a, c = ram(k[0][2], k[0][1]) if k[0][2] else block(k[0][1]); x, y = float(q[1]), float(q[2])
            assert x >= 0 and y >= 0 and x + a <= w + 0.01 and y + c <= h + 0.01, f"{b}: {l} is outside of {w} x {h}"
            m.append((x, y, x + a, y + c, k[0][1], q[3], q[0].replace("?", "|"))); seen[k[0][1]] = seen.get(k[0][1], 0) + 1
        over = [(p[6], q[6]) for i, p in enumerate(m) for q in m[i + 1:] if min(p[2], q[2]) - max(p[0], q[0]) > 0.001 and min(p[3], q[3]) - max(p[1], q[1]) > 0.001]
        assert not over, (b, "macros overlap", len(over), over[:3])
        v = wires(b, w, h)
        (OUT / f"{b}.txt").write_text(f"die 1000 0 0 {round(1000 * w)} {round(1000 * h)} {b}\n" + "".join(f"M {round(1000 * x0)} {round(1000 * y0)} {round(1000 * x1)} {round(1000 * y1)} {k} {o} {n}\n" for x0, y0, x1, y1, k, o, n in m) + "".join("W " + " ".join(str(round(1000 * x)) for x in q) + "\n" for q in v))
        print(b, f"{w} x {h} um", seen, "no overlap, all inside", f"{len(v):,} wires" if v else "")
