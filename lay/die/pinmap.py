#!/usr/bin/env python3
"""Pin files of the die's own macros -> flow/hbf_die_*.pins, one line per pin: port, layer, x, y in um (the edge is where x or y
is 0 or the size). hbf_die_put.tcl places them, build.py takes them for macros that have no layout yet.

  pinmap.py [strip.lef]      pins of the strip from its layout, or from the windows of its plan (plan/pins/strip_exact.txt)
"""
import re
import sys
import geo
from lef import pins as lef_pins

# struct fields of hbf_die_pkg: lowest bit of the field, for the pins of the RDI and of the always-on part
PL = dict(trdy=45, valid=44, error=43, state_sts=39, stallreq=38, inband_pres=37, clk_req=36, wake_ack=35, trainerror=34, cfg_crd=33, cfg_vld=32, cfg=0)
LP = dict(valid=43, irdy=42, state_req=38, stallack=37, clk_ack=36, wake_req=35, linkerror=34, cfg_crd=33, cfg_vld=32, cfg=0)
ALL = dict(refclk=42, aon_rst_n=41, sb_rst_n=40, tj=32, aq_rdata=0)
CMD = dict(adp_on=8, link_on=7, ch_on=6, adp_rst_n=5, link_rst_n=4, ch_rst_n=3, aq_ack=2, cold=1, lived=0)
RSP = dict(rq_valid=60, rq_type=58, quiet=57, part_rst_n=54, aq_valid=53, aq_we=52, aq_addr=40, aq_wdata=8, run=7, fatal=6, stopped=5, tables_ok=4,
           awake=3, cattrip=2, light=1, shutdown=0)


def band_port(side, j, name):
    """Port of hbf_die_band for pin <name> of the strip or of the PHY number j (0 left, 1 right); side "s" or "p"."""
    n, i = re.fullmatch(r"(\w+?)(?:\[(\d+)\])?", name).groups(); i = int(i or 0)
    if n in ("lclk", "phy_sb_rst_n", "phy_mb_rst_n"): return f"{side}_{n.removeprefix('phy_')}[{j}]"
    if n in ("r_lp_data", "r_pl_data"): return f"{side}_{n[2:]}[{2048 * j + i}]"
    for pre, tab, port, w in (("r_pl_", PL, "pl", 46), ("r_lp_", LP, "lp", 44), ("", ALL, "all", 43), ("", CMD, "cmd", 9), ("", RSP, "rsp", 61)):
        if n.startswith(pre) and n[len(pre):] in tab: return f"{side}_{port}[{w * j + tab[n[len(pre):]] + i}]"
    raise KeyError(name)


def bus(a, c, r, x):
    """Wires of the always-on part at a side: all_t (43 bits), 8 x cmd_t (10), 8 x rsp_t (61), one every 0.288 um. The same bit of the
    eight positions side by side, because a macro hands a signal on two positions lower. The answers stand together: at the outer end of
    the die they are tied to 0."""
    names = [f"{a}[{b}]" for b in range(43)] + [f"{c}[{10 * p + b}]" for b in range(10) for p in range(8)] + [f"{r}[{61 * p + b}]" for b in range(61) for p in range(8)]
    return [(n, "M4", x, 13.548 + 0.288 * k) for k, n in enumerate(names)]


def main():
    if len(sys.argv) > 1:
        top, bot, h = {}, {}, lef_pins(sys.argv[1])
        for n, (layer, x0, y0, x1, y1) in h.pins.items():
            if layer == "M5" and y1 > h.height - 0.2: top[n] = round((x0 + x1) / 2, 3)
            elif layer == "M5" and y0 < 0.2: bot[n] = round((x0 + x1) / 2, 3)
    else: top, bot = geo.planned_strip()

    # registers on the way to the core dies: upper and lower edge alike, every wire runs straight down
    ch = ({}, {})
    for n, x in bot.items():
        c, s = geo.pins_signal(n)
        ch[c][s] = round(x - c * geo.PINS_W, 3)
    print(f"{len(ch[0])} + {len(ch[1])} signals to the core dies, {sum(ch[0][s] == ch[1].get(s) for s in ch[0])} at the same place in both halves")
    chain = []
    for s, x in ch[0].items():
        u, d = (s, s + "_o") if s in ("clk", "rst_n") else ("u_" + s, "d_" + s)
        chain += [(u, "M5", x, geo.PINS_H), (d, "M5", x, 0)]

    # band: lower edge above two strips, upper edge below two PHYs in the same order
    rdi = [n for n in sorted(top, key=top.get) if n.startswith("r_") or n == "lclk"]
    rdi[len(rdi) // 2:len(rdi) // 2] = ["phy_sb_rst_n", "phy_mb_rst_n"]
    band = []
    for j in (0, 1):
        x0 = geo.PHY_PITCH * j + (geo.PHY_PITCH - geo.PHY_W) / 2
        band += [(band_port("p", j, n), "M5", x, geo.BAND_H) for n, x in geo.spread(rdi, x0 + 0.5, x0 + geo.PHY_W - 0.5).items()]
        band += [(band_port("s", j, n), "M5", round(geo.STRIP_X[j] + x, 3), 0) for n, x in top.items()]
    sides = [bus("m_all", "m_cmd", "m_rsp", x) + bus("f_all", "f_cmd", "f_rsp", geo.BAND_W - x) for x in (geo.BAND_W, 0)]
    print(f"{len(rdi)} pins at a PHY, {len(top)} at the upper edge of a strip")

    # always-on part: channels left and right, pins of the stack above, where their bumps stand, detectors and sensors below
    aon = bus("l_all", "l_cmd", "l_rsp", 0) + bus("r_all", "r_cmd", "r_rsp", geo.AON_W)
    for y, names in ((geo.AON_H, "resetsb_n resetbd_n strap[0] strap[1] strap[2] strap[3] clk chipid[0] chipid[1] chipid[2] ready cattrip"),
                     (0, "por_n vdd_ok tj[0] tj[1] tj[2] tj[3] tj[4] tj[5] tj[6] tj[7] temp_range[0] temp_range[1]")):
        aon += [(n, "M5", 4.332 + 2.016 * k, y) for k, n in enumerate(names.split())]

    for f, pins in (("hbf_die_aon", aon), ("hbf_die_bandODD0", band + sides[0]), ("hbf_die_bandODD1", band + sides[1]), ("hbf_die_pins", chain)):
        (geo.LAY / f"flow/{f}.pins").write_text("".join(f"{n} {l} {x:.3f} {y:.3f}\n" for n, l, x, y in pins))


if __name__ == "__main__": main()
