"""python build.py: writes index.html (the page) and tree.txt (the same in text) from blocks.py"""
import html, json
from pathlib import Path
from blocks import B, TIME, NAMES
from layout_state import faults as wrongs, mhz as clock_of, OTHER, JOINTS, TOLD
HERE = Path(__file__).resolve().parent; PLAN = HERE if (HERE / "ppa.json").exists() else HERE.parent.parent / "flow/plan"
WORD = {"ok": "done", "go": "under way", "no": "not started", "bad": "failed", "off": "outside this design"}
COLS = [("RTL", 3), ("Tests", 4), ("Planted faults found", 5), ("Layout, 7 nm", 6)]
e = html.escape
def last(i, lv):                                                # is block i the last one of its level under its parent?
    for b in B[i + 1:]:
        if b[0] < lv: return True
        if b[0] == lv: return False
    return True
def lines(i):                                                   # which levels go on below block i
    return [not last(max(j for j in range(i + 1) if B[j][0] == k), k) for k in range(1, B[i][0] + 1)]
rows = []
for i, b in enumerate(B):
    lv, name, mod, rtl, tests, faults, lay, note = b
    g = lines(i); out = "".join(f'<i class="v" style="--k:{k}"></i>' for k, on in enumerate(g[:-1]) if on)
    par = ""
    if lv: out += f'<i class="{"t" if g[-1] else "l"}" style="--k:{lv - 1}"></i>'
    if i + 1 < len(B) and B[i + 1][0] > lv: out += f'<i class="d" style="--k:{lv}"></i>'; par = " p"
    cells = "".join(f'<div class="s" data-l="{e(c)}">' + (f'<b class="{b[k][0]}" role="img" aria-label="{WORD[b[k][0]]}"></b><span>{e(b[k][1])}</span>' if b[k] else "") + "</div>" for c, k in COLS)
    rows.append(f'<div class="r v{lv}{par}" style="--n:{lv}">{out}<div class="b"><strong>{e(name)}</strong>{f"<code>{e(mod)}</code>" if mod else ""}</div>{cells}<div class="n">{e(note)}</div></div>')
bars = []
for c, k in COLS:
    n = {x: sum(1 for b in B if b[k] and b[k][0] == x) for x in WORD}; tot = sum(n[x] for x in ("ok", "go", "no", "bad"))
    bars.append((c, n, tot))
def bar(c, n, tot):
    seg = "".join(f'<span class="{x}" style="flex:{n[x]}">{n[x]}</span>' for x in ("ok", "go", "no", "bad") if n[x])
    return f'<div class="bar"><span>{e(c)}</span><div>{seg}</div></div>'
P = json.loads((PLAN / "ppa.json").read_text()); Q = json.loads((PLAN / "quick.json").read_text())["factors"]
ST = json.loads((HERE / "stages.json").read_text())
NUM = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen", "Twenty", "Twenty-one", "Twenty-two", "Twenty-three", "Twenty-four", "Twenty-five", "Twenty-six", "Twenty-seven", "Twenty-eight", "Twenty-nine", "Thirty"]
HEAD = f"{NUM[sum(1 for o in ST if o['stage'] == 'accepted' and o['key'] != 'hbf_sync_all')]} blocks have passed every layout check, the others are placed or further"
def ppa():
    """One row per block of a channel: clock on a line, area and power as bars, every number printed beside its mark."""
    rows = [r for r in P["rows"] if r["per_channel"]]; lo, hi = 50 * (min(r["mhz_slow"] for r in rows if r["mhz_slow"]) // 50) - 20, 1250
    x = lambda mhz: 100 * (mhz - lo) / (hi - lo); ma = max((r["cell_um2"] + r["memory_um2"]) * r["per_channel"] for r in rows); mp = max((r["mw"] + r["mem_mw"]) * r["per_channel"] for r in rows)
    kind = {"layout": ("ok", "measured on a routed layout"), "clock tree": ("go", "estimate, clock tree placed"), "global routing": ("go", "estimate, roughly routed"), "placement": ("go", "estimate, cells placed"), "synthesis": ("go", "estimate, gates only"), "size": ("no", "size only")}
    o = ['<div class="ph"><div>Block</div><div>Clock, MHz</div><div>Area in one channel, mm²</div><div>Power in one channel, mW</div></div>']
    for r in rows:
        n = r["per_channel"]; k, words = kind[r["state"]]; times = f" ×{n:.0f}" if n > 1 else " (half of one)" if n < 1 else ""
        if r["mhz_typical"]:
            t, sl = r["mhz_typical"], r["mhz_slow"]; miss = t < 1000
            clock = (f'<div class="ck" aria-hidden="true"><i class="aim" style="left:{x(1000):.1f}%"></i><i class="ln" style="left:{x(sl):.1f}%;width:{x(t) - x(sl):.1f}%"></i><i class="sl" style="left:{x(sl):.1f}%"></i><i class="ty{" miss" if miss else ""}" style="left:{x(t):.1f}%"></i></div>'
                     f'<span>{t:,.0f} <em>/ {sl:,.0f}</em></span>')
        else: clock = '<span><em>follows with its layout</em></span>'
        c, m = r["cell_um2"] * n / 1e6, r["memory_um2"] * n / 1e6; w, u = r["mw"] * n, r["mem_mw"] * n
        num = lambda v: f"{v:.3f}" if v < 0.0995 else f"{v:.2f}"
        area = f'<div class="ba" aria-hidden="true"><i class="lo" style="width:{100 * c / (ma / 1e6):.2f}%"></i>{f"""<i class="me" style="width:{100 * m / (ma / 1e6):.2f}%"></i>""" if m else ""}</div><span>{num(c)}{f" <em>+ {num(m)}</em>" if m else ""}</span>'
        power = f'<div class="ba" aria-hidden="true"><i class="lo" style="width:{100 * w / mp:.2f}%"></i>{f"""<i class="me up" style="width:{100 * u / mp:.2f}%"></i>""" if u else ""}</div><span>{w:.0f}{f" <em>+ {u:.0f}</em>" if u else ""}</span>'
        o.append(f'<div class="pr"><div class="pb"><strong>{e(NAMES[r["block"]])}{times}</strong><small><b class="{k}"></b>{words}</small></div><div data-l="Clock">{clock}</div><div data-l="Area">{area}</div><div data-l="Power">{power}</div></div>')
    c, d = P["channel"], P["die"]
    o.append(f'<div class="pr sum"><div class="pb"><strong>One channel</strong></div><div data-l="Clock"><span>{P["mhz_typical"]:,.0f} <em>/ {P["mhz_slow"]:,.0f}</em></span></div><div data-l="Area"><span>{c["cell_um2"] / 1e6:.2f} <em>+ {c["memory_um2"] / 1e6:.2f}</em> in a strip of {c["strip_um2"] / 1e6:.2f}</span></div><div data-l="Power"><span>{c["mw"]:.0f} <em>+ {c["mem_mw"]:.0f}</em></span></div></div>')
    o.append(f'<div class="pr sum"><div class="pb"><strong>Base die, 16 channels</strong></div><div data-l="Clock"><span><em>as its slowest channel</em></span></div><div data-l="Area"><span>{d["cell_um2"] / 1e6:.1f} <em>+ {d["memory_um2"] / 1e6:.1f}</em> of {d["die_um2"] / 1e6:.0f}</span></div><div data-l="Power"><span>{d["mw"] / 1e3:.1f} W <em>+ {d["mem_mw"] / 1e3:.1f} W</em></span></div></div>')
    new = [o for o in ST if o["stage"] == "accepted" and any(r["block"] == o["key"] and r["state"] != "layout" for r in rows)]      # finished after this table was made
    late = "".join(f' {NAMES[o["key"]]} ({o["key"]}) stand here with their estimate; their layout is finished since and reaches {clock_of(o).replace(" / ", " and ")} MHz.' for o in new)
    late += "".join(f' {NAMES[o["key"]]} ({o["key"]}) stand here with the estimate from before their routing; the routed layout is not accepted yet.' for o in ST if o["stage"] == "routed" and any(r["block"] == o["key"] and r["state"] != "layout" for r in rows))
    q = Q["clock tree"]; pc = lambda k, i: f'{100 * q[k][i]:.0f}'
    return f"""<section class="w fig"><h2>Clock, area and power of every block</h2>
<p>The aim is 1,000 MHz. The slowest part today is the wiring between the blocks of a channel: {P["mhz_typical"]:,.0f} MHz under typical conditions and {P["mhz_slow"]:,.0f} under slow ones in this estimate; a later trial with the real pins of all nine blocks gives 795 and 538. Until the evening of 25 December it was the circuit around the page buffers, with 444 MHz; a planned clock tree has doubled that.{late} Blocks without a routed layout are estimated, calibrated on {q["mhz"]["blocks"]} routed ones. Once the clock tree is placed, half of these estimates are within {pc("mhz", "error_median")} % of the final clock and {pc("mw", "error_median")} % of the final power; the worst were off by {pc("mhz", "error_worst")} and {pc("mw", "error_worst")} %.</p>
<div class="key"><span><i class="dty"></i>clock, typical</span><span><i class="dty miss"></i>below the aim</span><span><i class="dsl"></i>clock, slow conditions</span><span><i class="sw lo"></i>logic</span><span><i class="sw me"></i>memories</span><span><i class="sw me up"></i>memories, upper limit: read and written in every cycle</span></div>
{"".join(o)}
<p class="fn">Power at 1 GHz with random data on all inputs, not of a real workload, and without the UCIe PHY and the connections to the flash dies. Slow conditions: 0.63 V, 100 °C.</p></section>"""
STAGE = ["placed", "clock tree", "global routing", "routing", "routed", "accepted"]
WORDS = {"placed": "placed", "clock tree": "placed, clock tree", "global routing": "global routing done", "routing": "in detailed routing", "routed": "routed", "accepted": "accepted", "none": "trial", "floorplan": "floor plan", "drawn": "wires drawn"}
REAL = [o for o in ST if o["key"] != "hbf_sync_all"]                       # a test piece, not a part of a die
def count(s): return sum(1 for o in REAL if o["stage"] == s)
_n = count("routing") + count("global routing"); PART = "1 is part of the way through its routing" if _n == 1 else f"{_n} are part of the way through their routing"
PLACED = f", {count('placed')} are placed" if count("placed") else ""
def track(s):
    n = STAGE.index(s) if s in STAGE else {"drawn": 3}.get(s, -1)
    return f'<span class="tr{" acc" if s == "accepted" else ""}" role="img" aria-label="step {n + 1} of 6">' + "".join(f'<i{" class=on" if i <= n else ""}></i>' for i in range(6)) + "</span>"
def fault(o):
    f = wrongs(o); clean = f in ("none", "0 routing violations") or o["stage"] == "accepted"; f = {"none": "no violation at this stage", "no result after its clock tree stored": "timing not evaluated"}.get(f, f)
    return f'<span class="{"fine" if clean else "open" if f.startswith("timing not") or o["stage"] == "floorplan" else "wrong"}">{e(f)}</span>'
def label(o): return o["key"].replace("band0", "band, even").replace("band1", "band, odd").replace("_c3", "")
def card(o):
    facts = " · ".join(x for x in (f"{o['cells']:,} cells" if o.get("cells") else "", f"{clock_of(o)} MHz" if clock_of(o) else "") if x)
    return (f'<figure><button type="button" data-p="img/layouts/{o["key"]}.png" data-n="{e(label(o))}" aria-label="Show the layout of {e(label(o))} large"><img src="img/layouts/small/{o["key"]}.webp" alt="Layout of {e(label(o))}" loading="lazy"></button>'
            f'<figcaption><strong>{e(label(o))}</strong><small>{e(o["what"])}</small><span class="st">{track(o["stage"])}{e(WORDS[o["stage"]])}</span>{fault(o)}<small>{e(facts)}</small>{"<small>" + ("By another agent, 26 December; its GDS file was read again here" if o["key"] in JOINTS else "As reported by another agent, 26 December" if o["key"] in TOLD else "By another agent, 26 December") + "</small>" if o["key"] in OTHER else ""}</figcaption></figure>')
def overview(p, title, text): return f'<h3>{title}</h3><p>{text}</p><div class="sc"><button type="button" class="wide" data-p="img/layouts/{p}.png" data-n="{title}"><img src="img/layouts/{p}.png" alt="{title}"></button></div>'
groups = list(dict.fromkeys(o["group"] for o in ST))
CHANNEL = f"""<section class="w fig"><h2>Every layout in the stage it has reached</h2>
<p>{count("accepted")} blocks have passed every check, {count("routed")} more are routed without a routing violation; what they still miss stands below each of them. {PART}, {count("clock tree")} have their clock tree{PLACED}. {NUM[len(OTHER)]} blocks were brought to their stage by another agent on 26 December; {NUM[len(TOLD)].lower()} of them stand here as reported, because their runs are not in the repository. Violations are shown as they are; before the routing they are normal, and the later steps repair most of them.</p>
<div class="key"><span>{track("clock tree")}six steps: placed, clock tree, global routing, detailed routing, routed, accepted</span></div>
{overview("01_channel", "HBF base die: one of 16 flash channels", "2.49 × 0.64 mm. Choose a picture to see it large.")}
{overview("02_npu_strip", "NPU: one of 64 flash channels", "7.9 × 0.65 mm. The base die came first, so little is accepted here yet: the small register block at this end of the link, the SwiGLU lanes and the sums over the experts, and, outside this strip, the FP8 row.")}
{overview("03_die", "The whole base die and one strip of it", "11 × 16 mm. A drawing that puts every block in its place. Coloured wires are real layouts, blue areas are outlines from the floor plan.")}
{overview("04_npu_die", "The compute die, one of two", "33 × 26 mm. A plan at the real sizes, not a layout.")}</section>"""
def plan(p, title, text): return f'<figure><button type="button" data-p="img/floorplan_{p}.png" data-n="{title}" aria-label="Show the floor plan: {title}, large"><img src="img/layouts/small/floorplan_{p}.webp" alt="Floor plan: {title}" loading="lazy"></button><figcaption><strong>{title}</strong><small>{text}</small></figcaption></figure>'
FLOOR = f"""<section class="w fig"><h2>Floor plans with the outlines the layouts really have</h2>
<p>Both floor plans were compared with every layout on 26 December. Base die: plan and layouts agree, all 45,341 pins of a channel are where the plan wants them, and 58 % of the die is free. Compute die: the drawn plan is out of date. The channel strip came out 207 µm shorter and 8 µm wider than drawn, the attention tile 249 µm narrower and 17 µm higher. With the real outlines nothing overlaps, every planned block has a place and a third of the die stays free.</p>
<p>Open are the wires of the network over the attention tiles: the rule check of the process kit wants them farther apart than the plan has them. And 13,077 of the 66,108 wires between the parts of a channel strip end beside their partner; the scripts are repaired, five blocks have to be laid out again. Choose a picture to see it large, with a list of its blocks, their stage and their violations.</p>
<div class="cards">{plan("npu_die", "Compute die", "33 × 26 mm, one of two. Hatched: planned, no layout yet")}{plan("npu_strip", "Channel strip of the compute die", "0.65 × 7.95 mm, 32 on the die")}{plan("attention_tile", "Attention tile", "1.88 × 1.27 mm, 64 on the die")}{plan("base_die", "Base die of the flash stack", "10.98 × 16.00 mm")}{plan("base_channel", "One flash channel of the base die", "0.64 × 2.49 mm, 16 on the die")}</div></section>"""
CARDS = f"""<section class="w fig"><h2>Each block by itself</h2>
<p>Cells of placed blocks: blue logic, orange registers, green repeaters, black clock tree, grey memories. Routed blocks show their metal. A clock with ≈ is an estimate; two values are typical and slow conditions of a finished layout.</p>
{"".join(f'<h3>{e(g)}</h3><div class="cards">{"".join(card(o) for o in ST if o["group"] == g)}</div>' for g in groups)}</section>"""
SCRIPT = """<dialog id="big"><form method="dialog"><strong></strong><button aria-label="Close">Close</button></form><div><img alt=""></div></dialog>
<script>const d=document.getElementById("big"),im=d.querySelector("img"),n=d.querySelector("strong");document.querySelectorAll("button[data-p]").forEach(b=>b.onclick=()=>{im.src=b.dataset.p;im.alt="Layout of "+b.dataset.n;n.textContent=b.dataset.n;d.showModal()});d.onclick=e=>{if(e.target===d)d.close()}</script>"""
page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Block status</title>
<meta name="search" content="State of every block of a chip design with an NPU, HBM4 and HBF stacks, drawn as a tree from the package down to the hard macros. For each block it shows whether the RTL is written, the tests pass, planted faults are found and the layout is finished, with what is still open. A status board or progress tree of a design hierarchy.">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Literata:opsz,wght@7..72,400;7..72,600&display=swap">
<style>
:root{{--mem:light-dark(#86aed3,#3f6f9b);--good:light-dark(#00632f,#5fd08a);color-scheme:light dark;--bg:light-dark(#fff,#0f1217);--ink:light-dark(#10131a,#eceef2);--soft:light-dark(#5a6170,#a3abba);--line:light-dark(#d9dde4,#2b313c);--blue:light-dark(#0b4f8a,#6fb1ea);--red:light-dark(#c1121f,#ff6b72);--band:light-dark(#0b4f8a,#0a2f52);--tint:light-dark(#eaf1f8,#17202c)}}
:root[data-theme=light]{{color-scheme:light}}:root[data-theme=dark]{{color-scheme:dark}}
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.4 Literata,Georgia,serif;overflow-x:clip}}
header{{background:var(--band);color:#fff;padding:34px 0 30px}}
.w{{max-width:1240px;margin:auto;padding:0 20px}}
h1{{font-size:clamp(30px,4.4vw,46px);line-height:1.08;font-weight:600;margin:0 0 10px;max-width:22ch;text-wrap:balance}}
header p{{margin:0 0 22px;max-width:66ch}}
.bar{{display:grid;grid-template-columns:190px 1fr;gap:14px;align-items:center;margin-top:8px}}
.bar>div{{display:flex;gap:2px;height:30px}}
.bar>div>span{{display:grid;place-items:center;font-weight:600;min-width:26px}}
.bar .ok{{background:#fff;color:#0b4f8a}}.bar .go{{background:repeating-linear-gradient(135deg,#fff 0 3px,#8db8de 3px 7px);color:#0a2f52;text-shadow:0 0 4px #fff,0 0 4px #fff,0 0 4px #fff}}
.bar .no{{border:1.5px solid #a9c8e4;color:#fff}}.bar .bad{{background:#c1121f;color:#fff}}
.key{{display:flex;flex-wrap:wrap;gap:6px 22px;padding:16px 0 12px;color:var(--soft);font-size:15px}}.key span{{display:flex;align-items:center;gap:7px}}
.h,.r{{display:grid;grid-template-columns:minmax(0,2.5fr) repeat(4,minmax(0,1fr)) minmax(0,2.6fr);gap:0 14px}}
.h{{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:2px solid var(--ink);padding:9px 0;font-size:14px;font-weight:600;line-height:1.2;align-items:end}}
.r{{position:relative;border-bottom:1px solid var(--line);padding:8px 0;--i:22px}}
.b{{padding-left:calc(var(--n)*var(--i) + 1px)}}.b strong{{font-weight:600;display:block}}
code{{font:13px/1.35 ui-monospace,Menlo,Consolas,monospace;color:var(--soft);overflow-wrap:anywhere;display:block}}
.p code{{padding-left:19px}}.v0 strong,.v1 strong{{font-size:20px}}.v1{{background:var(--tint)}}.v2 strong{{font-size:17px}}.v5 strong,.v4 strong{{font-weight:400}}
.s{{display:flex;gap:7px;align-items:baseline;font-size:15px}}.n{{font-size:14.5px;color:var(--soft)}}
b{{flex:none;width:13px;height:13px;border-radius:50%;border:2px solid var(--blue);position:relative;top:2px}}
b.ok{{background:var(--blue)}}b.go{{background:linear-gradient(90deg,var(--blue) 50%,transparent 50%)}}
b.off{{border:0;height:3px;border-radius:0;background:var(--soft);top:-3px}}
b.bad{{border:0;border-radius:0;background:linear-gradient(45deg,transparent 40%,var(--red) 40% 60%,transparent 60%),linear-gradient(-45deg,transparent 40%,var(--red) 40% 60%,transparent 60%)}}
.r>i{{position:absolute;left:calc(var(--k)*var(--i) + 7px);border-left:1.5px solid var(--blue);opacity:.55;top:0;bottom:-1px}}
.r>i.l{{bottom:auto;height:20px}}.r>i.t::after,.r>i.l::after{{content:"";position:absolute;left:0;top:19px;width:10px;border-top:1.5px solid var(--blue)}}
.r>i.d{{top:32px}}.v0>i.d,.v1>i.d{{top:36px}}
.w.fig{{padding-top:26px}}.fig h2{{font-size:26px;line-height:1.15;margin:0 0 6px;font-weight:600}}.fig p{{max-width:72ch;margin:0 0 14px}}
.sc{{overflow-x:auto}}.fig h3{{font-size:19px;margin:22px 0 4px;font-weight:600}}
button{{font:inherit;color:inherit;background:none;border:0;padding:0;cursor:zoom-in}}button:focus-visible{{outline:3px solid var(--blue);outline-offset:2px}}.wide{{display:block;width:100%;min-width:900px}}.wide img{{display:block;width:100%;background:#fff}}
.cards{{display:grid;grid-template-columns:repeat(auto-fill,minmax(212px,1fr));gap:26px 22px;align-items:start;margin-top:12px}}.cards figure{{margin:0}}.cards button{{display:grid;place-items:center;width:100%;height:170px;background:#fff;border:1px solid var(--line);padding:8px}}.cards img{{max-width:100%;max-height:152px;display:block}}
.cards figcaption{{font-size:14.5px;line-height:1.35;margin-top:8px;display:grid;gap:2px}}.cards strong{{font:600 14px/1.3 ui-monospace,Menlo,Consolas,monospace;overflow-wrap:anywhere}}.cards small{{font-size:14px;color:var(--soft)}}.st{{display:flex;gap:8px;align-items:center;flex-wrap:wrap}}
.tr{{display:inline-flex;gap:2px;flex:none}}.tr i{{width:13px;height:7px;border-radius:2px;background:var(--line)}}.tr .on{{background:var(--blue)}}.tr.acc .on{{background:var(--good)}}.fine{{color:var(--good)}}.wrong{{color:var(--red);font-weight:600}}.open{{color:var(--soft)}}
dialog{{border:0;padding:0;width:min(96vw,1700px);max-height:94vh;background:#fff;color:#10131a}}dialog::backdrop{{background:rgb(0 0 0/.6)}}dialog form{{display:flex;justify-content:space-between;align-items:center;padding:10px 16px;border-bottom:1px solid #d9dde4;position:sticky;top:0;background:#fff}}dialog form button{{cursor:pointer;text-decoration:underline;padding:6px}}dialog div{{overflow:auto;max-height:calc(94vh - 56px)}}dialog img{{display:block;max-width:none;margin:auto}}
.ph,.pr{{display:grid;grid-template-columns:minmax(0,1.5fr) repeat(3,minmax(0,1fr));gap:0 26px;align-items:center;border-bottom:1px solid var(--line);padding:7px 0}}.ph{{border-bottom:2px solid var(--ink);font-size:14px;font-weight:600}}
.pr>div{{display:grid;grid-template-columns:1fr 112px;gap:10px;align-items:center;font-size:15px;font-variant-numeric:tabular-nums}}.pr>div>span:only-child{{grid-column:1/-1}}.pr em{{font-style:normal;color:var(--soft)}}
.pr .pb{{display:block;font-size:16px}}.pb strong{{font-weight:600;display:block;line-height:1.25}}.pb small{{font-size:14px;color:var(--soft);display:flex;gap:7px;align-items:baseline}}.pb small b{{width:11px;height:11px;top:1px}}
.ck{{position:relative;height:18px}}.ck::before{{content:"";position:absolute;left:0;right:0;top:8.5px;border-top:1px solid var(--line)}}.ck i{{position:absolute}}.ck .aim{{top:0;bottom:0;border-left:1.5px dashed var(--ink)}}.ck .ln{{top:8px;height:2px;background:var(--blue);opacity:.5}}
.ck .ty,.ck .sl,.dty,.dsl{{width:11px;height:11px;border-radius:50%;background:var(--blue);box-shadow:0 0 0 2px var(--bg)}}.ck .ty,.ck .sl{{top:3.5px;margin-left:-5.5px}}.ck .sl,.dsl{{background:var(--bg);border:2px solid var(--blue)}}.ck .miss,.dty.miss{{background:var(--red)}}
.ba{{display:flex;gap:2px;height:14px}}.ba i:last-child{{border-radius:0 4px 4px 0}}.lo{{background:var(--blue)}}.me{{background:var(--mem)}}.me.up{{background:repeating-linear-gradient(135deg,var(--mem) 0 4px,transparent 4px 7px)}}.sw{{width:22px;height:12px;border-radius:2px;display:inline-block}}.dty,.dsl{{display:inline-block}}
.sum{{background:var(--tint);font-weight:600}}.sum em{{font-weight:400}}.fig .fn{{font-size:14.5px;color:var(--soft);margin:12px 0 0}}.fig .key{{padding:2px 0 10px}}
footer{{color:var(--soft);font-size:15px;padding:22px 0 50px}}footer p{{max-width:72ch;margin:0 0 8px}}
@media(max-width:1000px){{.h,.r{{grid-template-columns:minmax(0,2.3fr) repeat(4,minmax(0,1fr))}}.h .n{{display:none}}.r .n{{grid-column:1/-1;padding-left:calc(var(--n)*var(--i))}}.p .n{{padding-left:calc(var(--n)*var(--i) + 19px)}}.r .n:empty{{display:none}}}}
@media(max-width:860px){{.ph{{display:none}}.pr{{grid-template-columns:1fr;gap:5px;padding:11px 0}}.pr>div:not(.pb){{grid-template-columns:52px 1fr 104px}}.pr>div:not(.pb)::before{{content:attr(data-l);font-size:14px;color:var(--soft)}}.pr>div>span:only-child{{grid-column:2/-1}}}}
@media(max-width:620px){{.w{{padding:0 14px}}.bar{{grid-template-columns:1fr;gap:3px}}.h{{display:none}}.r{{grid-template-columns:repeat(2,minmax(0,1fr));gap:2px 10px;--i:13px;padding:10px 0}}.b{{grid-column:1/-1}}.r .s{{grid-column:1/-1;margin-left:calc(var(--n)*var(--i))}}.p .s{{margin-left:calc(var(--n)*var(--i) + 19px)}}.r .s:empty{{display:none}}.r .s::before{{content:attr(data-l);width:11.2em;font-size:14px;color:var(--soft)}}}}
</style></head><body>
<header><div class="w"><h1>{HEAD}</h1><p>NPU with HBM4 and HBF, {len(B)} blocks from the package down to the hard macros. The bars count them; one with several layouts is done only when all of them are. State of {TIME}.</p>
{"".join(bar(*x) for x in bars)}</div></header>
<main>{CHANNEL}{FLOOR}
{CARDS}{ppa()}<div class="w fig"><h2>Every block, from the package down</h2><div class="key"><span><b class="ok"></b>done</span><span><b class="go"></b>under way</span><span><b class="no"></b>not started</span><span><b class="bad"></b>failed, being changed</span><span><b class="off"></b>a model or put aside</span></div>
<div class="h"><div>Block</div>{"".join(f"<div>{e(c)}</div>" for c, _ in COLS)}<div class="n" style="color:inherit;font-size:14px">What is open</div></div>
{"".join(rows)}</div><div class="w">
<footer><p>Planted faults: one fault at a time is put into the circuit on purpose, and the tests have to notice it.</p>
<p>A layout counts as done when it has no routing violations, reaches 1 GHz under typical conditions, and keeps its limits for early signals and slow edges. Under slow conditions most finished blocks reach 669 to 870 MHz; only the command unit, the sideband registers and the keeper of the link stay above 1,000.</p></footer></div></main>{SCRIPT}</body></html>"""
open("index.html", "w").write(page)
SY = {"ok": "●", "go": "◐", "no": "○", "bad": "✕", "off": "–"}
def cell(x, w, words=True): return ((SY[x[0]] + (" " + x[1] if words else "")) if x else "").ljust(w)
t = [f"{'Block':<42}{'RTL':<5}{'Tests':<24}Layout, 7 nm"]
for i, b in enumerate(B):
    g = lines(i); pre = "".join("│ " if on else "  " for on in g[:-1]) + (("├ " if g[-1] else "└ ") if b[0] else "")
    assert len(pre + b[1]) < 46, b[1]
    t.append(((pre + b[1]).ljust(42) + cell(b[3], 5, False) + cell(b[4], 24) + cell(b[6], 1)).rstrip())
open("tree.txt", "w").write("\n".join(t) + "\n"); print("\n".join(t)); print({c: n for c, n, _ in bars}, len(B))

# the same as Markdown, for a place that shows no HTML
def md(x): return f"{SY2[x[0]]} {x[1]}".strip() if x else ""
SY2 = {"ok": "🟢", "go": "🟡", "no": "⚪", "bad": "🔴", "off": "➖"}
m = ["# State of every block", "", f"From the package down to the hard macros. State of {TIME}. 🟢 done · 🟡 under way · ⚪ not started · 🔴 failed, being changed · ➖ a model on purpose, or put aside", "",
     "Planted faults: one fault at a time is put into the circuit on purpose, and the tests have to notice it. A layout counts as done when it has no routing violations, reaches 1 GHz under typical conditions, and keeps its limits for early signals and slow edges;",
     "under slow conditions most finished blocks reach 669 to 870 MHz. [block_status.html](block_status.html) is the same as a page of its own.", "",
     "| Block | Module | RTL | Tests | Planted faults found | Layout, 7 nm | What is open |", "|---|---|---|---|---|---|---|"]
for lv, name, mod, rtl, tests, faults, lay, note in B:
    n = f"**{name}**" if lv < 3 else name
    m.append(f"| {'&emsp;' * lv}{n} | {' '.join(f'`{x}`' for x in mod.split()) if mod and 'model' not in mod else mod} | {md(rtl)} | {md(tests)} | {md(faults)} | {md(lay)} | {note} |")
open("block_status.md", "w").write("\n".join(m) + "\n")
