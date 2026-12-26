"""python pics_blocks.py <dumps> <runs> <pictures> [block ...]: one picture per block with its stage and violations."""
import json, sys
from pathlib import Path
import raster as R
from raster import *
from layout_state import faults, mhz, WORDS, OTHER, JOINTS, TOLD, FROM, MENDED
OUT, RUNS, PICS = (Path(x) for x in sys.argv[1:4]); R.OUT, R.RUNS, R.PICS = OUT, RUNS, PICS; PICS.mkdir(parents=True, exist_ok=True)
S = {o["key"]: o for o in json.loads((H / "stages.json").read_text())}
only = sys.argv[4:]; book = R.Book(list(S.values()), OUT)
NAMES = {"placed": "Placed", "clock tree": "Placed, with clock tree", "global routing": "Global routing done", "routing": "In detailed routing", "routed": "Routed", "accepted": "Accepted", "none": "Trial", "floorplan": "Floor plan", "drawn": "Wires drawn between its blocks"}


def header(im, o, legend):
    W = max(im.width + 80, 1060); g = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    f = faults(o); clean = f in ("none", "0 routing violations"); f = {"none": "No violation at this stage", "no result after its clock tree stored": "Timing not evaluated"}.get(f, f); f = f[0].upper() + f[1:]
    facts = [f"{o['cells']:,} cells" if o.get("cells") else "", f"{o['macros']} macro" + "s" * (o['macros'] > 1) if o.get("macros") else "", f"{mhz(o)} MHz" if mhz(o) else "", o["size"]]; t = "   ·   ".join(x for x in facts if x)
    fx, lines = 40 + g.textlength(t, font=font(20)) + 34, [f]                                        # violations beside the facts; where they do not fit, below them in lines of their own
    if fx + 30 + g.textlength(f, font=font(20, True)) > W - 30:
        fx, lines = 40, [""]
        for w in f.split():
            if g.textlength(f"{lines[-1]} {w}", font=font(20, True)) > W - 110: lines.append("")
            lines[-1] = f"{lines[-1]} {w}".strip()
    below = 28 * len(lines) if fx == 40 else 0; top, foot = 176 + below, 76 if legend else 34; c = Image.new("RGB", (W, im.height + top + foot), SURF); g = ImageDraw.Draw(c)
    name = o["key"].replace("band0", "band, even channels").replace("band1", "band, odd channels").replace("_c3", "")
    g.text((40, 28), name, font=font(34, True), fill=INK); g.text((40 + g.textlength(name, font=font(34, True)) + 18, 40), o["what"], font=font(20), fill=INK2)
    x = track(g, 40, 84, o["stage"], 1.5); g.text((x + 10, 76), NAMES[o["stage"]], font=font(22, True), fill=GOOD if o["stage"] == "accepted" else INK)
    g.text((40, 122), t, font=font(20), fill=INK2); x, y = fx, 122 + (28 if below else 0)
    mark = "✓" if clean else "!"; col = GOOD if clean else (INK2 if f.startswith("Timing not") or o["stage"] == "floorplan" else BAD)
    g.ellipse([x, y + 2, x + 20, y + 22], fill=col); g.text((x + 10, y + 12), "+" if clean else "!", font=font(15, True), fill=SURF, anchor="mm")
    for i, l in enumerate(lines): g.text((x + 30, y + 28 * i), l, font=font(20, True), fill=col)
    c.paste(im, ((W - im.width) // 2, top)); g.rectangle([(W - im.width) // 2 - 1, top - 1, (W + im.width) // 2, top + im.height], outline=MUTED)
    if o["key"] in OTHER:
        n = FROM[o["key"]]; g.text((40, 148 + below), f"Made by another agent (commit {n}). Its wires are drawn from the file in gds/." if o["key"] in JOINTS else f"Reported by another agent (commit {n}). Only the places of its macros are in the repository."
                                   if o["key"] in TOLD else f"Routed by another agent (commit {n}); {MENDED[o['key']]} straps of its supply grid made longer since." if o["key"] in MENDED else f"Brought to this stage by another agent (commit {n}).", font=font(18), fill=INK2)
    if legend:
        d = book.dump(o["key"]); bare = all(m[4].startswith("ram") for m in d.macros) and not len(d.kind)      # only memories to be seen
        x, y = 40, top + im.height + 28
        for col, t in ((KIND["l"], "logic"), (KIND["r"], "registers"), (KIND["b"], "repeaters"), (KIND["h"], "repeaters against hold"), (INK, "clock: cells and lines from driver to register"), (MACRO, "macro"), *([(WIRE, "wires between the blocks")] if d.wires else []), *([(BAD, "no room for all wires")] if o.get("crowd") else [])):
            if bare and col != MACRO: continue
            g.rectangle([x, y + 4, x + 16, y + 20], fill=col, outline=MEDGE if col == MACRO else None); g.text((x + 24, y), t, font=font(18), fill=INK2); x += 24 + g.textlength(t, font=font(18)) + 30
    return c


for key, o in S.items():
    if only and key not in only: continue
    dump = OUT / f"{key}.txt"; im = None; box = o.get("die_um2")
    if o["stage"] in ("accepted", "routed") and o["run"]:
        p = RUNS / o["run"] / f"results/asap7/{o['module']}/base/{o['module']}.lef"
        if p.exists():
            w, h = next((float(l.split()[1]), float(l.split()[3])) for l in p.read_text().splitlines() if l.split()[:1] == ["SIZE"]); o["size"] = f"{w:,.0f} × {h:,.0f} µm" if w > 30 else f"{w:.1f} × {h:.1f} µm"
            im = metal(o["run"], o["module"], w, h, min(1500 / h, 1500 / w))
    legend = im is None
    if im is None:
        if not dump.exists(): print("no dump", key); continue
        d = Dump(dump); o["size"] = f"{d.w:,.0f} × {d.h:,.0f} µm"; q = R.turn; turned = d.h > 3.2 * d.w; s = min(1500 / max(d.w, d.h) if not turned else 2200 / d.h, 14); im = cells(d, s, inner=book)
        for x0, y0, x1, y1 in o.get("crowd", []):                                                    # no room for all wires here
            x, y = (x0 + x1) / 2 * s, (d.h - (y0 + y1) / 2) * s; ImageDraw.Draw(im).ellipse([x - 5, y - 5, x + 5, y + 5], outline=BAD, width=2)
        if turned: im = im.transpose(Image.ROTATE_270)
    q = im.copy(); q.thumbnail((620, 400), Image.LANCZOS); (PICS / "small").mkdir(exist_ok=True); q.convert("RGB").save(PICS / "small" / f"{key}.webp", quality=82, method=6)
    c = header(im, o, legend); (c if key in ("attn_tile", "npu_channel") else c.quantize(256 if not legend else 160, dither=Image.Dither.NONE)).save(PICS / f"{key}.png", optimize=True); print(key, c.size, (PICS / f"{key}.png").stat().st_size // 1000, "KB", flush=True)
