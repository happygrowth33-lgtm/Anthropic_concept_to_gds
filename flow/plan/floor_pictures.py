"""Pictures and page of the comparison between floor plan and layouts; called by tools/floorplan_check.py --write.
Every block at its true size and place: colour = stage that its layout has reached, mark = clock missed or other violations, hatched = planned, no layout yet.
Upright and with large letters, so that they can be read on a phone."""
import collections, subprocess, sys
from pathlib import Path
import floorplan_check as fc
INK, SOFT, LINE, FRAME, GOOD, WARN, BAD = "#191919", "#666666", "#c9c9c9", "#efefef", "#0aac23", "#fbb315", "#dc3c3d"
STAGE = {"clock tree": "#84b9f3", "global routing": "#519ced", "drawn": "#257de0", "routed": "#1b64be", "accepted": "#0f4a96"}      # one hue, light to dark
WORD = {"none": "trial only", "clock tree": "clock tree", "global routing": "global routing", "drawn": "wires drawn", "routed": "routed",
    "accepted": "accepted"}
WIDE = 720


class Page:
    def __init__(self): self.o, self.y = [], 0
    def rect(self, x, y, w, h, fill="none", stroke="none", sw=1.0,
        extra=""): self.o.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{max(w, .1):.2f}" height="{max(h, .1):.2f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" {extra}/>')
    def line(self, *p, c=SOFT, w=1.2): self.o.append(f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in zip(p[::2], p[1::2]))}" fill="none" stroke="{c}" stroke-width="{w}"/>')
    def text(self, x, y, s, size=20, weight=400, fill=INK, anchor="start",
        extra=""): self.o.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}" {extra}>{esc(s)}</text>')
    def para(self, x, y, s, width, size=20, weight=400, fill=INK, step=1.28):
        for l in wrap(s, width, size, weight): self.text(x, y, l, size, weight, fill); y += size * step
        return y
    def mark(self, x, y, kind, r=9):
        """Clock missed: red triangle; other violations: yellow diamond; accepted: green tick. Never colour alone."""
        if kind == "bad": self.o.append(f'<path d="M{x} {y - r * 1.1}L{x + r * 1.1} {y + r * .85}H{x - r * 1.1}Z" fill="{BAD}" stroke="#fff" stroke-width="{r / 5}" stroke-linejoin="round"/><path d="M{x} {y - r * .35}v{r * .55}M{x} {y + r * .5}v.1" stroke="#fff" stroke-width="{r / 4.5}" stroke-linecap="round"/>')
        elif kind == "warn": self.o.append(f'<path d="M{x} {y - r}L{x + r} {y}L{x} {y + r}L{x - r} {y}Z" fill="{WARN}" stroke="#fff" stroke-width="{r / 5}"/>')
        elif kind == "good": self.o.append(f'<circle cx="{x}" cy="{y}" r="{r * .95}" fill="{GOOD}" stroke="#fff" stroke-width="{r / 5}"/><path d="M{x - r * .4} {y}l{r * .3} {r * .35}l{r * .5} {-r * .65}" fill="none" stroke="#fff" stroke-width="{r / 4}" stroke-linecap="round" stroke-linejoin="round"/>')
    def tag(self, x, y, s, r=12): self.o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="#fff" stroke="{INK}" stroke-width="1.4"/>'); self.text(x,
        y + r * .42, s, r * 1.2, 700, anchor="middle")
    def save(self, path, h):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDE}" height="{h:.0f}" viewBox="0 0 {WIDE} {h:.0f}" font-family="Inter, Arial, sans-serif"><defs><pattern id="new" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
               f'<rect width="7" height="7" fill="#fff"/><path d="M0 0V7" stroke="#8c8c8c" stroke-width="2.4"/></pattern></defs><rect width="{WIDE}" height="{h:.0f}" fill="#fff"/>{"".join(self.o)}</svg>\n')
        Path(path).write_text(svg)
        subprocess.run(["google-chrome", "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--disable-background-networking",
            "--disable-component-update", "--disable-extensions", "--no-first-run", "--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND",
            "--force-device-scale-factor=2", f"--window-size={WIDE},{h:.0f}",
                        f"--screenshot={Path(path).with_suffix('.png')}", f"file://{Path(path).resolve()}"], stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, timeout=100)


esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
long = lambda s, size, weight: sum(.29 if c in "il.,:;'|()[] " else .84 if c in "mwMW%" else .66 if c.isupper() else .6 if c.isdigit() else .545
    for c in s) * size * (1.05 if weight > 500 else 1)      # width of a line of Inter, near enough


def wrap(s, width, size=20, weight=400):
    out = [""]
    for w in s.split():
        if out[-1] and long(out[-1] + " " + w, size, weight) > width: out.append(w)
        else: out[-1] = (out[-1] + " " + w).strip()
    return out


def kind(b):
    q = b.get("inside") or dict(misses_clock=[], violations=[])               # a joined level is not better than what stands in it
    return "bad" if b["misses_clock"] or q["misses_clock"] else "warn" if b["violations"] or q["violations"] else "good" if b["stage"] == "accepted" else None
def inner(b):
    q = b["inside"]; n = lambda v, one, more: f"{len(v)} {one if len(v) == 1 else more}" if v else ""
    x = [y for y in (n(q["misses_clock"], "misses the clock", "miss the clock"), n(q["violations"], "has other violations", "have other violations")) if y]
    return f"Of its {q['kinds']} kinds of blocks {q['accepted'] or 'none'} {'is' if q['accepted'] == 1 else 'are'} accepted" + (", " + ", ".join(x) if x
        else "") + "."
def words(b):
    x = [*b["misses_clock"], *b["violations"]]
    if x: return ", ".join(x)
    return "to be repeated" if b["stage"] == "none" else "times not evaluated yet" if b["stage"] == "drawn" else "no violation"
DRAWN = set()                                   # every layout has to be in one of the pictures
def paint(p, x, y, w, h, b, sw=1.0): DRAWN.add(b["key"]); p.rect(x, y, w, h, STAGE.get(b["stage"], "url(#new)"), "#fff" if b["stage"] in STAGE else "#8c8c8c",
    sw)


def head(p, title, sub):
    y = p.para(24, 40, title, WIDE - 48, 27, 800); return p.para(24, y + 2, sub, WIDE - 48, 19, fill=SOFT) + 6


def legend(p, y, frame=False):
    x = 24; p.text(x, y, "Stage of the layout:", 18, 600); x = 214
    for s, c in STAGE.items():
        w = long(WORD[s], 18, 400) + 36
        if x + w > WIDE - 16: x, y = 24, y + 28
        p.rect(x, y - 14, 18, 18, c); p.text(x + 24, y, WORD[s], 18); x += w + 10
    y += 30; x = 24
    for k, s in (("new", "planned, no layout"), *((("frame", "outline of a foreign part"),) if frame else ()), ("bad", "clock missed"),
        ("warn", "other violations"), ("good", "accepted")):
        w = long(s, 18, 400) + 36
        if x + w > WIDE - 16: x, y = 24, y + 28
        if k == "new": p.rect(x, y - 14, 18, 18, "url(#new)", "#8c8c8c")
        elif k == "frame": p.rect(x, y - 14, 18, 18, FRAME, "#a8a8a8")
        else: p.mark(x + 9, y - 6, k)
        p.text(x + 24, y, s, 18); x += w + 14
    return y + 26


def beside(p, items, x, y0, y1, anchor_x):
    """List beside a strip: every text as near as possible to its block, none over another. items: (height of the block in the picture, block, heading, text)"""
    items = sorted(items, key=lambda i: i[0]); size = []
    for _, _, h, t in items: size.append(24 * len(wrap(h, WIDE - x - 44, 20, 700)) + 23 * len(wrap(t, WIDE - x - 20, 18)) + 12)
    at = []; y = y0
    for (a, *_), s in zip(items, size): at.append(max(y, a - 14)); y = at[-1] + s
    low = y1                                                                # too long below: push upwards from the end
    for i in range(len(at) - 1, -1, -1): at[i] = min(at[i], low - size[i]); low = at[i]
    for (a, b, h, t), y in zip(items, at):
        p.line(anchor_x, a, x - 26, y + 14, x - 6, y + 14, c="#8c8c8c"); k = kind(b) if b else None
        if b: p.rect(x, y + 5, 18, 18, STAGE.get(b["stage"], "url(#new)"), "none" if b["stage"] in STAGE else "#8c8c8c")
        else: p.rect(x, y + 5, 18, 18, "url(#new)", "#8c8c8c")
        if k: p.mark(WIDE - 24, y + 14, k)
        yy = p.para(x + 25, y + 21, h, WIDE - x - 69, 20, 700, step=1.2); p.para(x, yy, t, WIDE - x - 20, 18, fill="#3c3c3c")
    return max(a + s for a, s in zip(at, size))


def size_um(b): return f"{b['layout'][0]:,.1f} × {b['layout'][1]:,.1f} µm"


def strip(path, f, title, sub, size, blocks, by, names, k, x0=36, extra=(), joined=()):
    """A channel strip, upright, with the list at its right side."""
    p = Page(); y0 = head(p, title, sub); y0 = legend(p, y0 + 8) + 14; W, H = size; Y = lambda y, h=0: y0 + (H - y - h) * k; X = lambda x: x0 + x * k
    items = []
    p.rect(x0, y0, W * k, H * k, "#f1f1f1")
    seen = {}; marks = []
    def draw(b, sw, first=True):
        paint(p, X(b["x"]), Y(b["y"], b["h"]), b["w"] * k, b["h"] * k, by[b["key"]], sw); seen.setdefault(b["key"], []).append(b); m = kind(by[b["key"]])
        there = set()
        u, v, big = {"npu_mid_core": (.62, .25, 7)}.get(b["key"],
            (.5, .5, 9 if sw == 1 else 7))      # where in the block the mark stands: beside what stands inside it
        if m and first and min(b["w"], b["h"]) * k > 8: marks.append((X(b["x"] + b["w"] * u), Y(b["y"] + b["h"] * v), m, min(big, b["w"] * k / 2.6,
            b["h"] * k / 2.3)))
        for i in fc.within(f, b): draw(i, sw * .6,
            first and i["key"] not in there); there.add(i["key"])      # of many equal ones inside a block only the first has a mark
    for b in blocks: draw(b, 1)
    for m in marks: p.mark(*m)
    for key, name, at, (x, y, w, h) in joined:
        p.rect(X(x), Y(y, h), w * k, h * k, "none", INK, 1.4); DRAWN.add(key); b = by[key]
        items.append((Y(H * (1 - at)), b, name, f"{key}, {size_um(b)}. {WORD[b['stage']].capitalize()}: {words(b)}."))
    for key, bs in seen.items():
        b = by[key]; name, at = names[key]
        q = min(bs, key=lambda q: abs(1 - (q["y"] + q["h"] / 2) / H - at)) if at is not None else max(bs, key=lambda q: q["y"])
        n = f" ×{len(bs)}" if len(bs) > 1 else ""
        items.append((Y(H * (1 - at)) if q["h"] > .8 * H and at else Y(q["y"] + q["h"] / 2), b, name + n,
            f"{key.replace('_c3', '')}, {size_um(b)}. {WORD[b['stage']].capitalize()}: {words(b)}."))
    for (x, y, w, h), name, text in extra: p.rect(X(x), Y(y, h), w * k, h * k, "url(#new)", "#8c8c8c"); items.append((Y(y + h / 2), None, name, text))
    end = beside(p, items, x0 + W * k + 48, y0, y0 + H * k + 60, x0 + W * k + 2); p.save(path, max(end, y0 + H * k) + 24)


def numbered(p, items, y, first=1):
    """The list below a picture: number, stage, name, text; items: (block, or None, or the mark of something planned, heading, text)"""
    for n, (b, h, t) in enumerate(items, first):
        k, b = (b, None) if isinstance(b, str) else (kind(b) if b else None, b)
        p.tag(38, y + 14, n, 13)
        p.rect(62, y + 5, 18, 18, STAGE.get(b["stage"], "url(#new)") if b else "url(#new)", "none" if b and b["stage"] in STAGE else "#8c8c8c")
        if k: p.mark(WIDE - 30, y + 14, k, 10)
        yy = p.para(90, y + 21, h, WIDE - 146, 21, 700, step=1.2); y = p.para(90, yy, t, WIDE - 116, 19, fill="#3c3c3c") - 8
    return y + 12


def about(b, die, more=""):
    """Size, how often, stage and violations of a block for a list"""
    return f"{b['key'].replace('_c3', '')}, {size_um(b)}, {b['count'].get(die, 0):,} on the die. {WORD[b['stage']].capitalize()}: {words(b)}.{' ' + more if more else ''}"


def room(n, mm=True):
    """The same for a block that has no layout yet"""
    if n["needs_mm2"] is None: return f"{n['part'].capitalize()}. No size yet, {n['place_mm2']:.2f} mm² kept free."
    return f"{n['part'][0].upper() + n['part'][1:]}. Needs {n['needs_mm2']:.3f} mm², the place has {n['place_mm2']:.3f}." + (" Too small."
        if n["needs_mm2"] > n["place_mm2"] else "")


tight = lambda n: "bad" if n["needs_mm2"] and n["needs_mm2"] > n["place_mm2"] else None


def links(r):
    """Text on the links of the mesh, which have to go over the attention tiles"""
    m = r["mesh"]; g = list(m["gaps"].values())
    return (f"{m['wires']:,} wires on every side of a tile, over it on " + " and ".join(f"metal {l[1:]} ({v['tracks_used_percent']:.0f} % of its tracks)"
        for l, v in m["over"].items())
                                                       + f": the layout closes metal 1 to {m['closed_up_to'][1:]}, and between two rows are only {g[0]['gap_mm'] * 1000:.0f} µm. Open: the kit's rule check wants {m['rule']['apart']:g} µm between long wires on these two, and the seams for their repeaters are missing in the tile.")


def compute_die(path, f, r, levels, by):
    P = f.places["compute"]; W, D = P["size"]; k = (WIDE - 40) / W; p = Page(); new = {n["id"]: n for n in r["new"]}; free = r["free"]
    y0 = head(p, "Compute die, 33 × 26 mm, with the outlines that the layouts really have",
        f"The edge at the flash stacks is at the top. {free['compute']['free_percent']:.0f} % of the die is free, {free['compute_with_new']['free_percent']:.0f} % with the planned blocks.")
    y0 = legend(p, y0 + 8, True) + 10; X = lambda x: 20 + x * k; Y = lambda d: y0 + d * k; p.rect(20, y0, W * k, D * k, "#fafafa", INK, 1.4); at = {}
    for b in P["new"]:
        for x, d, w, h in fc.copies(b, W): p.rect(X(x), Y(d), w * k, h * k, "url(#new)", "#8c8c8c", .6); at.setdefault(b["id"], []).append((X(x) + w * k / 2,
            Y(d) + h * k / 2))
    for b in P["blocks"]:
        for x, d, w, h in fc.copies(b, W):
            key = b.get("layout"); lv = {"npu_channel": levels["npu"], "attn_tile": levels["tile"]}.get(key)
            if not key: p.rect(X(x), Y(d), w * k, h * k, FRAME, "#a8a8a8", .8)
            elif lv:
                w, h = [v / 1000 for v in lv[0]]; left = x + w / 2 < W / 2; p.rect(X(x), Y(d), w * k, h * k, "#dcdcdc")
                for i in lv[1]: ix = i["x"] / 1000 if left else w - (i["x"] + i["w"]) / 1000; paint(p, X(x + ix), Y(d + h - (i["y"] + i["h"]) / 1000),
                    i["w"] / 1000 * k, i["h"] / 1000 * k, by[i["key"]], .25)
                p.rect(X(x), Y(d), w * k, h * k, "none", INK, .7); DRAWN.add(key)
            else: paint(p, X(x), Y(d), w * k, h * k, by[key], .5)
            at.setdefault(b["name"], []).append((X(x) + w * k / 2, Y(d) + h * k / 2))
    p.rect(20, y0, W * k, D * k, "none", INK, 1.4)
    for s, x, d in (("HBM4 PHY", 1.25, 7.5), ("HBM4 PHY", 1.25, 18.5), ("HBM4 PHY", W - 1.25, 7.5), ("HBM4 PHY", W - 1.25, 18.5)): p.text(X(x) + 6, Y(d), s, 17,
        600, SOFT, "middle", f'transform="rotate(-90 {X(x) + 6:.1f} {Y(d):.1f})"')
    for x in (6.3, 8.89, 11.51, 14.1): p.text(X(x), Y(.75), "UCIe", 12, 600, SOFT, "middle"); p.text(X(W - x), Y(.75), "UCIe", 12, 600, SOFT, "middle")
    p.text(X(W / 2), Y(11.1), "wires between strips, HBM and attention tiles", 17, 400, SOFT, "middle")
    up = next(b["d"] for b in P["blocks"] if b.get("layout") == "attn_tile") - r["mesh"]["beside"]["higher_mm"]                     # the other way for the mesh
    p.o.append(f'<path d="M{X(2.6):.1f} {Y(up):.1f}H{X(W - 2.6):.1f}" stroke="{INK}" stroke-width="1.4" stroke-dasharray="9 7" fill="none"/>')
    die = "compute"
    order = [("channel strip", 4, by["npu_channel"], "Channel strip ×32", about(by["npu_channel"], die,
        inner(by["npu_channel"]) + " See the picture of the strip.")),
             ("attention tile", 0, by["attn_tile"], "Attention tile ×64", about(by["attn_tile"], die,
             inner(by["attn_tile"]) + " See the picture of the tile.")),
             ("HBM4 controller, near stack", 9, by["hbm_ctrl_ram"], "HBM4 controller ×32", about(by["hbm_ctrl_ram"], die)), ("dispatcher", 0, by["npu_disp"],
             "Dispatcher of the strips ×2", about(by["npu_disp"], die, "The drawn plan has no place for it: now beside the outer strip."))]
    for n in r["new"]:
        if n["die"] == die: order.append((n["id"], 0, tight(n), f"{n['name']}" + (f" ×{n['count']}" if n["count"] > 1 else ""), room(n)))
    at["links"] = [(at["attention tile"][2 * 27][0], at["attention tile"][2 * 27][1])]
    order.append(("links", 0, "bad", "Links of the mesh between the tiles", links(r)))
    p.text(X(2.8), Y(up) - 7, f"the tiles begin here if the links of the mesh ({len(order)}) go between them", 17, 400, SOFT)
    move = {"dma": (0, 13), "bridge": (0, -14), "dispatcher": (-10, 0), "controller": (0, -11), "near_end": (0, 26), "HBM4 controller, near stack": (0, 0),
        "host": (0, 4)}
    for n, (name, i, b, h, t) in enumerate(order, 1):
        x, y = at[name][i]; dx, dy = move.get(name, (0, 0)); p.tag(x + dx, y + dy, n, 11)
    end = numbered(p, [o[2:] for o in order], y0 + D * k + 22)
    end = apart(p, die, by, end + 6, .3, len(order) + 1, f"{300 / k:.0f} times the scale of the die above."); p.save(path, end + 16)


def base_die(path, f, r, levels, by):
    W, H = f.places["base"]["size"]; k = (WIDE - 130) / W; p = Page(); free = r["free"]; x0 = 65
    y0 = head(p, "Base die of the flash stack, 10,975 × 16,000 µm",
        f"The edge at the compute die is at the top. {free['base']['free_percent']:.0f} % of the die is free, most of it is the lower half, which has only supply connections.")
    y0 = legend(p, y0 + 8, True) + 10; X = lambda x: x0 + (x + W / 2) * k; Y = lambda y: y0 + (H / 2 - y) * k
    p.rect(x0, y0, W * k, H * k, "#fafafa", INK, 1.4); at = {}
    lv = levels["base"]
    for (kind_, cell, name, x, y, w, h, mirror), b in zip(f.die["places"], fc.die_base(f)):
        key = b[1]; w, h = b[4], b[5]
        if key == "hbf_base_die_ch":
            p.rect(X(x), Y(y + h), w * k, h * k, "#dcdcdc")
            for i in lv[1]: ix = w - i["x"] - i["w"] if mirror else i["x"]; paint(p, X(x + ix), Y(y + i["y"] + i["h"]), i["w"] * k, i["h"] * k, by[i["key"]],
                .4)
            p.rect(X(x), Y(y + h), w * k, h * k, "none", INK, .7); DRAWN.add(key)
        elif key: paint(p, X(x), Y(y + h), w * k, h * k, by[key], .5)
        else: p.rect(X(x), Y(y + h), w * k, h * k, FRAME, "#a8a8a8", .6)
        at.setdefault(cell, []).append((X(x + w / 2), Y(y + h / 2)))
    for b in f.places["base"]["new"]: p.rect(X(b["x"]), Y(b["y"] + b["h"]), b["w"] * k, b["h"] * k, "url(#new)", "#8c8c8c",
        .8); at[b["id"]] = [(X(b["x"] + b["w"] / 2), Y(b["y"] + b["h"] / 2))]
    p.text(X(0), Y(6950) + 6, "pins", 15, 600, SOFT, "middle")
    for x in (-3903, -1311, 1311, 3903): p.text(X(x), Y(6621) + 6, "UCIe ×4", 16, 600, SOFT, "middle")
    p.text(X(0), Y(358) + 6, "vertical connections to the core dies", 19, 600, SOFT, "middle")
    p.text(X(0), Y(-3600), "free (supply connections)", 20, 400, SOFT, "middle")
    one = lambda b, name, more="": (b, name, about(b, "base", more))
    order = [("hbf_base_die_ch", 2, *one(by["hbf_base_die_ch"], "Flash channel, joined ×16", inner(by["hbf_base_die_ch"])
        + " See the picture of the channel.")), ("hbf_die_band_0", 0, *one(by["hbf_die_band0"], "Band between links and channels, even ×4")),
             ("hbf_die_band_1", 1, *one(by["hbf_die_band1"], "The same, odd ×4")), ("hbf_die_aon", 0, *one(by["hbf_die_aon"], "Always-on part")),
             ("hbf_die_pins", 34, *one(by["hbf_die_pins"], "Registers at the core dies' pins ×128"))]
    for n in r["new"]:
        if n["die"] == "base": order.append((n["id"], 0, tight(n), n["name"], room(n)))
    p.line(X(0), Y(5950), X(0), Y(5150), c=INK, w=1.2); move = {"hbf_die_aon": (0, 52), "mcu": (24, -14)}
    for n, (name, i, b, h, t) in enumerate(order, 1): x, y = at[name][i]; dx, dy = move.get(name, (0, 0)); p.tag(x + dx, y + dy, n, 11)
    end = numbered(p, [o[2:] for o in order], y0 + H * k + 22); p.save(path, end + 16)


def apart(p, die, by, y, k, first, note):
    """Layouts that stand nowhere as a block of their own: in a row, true size to each other, numbers and list go on"""
    here = [(b, why) for b in by.values() for why in [b["stands"]] if why and not b["count"] and b["group"].startswith("Base") == (die == "base")]
    high = max(b["layout"][1] for b, _ in here) * k; x = 38
    p.text(24, y + 22, "Layouts that stand nowhere as a block of their own", 21, 700); p.text(24, y + 47, note, 18, fill=SOFT); y += 64
    for n, (b, _) in enumerate(here, first): paint(p, x, y + high - b["layout"][1] * k, b["layout"][0] * k, b["layout"][1] * k,
        b); p.tag(x + b["layout"][0] * k + 15, y + high - 11, n, 11); x += b["layout"][0] * k + 44
    return numbered(p, [(b, b["module"], f"{size_um(b)}. {WORD[b['stage']].capitalize()}: {words(b)}. {why[0].upper() + why[1:]}.") for b, why in here],
        y + high + 10, first)


def level_below(path, f, die, title, sub, size, blocks, by, names, k, extra=(), tail=(), rest=False):
    """A level drawn large, numbers in the blocks, the list below"""
    p = Page(); W, H = size; y0 = head(p, title, sub); y0 = legend(p, y0 + 8) + 12; x0 = (WIDE - W * k) / 2; Y = lambda y, h=0: y0 + (H - y - h) * k
    X = lambda x: x0 + x * k
    p.rect(x0, y0, W * k, H * k, "#f1f1f1", INK, 1.2); seen = {}; order = []; tags = []
    def draw(b, sw):
        paint(p, X(b["x"]), Y(b["y"], b["h"]), b["w"] * k, b["h"] * k, by[b["key"]], sw); seen.setdefault(b["key"], []).append(b)
        for i in fc.within(f, b): draw(i, sw * .6)
    for b in blocks: draw(b, .8)
    for key in names:
        q = seen[key][names[key][1] if len(names[key]) > 1 else 0]; b = by[key]; n = f" ×{len(seen[key])}" if len(seen[key]) > 1 else ""
        order.append((b, names[key][0] + n, about(b, die))); tags.append((X(q["x"] + q["w"] / 2), Y(q["y"] + q["h"] / 2)))
    for (x, y, w, h), mark, name, text in extra: p.rect(X(x), Y(y, h), w * k, h * k, "url(#new)", "#8c8c8c", .8); order.append((mark, name,
        text)); tags.append((X(x + w / 2), Y(y + h / 2)))
    for n, (x, y) in enumerate(tags, 1): p.tag(x, y, n, 13)
    order += list(tail); end = numbered(p, order, y0 + H * k + 22)
    if rest: end = apart(p, die, by, end + 6, k, len(order) + 1, "On the scale of the picture above.")
    p.save(path, end + 16)


def write(f, r, levels):
    by = {b["key"]: b for b in r["blocks"]}; img = f.root / "docs/img"; new = {n["id"]: n for n in r["new"]}; free = r["free"]
    size, blocks, whole = levels["npu"]; dma = f.places["compute"]["new"][0]; dh = dma["h"] * 1000
    strip(img / "floorplan_npu_strip.svg", f, "Channel strip of the compute die: one flash channel's share of the engine",
        f"{size[0]:.0f} µm wide, {size[1]:,.0f} µm high, 32 on the die. The link to the flash is at the top, HBM at the bottom.",
          (size[0], size[1] + dh), [dict(b, y=b["y"] + dh) for b in blocks], by,
          {"ucie_adapter_wrap": ("Link adapter", 0), "npu_link_host": ("Link end: reads, writes, answers", 0), "npu_rd_lane": ("Flash reader", .09),
          "npu_act_seg": ("Activations", .235), "mac_tile_fp4_core": ("FP4 multipliers", .33), "npu_edge_a": ("Edge A: weights to the tiles", .55),
           "npu_mid_core": ("Middle: staging, SwiGLU, sums", .57), "npu_edge_b": ("Edge B: sums, activations", .59), "npu_spine": ("Clock spine", .86),
           "npu_hbm_end": ("End at the HBM", 1),
           "pe_group_fp4": ("FP4 group of 32 rows", .4), "pe_row_fp4": ("FP4 row", .46), "weight_stage_ctl": ("Control of the weights in HBM", .57),
           "swiglu_lane": ("SwiGLU lane", .57), "eng_reduce": ("Sum over the experts", .59)}, .235,
          extra=[((0, 0, size[0], dh), dma["name"] + ", planned", room(new["dma"]))],
          joined=[("npu_flash_end", "Flash end, joined", .13, tuple(v + (dh if i == 1 else 0) for i, v in enumerate(whole["npu_flash_end"]))),
          ("npu_strip", "Engine part, joined", .7, tuple(v + (dh if i == 1 else 0) for i, v in enumerate(whole["npu_strip"])))])
    size, blocks = levels["base"]; left = free["base_strip"]
    level_below(img / "floorplan_base_channel.svg", f, "base", "One flash channel of the base die",
        f"{size[0]:.0f} × {size[1]:,.0f} µm, 16 on the die. The link is at the top, the core dies at the bottom. {left['free_mm2']:.3f} mm² ({left['free_percent']:.0f} %) between the blocks is free.",
                size, blocks, by, {"ucie_adapter_wrap": ("Link adapter",), "hbf_link_dev": ("Link end",), "hbf_route": ("Address check and routing",),
                "hbf_rd_core_c3": ("Read path, 4 lanes with error correction",), "hbf_wr_ctl": ("Write path, control",), "hbf_dat": ("Write path, data",),
                                   "hbf_mgt": ("Registers, log, heat, resets",), "hbf_blk": ("Block management",), "hbf_boot": ("Start, stop, saved tables",),
                                   "hbf_ecc_dec": ("Decoder of the error correction", 1), "hbf_rd_dir": ("Directory of a quarter of the planes", 1),
                                   "hbf_rd_port": ("Read port of the link", 2), "hbf_wr_dir": ("Pages that wait for their program",)}, .46, rest=True,
                tail=[(by["hbf_base_die_ch"], "The whole channel, joined", about(by["hbf_base_die_ch"], "base", inner(by["hbf_base_die_ch"])))])
    size, blocks = levels["tile"]; a = next(b for b in f.places["compute"]["blocks"] if b.get("layout") == "attn_tile")
    q = next(b for b in f.places["compute"]["new"] if b["id"] == "tile_net")["rects"]
    ex = [((r_["x"] - a["x"]) * 1000, size[1] - (r_["d"] - a["d"] + r_["h"]) * 1000, r_["w"] * 1000, r_["h"] * 1000) for r_ in q]
    level_below(img / "floorplan_attention_tile.svg", f, "compute", f"Attention tile of the compute die in its place of {a['dx']} × {a['dd']} mm",
        f"The layout is {size[0]:,.0f} × {size[1]:,.0f} µm, 64 on the die. Hatched: room for the router of the mesh and the other new circuits.",
                (a["dx"] * 1000, size[1]), blocks, by, {"attn_group": ("Group of 8 rows", 5), "attn_head": ("Head: sequencer, key/value buffer",),
                "attn_spine": ("Spine of a pair of groups", 3), "attn_turn": ("Turn", 3), "attn_trunk": ("Trunk",), "fp8_row_core": ("FP8 row", 18)}, .312,
                extra=[(ex[0], tight(new["tile_net"]), "Mesh router, engine port, general mode, scan, lists", room(new["tile_net"])),
                (ex[1], None, "The same, second part", "Below the head, between the groups and the right edge of the layout.")],
                tail=[(by["attn_tile"], "The whole tile, joined", about(by["attn_tile"], "compute", inner(by["attn_tile"]))),
                ("bad", "Links of the mesh to the four neighbours", links(r))])
    compute_die(img / "floorplan_npu_die.svg", f, r, levels, by); base_die(img / "floorplan_base_die.svg", f, r, levels, by)
    (f.root / "docs/floorplan_status.md").write_text(page(f, r, by, levels)); gone = sorted(set(by) - DRAWN)
    if gone: sys.exit(f"in none of the pictures: {', '.join(gone)}")


def where(f, levels, die):
    """Place of the first of its kind: on a die in mm from its left and its upper edge, in a part of it in um from the lower left corner of that part"""
    out = {}; um = lambda x, y: f"{x:,.1f} / {y:,.1f} µm"
    if die == "compute":
        for b in f.places["compute"]["blocks"]:
            if b.get("layout"): out.setdefault(b["layout"], f"die, {b['x']:.2f} / {b['d']:.2f} mm")
        parts = [("strip", levels["npu"][1]), ("attention tile", levels["tile"][1])]
        for k, v in levels["npu"][2].items(): out.setdefault(k, f"strip, {um(*v[:2])}")
    else:
        W, H = f.places["base"]["size"]; parts = [("channel", levels["base"][1])]
        for _, k, x, y, w, h in fc.die_base(f):
            if k: out.setdefault(k, f"die, {(x + W / 2) / 1000:.2f} / {(H / 2 - y - h) / 1000:.2f} mm")
    for part, blocks in parts:
        for b in sorted(blocks, key=lambda b: (b["y"], b["x"])): out.setdefault(b["key"], f"{part}, {um(b['x'], b['y'])}")
    for _, blocks in parts:                                                  # blocks inside these blocks
        for b in blocks:
            for i in fc.within(f, dict(b, x=0, y=0, turned=False)):
                out.setdefault(i["key"], f"`{f.stages[b['key']]['module']}`, {um(i['x'], i['y'])}")
                for j in fc.within(f, dict(i, x=0, y=0, turned=False)): out.setdefault(j["key"], f"`{f.stages[i['key']]['module']}`, {um(j['x'], j['y'])}")
    return out


def side(f, r, levels, die):
    """Plan and layout side by side: block, place and size in the plan, what the layout is, does it fit"""
    at = where(f, levels, die); size = lambda w, h: f"{w:,.1f} × {h:,.1f}"; o = []; W, H = f.places["base"]["size"]
    for b in r["blocks"]:
        if not b["count"].get(die): continue
        p = b["plan"]; w, h = (p["w"], p["h"]) if p else b["used_size"] or b["flow_file"] or b["layout"]; bad = [*b["misses_clock"], *b["violations"]]
        same = max(abs(w - b["layout"][0]), abs(h - b["layout"][1])) <= fc.LIMIT["outline"][0]
        stage = "**accepted**" if b["stage"] == "accepted" else WORD[b["stage"]]
        what = "; ".join(bad) or ("times not evaluated" if b["stage"] in ("drawn", "none") else "no violation"); v, why = b["fits"]
        o.append(f"| `{b['key'].replace('_c3', '')}` ×{b['count'][die]:,} | {at[b['key']]}; {size(w, h)} | {stage}; {'same size' if same else size(*b['layout'])}; {what} | {'yes' if v == 'yes' else f'**{v}**: {why}'} |")
    places = {b["id"]: next(fc.copies(b, f.places[die]["size"][0])) for b in f.places[die]["new"]}
    for n in r["new"]:
        if n["die"] != die: continue
        x, y, w, h = places[n["id"]]; mm = 1 if die == "compute" else 1e-3
        if die == "base": x, y = x + W / 2, H / 2 - y - h
        need = f"needs {n['needs_mm2']:.3f} mm²" if n["needs_mm2"] else "no size yet"
        fit = "**open**: no size yet" if not n["needs_mm2"] else "**no**: too large" if tight(n) else "yes, by its area"
        o.append(f"| {n['name']} ×{n['count']} | die, {x * mm:.2f} / {y * mm:.2f} mm; {n['place_mm2']:.3f} mm² | no layout; {need} | {fit} |")
    return "| Block | Plan: place, size in µm | Layout: stage, size, violations | Fits |\n|---|---|---|---|\n" + "\n".join(o) + "\n"


def page(f, r, by, levels):
    """docs/floorplan_status.md: the answer in ten lines, pictures, tables"""
    B, D, free = r["blocks"], r["differences"], r["free"]; tick = lambda k: f"`{k.replace('_c3', '')}`"
    names = lambda ks: ", ".join(tick(k) for k in ks) or "none"; new = {n["id"]: n for n in r["new"]}
    stage = [(WORD[s], sum(b["stage"] == s for b in B)) for s in ("accepted", "routed", "drawn", "global routing", "clock tree", "none")]
    done = [b for b in B if b["stage"] == "accepted"]; base = {b["key"] for b in B if b["count"].get("base")}
    fit = collections.Counter(b["fits"][0] for b in B)
    just = [n for n in r["new"] if n["needs_mm2"] and .9 * n["place_mm2"] < n["needs_mm2"] <= n["place_mm2"]]; drawn = [x for x in D if x["kind"] == "outline"]
    wrong = [x for x in D if x["block"] in base and x["kind"] in ("outline", "overlap", "place", "pin") and not x["id"].startswith("place hbf_wr_ctl")]
    outgrown = [x for x in drawn if "no longer fits" in x["what"]]
    miss = [b["key"] for b in B if b["misses_clock"] and b["stage"] != "none"]
    repaired = "pw_grid" in (f.root / "flow/pins_window.tcl").read_text()      # the joints of the strip: every place of the power grid counts
    short = {b["key"]: float(v.split("(")[1].split()[0]) for b in B for v in b["violations"] if v.startswith("short of room")}
    j = r["joints"]["joints"]; small = [n["name"] for n in r["new"] if tight(n)]; g = list(r["mesh"]["gaps"].values()); bs = r["mesh"]["beside"]
    known = [x for x in D if x["known"]]; pins = sum(sum(q["sides"].values()) for q in r["pins"].values())
    ch, at, lk = by["npu_channel"], by["attn_tile"], by["npu_link_host"]
    newer = lambda k: [x["id"].split()[2] for x in D if x["id"].startswith(f"moved {k} ") and not x["id"].endswith(" size")]
    WHOLE = {"npu_strip": "the strip", "npu_flash_end": "its flash end", "hbf_base_die_ch": "the channel of the base die"}
    old = sorted({x["id"].split()[1] for x in D if x["kind"] == "moved"}, reverse=True)
    o = [f"""# Floor plans and layouts: do they agree, and what is still missing?

Made by `python3 tools/floorplan_check.py --write` from the plans, the state of the layouts and what their databases contain. Do not edit this page by hand.

## The answer

1. **Base die: plan and layouts {'agree' if not wrong else f'do not agree in {len(wrong)} points'}.** {'All sizes' if not wrong else 'Not all sizes'} and {'all' if not sum(q['outside'] for q in r['pins'].values()) else 'not all'} {pins:,} pins of a channel's blocks are where the plan wants them; {free['base']['free_percent']:.0f} % of the die is free.
2. **Compute die: the drawn plan is out of date.** Channel strip {-ch['difference'][1]:.0f} µm shorter and {ch['difference'][0]:.0f} µm wider than drawn (neighbours would overlap by 1.7 µm), attention tile {-at['difference'][0]:.0f} µm narrower and {at['difference'][1]:.0f} µm higher, link end {-lk['difference'][1]:.0f} µm lower. With the corrected places in the pictures nothing overlaps.
3. **{'No accepted layout has outgrown its place.' if not outgrown else f'{len(outgrown)} accepted layouts have outgrown their places.'}** Of the {sum(fit[v] for v in ('yes', 'no', 'open'))} layouts that have a place {fit['yes']} fit, {fit['no']} are not as drawn any more, {fit['open']} are open, because they will still change. The dispatcher `npu_disp` had no place at all; it stands beside the outer strip now, opposite the pins that it drives. 728 of its 791 pins there meet those of the strip; the 63 of the commands (`cm_*`) stand up to 22 µm beside theirs, because flow/npu_disp_pins.tcl spreads them over a window that they share with 190 others in `npu_mid_core`: they need a gap of about 5 µm with bends, or other pins.
4. **{len(B)} layouts:** {', '.join(f'{n} {s}' for s, n in stage if n)}. {len(miss)} miss the clock at the stage they have reached: {names(miss)}.
5. **{ {1: 'One', 2: 'Two', 3: 'Three'}.get(len(old), len(old))} joined levels are older than their blocks:** {', '.join(f'''{WHOLE.get(k, tick(k))} (newer: {names(newer(k))})''' for k in old)}. They have to be joined again. In the strip {j[1]:,} of {sum(j):,} wires between its blocks no longer meet. {'Three small errors in the flow files caused that; they are repaired, so the blocks meet as soon as tile, edges, middle and spine have been laid out again' if repaired else 'There three small errors in the flow files have to be repaired first, else they miss each other again; with the repair they all meet'}, tried with power grids and pins alone (list of the known differences, below).
6. **{len(short)} blocks are short of room for their wires** ({names(sorted(short, key=short.get))}). The router of the flow holds a quarter of the tracks back and finds no way for all of them; the second router of the tool lacks {min(short.values(), default=0):g} to {max(short.values(), default=0):g} tracks (flow/plan/waiting.json). The detailed router has not been asked. If one of them gets other pins or more height, the plan changes with it.
7. **Every planned block has a place{' except ' + ', '.join(small) if small else ''}:** controller, DMA, memory ports, vector tiles, stores, bridge and host link; processor, test port and self test on the base die, which gets no DMA of its own. {'All with a known size have room to spare.' if not just else 'Only just: ' + ', '.join(f'''{n['name']} ({n['needs_mm2']:.3f} of {n['place_mm2']:.3f} mm²)''' for n in just) + '.'} Sizes come from the synthesis where there is one, else from the plan; {', '.join(n['name'].split(' (')[0].lower() for n in r['new'] if not n['cells_mm2'])} have none yet.
8. **Largest open point, the links of the mesh:** {r['mesh']['wires']:,} wires on every side of an attention tile, and only {g[0]['gap_mm'] * 1000:.0f} µm between two rows of tiles. The plan leads them over the tiles on {' and '.join(f"metal {l[1:]} ({v['tracks_used_percent']:.0f} % of its tracks)" for l, v in r['mesh']['over'].items())}, with {r['mesh']['seams']['upright']['needed']} + {r['mesh']['seams']['across']['needed']} new seams for repeaters. **But the kit's own rule check rejects that:** on these two layers it wants {r['mesh']['rule']['apart']:g} µm between wires longer than 1 µm; the rule file of the router allows 0.04 µm. Somebody has to decide which holds. The other way, channels of {bs['channel_mm'] * 1000:.0f} µm between the rows, would fill {bs['tracks_percent']:.0f} % of the tracks between strips and array ({bs['tracks_percent_today']:.0f} % without them) and, upright, {60 * g[1]['needed_mm'] / g[1]['gap_mm']:.0f} % of those in the gap of {g[1]['gap_mm'] * 1000:.0f} µm between two columns, where the router of the tile stands, too; {bs['tracks_percent_half_width']:.0f} % between strips and array if the memory plane had half its width, {bs['half_width_price']}.
9. **Free:** {free['compute_with_new']['free_mm2']:.0f} of {free['compute']['area_mm2']:.0f} mm² of the compute die ({free['compute_with_new']['free_percent']:.0f} %), most of it for the wires between strips, HBM and attention tiles; {free['base_with_new']['free_mm2']:.0f} of {free['base']['area_mm2']:.0f} mm² of the base die ({free['base_with_new']['free_percent']:.0f} %), most of it the lower half.
10. **The check** takes seconds and should run before every push. It ends well today only because {len(known)} known differences are listed with cause and repair (`flow/plan/floor_known.json`); anything new, larger or farther away is an error, `--strict` counts the known ones, too. It cannot see whether the pins of the channel strip and of the attention tile stand on the right edge: no plan of the compute die says where they belong.

## Plan and layout side by side

Place: where the first of its kind stands, on a die from its left and its upper edge, else from the lower left corner of the part it stands in. Size of the drawn plan; for a block inside a joined block the size it was joined with. "Open": it fits today, but its size, its pins or its circuit will still change.

### Base die

{side(f, r, levels, "base")}
### Compute die

{side(f, r, levels, "compute")}
## Pictures

True sizes and places, every one of the {len(B)} layouts is in one of them. Colour = stage of the layout, mark = clock missed or other violations, hatched = planned, no layout yet.

![Compute die](img/floorplan_npu_die.png)

![Channel strip of the compute die](img/floorplan_npu_strip.png)

![Attention tile](img/floorplan_attention_tile.png)

![Base die](img/floorplan_base_die.png)

![One flash channel of the base die](img/floorplan_base_channel.png)
"""]
    um = lambda s: f"{s[0]:,.1f} × {s[1]:,.1f}"; three = lambda v: "-" if not v else " / ".join("-" if x is None else f"{x:+.0f}" for x in v)
    head_ = "| Block | Number | Plan, µm | Layout, µm | mm² | Full | Stage | Set-up, ps: TT / SS / FF | Hold, ps: TT / SS / FF | Violations |\n|---|---|---|---|---|---|---|---|---|---|"
    def row(b, die):
        d = b["difference"]; same = d and max(map(abs, d)) <= fc.LIMIT["outline"][0]
        flow = b["flow_file"] and max(abs(b["flow_file"][i] - b["layout"][i]) for i in (0, 1)) <= fc.LIMIT["outline"][0]
        plan = "as the layout" if same else f"{um([b['plan']['w'], b['plan']['h']])} ({d[0]:+,.1f}, {d[1]:+,.1f})" if d else f"as used in {tick(b['used_in'])}" if b["used_in"] and max(abs(b["used_size"][i] - b["layout"][i]) for i in (0, 1)) <= fc.LIMIT["outline"][0] else "as in its flow file" if flow else "none"
        s = b["slack"] or {}; w = [*b["misses_clock"], *b["violations"]]
        return (f"| {tick(b['key'])} | {b['count'].get(die, 0) or '-'} | {plan} | {um(b['layout'])} | {b['mm2']:.4f} | {str(b['full_percent']) + ' %' if b['full_percent'] else '-'} | {'**accepted**' if b['stage'] == 'accepted' else WORD[b['stage']]}"
                f" | {three(s.get('setup_ps'))} | {three(s.get('hold_ps'))} | {'; '.join(w) or ('-' if b['stage'] in ('drawn', 'none') else 'none')} |")
    o.append(f"""## The same with area, times and filling

Plan: outline in the plan of the die or the channel; in brackets what the layout has more or less, width and height. Full: cells, memories and inner blocks. Set-up and hold: between the registers of a block at 1,000 ps, typical 0.70 V / slow 0.63 V / fast 0.77 V; from the finished wires if the block is routed or accepted, else from estimated wires.
The aim is 1 GHz at 0.70 V; at 0.63 V nearly every block misses it, that is expected. A miss "at its pins" counts 200 ps for the neighbour.
""")
    for die, title in (("base", "Base die"), ("compute", "Compute die")): o.append(f"### {title}\n\n{head_}\n" + "\n".join(row(b, die) for b in B
        if b["count"].get(die)) + "\n")
    o.append("## What will change in the plan next\n\n| Blocks | Why | What follows |\n|---|---|---|\n"
        + "\n".join(f"| {names(n['blocks'])} | {n['what']} | {n['means']} |" for n in r["next"]) + "\n")
    out = [b for b in B if not b["count"]]
    o.append("### Layouts that stand on no die as a block of their own\n\n| Block | Layout, µm | Stage | Why |\n|---|---|---|---|\n"
        + "\n".join(f"| {tick(b['key'])} | {um(b['layout'])} | {WORD[b['stage']]} | {b['stands'] or '-'} |" for b in out) + "\n")
    o.append("""## Blocks that have no layout yet: is there room?

Needs: cells and memories, 65 % full. Sizes from `docs/design/soc.md`, section 16, unless the last column says something else; where synthesis has a result it will replace them.

| Block | Die | Number | Cells and memories, mm² | Needs, mm² | Place, mm² | Where | Source of the size |
|---|---|---|---|---|---|---|---|
""" + "\n".join(f"| {n['name']} | {'compute' if n['die'] == 'compute' else 'base'} | {n['count']} | {n['cells_mm2'] if n['cells_mm2'] else 'open'} | {n['needs_mm2'] or 'open'} | {n['place_mm2']:.3f}{' **too small**' if tight(n) else ''} | {n['part']} | {n['source']} |" for n in r["new"]) + "\n")
    big = lambda v, mm: "; ".join(f"{e[2] * mm:,.2f} × {e[3] * mm:,.2f}" for e in v[:4])
    o.append(f.places["base"]["without"] + "\n")
    o.append("## What is free\n\n| | Area, mm² | Free, mm² | Free | Largest empty rectangles, mm |\n|---|---|---|---|---|\n"
        + "\n".join(f"| {n} | {free[k]['area_mm2']:,.2f} | {free[k]['free_mm2']:,.3f} | {free[k]['free_percent']} % | {big(free[k]['largest'], m)} |"
        for k, n, m in (
        ("compute", "Compute die, layouts and foreign parts", 1), ("compute_with_new", "Compute die with the planned blocks", 1),
        ("npu_strip", "One channel strip of it", 1e-3), ("attn_tile", "One attention tile, inside its outline", 1e-3), ("base", "Base die", 1e-3),
        ("base_with_new", "Base die with the planned blocks", 1e-3), ("base_strip", "One channel of it", 1e-3))) + "\n")
    fam = {}
    for x in known: fam.setdefault((x["cause"], x["repair"]), []).append(x)
    o.append("## Known differences, why they are there and what repairs them\n\n| Difference | Cause | Repair |\n|---|---|---|\n"
        + "\n".join(f"| {('<br>'.join(x['what'].replace('|', 'and') for x in v[:3]) + (f'<br>and {len(v) - 3} more of this kind' if len(v) > 3 else ''))} | {c} | {q} |" for (c, q), v in fam.items()) + "\n")
    if len(known) < len(D): o.append("**Not known, so an error:**\n\n" + "\n".join(f"- {x['what']}" for x in D if not x["known"]) + "\n")
    o.append("## Limits of the check\n\n| What | Allowed |\n|---|---|\n" + "\n".join(f"| {v['what']} | {v['limit']:g} {v['unit']} |"
        for v in r["limits"].values()) + """

What to do after a layout has gone on: nothing but `python3 tools/floorplan_check.py --write`. A run keeps its outline, pins and places from the floorplan to the end; the times of finished layouts come from `results/layout_runs/`, their outline and pins are compared with `gds/views/`. A block with a **new run** has to be read first: `flow/plan/read_odb.tcl` and `flow/plan/read_layouts.py`, their heads say how.
""")
    return "\n".join(o).replace(" um ", " µm ").replace(" um)", " µm)").replace(" um<", " µm<").replace(" um,", " µm,").replace(" um.", " µm.").replace(" um2 ",
        " µm² ").replace("mm2", "mm²")
