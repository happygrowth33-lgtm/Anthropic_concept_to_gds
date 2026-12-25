"""What the Liberty model of a core says about its pins.
libsum.py <file.lib>          tree inside; for every bus the worst set-up (from the pin to the tick of the registers behind it), the hold, and the latest and earliest time
                              from the tick to the output at small load. ps, against the latest leaf of the tree (hold and earliest output: against the first)
libsum.py -d <file.lib> ...   one line per core for the clock plan: "<core> <ps>", the time from its clock pin to the tick that its neighbours should share.
                              Inputs may then come 200 ps after that tick and outputs leave 200 ps before the next one, and data that leave a register at the
                              tick (30 ps later at the pin) do not come too early. If all of it does not fit, the middle."""
import re, sys

def read(name):
    tree, pins, pin, ty, tab = {}, {}, None, None, None
    # our outlines (outline.py) have several statements in a line, the models of the sign-off one
    lines = (s.strip() for l in open(name) for s in (re.sub(r"([{};])", r"\1\n", l).split("\n") if "timing()" in l and "values" in l else (l,)))
    for s in lines:
        if s.startswith(("pin(", "bus(")): pin = re.match(r'[^"\[)]*', s[4:].lstrip('"'))[0]; ty = "comb"
        elif s.startswith("timing()"): ty = "comb"
        elif s.startswith("timing_type"): ty = s.split(":")[1].strip(" ;")
        elif s.startswith(("cell_rise", "cell_fall", "rise_constraint", "fall_constraint")): tab = s.split("(")[0]
        elif s.startswith(("rise_transition", "fall_transition")): tab = None
        elif s.startswith("values(") and tab and pin:
            v = [float(x) for x in re.findall(r"-?[\d.]+(?:e[+-]?\d+)?", s)]
            if ty.endswith("_clock_tree_path"):
                if tab == "cell_rise": tree.setdefault(ty[:3], v[0])
                continue
            p = pins.setdefault(pin, {})
            for k in (ty[:5] + ".max", ty[:5] + ".min"): p[k] = (max if k.endswith("max") else min)(p.get(k, v[0]), v[0])
    return tree, pins

def depth(name, ps=1000, out=200, early=30):
    tree, pins = read(name); get = lambda k: [p[k] for n, p in pins.items() if k in p and n != "rst_n"]
    top = min([ps - out - v for v in get("setup.max")] + [v - 10 for v in get("risin.min")] + [1e9])
    low = max([v - early for v in get("hold_.max")] + [v - (ps - out) for v in get("risin.max")] + [0])
    return ((low + top) / 2 if low > top else min(top, max(low, tree.get("max", 0)))), low, top, tree

if __name__ == "__main__":
    if sys.argv[1] == "-d":
        for f in sys.argv[2:]:
            d, low, top, tree = depth(f); b = re.sub(r"_(TT|SS|FF).lib$", "", f.split("/")[-1])
            # Agreed with the read core: its registers at the pins tick at 850 ps. Its wishes for hold go far beyond both sides of that (delay cells in the strip do it),
            # its slowest pins, nc_valid and nc_ready, are equally late there.
            if b == "hbf_rd_core": d = 850 * dict(TT=1, SS=1.36, FF=0.77)[f[-6:-4]]
            print(f"{re.sub(r'_[A-Za-z]+.lib$', '', f.split('/')[-1]):20s} {d:5.0f}    # hold and outputs want at least {low:.0f}, set-up at most {top:.0f}; leaves {tree.get('min', 0):.0f} .. {tree.get('max', 0):.0f}")
        sys.exit()
    tree, pins = read(sys.argv[1]); lo, hi = tree.get("min", 0), tree.get("max", 0)
    print(f"tree {lo:.0f} .. {hi:.0f} ps;  bus: set-up, hold | latest, earliest output")
    f = lambda x, d: "    -" if x is None else f"{x + d:5.0f}"
    for n, p in sorted(pins.items()): print(f"{n:18s} {f(p.get('setup.max'), hi)} {f(p.get('hold_.max'), -lo)} | {f(p.get('risin.max'), -hi)} {f(p.get('risin.min'), -lo)}")
