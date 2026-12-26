#!/usr/bin/env python3
"""Do the floor plans of both dies agree with the layouts that really exist?

  python3 tools/floorplan_check.py            compare (seconds); exit code 1 if plan and layout disagree more than allowed. Meant to run before every push
  python3 tools/floorplan_check.py --write    the same, and writes results/floorplan_check.json, docs/floorplan_status.md, docs/img/floorplan_*.svg and .png
  python3 tools/floorplan_check.py --strict   the differences that are known (flow/plan/floor_known.json) count as errors, too

Reads only files of the repository: the plans (flow/plan/npu_die.json, channel.json, pins/, lay/die/out/die.json, flow/*_place.txt, flow/*.mk), the state of the layouts
(tools/block_status/stages.json) and what their databases contain (flow/plan/layouts.json, made by flow/plan/read_odb.tcl and read_layouts.py). flow/plan/floor_places.json
holds the places with the real outlines and those of the blocks that have no layout yet."""
import argparse, collections, fnmatch, json, re, sys, time
from pathlib import Path
sys.dont_write_bytecode = True; sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "flow/plan"))
import read_layouts as rl

LIMIT = {                                       # what is allowed before the check ends with an error
    "outline": (0.432, "um", "outline in a plan against the layout (one placement step)"),
    "place": (0.0045, "um", "place of a block in a plan against the joined database: there the wires are straight pieces of metal"),
    "overlap": (0.001, "um", "overlap of two blocks with their real outlines, or a block beyond the edge"),
    "pin": (0.1, "um", "pin outside the window of the plan, or on another edge or layer"),
    "moved": (0, "pins", "pins of a block that have moved by more than 0.0045 um or changed the layer since the level above was joined"),
    "joint": (0, "wires", "wires between two neighbours of the strip whose pins do not stand on one track"),
    "area": (0.01, "%", "width x height as read against the area that the run reports"),
    "reading": (0, "", "a layout that was read is not the one that the state names, or its finished view (gds/views) has another outline or other pins"),
    "room": (1.0, "x", "needed area (cells and memories / 0.65) against the place"),
    "number": (0, "", "how often a block stands on a die against what the design needs"),
    "wires": (60.0, "%", "tracks that the links of the mesh use on a layer over an attention tile"),
    "seam": (0, "", "seams for repeaters of these links that the attention tile does not have"),
    "rule": (0.0, "um", "distance that the kit's own rule check wants between long wires, beyond the distance that the plan gives them"),
}
SIDE = ("top", "bottom", "left", "right")
DONE = ("routed", "accepted")
ORDER = ["none", "floorplan", "placed", "clock tree", "global routing", "routing", "drawn", "routed", "accepted"]


class Files:
    def __init__(self, root):
        self.root = R = Path(root); j = lambda p: json.loads((R / p).read_text())
        self.stages = {o["key"]: o for o in j("tools/block_status/stages.json")}; self.real = j("flow/plan/layouts.json")
        self.places = j("flow/plan/floor_places.json")
        self.known = j("flow/plan/floor_known.json"); self.waiting = {e["run"]: e for e in j("flow/plan/waiting.json")}
        self.faults = {r: n["faults"] for r, n in j("flow/plan/judged_notes.json").items() if n.get("faults")}      # refused by the judge with a fault that has a name
        self.npu, self.channel, self.die = j("flow/plan/npu_die.json"), j("flow/plan/channel.json"), j("lay/die/out/die.json")
        self.key = {}                           # module -> key of the layout in stages.json
        for k, o in self.stages.items(): self.key.setdefault(o["module"], k)
        for k, r in self.real.items():          # finished since it was read: the times of its real wires
            if self.stages[k]["stage"] in DONE: r["slack"] = rl.slack(self.stages[k], [], R) or r["slack"]

    def outline(self, k):
        """um, of the layout; where no database was read, the outline of the flow file or the one that a level above contains, held against the area that the run reports"""
        if k in self.real: return self.real[k]["w"], self.real[k]["h"]
        return self.flow(k) or next((tuple(i[4:6]) for r in self.real.values() for i in r.get("inside", ()) if self.key[i[1]] == k), None)

    def flow(self, k):
        """um, the outline that the flow file of the block asks for"""
        f = self.root / f"flow/{self.stages[k]['module']}.mk"
        if not f.exists(): return None
        t = f.read_text(); a = [re.search(rf"^\s*(?:export\s+)?CORE_{c}\s*:?=\s*([\d.]+)", t, re.M) for c in "WH"]
        d = re.search(r"DIE_AREA\s*:?=\s*[\d.]+\s+[\d.]+\s+([\d.]+)\s+([\d.]+)", t)
        return (float(a[0][1]), float(a[1][1])) if all(a) else (float(d[1]), float(d[2])) if d else None

    def place_file(self, b):
        """instance (? stands for a bracket), x, y, orientation of every block that a level is made of, memories left out by who asks"""
        f = self.root / f"flow/{b}_place.txt"
        for l in f.read_text().splitlines() if f.exists() else ():
            w = l.split()
            if len(w) == 4 and l[0] != "#": yield w[0], float(w[1]), float(w[2]), w[3]


def family(q, name): return re.fullmatch(".*".join(map(re.escape, q.split("*"))), name) is not None      # a star in floor_known.json stands for anything


class Check:
    """Every difference has a name of its own, so that floor_known.json can say why it is there and how large it may be."""
    def __init__(self, files): self.f, self.found = files, []

    def say(self, kind, name, value, what, block=None, always=False, far=0.0):
        """far: um, for the kinds whose value is a number of pins or wires; a known difference may not grow in either of the two"""
        limit = LIMIT[kind][0]
        if not always and value <= limit: return
        k = next((v for q, v in self.f.known["differences"].items() if family(q, f"{kind} {name}")), None)
        self.found.append(dict(id=f"{kind} {name}", kind=kind, block=block, value=round(value, 4), limit=limit, unit=LIMIT[kind][1], what=what,
            known=bool(k) and value <= k["up_to"] + 1e-9 and far <= k.get("far", 0) + 5e-4,
                               cause=(k or {}).get("cause"), repair=(k or {}).get("repair"), **({"far_um": round(far, 3)} if far else {})))


def over(a, b):
    """um that two rectangles (x, y, w, h) lie over each other; 0 if they only touch"""
    return max(0.0, min(min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]), min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])))


def empty(w, h, rects, n, least=0.0):
    """The n largest empty rectangles, one after the other, each taken before the next is looked for."""
    rects = [r[:4] for r in rects]; out = []
    for _ in range(n):
        xs = sorted({0.0, w, *(min(max(v, 0), w) for r in rects for v in (r[0], r[0] + r[2]))})
        ys = sorted({0.0, h, *(min(max(v, 0), h) for r in rects for v in (r[1], r[1] + r[3]))})
        ix, iy = {v: i for i, v in enumerate(xs)}, {v: i for i, v in enumerate(ys)}; full = [bytearray(len(xs) - 1) for _ in ys[1:]]
        for r in rects:
            a, b, c, d = (min(max(v, 0), m) for v, m in ((r[0], w), (r[0] + r[2], w), (r[1], h), (r[1] + r[3], h)))
            for j in range(iy[c], iy[d]): full[j][ix[a]:ix[b]] = b"\1" * (ix[b] - ix[a])
        low = [0] * (len(xs) - 1); best = (0,)
        for j in range(len(ys) - 1):
            for i in range(len(xs) - 1):
                if full[j][i]: low[i] = j + 1
            stack = []                          # columns whose empty height still grows: (left column, lower edge)
            for i in range(len(xs)):
                y0 = low[i] if i < len(xs) - 1 else j + 1; left = i
                while stack and stack[-1][1] < y0:
                    left, b = stack.pop(); a = (xs[i] - xs[left]) * (ys[j + 1] - ys[b])
                    if a > best[0]: best = (a, xs[left], ys[b], xs[i] - xs[left], ys[j + 1] - ys[b])
                if y0 <= j and (not stack or stack[-1][1] > y0): stack.append((left, y0))
        if best[0] <= least: break
        out.append(best[1:]); rects.append(best[1:])
    return out


def copies(b, width=None):
    """All places of an entry of floor_places.json: [(x, y, w, h)]"""
    for r in b.get("rects", [b]):
        for i in range(b.get("nx", 1)):
            for j in range(b.get("nd", 1)):
                x, y = r["x"] + i * b.get("dx", 0), r.get("d", r.get("y")) + j * b.get("dd", 0); yield x, y, r["w"], r["h"]
                if b.get("mirror"): yield width - x - r["w"], y, r["w"], r["h"]


# ---------------------------------------------------------------- levels: where every block stands, with the outline that its layout has
def level(f, k, dx=0.0, dy=0.0):
    """Blocks of a joined layout as its plan places them (flow/<block>_place.txt), um from the lower left corner: name, key, x, y, w, h, turned, and the place in the database."""
    out, inside = [], f.real[k]["inside"]
    for name, x, y, o in f.place_file(f.stages[k]["module"]):
        hit = [i for i in inside if fnmatch.fnmatchcase(i[0], name.replace("[", "?").replace("]", "?"))]
        if len(hit) != 1: continue                                          # a memory
        i, m, rx, ry, _, _, _ = hit[0]; key = f.key[m]; w, h = f.outline(key)
        out.append(dict(name=i, key=key, x=x + dx, y=y + dy, w=w, h=h, turned=o == "MX", at=(rx + dx, ry + dy), way=(o, hit[0][6])))
    return out


def within(f, b):
    """The layouts inside a block of a level at their true places, turned with it. Of the FP4 group no database exists: there the rule of its flow file."""
    q = [(i[0], f.key[i[1]], i[2], i[3]) for i in f.real.get(b["key"], {}).get("inside", ())]
    if b["key"] == "pe_group_fp4":
        (x0, dx), (y0, dy) = [[float(v) for v in e] for e in re.findall(r"expr \{([\d.]+) \+ .*? \* ([\d.]+)\}",
            (f.root / "flow/pe_group_fp4_macros.tcl").read_text())]
        q = [(f"lane[{p}].row[{7 - r}]", "pe_row_fp4", x0 + p * dx, y0 + r * dy) for p in range(4) for r in range(8)]
    for n, k, x, y in q: w, h = f.outline(k); yield dict(name=f"{b['name']}.{n}", key=k, x=b["x"] + x, y=b["y"] + (b["h"] - y - h if b["turned"] else y), w=w,
        h=h, turned=b["turned"], at=None)


def strip_npu(f):
    """The whole strip of the compute die: strip and flash end with the blocks inside them."""
    p = {n: (x, y) for n, x, y, _ in f.place_file("npu_channel")}
    return f.outline("npu_channel"), level(f, "npu_strip", *p["u_strip"]) + level(f, "npu_flash_end", *p["u_flash"]), {k: (*p[u], *f.outline(k))
        for k, u in (("npu_strip", "u_strip"), ("npu_flash_end", "u_flash"))}


def strip_base(f):
    inside = {i[1]: i for i in f.real["hbf_base_die_ch"]["inside"]}; out = []
    for m, b in f.channel["blocks"].items():
        k = f.key[m]; w, h = f.outline(k)
        out.append(dict(name=m, key=k, x=b["x"], y=b["y"], w=w, h=h, turned=False, at=tuple(inside[m][2:4]) if m in inside else None))
    return (f.channel["strip"]["width"], f.channel["strip"]["height"]), out


CELL = {"hbf_die_band_0": "hbf_die_band0", "hbf_die_band_1": "hbf_die_band1", "hbf_base_die_ch": "hbf_base_die_ch", "hbf_die_pins": "hbf_die_pins",
    "hbf_die_aon": "hbf_die_aon"}
FRAME = {"hbf_ucie_phy_frame": "UCIe PHY", "hbf_vertical_frame": "vertical connections to the core dies", "hbf_gpio_frame": "pins of the stack",
    "hbf_analog_frame": "analog part"}


def die_base(f):
    """[(name, key or None, x, y, w, h)], um, origin in the middle"""
    return [(FRAME.get(c, c), CELL.get(c), x, y, *(f.outline(CELL[c]) if c in CELL else (w, h))) for _, c, _, x, y, w, h, _ in f.die["places"]]


def die_npu(f):
    """The same for the compute die, mm: the real outline at the place that the layout has now."""
    c = f.places["compute"]; W = c["size"][0]; out = []
    for b in c["blocks"]:
        k = b.get("layout"); w, h = [v / 1000 for v in f.outline(k)] if k else (b["w"], b["h"])
        for x, d, _, _ in copies(dict(b, w=w, h=h), W): out.append((b["name"], k, x, d, w, h))
    return out


def count(f):
    """How often every layout stands on its die: through all levels of the databases."""
    n = {"compute": collections.Counter(), "base": collections.Counter()}
    def down(die, k, m):
        n[die][k] += m
        for b in f.real.get(k, {}).get("inside", ()): down(die, f.key[b[1]], m)
    for b in die_npu(f):
        if b[1]: down("compute", b[1], 1)
    for b in die_base(f):
        if b[1]: down("base", b[1], 1)
    if n["compute"]["pe_group_fp4"]: n["compute"]["pe_row_fp4"] = 32 * n["compute"]["pe_group_fp4"]      # of the group no database exists: 32 rows (rtl/pe_group_fp4.sv)
    return n


# ---------------------------------------------------------------- the checks
def check_readings(f, c):
    """Does layouts.json still hold the layout that the state names? A run that only went on keeps outline, pins and places; what gds/views says of the finished one is compared."""
    fine = {p.stem for p in (f.root / "flow/plan/pins").glob("*.txt")}; how = "read its database again (flow/plan/read_odb.tcl, read_layouts.py)"
    for k, o in f.stages.items():
        r = f.real.get(k); v = f.root / f"gds/views/{o['module']}/{o['module']}.lef"
        if r and r["run"] != o["run"]: c.say("reading", k, 1, f"state names {o['run']}, read was {r['run']}: {how}", k)
        elif r and o["stage"] in DONE and v.exists():
            size, pins = rl.view(v); same = size == (r["w"], r["h"]) and rl.rows(pins, o["module"] in fine) == r["pins"]
            c.say("reading", k, int(not same),
                f"{o['run']}: the finished layout in gds/views has another outline or other pins than the one that was read ({r['database']}): {how}", k)
        elif r and o["stage"] in DONE and "final" not in r["database"]: c.say("reading", k, 1,
            f"{o['run']} is {o['stage']}, read was its database {r['database']}, and gds/views has nothing to compare it with: {how}", k)
        if not r and o["stage"] != "none" and k not in f.known["no_database"]: c.say("reading", k, 1, f"{o['run']} ({o['stage']}) has not been read", k)
        size = f.outline(k)
        if size and o.get("die_um2"): c.say("area", k, abs(size[0] * size[1] / o["die_um2"] - 1) * 100,
            f"{size[0]} x {size[1]} um is not the {o['die_um2']} um2 of the run", k)


def planned(f):
    """key -> [(plan, w, h, um)] : every outline that a plan gives a block"""
    out = collections.defaultdict(list)
    for b in f.npu["strip"]:
        k = f.places["names_in_npu_die"]["names"].get(b["name"])
        if k: out[k].append(("npu_die.json", b["w"] * 1000, b["h"] * 1000))
    for n, k in (("strip", "npu_channel"), ("attention tile", "attn_tile")):
        b = next(b for b in f.npu["blocks"] if b["name"] == n); out[k].append(("npu_die.json", b["w"] * 1000, b["h"] * 1000))
    for m, b in f.channel["blocks"].items(): out[f.key[m]].append(("channel.json", b["width"], b["height"]))
    for _, cell, _, _, _, w, h, _ in f.die["places"]:
        if cell in CELL and not any(p == "die.json" for p, _, _ in out[CELL[cell]]): out[CELL[cell]].append(("die.json", w, h))
    for k in f.stages:
        s = f.flow(k)
        if s: out[k].append(("flow file", *s))
    return out


def check_outlines(f, c, plans):
    for k, ps in plans.items():
        real = f.outline(k)
        if not real: continue
        for p, w, h in ps:
            d = max(abs(real[0] - w), abs(real[1] - h)); bigger = real[0] - w > LIMIT["outline"][0] or real[1] - h > LIMIT["outline"][0]
            tail = " Accepted although it no longer fits this place." if bigger and f.stages[k]["stage"] == "accepted" else ""
            c.say("outline", f"{k} {p}", d,
                f"{k}: {w:,.3f} x {h:,.3f} um in {p}, {real[0]:,.3f} x {real[1]:,.3f} um in its layout ({real[0] - w:+,.1f}, {real[1] - h:+,.1f}).{tail}", k)


def check_level(f, c, name, size, blocks):
    """Real outlines on the places of the plan: over each other, beyond the edge, or not where the joined database has them."""
    for i, a in enumerate(blocks):
        r = (a["x"], a["y"], a["w"], a["h"])
        c.say("overlap", f"{name} {a['name']} edge", max(-r[0], -r[1], r[0] + r[2] - size[0], r[1] + r[3] - size[1], 0),
            f"{a['name']} stands beyond the edge of {name}", a["key"])
        for b in blocks[i + 1:]: c.say("overlap", f"{name} {a['name']} {b['name']}", over(r, (b["x"], b["y"], b["w"], b["h"])),
            f"{a['name']} and {b['name']} stand over each other in {name}", a["key"])
        if a["at"]: c.say("place", f"{name} {a['name']}", max(abs(a["at"][0] - a["x"]), abs(a["at"][1] - a["y"])),
            f"{a['name']} stands at {a['at'][0]:.3f}, {a['at'][1]:.3f} in the joined database, the plan says {a['x']:.3f}, {a['y']:.3f}", a["key"])
        o, real = a.get("way") or (0, 0)
        if o != real: c.say("place", f"{name} {a['name']} turned", 1e3, f"{a['name']} stands as {real} in the joined database, the plan says {o}", a["key"])


def check_die(f, c, name, blocks, unit, size, origin):
    """Many equal blocks: only the worst overlap of every pair of kinds, with how often it happens."""
    worst = {}
    for i, (n, k, x, y, w, h) in enumerate(blocks):
        out = max(origin[0] - x, origin[1] - y, x + w - origin[0] - size[0], y + h - origin[1] - size[1], 0) * unit
        if out > LIMIT["overlap"][0]: v = worst.setdefault((n, "edge"), [0, 0]); v[0] = max(v[0], out); v[1] += 1
        for m, _, x1, y1, w1, h1 in blocks[i + 1:]:
            d = over((x, y, w, h), (x1, y1, w1, h1)) * unit
            if d > LIMIT["overlap"][0]: v = worst.setdefault(tuple(sorted((n, m))), [0, 0]); v[0] = max(v[0], d); v[1] += 1
    for (a, b), (v, n) in worst.items(): c.say("overlap", f"{name} {a} {b}", v, f"{name}: {a} over {b}, {n} times, up to {v:,.3f} um" if b != "edge"
        else f"{name}: {a} stands beyond the edge")


def windows(path):
    """edge, layer, from, to, {port: set of bits, None = all, (part, of)} of every line of a pin plan"""
    for l in path.read_text().splitlines():
        w = l.split("#")[0].split()
        if not w: continue
        names = []
        for t in w[4:]:
            of, part = 1, 0
            if m := re.fullmatch(r"(.*)\{(\d+)\}@(\d+)", t): t, of, part = m[1], int(m[2]), int(m[3])
            if m := re.fullmatch(r"([^\[]+)\[(\d+)(?::(\d+))?\]", t): a, b = sorted((int(m[2]), int(m[3] or m[2]))); names.append((m[1], (a, b), 1, 0))
            else: names.append((t, None, of, part))
        yield w[0], w[1], min(float(w[2]), float(w[3])), max(float(w[2]), float(w[3])), names


def check_pins(f, c):
    """Pins of the layouts against the windows of flow/plan/pins (blocks of a channel of the base die)."""
    told = {}
    for path in sorted((f.root / "flow/plan/pins").glob("*.txt")):
        k = f.key.get(path.stem)
        if k not in f.real: continue
        rows = f.real[k]["pins"]; width = collections.Counter(); bad = [0, 0.0, 0]; free = 0
        for r in rows: width[r[0]] = max(width[r[0]], r[2] + 1)
        plan = list(windows(path)); n = collections.Counter()
        for p, a, b, side, layer, lo, hi, m in rows:
            best = None
            for s, l, x0, x1, names in plan:
                for q, bits, of, part in names:
                    if not fnmatch.fnmatchcase(p, q): continue
                    lo_bit, hi_bit = bits or (width[p] // of * part, width[p] // of * (part + 1) - 1)
                    if a < lo_bit or b > hi_bit: continue
                    v = 1e3 if (s, l) != (side, layer) else max(x0 - lo, hi - x1, 0); best = v if best is None else min(best, v)
            if best is None: free += m
            elif best > LIMIT["pin"][0]: bad[0] += m; bad[1] = max(bad[1], best if best < 1e3 else 0); bad[2] += m if best >= 1e3 else 0
            n[side] += m
        told[k] = dict(sides=dict(n), outside=bad[0], other_edge=bad[2], farthest_um=round(bad[1], 3), not_in_plan=free)
        c.say("pin", k, 1e3 if bad[2] or free else bad[1],
            f"{bad[0]} pins outside their window, {bad[2]} of them on another edge or layer, farthest {bad[1]:.2f} um; {free} pins that the plan does not name",
            k)
    return told


def check_joints(f, c):
    """Were the joined levels made with the outlines that the blocks have today, and do the pins of neighbours in the strip still stand across from each other?"""
    for k, r in f.real.items():
        for m, o in r.get("outlines", {}).items():
            if o["today"] is None: continue
            t = f.key[m]
            if o["size"] != o["today"]: c.say("moved", f"{k} {t} size", o["pins"], f"{k} was joined with {t} as {o['size']}, the layout is {o['today']}", t)
            n = o["moved"] + o["other_layer"] + o["missing"]
            c.say("moved", f"{k} {t}", n, f"{k} was joined with an older outline of {m}: {n:,} of {o['pins']:,} pins have moved since, up to {o['moved_um']:.3f} um"
                  + (f", {o['other_layer']} are on another layer" if o["other_layer"] else ""), t, far=o["moved_um"])
    r = f.real["npu_strip"]
    if "joints" not in r: return None
    total = {w: [sum(j[i] for j in r[w] if "npu_flash_end" not in j[0]) for i in (1, 2, 4)] for w in ("joints",
        "joints_then")}      # the gap below the flash end is made for bends
    for j in r["joints"]:
        if "npu_flash_end" not in j[0]: c.say("joint", f"npu_strip {j[0]}", j[2],
            f"{j[2]:,} of {sum(j[1:3]) + j[4]:,} wires between {j[0].replace(' | ', ' and ')} cannot be straight, pins up to {j[3]:.3f} um beside each other",
            "npu_strip", far=j[3])
    return total


def drawn_npu(f):
    """The compute die as npu_die.json draws it, with today's outlines on the drawn places (middle of the drawn outline, upper edge)."""
    for b in f.npu["blocks"]:
        k = {"strip": "npu_channel", "attention tile": "attn_tile"}.get(b["name"]); w, h = [v / 1000 for v in f.outline(k)] if k else (b["w"], b["h"])
        yield b["name"], k, b["x"] + (b["w"] - w) / 2, b["d"], w, h


def new_blocks(f, c, tile):
    """Blocks without a layout: is there room for cells and memories at 65 %, and is their place really empty?"""
    P = f.places; out = []; stands = die_npu(f)
    for die in ("compute", "base"):
        size, unit = P[die]["size"], 1.0 if die == "compute" else 1e-6; blocks = stands if die == "compute" else die_base(f)
        for b in P[die]["new"]:
            rects = list(copies(b, size[0])); one = sum(r["w"] * r["h"] for r in b.get("rects", [b])) * unit; need = b["mm2"] / P["fill"] if b["mm2"] else None
            e = dict(id=b["id"], die=die, name=b["name"], part=b["part"], count=b["count"], cells_mm2=b["mm2"], source=b["source"],
                needs_mm2=need and round(need, 4), place_mm2=round(one, 4),
                     full_percent=b["mm2"] and round(100 * b["mm2"] / one, 1), kb=b.get("clock"))
            c.say("room", b["id"], need / one if need else 0,
                f"{b['name']}: {b['mm2']} mm2 of cells and memories need {need or 0:.3f} mm2 at {P['fill']:.0%}, the place has {one:.3f} mm2 ({100 * (b['mm2'] or 0) / one:.0f} % full)")
            per = len(rects) // len(b.get("rects", [b]))
            c.say("number", f"new {b['id']}", abs(per - b["count"]), f"{b['name']}: {per} places, {b['count']} needed", always=per != b["count"])
            if b["id"] == "tile_net":           # partly inside the outline of the attention tile: there against its blocks
                for r in b["rects"][1:]:
                    t = P["compute"]["blocks"]; a = next(q for q in t if q.get("layout") == "attn_tile")
                    q = ((r["x"] - a["x"]) * 1000, tile[0][1] - (r["d"] - a["d"] + r["h"]) * 1000, r["w"] * 1000, r["h"] * 1000)
                    for i in tile[1]: c.say("overlap", f"new {b['id']} {i['name']}", over(q, (i["x"], i["y"], i["w"], i["h"])),
                        f"{b['name']} over {i['name']} of the attention tile")
            for n, k, *r in blocks:
                if k and k == b.get("holds") or b["id"] == "tile_net" and k == "attn_tile": continue
                d = max(over(q, r) for q in rects) * (1000 if die == "compute" else 1)
                c.say("overlap", f"new {b['id']} {n}", d, f"the place of {b['name']} lies {d:,.1f} um over {n}")
            out.append(e)
        q = [(b["id"], None, *r) for b in P[die]["new"] for r in copies(b, size[0])]
        check_die(f, c, f"new blocks of the {die} die", q, 1000 if die == "compute" else 1, size, (0, 0) if die == "compute" else (-size[0] / 2, -size[1] / 2))
    return out


def covered(w, h, rects):
    xs = sorted({0.0, w, *(min(max(v, 0), w) for r in rects for v in (r[0], r[0] + r[2]))})
    ys = sorted({0.0, h, *(min(max(v, 0), h) for r in rects for v in (r[1], r[1] + r[3]))}); a = 0.0
    for y0, y1 in zip(ys, ys[1:]):
        s = sorted((max(r[0], 0), min(r[0] + r[2], w)) for r in rects if r[1] < y1 - 1e-9 and r[1] + r[3] > y0 + 1e-9); end = 0.0
        for x0, x1 in s: a += (y1 - y0) * max(0.0, x1 - max(x0, end)); end = max(end, x1)
    return a


def free_areas(f, npu, tile, base):
    """What is left between the blocks, and the largest empty rectangles: (x, y, w, h)"""
    out = {}; r4 = lambda bs: [(b["x"], b["y"], b["w"], b["h"]) for b in bs]
    def one(name, w, h, rects, unit, n, old=None):
        a = w * h * unit; u = covered(w, h, rects) * unit
        out[name] = dict(area_mm2=round(a, 4), blocks_mm2=round(u, 4), free_mm2=round(a - u, 4), free_percent=round(100 * (1 - u / a), 1),
            largest=[[round(v, 4) for v in e] for e in empty(w, h, rects, n)])
    one("npu_strip", *npu[0], r4(npu[1]), 1e-6, 6); one("attn_tile", *tile[0], r4(tile[1]), 1e-6, 3); one("base_strip", *base[0], r4(base[1]), 1e-6, 6)
    W, D = f.places["compute"]["size"]; d = [b[2:] for b in die_npu(f)]; new = [r for b in f.places["compute"]["new"] for r in copies(b, W)]
    one("compute", W, D, d, 1.0, 6); one("compute_with_new", W, D, d + new, 1.0, 6)
    W, H = f.places["base"]["size"]; d = [(b[2] + W / 2, b[3] + H / 2, *b[4:]) for b in die_base(f)]
    new = [(x + W / 2, y + H / 2, w, h) for b in f.places["base"]["new"] for x, y, w, h in copies(b, W)]
    one("base", W, H, d, 1e-6, 8); one("base_with_new", W, H, d + new, 1e-6, 8)
    return out


TRACKS = dict(M4=14750, M5=14043, M6=11065, M7=10533)                       # per mm that the router can use, notes_soc_noc.md and flow/plan/npu_die.py


def seams(blocks, size, axis, least):
    """How many strips of at least this width run straight through a level between its blocks, not counting the ones at its edges"""
    n, end = 0, None
    for a, b in sorted((b["xy"[axis]], b["xy"[axis]] + b["wh"[axis]]) for b in blocks):
        if end is not None and a - end >= least - 1e-6: n += 1
        end = b if end is None else max(end, b)
    return n


def mesh_wires(f, c, tile):
    """The links of the mesh: is there a way between the attention tiles (metal 4 to 7), or over them on the layers that their layout leaves free, and has the tile the seams for the repeaters?"""
    m = f.places["mesh"]; n = m["wires"]; top = f.real["attn_tile"].get("closed_to") or 0; w, h = [v / 1000 for v in f.outline("attn_tile")]
    b = next(b for b in f.places["compute"]["blocks"] if b.get("layout") == "attn_tile"); g = {}
    for name, gap, layers in (("between two rows of tiles", b["dd"] - h, ("M4", "M6")), ("between two columns of tiles", b["dx"] - w, ("M5", "M7"))):
        t = sum(TRACKS[l] for l in layers); g[name] = dict(gap_mm=round(gap, 4), needed_mm=round(n / (0.6 * t), 4), layers="+".join(layers))
    over_ = {l: dict(tracks_used_percent=round(100 * n * p / 1000 / (h if int(l[1]) % 2 == 0 else w), 1), free=int(l[1]) > top) for l, p in m["over"].items()}
    for l, v in over_.items(): c.say("wires", f"mesh {l}", v["tracks_used_percent"] if v["free"] else 1e3,
        f"the {n:,} links of a side take {v['tracks_used_percent']} % of {l} over an attention tile"
        + ("" if v["free"] else f", but its layout closes metal 1 to {top}"), "attn_tile")
    q = m["rule"]
    for l, p in m["over"].items(): c.say("rule", f"mesh {l}", q["apart"] - (p - q["width"]),
        f"the links of the mesh are planned with {p - q['width']:.2f} um between their wires on {l}, the kit's rule check wants {q['apart']:g} um between long ones")
    q, rows, t = m["beside"], b["nd"], TRACKS["M4"] + TRACKS["M6"]
    low = max(e["d"] + e["h"] for e in f.places["compute"]["blocks"] + f.places["compute"]["new"] if e.get("layout") == "npu_channel" or e.get("id") == "dma")
    there = b["d"] - low
    full = lambda wires: (rows * wires + q["past"]) / (t * (there
        + rows * (b["dd"] - h)))      # channels and passing wires share the height: how full are the tracks then?
    beside = dict(space_mm=round(there, 3), passing_wires=q["past"], tracks_percent_today=round(100 * q["past"] / (t * there), 1),
        tracks_percent=round(100 * full(n), 1), channel_mm=round(n / full(n) / t, 3),
                  higher_mm=round(rows * (n / full(n) / t - (b["dd"] - h)), 2), half_width_wires=q["half_width"], half_width_price=q["price"],
                  tracks_percent_half_width=round(100 * full(q["half_width"]), 1))
    have = {s: seams(tile[1], tile[0], i, m["seams"][s][1]) for i, s in enumerate(("upright", "across"))}
    for s, (k, um) in m["seams"].items(): c.say("seam", f"attn_tile {s}", k - have[s],
        f"attn_tile has {have[s]} of the {k} seams of {um:g} um {s} that the repeaters of the mesh's links need between its blocks", "attn_tile")
    return dict(wires=n, closed_up_to=f"M{top}", gaps=g, over=over_, rule=m["rule"], beside=beside, seams={s: dict(needed=k, um=um, there=have[s])
        for s, (k, um) in m["seams"].items()})


# ---------------------------------------------------------------- one line per layout
SHORT = "short of room for its wires"             # the router of the flow finds no way for all of them; in brackets: tracks that the second router of the tool lacks
REFUSED = "refused, to be laid out again (flow/plan/judged.md)"
def trouble(o, s, wait, faults=()):
    """What is wrong at the stage a layout has reached: (misses its clock, other violations), both in short words. Clock: registers and pins at 0.70 V, hold in all corners.
    wait: the entry of flow/plan/waiting.json, where the global router was asked whether the wires find room; faults: what the judge has found in this run."""
    s = s or {}; miss, other = [], [REFUSED] if faults else []; done = o["stage"] in DONE; ask = (wait or {}).get("sign_off_questions_before_routing") or {}
    v = [x for x in (s.get("setup_ps") or [None])[:1] + (s.get("setup_pins_ps") or [None])[:1] if x is not None]
    if not s: v = [ask[q] for q in ("inside_ps", "pins_ps") if ask.get(q) is not None]      # the same two questions, their answers stand in the waiting list
    if not s and not v and o.get("setup_n"): v.append(o["setup_ps"])        # only the report of the flow, with the block's own limits at its pins
    if min(v, default=0) < 0: miss.append(f"set-up {min(v):.0f} ps" + (" at its pins" if (s.get("setup_ps") or [0])[0] is not None
        and (s.get("setup_ps") or [0])[0] >= min(v) + 0.05 else ""))
    h = [x for x in s.get("hold_ps") or () if x is not None]
    if min(h, default=0) < 0: miss.append(f"hold {min(h):.0f} ps")
    if not done:
        if o.get("slew_n"): other.append(f"{o['slew_n']:,} slow edge" + "s" * (o["slew_n"] > 1))
        if o.get("cap_n"): other.append(f"{o['cap_n']} load" + "s" * (o["cap_n"] > 1) + " too large")
    else:
        n = int((o.get("sign") or {}).get("slew_violations_TT") or 0)
        if n: other.append(f"{n} slow edge" + "s" * (n > 1))
        if o.get("drc"): other.append(f"{o['drc']} routing violations")
        if o.get("drop_mv", 0) > 35: other.append(f"voltage drop {o['drop_mv']:.0f} mV, 35 allowed")
    room = (wait or {}).get("room_for_wires"); two = room.get("second_router") if isinstance(room, dict) else None
    if not done and two: other.append(f"{SHORT} ({two['tracks_of_wire_too_many']:g} tracks)")
    if o.get("late_outputs"): other.append(f"{o['late_outputs'][0]:,} of {o['late_outputs'][1]:,} outputs slow")
    return miss, other


def lines(f, c, plans, number, joints):
    out = []; old = collections.defaultdict(list)
    for x in c.found:
        if x["kind"] == "moved": old[x["id"].split()[1]].append(x["id"].split()[2])
    for k, o in f.stages.items():
        r = f.real.get(k, {}); size = f.outline(k); miss, other = trouble(o, r.get("slack"), f.waiting.get(o["run"]), f.faults.get(o["run"], ()))
        n = {d: number[d][k] for d in number if number[d][k]}
        full = round(100 * (r["cells_um2"] + r["rams_um2"] + r["blocks_um2"]) / (r["w"] * r["h"]), 1) if r else round(100 * o["util"],
            1) if o.get("util") else None
        if old[k]: other.append(f"joined with older outlines of {', '.join(sorted(f.stages[q]['module'] for q in set(old[k])))}")
        if k == "npu_strip" and joints and joints["joints"][1]: other.append(f"{joints['joints'][1]:,} of {sum(joints['joints']):,} wires between its blocks no longer meet")
        used = next(((q, o_["size"]) for q, r_ in f.real.items() for m, o_ in r_.get("outlines", {}).items() if f.key[m] == k),
            None)     # the outline that the level above was joined with
        drawn = next((p for p in plans[k] if p[0] != "flow file"), None); real = size and [round(v, 3) for v in size]
        out.append(dict(key=k, module=o["module"], run=o["run"], what=o["what"], group=o["group"], count=n, stands=f.places["as_cells"].get(k, [None, None])[1],
            plan=drawn and dict(source=drawn[0], w=round(drawn[1], 3), h=round(drawn[2], 3), mm2=round(drawn[1] * drawn[2] / 1e6, 4)),
                        flow_file=next(([p[1], p[2]] for p in plans[k] if p[0] == "flow file"), None), used_in=used and used[0], used_size=used and used[1],
                        layout=real, mm2=size and round(size[0] * size[1] / 1e6, 4),
                        difference=drawn and size and [round(size[0] - drawn[1], 3), round(size[1] - drawn[2], 3)], full_percent=full, stage=o["stage"],
                        slack=r.get("slack"), misses_clock=miss, violations=other,
                        remarks=[x["what"] for x in c.found if x["block"] == k]))
    return out


def add_inside(f, blocks):
    """How far the blocks inside a joined level are: kinds, accepted, those that miss the clock, those with other violations"""
    by = {b["key"]: b for b in blocks}
    def below(k): return {f.key[i[1]] for i in f.real.get(k, {}).get("inside", ())} | {q for i in f.real.get(k, {}).get("inside",
        ()) for q in below(f.key[i[1]])}
    for b in blocks:
        q = sorted(below(b["key"]) - {b["key"]})
        if q: b["inside"] = dict(kinds=len(q), accepted=sum(by[i]["stage"] == "accepted" for i in q), misses_clock=[i for i in q if by[i]["misses_clock"]],
            violations=[i for i in q if by[i]["violations"] and not by[i]["misses_clock"]])
    return blocks


def add_fits(f, blocks):
    """Does the layout fit its place in the plan? yes, no, open (its size, its pins or its circuit will still change), "-" if it stands nowhere as a block of its own; and why"""
    change = {}
    for n in f.places["next"]:
        for k in n["blocks"]: change.setdefault(k, n["short"])
    for b in blocks:
        d = b["difference"]; tight = [v for v in b["violations"] if v.startswith(SHORT)]
        b["fits"] = (["-", b["stands"] or ""] if not b["count"] else ["no", f"{d[0]:+.1f} and {d[1]:+.1f} um against the drawing"] if d
            and max(map(abs, d)) > LIMIT["outline"][0]
                     else ["open", "trial only"] if b["stage"] == "none" else ["open", REFUSED] if REFUSED in b["violations"] else ["open", SHORT] if tight else ["open", change[b["key"]]] if b["key"] in change
                     else ["yes", ""])
    return blocks


def numbers(f, c, number):
    """As often on the die as the design needs it?"""
    for die, need in f.places["needs"].items():
        for k, n in need.items(): c.say("number", f"{die} {k}", abs(number[die][k] - n), f"{k}: {number[die][k]} on the {die} die, the design needs {n}", k)


def run(root):
    f = Files(root); c = Check(f); plans = planned(f); check_readings(f, c); check_outlines(f, c, plans)
    npu, tile, base = strip_npu(f), (f.outline("attn_tile"), level(f, "attn_tile")), strip_base(f)
    check_level(f, c, "npu_channel", npu[0], npu[1]); check_level(f, c, "attn_tile", *tile); check_level(f, c, "hbf_base_die_ch", *base)
    for k in ("hbf_rd_core_c3", "hbf_wr_ctl", "npu_mid_core", "npu_edge_b", "attn_group"): check_level(f, c, k, f.outline(k), level(f, k))
    k = "pe_group_fp4"; w, h = f.outline(k); check_level(f, c, k, (w, h), list(within(f, dict(name=k, key=k, x=0, y=0, w=w, h=h, turned=False))))
    um = f.places["base"]["size"]; check_die(f, c, "base die", die_base(f), 1, um, (-um[0] / 2, -um[1] / 2)); mm = f.places["compute"]["size"]
    check_die(f, c, "compute die", die_npu(f), 1000, mm, (0, 0)); check_die(f, c, "npu_die.json", list(drawn_npu(f)), 1000, mm, (0, 0))
    pins = check_pins(f, c); joints = check_joints(f, c); new = new_blocks(f, c, tile); number = count(f); numbers(f, c, number); wires = mesh_wires(f, c, tile)
    return f, dict(limits={k: dict(limit=v[0], unit=v[1], what=v[2]) for k, v in LIMIT.items()}, blocks=add_fits(f,
        add_inside(f, lines(f, c, plans, number, joints))), new=new, next=f.places["next"], free=free_areas(f, npu, tile, base), mesh=wires, pins=pins,
        joints=joints,
                   differences=c.found), dict(npu=npu, tile=tile, base=base)


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0]); a.add_argument("repo", nargs="?", default=str(Path(__file__).resolve().parents[1]))
    a.add_argument("--write", action="store_true"); a.add_argument("--strict", action="store_true")
    a = a.parse_args(); t = time.time(); f, r, levels = run(a.repo)
    known, new = [x for x in r["differences"] if x["known"]], [x for x in r["differences"] if not x["known"]]
    for x in r["differences"]: print(f"{'known' if x['known'] else 'ERROR'}  {x['id']}: {x['what']}" + (f"   [{x['cause']}]" if x["known"] else ""))
    here = {x["id"] for x in r["differences"]}; gone = [k for k in f.known["differences"] if not any(family(k, i) for i in here)]
    for k in gone: print(f"note   {k} is no longer there: take it out of flow/plan/floor_known.json")
    if a.write:
        import floor_pictures
        (f.root / "results/floorplan_check.json").write_text(json.dumps(r, indent=1) + "\n"); floor_pictures.write(f, r, levels)
    print(f"{len(r['blocks'])} layouts compared in {time.time() - t:.1f} s: {len(new)} differences that nobody knew, {len(known)} known ones"
        + (", which count, too (--strict)" if a.strict and known else ""))
    sys.exit(bool(new or a.strict and known))


if __name__ == "__main__": main()
