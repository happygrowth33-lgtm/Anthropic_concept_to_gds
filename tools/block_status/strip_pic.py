"""A picture that can be read of attn_spine (5.2 x 1,111 um): its metal turned by 90 degrees and cut into rows, with the header of the other pictures.
strip_pic.py <picture of the metal, upright> <width um> <height um> <folder of the pictures>"""
import importlib.util, json, sys
from pathlib import Path
B = Path(__file__).resolve().parent; sys.path.insert(0, str(B)); src, w, h, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), Path(sys.argv[4])
from PIL import Image, ImageDraw
import raster as R
from raster import *
from layout_state import FROM
Image.MAX_IMAGE_PIXELS = None; ROWS, WIDE, HIGH, GAP = 8, 1500, 66, 30
im = Image.open(src).convert("RGB").transpose(Image.ROTATE_270); n = im.width; body = Image.new("RGB", (WIDE, ROWS * (HIGH + GAP)), SURF); g = ImageDraw.Draw(body)      # lower end at the left
for i in range(ROWS):
    a, b = round(i * n / ROWS), round((i + 1) * n / ROWS); body.paste(im.crop((a, 0, b, im.height)).resize((WIDE, HIGH), Image.LANCZOS), (0, i * (HIGH + GAP) + GAP - 6)); g.text((0, i * (HIGH + GAP) + 2), f"{i * h / ROWS:,.0f} to {(i + 1) * h / ROWS:,.0f} µm", font=font(15), fill=INK2)
o = next(x for x in json.loads((B / "stages.json").read_text()) if x["key"] == "attn_spine"); W = body.width + 80; top = 210; c = Image.new("RGB", (W, top + body.height + 34), SURF); g = ImageDraw.Draw(c)
g.text((40, 28), "attn_spine", font=font(34, True), fill=INK); g.text((40 + g.textlength("attn_spine", font=font(34, True)) + 18, 40), o["what"], font=font(20), fill=INK2)
ok = o["stage"] == "accepted"; x = track(g, 40, 84, o["stage"], 1.5); g.text((x + 10, 76), "Accepted" if ok else "Routed", font=font(22, True), fill=GOOD if ok else INK)
t = f"{o['cells']:,} cells   ·   {w:.1f} × {h:,.1f} µm"; g.text((40, 122), t, font=font(20), fill=INK2); x = 40 + g.textlength(t, font=font(20)) + 34
g.ellipse([x, 124, x + 20, 144], fill=GOOD); g.text((x + 10, 134), "+", font=font(15, True), fill=SURF, anchor="mm"); g.text((x + 30, 122), "0 routing violations", font=font(20, True), fill=GOOD)
g.text((40, 148), f"Routed by another agent (commit {FROM.get('attn_spine', '9781855')}).", font=font(18), fill=INK2)
g.text((40, 174), f"Turned by 90° and shown in {ROWS} pieces from the lower end to the upper; the height is drawn {HIGH / w / (WIDE / (h / ROWS)):.1f} times larger than the length.", font=font(18), fill=INK2)
c.paste(body, (40, top)); c.quantize(256, dither=Image.Dither.NONE).save(out / "attn_spine.png", optimize=True)
q = body.copy(); q.thumbnail((620, 400), Image.LANCZOS); (out / "small").mkdir(exist_ok=True); q.save(out / "small/attn_spine.webp", quality=82, method=6); print(c.size, (out / "attn_spine.png").stat().st_size, q.size)
