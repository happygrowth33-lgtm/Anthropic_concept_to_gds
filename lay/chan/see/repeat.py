"""ps per um of a long wire with repeaters, from the kit's tables (TT): which cell, how far apart. Wire 16.5 Ohm/um and 0.17 fF/um (M4 .. M7, long_wires_rc.tcl);
delay of a wire 0.69 R (C/2 + Cpin), its edge 2.2 R (C/2 + Cpin) added in squares. Two stages with rising and falling edge count alike."""
import re
t = open("@ROOT@/lay/chan/see/invbuf.lib").read(); R, C = 16.5, 0.17
num = lambda s: [float(x) for x in re.findall(r"[\d.eE+-]+", s)]
def cell(name):
    b = t[t.index(f"cell ({name})") if f"cell ({name})" in t else t.index(f'cell ("{name}")'):]; e = b.find("\n  cell (", 10); b = b[:e if e > 0 else None]; T = {}
    for k in ("cell_rise", "cell_fall", "rise_transition", "fall_transition"):
        s = re.search(k + r" \([^)]*\) \{(.*?)\n\s*\}", b, re.S)[1]; f = lambda i: num(re.search(i + r" \(\s*\"([^\"]*)\"", s, re.S)[1])
        T[k] = f("index_1"), f("index_2"), [num(r) for r in re.findall(r"\"([^\"]*)\"", s[s.index("values"):])]
    return T, float(re.search(r"pin \(\"?A\"?\).*?\n\s*capacitance : ([\d.]+)", b, re.S)[1])
def at(T, a, b):
    x, y, v = T; i = max(0, min(len(x) - 2, sum(q <= a for q in x) - 1)); j = max(0, min(len(y) - 2, sum(q <= b for q in y) - 1))
    u = (a - x[i]) / (x[i+1] - x[i]); w = (b - y[j]) / (y[j+1] - y[j])
    return (1-u)*(1-w)*v[i][j] + (1-u)*w*v[i][j+1] + u*(1-w)*v[i+1][j] + u*w*v[i+1][j+1]
if __name__ == "__main__":
    print("um between repeaters:" + "".join(f"{d:12d}" for d in (60, 80, 90, 100, 120, 140, 160, 200)))
    for n in ("BUFx4f", "BUFx6f", "BUFx8", "BUFx10", "BUFx12f", "BUFx16f", "BUFx24"):
        T, cin = cell(n + "_ASAP7_75t_R"); out = []
        for d in (60, 80, 90, 100, 120, 140, 160, 200):
            r, c = R * d, C * d; el = r * (c / 2 + cin) / 1000; s = 30.0
            for _ in range(20):
                load = c + cin; dl = [at(T["cell_" + k], s, load) for k in ("rise", "fall")]; sl = max(at(T[k + "_transition"], s, load) for k in ("rise", "fall"))
                s = (sl ** 2 + (2.2 * el) ** 2) ** 0.5
            out.append(f"{(sum(dl) / 2 + 0.69 * el) / d:6.2f} ({s:3.0f})")
        print(f"{n:8s} {cin:4.1f} fF        " + "".join(f"{o:>12s}" for o in out))
