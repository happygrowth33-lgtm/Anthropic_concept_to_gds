"""Places on the base die in um, and the pins at the edges of the strip. One source for the pin files of the macros and for
the script that puts the die together. x = 0 is the middle of the die, y = 0 its middle; seen from above."""
import json
import re
from pathlib import Path

LAY = Path(__file__).resolve().parent.parent
DIE_W, DIE_H = 10975.0, 16000.0
STRIP_W, PITCH = 643.68, 648.0              # strip and its distance; the 4.32 um between strips stay empty
MID = 15.12                                 # half of the corridor in the middle of the die, for hbf_die_aon
BAND_W, BAND_H = 2 * PITCH, 198.72          # hbf_die_band: two strips
AON_W, AON_H = 2 * MID, BAND_H
PHY_W, PHY_H, PHY_PITCH = 388.8, 1043.0, 397.44
PHY_Y = 6099.84                             # lower edge of the PHYs (6.09 mm in figure 37)
JOG = 8.64                                  # field of wires between the strip and a macro of the die, see jog.py
STRIP_TOP, STRIP_H = PHY_Y - BAND_H - JOG, json.loads((LAY / "plan/channel.json").read_text())["strip"]["height"]
STRIP_X = (2.16, 2.16 + PITCH)               # left edges of the two strips below an hbf_die_band
STAGES, PINS_W, PINS_H = 4, STRIP_W / 2, 604.8
PINS_TOP = STRIP_TOP - STRIP_H - JOG        # upper edge of the uppermost hbf_die_pins
FIELD_TOP = PINS_TOP - STAGES * PINS_H      # field of the vertical connections
GROUP_X = [-(MID + 3 * BAND_W), -(MID + BAND_W), MID + BAND_W, MID + 3 * BAND_W]     # middles of the four groups of four


def strip_x(c):
    """Left edge of the strip of channel c = 0..15, and whether it is mirrored."""
    g, i = divmod(c, 4)
    left = GROUP_X[g] + (2.16 + (i - 2) * PITCH if i >= 2 else -2.16 - (1 - i) * PITCH - STRIP_W)
    return round(left, 3), i < 2


def phy_x(c):
    g, i = divmod(c, 4)
    return round(GROUP_X[g] + (i - 2) * PHY_PITCH + (PHY_PITCH - PHY_W) / 2, 3)


def spread(names, a, b, step=0.048, first=0.012):
    """Tracks between a and b, evenly, in this order."""
    lo, hi = round((a - first) / step + 0.4999), int((b - first) / step)
    n = hi - lo + 1
    assert n >= len(names), (n, len(names))
    return {s: round(first + step * (lo + (k * (n - 1)) // max(1, len(names) - 1)), 3) for k, s in enumerate(names)}


BUS = {"r_lp_state_req": 4, "r_pl_state_sts": 4, "r_lp_cfg": 32, "r_pl_cfg": 32, "rq_type": 2, "part_rst_n": 3, "aq_addr": 12, "aq_wdata": 32, "aq_rdata": 32, "tj": 8}


def planned_strip(f=LAY / "plan/pins/strip_exact.txt"):
    """Pins of the strip until its layout is there: x of every pin at the upper and at the lower edge, from the windows of the plan."""
    edge = {"top": {}, "bottom": {}}
    text = f.read_text()                                         # two levels came later (awake, lived); plan/channel.py puts them in the same way
    if " awake " not in text: text = text.replace(" cold run", " cold lived run").replace("tables_ok cattrip", "tables_ok awake cattrip")
    for l in text.splitlines():
        w = l.split("#")[0].split()
        if not w: continue
        names = []
        for p in w[4:]:
            m = re.fullmatch(r"(\w+)(?:\[(\d+)(?::(\d+))?\])?", p)
            if m[2]: names += [f"{m[1]}[{i}]" for i in range(int(m[2]), int(m[3] or m[2]) + 1)]
            else: names += [f"{p}[{i}]" for i in range(BUS[p])] if p in BUS else [p]
        a, b = float(w[2]), float(w[3])
        n0 = -(-round((a - 0.012) * 1000) // 48); m = round((b - 0.012) * 1000) // 48 - n0 + 1
        for k, s in enumerate(names): edge[w[0]][s] = round(0.012 + 0.048 * (n0 + k * (m - 1) // (len(names) - 1)), 3)
    return edge["top"], edge["bottom"]


def pins_signal(name):
    """Pin at the lower edge of the strip -> core-die channel, signal of hbf_die_pins without its u_ / d_."""
    m = re.fullmatch(r"(?:pins_)?(\w+?)(?:\[(\d+)\])?", name)
    n, i = m[1], int(m[2] or 0)
    # {op, plane, row, lvl}, {plane, beat, free}, {plane, beat}; DAT_W 1152, PL_LG 7, ROW_W 17
    f = {"nc_op": (3, "nc", 27), "nc_plane": (7, "nc", 20), "nc_row": (17, "nc", 3), "nc_lvl": (3, "nc", 0), "nd_plane": (7, "nd", 6), "nd_beat": (5, "nd", 1),
         "nd_free": (1, "nd", 0), "ni_plane": (7, "ni", 5), "ni_beat": (5, "ni", 0), "nq_data": (1152, "nq_data", 0), "ni_data": (1152, "ni_data", 0)}
    if n.startswith("np_"): return i % 2, f"{n}[{i // 2}]"
    if n in f: w, s, o = f[n]; return i // w, f"{s}[{o + i % w}]"
    return i, n                                     # one bit per channel
