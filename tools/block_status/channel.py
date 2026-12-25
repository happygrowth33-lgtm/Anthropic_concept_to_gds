"""The two figures of the page: one channel of the base die to scale, with finished layouts as pictures in their places, and all finished layouts at
one scale. Coordinates in um as in lay/plan/channel.json (origin lower left, UCIe side at the top); the figure is turned, UCIe side on the left."""
import base64, html
H, W = 2488.32, 643.68
PIC = {  # block: (width, height) in um; the files are turned by 90 degrees already (pictures.py)
 "hbf_blk": (146.88, 518.4), "hbf_wr_ctl": (190.08, 241.92), "hbf_rd_dir": (86.4, 86.4), "hbf_rd_port": (105.84, 86.4), "hbf_ecc_dec": (105.84, 237.6), "hbf_wr_dir": (130.896, 70.2),
 "hbf_wr_pln": (74.304, 70.2), "hbf_die_aon": (30.24, 198.72), "pe_group_fp4": (389.232, 743.04), "pe_row_fp4": (92.016, 91.8), "fp8_row": (79.31, 79.31)}
def turn(x, y, w, h): return H - y - h, W - x - w, h, w                # place in the turned figure (y downwards)
def box(cls, x, y, w, h, extra=""):
    X, Y, a, b = turn(x, y, w, h); return f'<rect class="{cls}" x="{X:.1f}" y="{Y:.1f}" width="{a:.1f}" height="{b:.1f}"{extra}/>'
def pic(name, x, y):
    w, h = PIC[name]; X, Y, a, b = turn(x, y, w, h)
    return f'<use href="#p-{name}" x="{X:.1f}" y="{Y:.1f}"/><rect class="f" x="{X:.1f}" y="{Y:.1f}" width="{a:.1f}" height="{b:.1f}"/>'
def text(s, X, Y, up=False, cls="t", anchor="middle"):
    rot = f' transform="rotate(-90 {X:.1f} {Y:.1f})"' if up else ""
    return f'<text class="{cls}" x="{X:.1f}" y="{Y:.1f}" text-anchor="{anchor}"{rot}>{html.escape(s)}</text>'
RD = (0.864, 129.6)                                                     # origin of hbf_rd_core
DAT = (432.864, 129.6)
# name, module, x, y, w, h, vertical words?
PLAN = [("Die-to-die adapter", "ucie_adapter", 0.864, 2395.008, 435.456, 86.4, True), ("Side band", "flat", 437.184, 2395.008, 205.632, 86.4, True),
        ("AXI over UCIe", "hbf_link_dev", 0.864, 2092.608, 627.264, 293.76, False), ("Command routing", "hbf_route", 0.864, 2039.04, 627.264, 45.36, True),
        ("Registers", "hbf_csr", 432.864, 1641.6, 146.88, 95.04, True), ("Start-up", "hbf_boot", 432.864, 941.76, 146.88, 164.16, False)]
def figure(state):
    """state: module -> kind (ok go no bad) of the layout"""
    o = ['<svg class="ch" viewBox="-74 -8 2636 660" role="img" aria-label="Floor plan of one channel with the finished layouts">',
         '<defs><pattern id="hatch" width="14" height="14" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect class="ha" width="5" height="14"/></pattern>']
    for n, (w, h) in PIC.items():
        d = base64.b64encode(open(f"pic/{n}.webp", "rb").read()).decode()
        o.append(f'<image id="p-{n}" width="{h}" height="{w}" preserveAspectRatio="none" href="data:image/webp;base64,{d}"/>')
    o.append('</defs>'); o.append(f'<rect class="die" x="0" y="0" width="{H}" height="{W}"/>')
    k = lambda m: state.get(m, "no")
    for words, mod, x, y, w, h, up in PLAN:
        X, Y, a, b = turn(x, y, w, h); o.append(box("u " + k(mod), x, y, w, h)); o.append(text(words, X + a / 2 + (10 if up else 0), Y + b / 2 + (0 if up else 10), up))
    o.append(box("u " + k("hbf_rd_core"), *RD, 430.272, 1900.8))
    for i in range(4):
        o.append(pic("hbf_ecc_dec", RD[0] + 0.864 + 107.568 * i, RD[1] + 10.8))
        for y in (265.68, 431.136, 596.592, 762.048, 934.848, 1100.304, 1265.76, 1431.216): o.append(box("m", RD[0] + 2.16 + 107.568 * i, RD[1] + y, 101.52, 164.16))
        o.append(pic("hbf_rd_dir", RD[0] + 10.368 + 107.568 * i, RD[1] + 1597.536)); o.append(pic("hbf_rd_port", RD[0] + 0.864 + 107.568 * i, RD[1] + 1701.216))
    X, Y, a, b = turn(*RD, 430.272, 1900.8)
    o.append(f'<rect class="lab" x="{X + 700:.0f}" y="{Y + b / 2 - 48:.0f}" width="620" height="92" rx="6"/>'); o.append(text("Read path: page buffers", X + 1010, Y + b / 2 + 12, cls="t big"))
    X, Y, a, b = turn(RD[0], RD[1] + 10.8, 430.272, 237.6); o.append(f'<rect class="lab" x="{X + 30:.0f}" y="{Y + b / 2 - 42:.0f}" width="178" height="84" rx="6"/>')
    o.append(text("Error", X + 119, Y + b / 2 - 6)); o.append(text("correction", X + 119, Y + b / 2 + 28))
    o.append(box("u " + k("hbf_dat"), *DAT, 209.952, 803.52))
    for y in (110.16, 282.96, 455.76, 628.56):
        for x in (0.864, 107.568): o.append(box("m", DAT[0] + x, DAT[1] + y, 101.52, 164.16))
    X, Y, a, b = turn(*DAT, 209.952, 803.52); o.append(f'<rect class="lab" x="{X + 190:.0f}" y="{Y + b / 2 - 30:.0f}" width="300" height="58" rx="6"/>'); o.append(text("Write data", X + 340, Y + b / 2 + 10))
    o.append(pic("hbf_wr_ctl", 432.864, 1788.48)); o.append(pic("hbf_blk", 432.864, 1114.56))
    o.append(text("UCIe, towards the NPU", -26, W / 2, True, "t s")); o.append(text("flash core dies", H + 46, W / 2, True, "t s"))
    o.append(text("wires", H - 64, W / 2 + 10, True, "t s"))
    o.append("</svg>"); return "".join(o)
def one(name):
    w, h = PIC[name]; return f'<svg style="--w:{h};--h:{w}" viewBox="0 0 {h} {w}" aria-hidden="true"><use href="#p-{name}"/><rect class="f" width="{h}" height="{w}"/></svg>'
