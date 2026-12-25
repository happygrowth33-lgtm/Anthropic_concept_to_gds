"""What the outputs at the edges of the strip and of the macros of the die have to drive: wire beside the strip (jog.py) + pin of the
neighbour with its wire inside (Liberty models, TT, of out/sta or out/early)."""
import collections, re, sys
sys.path.insert(0, "lay/die")
import geo, parts, pinmap
def caps(f):
    c = {}
    for m in re.finditer(r'pin\("([^"]+)"\) \{\s+direction : input;(.*?)capacitance : ([\d.]+)', open(f).read(), re.S): c[m[1]] = float(m[3])
    return c
E = "lay/die/out/early/"
band, pins = caps(E + "hbf_die_band_0_TT.lib"), caps(E + "hbf_die_pins_TT.lib")
strip, b0, step = parts.load(parts.STRIP), parts.load(parts.BAND0), parts.load(parts.STEP)
C5, C4 = 0.164, 0.178
g = collections.defaultdict(list)
for n in strip.up:                                        # upper edge: strip pin -> band pin
    for j in (0, 1):
        p = pinmap.band_port("s", j, n); dx = b0.low[p] - geo.STRIP_X[j] - strip.up[n]; w = geo.JOG * C5 + abs(dx) * C4
        g[("upper edge, " + ("strip drives" if p in band else "band drives"), n.split("[")[0])].append((w, band.get(p, 0), abs(dx)))
for n in strip.low:
    c, s = geo.pins_signal(n); p = s if s in ("clk", "rst_n") else "u_" + s
    dx = c * geo.PINS_W + step.up[p] - strip.low[n]; w = geo.JOG * C5 + abs(dx) * C4
    g[("lower edge, " + ("strip drives" if p in pins else "registers drive"), n.split("[")[0])].append((w, pins.get(p, 0), abs(dx)))
for (e, n), v in sorted(g.items()):
    print(f"{e:32s} {n:16s} {len(v):5d}  sideways up to {max(x[2] for x in v):6.1f} um, wire up to {max(x[0] for x in v):5.1f} fF, with the pin up to {max(x[0] + x[1] for x in v):5.1f} fF")
