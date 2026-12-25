#!/usr/bin/env python3
"""Floor plan of the channel strip (hbf_base_die_ch): the one source for channel.json, pins/<block>.txt, channel.svg, channel.png and the tables
in channel.md. Checks that nothing overlaps, that every window of pins and every cut through the wires is at most 60 % full, and lists the ways
that need a register. Use: python3 channel.py    Units: um, origin = lower left corner of the strip, core dies at the bottom, UCIe at the top."""
import fnmatch, json, os, re, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
W, H, S = 643.68, 2488.32, 0.432                     # strip; step of all macros
# usable tracks per um: pitch of the layer less the straps of the power grid and their clearance (assumption, to be checked by the trial of the strip)
USE = {"M3": 27.8 * 0.80, "M4": 20.8 * 0.92, "M5": 20.8 * 0.92, "M6": 15.6 * 0.84, "M7": 15.6 * 0.84}

# ---------------------------------------------------------------- blocks: x, y, width, height, level, who, what is inside
B = {
    "ucie_adapter_wrap": (0.864,   2395.008, 435.456, 86.40,  2, "host",  "UCIe adapter with its retry memories"),
    "hbf_link_dev":      (0.864,   2092.608, 627.264, 293.76, 2, "link",  "AXI over UCIe"),
    "hbf_route":         (0.864,   2039.04, 627.264, 45.36,  1, "host",  "distributes the four AXI ports"),
    "hbf_rd_core":       (0.864,   129.60,  430.272, 1900.8, 2, "read",  "read path with page buffers and error correction"),
    "hbf_wr_ctl":        (432.864, 1788.48, 190.08,  241.92, 2, "write", "write path: wr_in, wr_dir, wr_ans and their tables"),
    "hbf_mgt":           (432.864, 1641.60, 146.88,  95.04,  2, "host",  "csr + log + memory of the log + therm"),
    "hbf_blk":           (432.864, 1114.56, 146.88,  518.40, 2, "write", "block management with its tables"),
    "hbf_boot":          (432.864, 898.56,  146.88,  207.36, 2, "host",  "start-up and saved tables, one bch_dec, one bch_enc"),
    "hbf_dat":           (432.864, 129.60,  209.952, 760.32, 2, "write", "hbf_wr_dat (data memories, wr_ld, wr_fw, wr_pln) + hbf_cmd + hbf_boot_dat; a clock passes through"),
}
# regions of flat cells of the strip: name -> x, y, w, h, what stands there
F = {
    "top":    (437.184, 2395.008, 205.632, 86.40, "hbf_sbreg, hbf_base_die_fdi, crossings to refclk, events, gate, lk_stat in turns"),
    "spine":  (580.608, 898.56,  62.208, 889.92, "registers of the long ways, trunk of the clock"),
    "bottom": (0.864,   0.0,     641.952, 129.60, "wires and repeaters only: no clock wire can arrive here"),
}

# ---------------------------------------------------------------- windows of pins, in coordinates of the block: edge layer from to ports
P4 = lambda names, p: " ".join(f"{n}{{4}}@{p}" for n in names.split())
AR, R = "ar_valid ar_ready ar_id ar_addr ar_len ar_user", "r_valid r_ready r_id r_resp r_last r_user r_data"
AWB, W1 = "aw_valid aw_ready aw_id aw_addr aw_len aw_user b_valid b_ready b_id b_resp b_user", "w_valid w_ready w_last"
pre = lambda t, names: " ".join(t + n for n in names.split())
def axi(edge, t, x_rd, x_wr):                       # reads left (above hbf_rd_core), writes right (above hbf_wr_ctl); same x on both sides of a gap
    out = []
    for p in range(4):
        a = x_rd + 107.568 * p
        out.append((edge, "M5", a + 0.6, a + 107.0, P4(pre(t, AR + " " + R), p)))
    for p in range(4) if x_wr is not None else ():
        a = x_wr + 47.52 * p
        out.append((edge, "M5", a + 0.4, a + 47.1, P4(pre(t, AWB + " " + W1), p) + f" {t}w_data{{8}}@{2 * p}"))
        out.append((edge, "M3", a + 0.4, a + 47.1, f"{t}w_data{{8}}@{2 * p + 1}"))
    return out
# 32 bits down next to the same 32 bits up, bit 0 left, at every edge from the PHY to the link: every bit runs straight through the adapter
pair = lambda t, a, b: " ".join(f"{t}lp_data[{i}:{i + 31}] {t}pl_data[{i}:{i + 31}]" for i in range(a, b, 32))
FDI = ("pl_valid pl_flit_cancel pl_trdy pl_stallreq pl_state_sts pl_inband_pres pl_clk_req pl_wake_ack pl_rx_active_req lp_valid lp_irdy "
       "lp_stallack lp_state_req lp_wake_req lp_clk_ack lp_rx_active_sts lp_linkerror")
RDI = ("r_lp_valid r_lp_irdy r_pl_trdy r_pl_valid r_pl_error r_lp_state_req r_pl_state_sts r_pl_stallreq r_lp_stallack r_pl_inband_pres "
       "r_pl_clk_req r_lp_clk_ack r_lp_wake_req r_pl_wake_ack r_lp_linkerror r_pl_trainerror")
BLK_MGT = "cfg_wls cfg_keep cfg_rd_limit cfg_lost_limit ad_a ad_b ad_busy ad_done ad_dop ad_left ad_op ad_ready ad_status {} ad_valid ad_zones bm_* bq_* lv_* st_avg st_bad st_pec_max st_pec_sum st_retired st_spare_min"
own = lambda b: [(w[0], w[1], float(w[2]), float(w[3]), " ".join(w[4:])) for l in open(f"{HERE}/../flow/pins/{b}.txt") for w in [l.split("#")[0].split()] if w]
P = {                                               # own(): the engineer of the block has fixed the order inside the windows
    "ucie_adapter_wrap": own("ucie_adapter_wrap"),
    "hbf_link_dev": [
        ("top",    "M5", 0.6, 205.0, pair("", 0, 1024)),
        ("top",    "M5", 206.0, 229.0, FDI),
        ("top",    "M5", 230.0, 434.8, pair("", 1024, 2048)),
        ("right",  "M4", 280.0, 160.0, "link_ready link_down link_error csr_* rst_n"),
        ("right",  "M6", 147.3, 146.5, "clk")] + axi("bottom", "", 0.0, 432.0),
    "hbf_route": axi("top", "", 0.0, 432.0) + axi("bottom", "f_", 0.0, 432.0) + [
        ("right",  "M4", 44.0, 1.4, "flush run en shst fatal severe flushing f_flushing fl_idle ad_wait cfg_ask cfg_free clk rst_n rd_hold rd_none m_*")],
    "hbf_rd_core": axi("top", "", 0.0, None) + [
        ("bottom", "M5", 0.6, 194.0, "nq_data{2}@0"),
        ("bottom", "M5", 195.0, 235.0, "nq_valid nd_valid nd_plane nd_beat nd_free nc_valid nc_ready nc_op nc_plane nc_row nc_lvl np_data np_idle bq_*"),
        ("bottom", "M5", 236.0, 429.6, "nq_data{2}@1"),
        ("right",  "M4", 1890.0, 1840.0, "pw_page pw_tag pw_hit pw_part inv_valid inv_page inv_block"),
        ("right",  "M4", 1652.0, 1606.0, "cfg_retry_host cfg_max_lvl cfg_cecc_thr cfg_batch_wait cfg_thr_gap thr_severe idle pe_* lk_* ue_* rst_n"),
        ("right",  "M6", 981.0, 980.2, "clk"),
        ("right",  "M4", 250.0, 11.0, "fw_valid fw_ready fw_tag fw_pair fw_there fw_data wr_busy rd_lat rd_pend")],
    "hbf_wr_ctl": own("hbf_wr_ctl"),
    "hbf_mgt": [
        ("top",    "M5", 1.0, 146.0, "cfg_retry_host cfg_max_lvl cfg_cecc_thr cfg_batch_wait thr_gap severe rd_idle pe_* cfg_max_units cfg_t_collect st_units m_* flushing cfg_ask cfg_free ad_wait "
                                     "rd_hold rd_none en sb_* ao_* irq rst_req rst_type tj cattrip light shutdown cold lk_event_valid lk_event_code lk_idx lk_word"),
        ("bottom", "M5", 0.6, 146.0, BLK_MGT.format("stop_req")),
        ("right",  "M4", 94.0, 1.0, "run fatal shst st_safe st_start st_copy be_* clk rst_n we_* st_pages st_erases cfg_max_erase thr_max_prog")],
    "hbf_blk": own("hbf_blk"),
    "hbf_boot": [
        ("top",    "M5", 0.6, 146.0, "tb_* walk walk_done tab_dirty own"),
        ("right",  "M4", 206.0, 60.0, "run fatal shst st_safe st_start st_copy be_* cold stop_req quiet tables_ok cfg_max_lvl clk rst_n lp_*"),
        ("bottom", "M5", 0.6, 140.0, "bl_o bl_i")],
    "hbf_dat": own("hbf_dat"),
    "strip": [
        ("top",    "M5", 1.464, 205.864, pair("r_", 0, 1024)),
        ("top",    "M5", 206.864, 229.864, RDI),
        ("top",    "M5", 230.864, 435.664, pair("r_", 1024, 2048))] + own("../../plan/pins/strip_exact")[3:],
}
# number of pins of every window: from the ports of the parts (chan/boxes.sh writes them); names as in flow/pins_window.tcl
INST = dict(ucie_adapter_wrap="u_adapter", hbf_link_dev="u_link", hbf_route="u_route", hbf_rd_core="u_rd", hbf_wr_ctl="u_ctl", hbf_mgt="u_mgt", hbf_blk="u_blk", hbf_boot="u_boot", hbf_dat="u_dat")
PORTS = {m: {k: v[1] for k, v in q.items()} for q0 in json.load(open(f"{HERE}/../chan/b1/ports.json")).values() for c, q in q0.items()
         for m in [n for n, i in INST.items() if i == c] if m}
def expand(b, names):
    """The pins that a list of ports stands for, in its order (as pw_ports of flow/pins_window.tcl)."""
    out = []
    for t in names.split():
        t, of, part = re.match(r"(.*)\{(\d+)\}@(\d+)$", t).groups() if "{" in t else (t, 1, 0)
        m = re.match(r"([^\[]+)\[(\d+)(?::(\d+))?\]$", t)
        if m:
            i, j = int(m[2]), int(m[3] or m[2]); out += [f"{m[1]}[{k}]" for k in (range(i, j + 1) if i <= j else range(i, j - 1, -1))]; continue
        hit = sorted((p for p in PORTS[b] if fnmatch.fnmatchcase(p, t)), key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p)])
        assert hit, (b, t)
        for p in hit:
            w = PORTS[b][p]; k = w // int(of)
            out += [p] if w == 1 else [f"{p}[{i}]" for i in range(int(part) * k, (int(part) + 1) * k)]
    return out

# ---------------------------------------------------------------- cuts: name, width across the wires, layers, wires
CUTS = [
    ("adapter | link, over the width of the adapter",            435.5, "M5", 4119, "FDI, straight down"),
    ("link | route",                                              627.3, "M3 M5", 4888, "AXI of four ports, straight down"),
    ("route | hbf_rd_core",                                       430.3, "M5", 2440, "AR, R"),
    ("route | hbf_wr_ctl",                                        190.1, "M3 M5", 2448, "AW, W, B"),
    ("spine beside link and route (x 628.6 .. 643.2)",            14.6,  "M5 M7", 236, "sb_* 90, ao_* 79, irq, lk_stat in turns 35, events 5, single bits 26"),
    ("spine beside hbf_wr_ctl (x 623.4 .. 643.2)",                19.8,  "M5 M7", 366, "the same and the serial link route - csr"),
    ("turn under hbf_wr_ctl (y 1737 .. 1788)",                    51.0,  "M4 M6", 800, "ctl - dat 450 of 606, cfg and events of hbf_rd_core, sideband"),
    ("spine beside hbf_mgt (x 580.2 .. 643.2)",                   63.0,  "M5 M7", 743, "ctl - dat 606, lk_* ue_* 67, wb_* wa_* ib_* 70"),
    ("spine beside hbf_blk",                                      63.0,  "M5 M7", 906, "ctl - dat 606, mgt - boot 136, mgt - dat 126, few others"),
    ("spine beside hbf_boot",                                     63.0,  "M5 M7", 872, "ctl - dat 606, mgt - dat 126, er_* ed_* lp_* 34, blk - cmd 106"),
    ("hbf_rd_core | hbf_dat (y 140 .. 380)",                      240.0, "M4", 1426, "fw_*, wr_busy, rd_lat, rd_pend"),
    ("bottom zone at x = 432 (y 3 .. 127)",                       124.0, "M4 M6", 1850, "write data to core-die channel 0, np_*, commands, part of the read data of channel 1"),
    ("bottom zone, left half, up and down",                       320.0, "M5", 2560, "pins to core-die channel 0"),
    ("bottom zone, right half, up and down",                      320.0, "M5", 2560, "pins to core-die channel 1"),
]
# ways between registers: from, to, um (centre to centre of the windows, along the axes), registers on the way besides those at both pins
WAYS = [
    ("hbf_sbreg (top zone)", "hbf_mgt", 830, 1, "sb_*, ao_*, lk_*, single bits"),
    ("hbf_route", "hbf_mgt", 480, 0, "serial link of the registers (any number of registers may be added)"),
    ("hbf_wr_ctl", "hbf_dat", 960, 1, "cd_*, dc_* (hbf_wr_way)"),
    ("hbf_rd_core", "hbf_mgt", 150, 0, "cfg_*, pe_*"),
    ("hbf_rd_core", "hbf_blk", 350, 0, "lk_*, ue_*"),
    ("hbf_mgt", "hbf_boot", 640, 1, "settings, state, events"),
    ("hbf_mgt", "hbf_dat", 830, 1, "we_*, st_*, cfg_max_*"),
    ("hbf_blk", "hbf_dat", 400, 0, "mp_*, mr_phys, ev_*, er_*, ed_*"),
    ("hbf_boot", "hbf_dat", 50, 0, "narrow link, lp_*"),
    ("hbf_dat, bottom", "pins of channel 0", 540, 0, "ni_data, nc_*, nd_*: repeaters, no register possible"),
    ("pins of channel 1", "hbf_rd_core, bottom", 250, 0, "read data: repeaters"),
    ("hbf_rd_core, bottom", "hbf_dat, bottom", 330, 0, "commands of the reads, np_idle_o"),
]

def strip_count(names):                             # the ports of the strip itself: bits that are written out; a name without index is one wire here (the wide ones have indices)
    return sum(abs(int(m[2]) - int(m[1])) + 1 if (m := re.search(r"\[(\d+):(\d+)\]$", t)) else dict(r_lp_cfg=32, r_pl_cfg=32, aq_wdata=32, aq_rdata=32, aq_addr=12, tj=8, part_rst_n=3, rq_type=2, r_lp_state_req=4, r_pl_state_sts=4).get(t, 1) for t in names.split())

def check():
    bad = []
    names = list(B)
    for n in names:
        x, y, w, h = B[n][:4]
        if any(abs(v / S - round(v / S)) > 1e-6 for v in (x, y, w, h)): bad.append(f"{n} is not on the grid of {S} um")
        if abs(y / 1.728 - round(y / 1.728)) > 1e-6: bad.append(f"{n}: y is not on the grid of 1.728 um, where the tracks of M4 and M6, the rows and the fins repeat together")
        if x < 0 or y < 0 or x + w > W or y + h > H: bad.append(f"{n} stands over the edge")
        for m in names[names.index(n) + 1:]:
            X, Y, V, U = B[m][:4]
            if x < X + V and X < x + w and y < Y + U and Y < y + h: bad.append(f"{n} and {m} overlap")
    win = []
    for b, rows in P.items():
        w, h = (W, H) if b == "strip" else B[b][2:4]
        all_pins = [p for r in rows for p in (r[4].split() if b == "strip" else expand(b, r[4]))]
        if b != "strip":
            want = {p if w1 == 1 else f"{p}[{i}]" for p, w1 in PORTS[b].items() for i in range(w1)}
            if len(all_pins) != len(set(all_pins)) or set(all_pins) != want:
                bad.append(f"pins of {b}: twice {sorted(p for p in set(all_pins) if all_pins.count(p) > 1)[:5]}, missing {sorted(want - set(all_pins))[:9]}, unknown {sorted(set(all_pins) - want)[:5]}")
        for e, l, a, c, names in rows:
            n = strip_count(names) if b == "strip" else len(expand(b, names))
            if max(a, c) > (w if e in ("top", "bottom") else h): bad.append(f"window of {b} {e} longer than the edge")
            fill = n / (abs(c - a) * USE[l])
            win.append((b, e, l, a, c, n, fill, names))
            if fill > 0.6 and n > 4: bad.append(f"{b} {e} {l} {a}..{c}: {fill:.0%}")
    cut = []
    for name, um, layers, n, what in CUTS:
        fill = n / (um * sum(USE[l] for l in layers.split()))
        cut.append((name, um, layers, n, fill, what))
        if fill > 0.6: bad.append(f"cut {name}: {fill:.0%}")
    return bad, win, cut

def svg(win):
    k, ox, oy = 0.62, 230, 60                       # px per um, room for the labels
    X, Y = lambda x: ox + k * x, lambda y: oy + k * (H - y)
    col = {"host": "#d9e8fb", "link": "#d9e8fb", "read": "#d8f0df", "write": "#fde8cf"}
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="960" height="{oy * 2 + k * H:.0f}" font-family="Helvetica,Arial,sans-serif" font-size="13" fill="#222">',
         '<rect width="100%" height="100%" fill="white"/>',
         f'<text x="{ox}" y="24" font-size="17" font-weight="bold">Channel strip of the HBF base die, floor plan version 1</text>',
         f'<text x="{ox}" y="42" fill="#555">{W} x {H} um, to scale. UCIe side at the top, core dies at the bottom</text>',
         f'<rect x="{X(0):.1f}" y="{Y(H):.1f}" width="{k * W:.1f}" height="{k * H:.1f}" fill="#f6f6f6" stroke="#222" stroke-width="1.5"/>']
    for n, (x, y, w, h, what) in F.items():
        o.append(f'<rect x="{X(x):.1f}" y="{Y(y + h):.1f}" width="{k * w:.1f}" height="{k * h:.1f}" fill="#ececec" stroke="#aaa" stroke-dasharray="4 3"/>')
    for n, (x, y, w, h, lvl, who, what) in B.items():
        o.append(f'<rect x="{X(x):.1f}" y="{Y(y + h):.1f}" width="{k * w:.1f}" height="{k * h:.1f}" fill="{col[who]}" stroke="#444"/>')
    edge = {"M3": "#8a2be2", "M4": "#c0392b", "M5": "#1f5fbf", "M6": "#c0392b"}
    for b, e, l, a, c, n, fill, names in win:
        x, y, w, h = (0, 0, W, H) if b == "strip" else B[b][:4]
        a, c = min(a, c), max(a, c); t = 3 if l != "M3" else 6
        if e in ("top", "bottom"): o.append(f'<line x1="{X(x + a):.1f}" x2="{X(x + c):.1f}" y1="{Y(y + h if e == "top" else y) + (t if e == "top" else -t):.1f}" y2="{Y(y + h if e == "top" else y) + (t if e == "top" else -t):.1f}" stroke="{edge[l]}" stroke-width="3"/>')
        else: o.append(f'<line y1="{Y(y + c):.1f}" y2="{Y(y + a):.1f}" x1="{X(x if e == "left" else x + w) + (t if e == "left" else -t):.1f}" x2="{X(x if e == "left" else x + w) + (t if e == "left" else -t):.1f}" stroke="{edge[l]}" stroke-width="3"/>')
    def label(y, t1, t2, left, tip):
        x = X(0) - 14 if left else X(W) + 14
        a = "end" if left else "start"
        o.append(f'<line x1="{x + (4 if left else -4):.1f}" y1="{Y(y):.1f}" x2="{X(tip):.1f}" y2="{Y(y):.1f}" stroke="#888"/>')
        o.append(f'<text x="{x:.1f}" y="{Y(y) - 2:.1f}" text-anchor="{a}" font-weight="bold">{t1}</text><text x="{x:.1f}" y="{Y(y) + 13:.1f}" text-anchor="{a}" fill="#555" font-size="12">{t2}</text>')
    for n, (x, y, w, h, lvl, who, what) in B.items():
        label(y + h / 2, n, f"{w} x {h} um", x < 400, x + 12 if x < 400 else x + w - 12)
    label(F["top"][1] + 55, "flat cells", "hbf_sbreg, fdi, crossings", False, 560)
    label(1536, "spine, flat cells", "long ways, clock trunk", False, 612)
    label(60, "bottom zone", "wires and repeaters", True, 30)
    yy = oy + k * H + 22
    for i, (l, t) in enumerate((("M5", "pins on M5"), ("M3", "pins on M3"), ("M4", "pins on M4"))):
        o.append(f'<line x1="{ox + 130 * i}" x2="{ox + 26 + 130 * i}" y1="{yy}" y2="{yy}" stroke="{edge[l]}" stroke-width="4"/><text x="{ox + 32 + 130 * i}" y="{yy + 4}">{t}</text>')
    o.append("</svg>")
    return "\n".join(o)

if __name__ == "__main__":
    bad, win, cut = check()
    json.dump({"version": 1, "unit": "um, origin lower left corner of the strip, UCIe side at the top, core dies at the bottom", "strip": {"width": W, "height": H, "step": S},
        "power": {"pins": "M8, horizontal", "width": 0.48, "pitch": 4.32, "offset": 1.08, "order": "VDD, VSS in turns, every 2.16 um a strap", "state": "plan, fixed by the trial of the strip"},
        "blocks": {n: {"x": x, "y": y, "width": w, "height": h, "orient": "R0", "level": l, "who": who, "what": what,
                       "pins": [{"edge": e, "layer": m, "from": a, "to": c, "count": k, "fill": round(f, 2), "ports": t} for b, e, m, a, c, k, f, t in win if b == n]}
                   for n, (x, y, w, h, l, who, what) in B.items()},
        "flat": {n: {"x": x, "y": y, "width": w, "height": h, "what": t} for n, (x, y, w, h, t) in F.items()},
        "pins_of_the_strip": [{"edge": e, "layer": m, "from": a, "to": c, "count": k, "fill": round(f, 2), "ports": t} for b, e, m, a, c, k, f, t in win if b == "strip"],
        "cuts": [{"where": n, "um": u, "layers": l, "wires": k, "fill": round(f, 2), "what": t} for n, u, l, k, f, t in cut],
        "ways": [{"from": a, "to": b, "um": u, "registers_between": r, "what": t} for a, b, u, r, t in WAYS]}, open(f"{HERE}/channel.json", "w"), indent=1)
    for b, rows in P.items():
        with open(f"{HERE}/pins/{b}.txt", "w") as f:
            f.write(f"# windows of {b} in the floor plan of the strip, format of flow/pins_window.tcl; edge layer from to ports (um from the lower left corner)\n")
            for e, l, a, c, names in rows: f.write(f"{e:6s} {l} {a:9.3f} {c:9.3f}  {names}\n")
    flow = f"{HERE}/../flow"                        # the same for the layout of the strip
    with open(f"{flow}/pins/hbf_base_die_ch.txt", "w") as f:
        f.write("# made by lay/plan/channel.py; format of pins_window.tcl\n" + "".join(f"{e:6s} {l} {a:9.3f} {c:9.3f}  {names}\n" for e, l, a, c, names in P["strip"]))
    with open(f"{flow}/hbf_base_die_ch_place.txt", "w") as f:
        f.write("# made by lay/plan/channel.py: instance, x, y, orientation\n" + "".join(f"*{INST[n]} {v[0]} {v[1]} R0\n" for n, v in B.items()))
    open(f"{HERE}/channel.svg", "w").write(svg(win))
    subprocess.run(["google-chrome", "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--disable-background-networking", "--disable-component-update", f"--window-size=960,{120 + int(0.62 * H)}",
                    f"--screenshot={HERE}/channel.png", f"file://{HERE}/channel.svg"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("\n".join(bad) or "no overlap, everything on the grid, every window and every cut at most 60 % full")
    md = open(f"{HERE}/channel.md").read() if os.path.exists(f"{HERE}/channel.md") else ""
    tab = {"blocks": "| block | x | y | width x height | level | engineer | what |\n|---|---|---|---|---|---|---|\n" + "\n".join(f"| {n} | {v[0]} | {v[1]} | {v[2]} x {v[3]} | {v[4]} | {v[5]} | {v[6]} |" for n, v in B.items()),
           "cuts": "| cut | um | layers | wires | used |\n|---|---|---|---|---|\n" + "\n".join(f"| {c[0].replace('|', '/')} | {c[1]:.0f} | {c[2]} | {c[3]:,} | {c[4]:.0%} |" for c in cut),
           "ways": "| from | to | um | registers between the two at the pins | what |\n|---|---|---|---|---|\n" + "\n".join(f"| {a} | {b} | {u} | {r} | {t} |" for a, b, u, r, t in WAYS)}
    for k, t in tab.items():                        # each table stands between two marks
        a, b = f"<!-- {k} -->\n", f"\n<!-- /{k} -->"
        if a in md: md = md.split(a)[0] + a + t + b + md.split(b)[1]
    if md: open(f"{HERE}/channel.md", "w").write(md)
    area = sum(v[2] * v[3] for v in B.values())
    print(f"macros {area:,.0f} um2 of {W * H:,.0f} um2 ({area / W / H:.0%})")
    for c in cut: print(f"| {c[0]} | {c[1]:.0f} | {c[2]} | {c[3]:,} | {c[4]:.0%} |")
    for b, e, l, a, c, n, f, t in win:
        if f > 0.45: print(f"{b} {e} {l} {a:.1f}..{c:.1f}: {n} pins, {f:.0%}")
