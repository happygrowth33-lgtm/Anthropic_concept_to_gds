#!/usr/bin/env python3
"""The attention tile: where its blocks stand, where their pins meet, and every cell of the three blocks that only carry wires over a distance.
  python3 attn_joints.py bus      flow/attn_bus_x.txt: x of the beats at the edge of a group, from the layout of fp8_row_core; the head takes its pins from it
  python3 attn_joints.py          the rest, from the pins of attn_group and attn_head (finished run or trial, as joints.py)
Groups in eight columns of two, column 0 beside the head at the right, the chain runs to the left. Even columns go down, odd ones up (mirrored top to
bottom). Above and below them attn_turn, along the upper edge attn_trunk, left of every column attn_spine. Files in flow/, um from the lower left corner:
  <block>_put.txt     <port> <layer> <x0> <y0> <x1> <y1>, for npu_put_pins.tcl
  <block>_cells.txt   the cells, for npu_plan.tcl
  attn_tile_place.txt <instance> <x> <y> <orientation>"""
import re, sys
from pathlib import Path
N = Path(__file__).resolve().parent; sys.path.insert(0, str(N)); import joints
F, RUNS = joints.F, N.parent / "runs"
GW, GH = 192.672, 554.688; HW, HH = 285.12, 174.96; ROW_X = 50.976             # attn_group, attn_head; the rows in a group (attn_group_place.txt)
SLOT = 6.048; P = GW + SLOT; GAP = 1.728; TURN = 70.848; TRUNK = 8.64           # every step a multiple of 1.728 um: the tracks of M4 to M7 fit
CK, RN = 3.024, 3.280                                                          # clock and reset in a slot, M7: between the supplies of attn_spine and of attn_turn
X = lambda c: (7 - c) * P                                                       # slot of a column; -1: the head
W = X(-1) + SLOT + HW; Y1 = TURN + GAP; Y2 = Y1 + GH + GAP; YT = Y2 + GH + GAP; YK = YT + TURN + GAP; H = YK + TRUNK; COL = 2 * GH + GAP
BACK = ("da_v", "da", "g_v", "g_y"); HALF = {"M4": 0.012, "M5": 0.012, "M6": 0.016, "M7": 0.016}
split = lambda n: re.match(r"(\w+?)((?:\[\d+\])?)$", n).groups()


def write(name, size, lines): (F / name).write_text("\n".join([f"# {size}, made by lay/npu/attn_joints.py"] + lines) + "\n"); print(name, len(lines), "lines")
def put(port, layer, x, edge, top=0.0): y = (0, 0.084) if edge == "bottom" else (top - 0.084, top); return f"{port} {layer} {x - HALF[layer]:.3f} {y[0]:.3f} {x + HALF[layer]:.3f} {y[1]:.3f}"


def bus():
    f = RUNS / "fp8_row_core_asap7_900_cg_hard/results/asap7/fp8_row_core/base/3_2_place_iop.tcl"; out = []; bottom = {}
    for n, l, x, y in re.findall(r"place_pin -pin_name \{([wvb]_[io]\S*)\} -layer (M\d) -location \{([\d.]+) ([\d.]+)", f.read_text()):
        assert l == "M5"; b, k = split(n)
        if b.endswith("_o"): bottom[b[0] + k] = float(x)
        else: out.append((b[0] + k, float(x)))
    assert all(abs(bottom[n] - x) < 0.004 for n, x in out) and len(out) == len(bottom)
    x5 = lambda x: 0.012 + 0.048 * round((ROW_X + x - 0.012) / 0.048)           # the file has the places rounded to 2 nm
    write("attn_bus_x.txt", "<port of attn_head> <um>", [f"{n} {x5(x):.3f}" for n, x in sorted(out, key=lambda q: q[1])])


def edge(g, size):                                                              # bus wire -> layer, x at the edge where the beats enter a group
    beat = dict((n, float(x)) for n, x in (q.split() for q in (F / "attn_bus_x.txt").read_text().splitlines()[1:])); enter = {}
    for n, (l, x, y) in g.items():
        if n in ("clk", "rst_n"): continue
        b, d, k = re.match(r"(\w+?)_([io])((?:\[\d+\])?)$", n).groups(); top = (d == "o") if b in BACK else (d == "i"); other = g[f"{b}_{'i' if d == 'o' else 'o'}{k}"]
        assert (y > size[1] / 2) == top and other[0] == l and (b in "wvb" or abs(other[1] - x) < 0.004), (n, l, x, y, other)
        enter[b + k] = (l, beat[b + k]) if b in "wvb" else (l, x)
    return enter


def turn(enter):
    """A net comes up at the right half, crosses at a height of its own and goes down at the left half (words on their way back the other way round):
    repeaters at the corners, one between them, the last one 3 to 9 um from the pin."""
    pins, cells = [], []
    for layer in ("M5", "M7"):
        nets = sorted((x, q) for q, (l, x) in enter.items() if l == layer)
        for i, (x, q) in enumerate(nets):
            b, k = split(q); back = b in BACK; y = 9 + (i + 0.5) * (TURN - 12) / len(nets); at, to = (x, P + x) if back else (P + x, x)
            pins += [put(f"{b}_i{k}", layer, at, "bottom"), put(f"{b}_o{k}", layer, to, "bottom")]
            way = [f"L,{to:.3f},{3 + i * 7 % 20 * 0.27:.3f}"] + ([f"R,{to:.3f},{y:.3f}"] if y > 30 else []) + [f"R,{(at + to) / 2:.3f},{y:.3f}", f"R,{at:.3f},{y:.3f}"]
            cells.append(f"back {b}_o{k} " + " ".join(way))
            if b in ("g_v", "g_y"): p = b.replace("g_", "gt_") + k; pins.append(put(p, layer, x, "top", TURN)); cells.append(f"back {p} L,{x:.3f},{TURN - 4 - i % 9 * 0.27:.3f}")
    write("attn_turn_put.txt", f"attn_turn {P + GW:.3f} x {TURN} um", pins); write("attn_turn_cells.txt", "attn_turn", cells)


S0 = lambda s: CK + P * s                                                       # x of slot s = 7 - column; 8 is the head
def trunk(enter, h, size):
    """Clock: from the middle slot (4) a line of repeaters, one every half slot, runs to either end. A slot at the distance d gets its clock from the
    line at (4 + d) / 2, on a way back: so every way is four slots long, and no delay cell is needed, whose delay would grow more than that of a line
    from one corner to the next. The head has no spine in front of it: its way goes twice more over two slots. Behind it the registers of the sums."""
    pins, cells = [], []; run = lambda name, frm, s, to, y: line(cells, name, frm, [(S0(s + (i if to > s else -i) * 0.5), y) for i in range(round(abs(to - s) * 2))])
    out = {side: run(f"out{side}", "port:clk", 4, 4 + 4 * d, 2.16 if d > 0 else 2.7) for side, d in (("r", 1), ("l", -1))}
    leaf = {4 + 4: None, 0: out["l"][-1]}                                       # slot -> the cell in front of its output
    for side, d in (("r", 1), ("l", -1)):
        for far in range(0 if d > 0 else 1, 4): leaf[4 + d * far] = run(f"in{4 + d * far}", out[side][3 + far], 4 + d * (4 + far) / 2, 4 + d * far, 3.24 + 0.54 * far)[-1]
    a = run("ha", out["r"][-1], 8, 6, 4.86); leaf[8] = run("hb", a[-1], 6, 8, 5.4)[-1]
    # The sums travel over five slots. Leave the long wire before the first
    # register, where there is time, and launch the last hop near the head.
    first, last = 6.5, 7.5
    q = run("q", leaf[8], 8, first, 5.94)
    for i in range(3): cells += [f"cell t2_{i} BUFx12f {S0(last) - 8 * i:.3f} 4.05 {q[0]}", f"cell t1_{i} BUFx12f {S0(first) - 8 * i:.3f} 4.05 {q[-1]}"]
    r = {d: run("r" + s, "net:rn_h", 4, 4 + 4 * d, 6.48) for s, d in (("r", 1), ("l", -1))}
    for s in range(9):
        c, n = 7 - s, f"[{7 - s}]" if s < 8 else ""; o = "c" if s < 8 else "h"
        pins += [put(f"ck_{o}{n}", "M7", S0(s), "bottom"), put(f"rn_{o}{n}", "M7", S0(s) + RN - CK, "bottom")]
        cells += [f"back ck_{o}{n} L,{S0(s):.3f},1.35 J,{leaf[s]}", f"back rn_{o}{n} L,{S0(s) + 1.5:.3f},1.08 J,{r[1 if s >= 4 else -1][max(0, min(7, 2 * abs(s - 4) - 1))]}"]
    pins += [put("clk", "M7", S0(4), "top", TRUNK), put("rst_n", "M7", S0(4) + RN - CK, "top", TRUNK)]
    sums = sorted((x, q) for q, (_, x) in enter.items() if q == "g_v" or q.startswith("g_y"))
    for i, (x, q) in enumerate(sums):
        b, k = split(q); hq = "g_v[1]" if b == "g_v" else f"g_y[{52 + int(k[1:-1])}]"; l, x2, _ = h[hq]
        x1, x2, y = X(4) + SLOT + x, X(-1) + SLOT + x2, 1.35 + (i % 24) * 0.27; pins += [put(f"{b}_i{k}", l, x1, "bottom"), put(f"{b}_o{k}", l, x2, "bottom")]
        reps = lambda a, z: [f"R,{a + (z - a) * j / n:.3f},{y:.3f}" for n in [round(abs(z - a) / 100)] for j in range(1, n)]
        f1, f2 = (S0(s) - 14 + i // 24 * 4.32 for s in (first, last))
        cells.append(" ".join([f"back {b}_o{k} L,{x2:.3f},{1.35 + i % 8 * 0.27:.3f}"] + reps(x2, f2) + [f"F,{f2:.3f},{y:.3f},t2_{i % 3}"] + reps(f2, f1) + [f"F,{f1:.3f},{y:.3f},t1_{i % 3}"] + reps(f1, x1) + [f"R,{x1:.3f},{y:.3f}"]))
    for q, (l, x) in enter.items():                                             # behind the last group nothing comes: zeros in the order of the port of attn_trunk
        b, k = split(q)
        if b in BACK: i = int(k[1:-1] or 0) if k else 0; i += {"g_y": 0, "g_v": 52, "da": 53, "da_v": 53 + 217}[b]; pins.append(put(f"zero[{i}]", l, X(7) + SLOT + x, "bottom")); cells.append(f"back zero[{i}] L,{X(7) + SLOT + x:.3f},{1.35 + i % 8 * 0.27:.3f}")
    cells.append(f"rest {S0(4) + 6:.3f} 4.05 outr_0")                            # the two registers of the reset
    write("attn_trunk_put.txt", f"attn_trunk {W:.3f} x {TRUNK} um", pins); write("attn_trunk_cells.txt", "attn_trunk", cells)


def line(cells, name, frm, points, master="BUFx12f"):
    names = []
    for i, (x, y) in enumerate(points): cells.append(f"cell {name}_{i} {master} {x:.3f} {y:.3f} {frm}"); frm = f"{name}_{i}"; names.append(frm)
    return names


def spine(g):
    """Down to the middle between the two groups, from there up and down: the same way to both, in a column as it is [0] and in a mirrored one [1]."""
    pins = [put("clk", "M7", CK, "top", COL), put("rst_n", "M7", RN, "top", COL)]; cells = []; ck, rn = g["clk"][2], g["rst_n"][2]; mid = COL / 2; up = GH + GAP
    d = line(cells, "d", "port:clk", [(2.2, COL - 3 - i * (COL - 3 - mid) / 5) for i in range(5)]); arm = (up + GH / 2 - mid) / 3
    end = {k: line(cells, k, d[-1], [(2.2, mid + s * (0.27 + arm * i)) for i in range(3)]) for k, s in (("u", 1), ("l", -1))}
    r = line(cells, "r", "port:rst_n", [(0.7, COL - 3 - i * 119) for i in range(8)])
    for k, y0 in (("u", up), ("l", 0.0)):
        for i in (0, 1):
            for p, y, src in (("ck", y0 + (GH - ck if i else ck), end[k][-1]), ("rn", y0 + (GH - rn if i else rn), r[2 if k == "u" else 6])):
                pins.append(f"{p}_{k}[{i}] M4 4.860 {y - 0.012:.3f} 5.184 {y + 0.012:.3f}"); cells.append(f"back {p}_{k}[{i}] L,4.4,{y:.3f} J,{src}")
    write("attn_spine_put.txt", f"attn_spine 5.184 x {COL:.3f} um", pins); write("attn_spine_cells.txt", "attn_spine", cells)


def tile():
    q = [f"u_trunk 0.000 {YK:.3f} R0", f"u_head {X(-1) + SLOT:.3f} {YT - GAP - HH:.3f} R0"]
    for c in range(8):
        up = c % 2; q += [f"col?{c}?.u_spine {X(c):.3f} {Y1:.3f} R0", f"col?{c}?.u_turn {X(c) + SLOT:.3f} {0 if up else YT:.3f} {'MX' if up else 'R0'}"]
        for k in (0, 1): q.append(f"col?{c}?.grp?{2 * c + k}?.u_grp {X(c) + SLOT:.3f} {Y1 if (k == 0) == bool(up) else Y2:.3f} {'MX' if up else 'R0'}")
    write("attn_tile_place.txt", f"attn_tile {W:.3f} x {H:.3f} um", q); print("area", round(W * H / 1e6, 3), "mm2, of it below the head", round(HW * (YT - GAP - HH) / 1e6, 3))


def main():
    if "bus" in sys.argv: return bus()
    g, gs, how = joints.pins("attn_group"); h, hs, how2 = joints.pins("attn_head"); print("attn_group:", how, gs, " attn_head:", how2, hs)
    assert abs(gs[0] - GW) + abs(gs[1] - GH) + abs(hs[0] - HW) + abs(hs[1] - HH) < 0.01
    enter = edge(g, gs); names = {"cfg_c": "cfg_c_o", "cfg_k": "cfg_k_o"}; bad = 0
    for q, (l, x) in enter.items():                                             # the head shows the edge of a group
        b, k = split(q); p = names.get(b, b) + ("[0]" if b == "g_v" else k)
        if p not in h or h[p][0] != l or abs(h[p][1] - x) > 0.004 or h[p][2] < HH / 2: bad += 1; bad < 6 and print("head:", p, h.get(p), "group:", l, x)
    print(len(enter), "wires of the bus,", bad, "of them do not meet the head")
    turn(enter); trunk(enter, h, hs); spine(g); tile()


if __name__ == "__main__": main()
