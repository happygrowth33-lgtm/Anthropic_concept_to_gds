"""python pics_plans.py <dumps> <runs> <pictures>: one flash channel of the base die and one of the NPU with every block in its place, stage and violations beside it."""
import json, sys
from pathlib import Path
import raster as R
from raster import *
from layout_state import faults, mhz
OUT, RUNS, PICS = (Path(x) for x in sys.argv[1:4]); R.OUT, R.RUNS, R.PICS = OUT, RUNS, PICS; PICS.mkdir(parents=True, exist_ok=True)
L = json.loads((H / "stages.json").read_text()); S = {o["key"]: o for o in L}; book = R.Book(L, OUT)
NAMES = {"placed": "placed", "clock tree": "placed, clock tree", "global routing": "global routing done", "routing": "in detailed routing", "routed": "routed", "accepted": "accepted", "none": "trial", "floorplan": "floor plan", "drawn": "wires drawn"}


def words(o):
    f = faults(o); clean = f in ("none", "0 routing violations") or o["stage"] == "accepted"; f = {"none": "no violation at this stage", "no result after its clock tree stored": "timing not evaluated"}.get(f, f)
    return f, GOOD if clean else INK2 if f.startswith("timing not") else BAD, clean


def label(g, x, y, o, name=None, k=1.0, width=None):
    """Name, stage, facts and violations of a block, upper left corner at x, y. Returns the height."""
    f = lambda n, b=False: font(round(n * k), b); n = name or o["module"]; g.text((x, y), n, font=f(25, True), fill=INK); e = track(g, x, y + 37 * k, o["stage"], k); g.text((e + 8 * k, y + 30 * k), NAMES[o["stage"]], font=f(19), fill=GOOD if o["stage"] == "accepted" else INK2)
    t = " · ".join(q for q in (f"{o['cells']:,} cells" if o.get("cells") else "", f"{mhz(o)} MHz" if mhz(o) else "") if q); g.text((x, y + 57 * k), t, font=f(19), fill=INK2)
    v, col, clean = words(o); parts = [v]
    if width:                                               # break long lines at the semicolons
        parts, line = [], ""
        for q in v.split("; "):
            if line and g.textlength(line + "; " + q, font=f(19, True)) > width: parts.append(line + ";"); line = q
            else: line = line + "; " + q if line else q
        parts.append(line)
    for i, q in enumerate(parts): g.text((x, y + (82 + 25 * i) * k), q, font=f(19, True), fill=col)
    return (82 + 25 * len(parts)) * k


def legend(g, x, y, k=1.0):
    for col, t in ((KIND["l"], "logic"), (KIND["r"], "registers"), (KIND["b"], "repeaters"), (INK, "clock tree"), (MACRO, "memory, outline only")):
        g.rectangle([x, y + 4 * k, x + 16 * k, y + 20 * k], fill=col, outline=MEDGE if col == MACRO else None); g.text((x + 24 * k, y), t, font=font(round(19 * k)), fill=INK2); x += 24 * k + g.textlength(t, font=font(round(19 * k))) + 28 * k
    g.text((x, y), "lines in red, blue and orange: metal of routed blocks", font=font(round(19 * k)), fill=INK2)


def channel(when):
    d = book.dump("hbf_base_die_ch"); s = 1.0; im = cells(d, s, inner=book); side = 560; top = 190; W = 2 * side + im.width + 60; c = Image.new("RGB", (W, top + im.height + 90), SURF); g = ImageDraw.Draw(c); X = side + 30
    g.text((40, 30), "One flash channel of the HBF base die", font=font(38, True), fill=INK)
    o = S["hbf_base_die_ch"]; g.text((40, 86), f"644 × 2,488 µm, 7 nm. 16 of these strips stand side by side on the die. Every block in its place and in the state it has reached on {when}.", font=font(21), fill=INK2)
    v, col, _ = words(o); g.text((40, 120), f"The strip as a whole: {NAMES[o['stage']]}, ≈ {o['quick_mhz']:,.0f} MHz in this trial,", font=font(21), fill=INK2); g.text((40 + g.textlength(f"The strip as a whole: {NAMES[o['stage']]}, ≈ {o['quick_mhz']:,.0f} MHz in this trial, ", font=font(21)), 120), v, font=font(21, True), fill=col)
    c.paste(im, (X, top)); g.rectangle([X - 1, top - 1, X + im.width, top + im.height], outline=INK2)
    left, right = [], []
    for x0, y0, x1, y1, m, _, _ in d.macros: (left if (x0 + x1) / 2 < d.w * 0.55 else right).append((top + (d.h - (y0 + y1) / 2) * s, m, X + (x0 if (x0 + x1) / 2 < d.w * 0.55 else x1) * s))
    extra = [("hbf_ecc_dec", "hbf_ecc_dec ×4, inside"), ("hbf_rd_dir", "hbf_rd_dir ×4, inside"), ("hbf_rd_port", "hbf_rd_port ×4, inside")]
    rc = next(q for q in d.macros if q[4] == "hbf_rd_core"); inner = book.dump("hbf_rd_core_c3")
    for m, n in extra:
        ys = [q for q in inner.macros if q[4] == m]; y = sum((q[1] + q[3]) / 2 for q in ys) / len(ys); left.append((top + (d.h - rc[1] - y) * s, m, X + (rc[0] + min(q[0] for q in ys)) * s))
    title = dict(extra)
    for col, x in ((left, 40), (right, X + im.width + 50)):
        col.sort(); y = top - 6; hs = []; ys = []
        for yc, m, xe in col: ys.append(yc - 55)
        need = [118 + 25 * (words(S["hbf_rd_core_c3" if m == "hbf_rd_core" else m])[0].count(";") > 1) for _, m, _ in col]
        for i in range(len(ys)): ys[i] = max(ys[i], top - 6 if i == 0 else ys[i - 1] + need[i - 1] + 16)
        end = top + im.height
        for i in range(len(ys) - 1, -1, -1): ys[i] = min(ys[i], end - need[i]); end = ys[i] - 16
        for (yc, m, xe), y in zip(col, ys):
            o = S["hbf_rd_core_c3" if m == "hbf_rd_core" else m]; h = label(g, x, y, o, title.get(m, m), width=side - 60)
            xl = x + side - 60 if col is left else x - 12; ym = y + 41
            if col is left: g.line([max(x + 430, x), ym, xl, ym], fill=MUTED, width=2); g.line([xl, ym, xe, yc], fill=MUTED, width=2); g.ellipse([xe - 4, yc - 4, xe + 4, yc + 4], fill=INK)
            else: g.line([xl, ym, xl - 14, ym], fill=MUTED, width=2); g.line([xl - 14, ym, xe, yc], fill=MUTED, width=2); g.ellipse([xe - 4, yc - 4, xe + 4, yc + 4], fill=INK)
    legend(g, 40, top + im.height + 36); return c


def strip(when):
    a, b = book.dump("npu_strip"), book.dump("npu_flash_end"); s = 0.42; one = cells(a, s, inner=book); two = cells(b, s, inner=book); w = max(one.width, two.width)
    whole = Image.new("RGB", (w, one.height + two.height), SURF); whole.paste(two, (0, 0)); whole.paste(one, (0, two.height)); im = whole.transpose(Image.ROTATE_270)      # flash end at the right
    k = 1.35; side = 40; top = 520; c = Image.new("RGB", (im.width + 2 * side, top + im.height + 500), SURF); g = ImageDraw.Draw(c)
    g.text((side, 30), "One flash channel of the NPU", font=font(52, True), fill=INK); g.text((side, 104), f"650 µm × 7.9 mm, 7 nm; the link to the flash stack is at the right, HBM at the left. 32 of these strips on each of two compute dies. State of {when}.", font=font(28), fill=INK2)
    c.paste(im, (side, top)); g.rectangle([side - 1, top - 1, side + im.width, top + im.height], outline=INK2); e = S["npu_flash_end"]
    # x from the left = height in the strip; y from the top = x in the strip
    P = {}
    for x0, y0, x1, y1, m, _, i in a.macros: P.setdefault(m, []).append(((y0 + y1) / 2 * s, x0 * s, x1 * s))
    for x0, y0, x1, y1, m, _, i in b.macros: P.setdefault(m, []).append((one.height + (y0 + y1) / 2 * s, x0 * s, x1 * s))
    P["pe_row_fp4"] = [(P["mac_tile_fp4_core"][1][0] - 300, *P["mac_tile_fp4_core"][1][1:])]
    up = [("npu_hbm_end", 0, ""), ("npu_act_seg", 1, " ×8"), ("npu_spine", 0, ""), ("npu_edge_b", 0, ""), ("npu_edge_a", 0, ""), ("ucie_adapter_wrap", 0, "")]; down = [("mac_tile_fp4_core", 0, " ×2"), ("npu_mid_core", 0, ""), ("pe_row_fp4", 0, " ×256, inside the tiles"), ("npu_rd_lane", 0, " ×4"), ("npu_link_host", 0, "")]
    print({m: len(v) for m, v in P.items()})
    for row, y, edge in ((up, 190, top), (down, top + im.height + 80, top + im.height)):
        row = [((max if edge > top else min)(P[m], key=lambda q: (q[2], -q[0]) if edge > top else (q[1], q[0])), m, t) for m, i, t in row if m in P]; row.sort(); n = len(row); xs = [side + q[0][0] - 150 for q in row]; wide = min(655, im.width // n)
        for i in range(n): xs[i] = max(xs[i], side if i == 0 else xs[i - 1] + wide)
        end = side + im.width
        for i in range(n - 1, -1, -1): xs[i] = min(xs[i], end - wide + 30); end = xs[i] + 30
        for ((px, py, pw), m, t), x in zip(row, xs):
            o = S.get(m) or book.s[m]; h = label(g, x, y, o, m + t, k, width=wide - 60); xe, ye = side + px + (700 if m == "npu_spine" else 0) * (-1), top + (max(py + 14, 6) if edge == top else pw - 16)
            if edge == top: h = max(h, 145); g.line([x + 100, y + h + 14, x + 100, y + h + 40], fill=MUTED, width=3); g.line([x + 100, y + h + 40, xe, ye], fill=MUTED, width=3)
            else: g.line([x + 100, y - 14, x + 100, y - 36], fill=MUTED, width=3); g.line([x + 100, y - 36, xe, ye], fill=MUTED, width=3)
            g.ellipse([xe - 6, ye - 6, xe + 6, ye + 6], fill=INK, outline=SURF)
    v, col, _ = words(e); t = f"Flash end as a whole: {NAMES[e['stage']]}, {mhz(e)} MHz, "; g.text((side, top + im.height + 380), t, font=font(26), fill=INK2); g.text((side + g.textlength(t, font=font(26)), top + im.height + 380), v + " (all at pins of blocks inside it)", font=font(26, True), fill=col)
    legend(g, side, top + im.height + 435, 1.35); return c


when = (H / "blocks.py").read_text().split('TIME = "')[1].split('"')[0]
for name, f in (("01_channel", channel), ("02_npu_strip", strip)):
    c = f(when); c.quantize(256, dither=Image.Dither.NONE).save(PICS / f"{name}.png", optimize=True); print(name, c.size, (PICS / f"{name}.png").stat().st_size // 1000, "KB", flush=True)
