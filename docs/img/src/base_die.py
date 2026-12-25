"""Block diagram of the HBF base die.   python base_die.py <out.html>
States: ok = checked by somebody else, own = tested by its designer, work = being built, out = put aside."""
import sys
INK, SOFT, PAPER, CARD = "#1a1817", "#6a5650", "#fff7f4", "#ffffff"
READ, WRITE, MGMT, LINK = "#00799a", "#b45309", "#5b4b8a", "#990f3d"
STATE = {"ok": ("checked independently", "#1d6b45"), "own": ("tested by designer", "#2f7d8c"), "work": ("being built", "#a35f00"), "out": ("put aside", "#6a5650")}
now = dict(phy="out", adapter="own", link="own", route="work", port="own", buf="own", ecc="own", dir="own", collect="work", enc="work", prog="work", cmd="work",
           csr="work", log="work", blk="work", boot="work", therm="work", aon="work", rst="work", sb="work")
o = []
def text(x, y, s, size=15, anchor="start", weight=400, fill=INK, extra=""):
    o.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="{fill}" {extra}>{s}</text>')
def rect(x, y, w, h, fill="none", stroke="none", sw=1, r=0, extra=""):
    o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" {extra}/>')
def box(key, x, y, w, h, title, lines, module, color):
    st, c = STATE[now[key]]; dash = 'stroke-dasharray="6 4"' if now[key] == "out" else ""
    o.append('<g class="box">'); rect(x, y, w, h, CARD if now[key] != "out" else "none", color, 1.8, 7, dash); rect(x, y + 8, 5, h - 16, color)
    text(x + 15, y + 24, title, 16.5, weight=750)
    for i, l in enumerate(lines): text(x + 15, y + 45 + 19 * i, l, 14.5)
    if module: text(x + 15, y + h - 30, module, 13, fill=SOFT, extra='font-family="DejaVu Sans Mono"')
    o.append(f'<circle cx="{x + 20}" cy="{y + h - 14}" r="4.5" fill="{c if now[key] in ("ok", "own") else CARD}" stroke="{c}" stroke-width="2"/>')
    text(x + 31, y + h - 9.5, st, 13, weight=650, fill=c); o.append('</g>')
def arrow(pts, color, w=5, both=False):
    d = "M" + " L".join(f"{a} {b}" for a, b in pts); n = {READ: "r", WRITE: "w", MGMT: "m", LINK: "l"}[color]
    o.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{w}" marker-end="url(#{n})" {f"""marker-start="url(#{n})" """ if both else ""}/>')

W, H = 1500, 1010
text(40, 58, "HBF base die: what is in it and how far each circuit is", 32, weight=800)
text(40, 90, "One of 16 equal channels is drawn. The base die is real RTL, the flash dies on the right are a model.", 18, fill=SOFT)
x = 40
for k in [k for k in STATE if k in now.values()]:
    s, c = STATE[k]
    o.append(f'<circle cx="{x + 7}" cy="122" r="6" fill="{c if k in ("ok", "own") else PAPER}" stroke="{c}" stroke-width="2.4"/>'); text(x + 21, 127.5, s, 15.5, weight=650, fill=c); x += 48 + 8.3 * len(s)
for i, (c, s) in enumerate(((READ, "reading"), (WRITE, "writing"), (MGMT, "management"))):
    x = 900 + 150 * i; o.append(f'<line x1="{x}" y1="122" x2="{x + 34}" y2="122" stroke="{c}" stroke-width="6"/>'); text(x + 43, 127.5, s, 15.5, weight=650)

T, B = 160, 975
rect(30, T, 112, B - T, "#f3e2dc", INK, 1.6, 8); text(86, 540, "NPU", 25, "middle", 800); text(86, 565, "reads the", 14.5, "middle"); text(86, 583, "weights", 14.5, "middle")
rect(196, T, 1086, B - T, "#fdeee8", INK, 2.4, 10); text(212, T + 28, "Base die, channel 1 of 16", 18, weight=800); text(1268, T + 28, "16 × 10.975 mm", 15.5, "end", fill=SOFT)
for k in (0, 1): rect(1346 + 8 * k, T + 12 - 8 * k, 118, B - T - 12, "#e6d3f0" if k else "#efe3f5", INK, 1.4, 8)
text(1413, 520, "16 flash", 19, "middle", 800); text(1413, 543, "dies", 19, "middle", 800); text(1413, 570, "128 planes", 14.5, "middle"); text(1413, 588, "per channel,", 14.5, "middle"); text(1413, 606, "4 KiB each", 14.5, "middle")

box("phy", 212, 210, 128, 548, "UCIe PHY", ["64 lanes,", "32 GT/s", "", "a model of", "the wires", "stands here"], "", LINK)
box("adapter", 356, 210, 168, 190, "Link adapter", ["check sums, sends", "damaged packets", "again: 250 of 256", "bytes are data"], "ucie_adapter", LINK)
box("link", 356, 416, 168, 190, "AXI over UCIe", ["four ports; up to", "219 GB/s of reads", "per module, needed", "are 192"], "hbf_link_dev", LINK)
box("route", 356, 622, 168, 136, "Sorting", ["flash or", "administration"], "hbf_route", LINK)

box("port", 566, 210, 196, 152, "Read ports", ["answers in order,", "64 bytes to 4 KiB"], "hbf_rd_port", READ)
box("buf", 806, 210, 196, 152, "Page buffers", ["1 MiB: two pages", "for every plane"], "hbf_rd_xbar", READ)
box("ecc", 1046, 210, 196, 152, "Error correction", ["corrects 6 wrong bits", "in 64 bytes"], "bch_dec × 4", READ)
box("dir", 806, 378, 196, 134, "Read scheduler", ["one sense serves all", "waiting reads"], "hbf_rd_dir, _sense", READ)

box("collect", 566, 528, 196, 152, "Collecting pages", ["64 pages at a time,", "any order of pieces"], "hbf_wr_core", WRITE)
box("enc", 806, 528, 196, 152, "Scramble, encode", ["check bits for", "error correction"], "hbf_scr, bch_enc × 2", WRITE)
box("prog", 1046, 528, 196, 152, "Program, erase", ["order of pages,", "failed programs"], "hbf_wr_core", WRITE)
box("cmd", 1046, 378, 196, 134, "Command bus", ["reads go first; finds", "the physical block"], "hbf_cmd", MGMT)

y = 780
for i, (k, t, l, m) in enumerate((("csr", "Registers", ["commands and", "settings of the host"], "hbf_csr"), ("log", "Error log", ["lost pages, alerts,", "interrupt"], "hbf_log"),
        ("blk", "Block table", ["spare blocks, wear,", "refresh"], "hbf_blk"), ("boot", "Start-up", ["tables survive a", "loss of power"], "hbf_boot"), ("therm", "Heat control", ["slows down before", "it gets too hot"], "hbf_therm"))):
    box(k, 212 + i * 208, y, 198, 128, t, l, m, MGMT)
o.append('<g class="box">'); rect(212, 920, 1040, 44, CARD, INK, 1.4, 7); text(226, 948, "For all 16 channels:", 15.5, weight=750)
text(382, 948, "power-up order, resets, always-on registers, access over the sideband, READY and CATTRIP pins", 15)
o.append(f'<circle cx="1118" cy="942.5" r="4.5" fill="{CARD}" stroke="{STATE["work"][1]}" stroke-width="2"/>'); text(1129, 947, STATE[now["aon"]][0], 13, weight=650, fill=STATE[now["aon"]][1]); o.append('</g>')

arrow([(156, 480), (198, 480)], LINK, 5, True)
arrow([(566, 270), (532, 270)], READ); arrow([(806, 270), (770, 270)], READ); arrow([(1046, 270), (1010, 270)], READ); arrow([(1346, 270), (1250, 270)], READ)
arrow([(664, 362), (664, 445), (798, 445)], READ, 3); arrow([(1002, 445), (1038, 445)], READ, 3); arrow([(1242, 445), (1338, 445)], MGMT, 3)
arrow([(524, 604), (558, 604)], WRITE); arrow([(762, 604), (798, 604)], WRITE); arrow([(1002, 604), (1038, 604)], WRITE); arrow([(1242, 604), (1338, 604)], WRITE)
arrow([(384, 758), (384, 772)], MGMT, 3)
arrow([(1144, 528), (1144, 519)], WRITE, 3)
marks = "".join(f'<marker id="{n}" viewBox="0 0 10 10" refX="6" refY="5" markerWidth="3.2" markerHeight="3.2" markerUnits="strokeWidth" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{c}"/></marker>'
                for n, c in (("r", READ), ("w", WRITE), ("m", MGMT), ("l", LINK)))
open(sys.argv[1], "w").write(f'''<!DOCTYPE html><html lang="en"><meta charset="utf-8"><style>body{{margin:0;background:{PAPER}}}svg{{display:block;font-family:Inter,sans-serif;background:{PAPER}}}</style>
<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"><defs>{marks}</defs>{"".join(o)}</svg></html>''')
