"""Picture and numbers of a placed strip: look.py <run> <step, e.g. 3_5_place_dp> <out folder>"""
import json, os, re, subprocess, sys
from collections import Counter, defaultdict
S = "@ROOT@/lay"; run, step, out = sys.argv[1:4]; os.makedirs(out, exist_ok=True)
base = run if "/" in run else f"{S}/runs/{run}/results/asap7/hbf_base_die_ch/base"      # a run or a folder with databases
if not os.path.exists(f"{out}/{step}.done"):
    subprocess.run(["docker", "run", "--rm", "--name", "chan_look", "--memory", "1500m", "-v", f"{base}:/r:ro", "-v", f"{out}:/o", "-v", f"{S}/chan/see:/s:ro",
                    "-e", f"ODB=/r/{step}.odb", "openroad/orfs:latest", "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad", "-exit", "-no_init", "-no_splash", "/s/dump.tcl"], check=True, capture_output=True)
    open(f"{out}/{step}.done", "w").close()
P = json.load(open(f"{S}/plan/channel.json")); W, H = P["strip"]["width"], P["strip"]["height"]
blocks = P["blocks"] if isinstance(P["blocks"], list) else [dict(v, name=k) for k, v in P["blocks"].items()]
cells = [l.split(None, 4) for l in open(f"{out}/cells.txt")]
kind = lambda m: "reg" if m.startswith(("DFF", "DLL", "SDF")) else "buf" if re.match("BUF|INV|HB", m) else "logic"
zone = lambda y: ("top" if y > 2394 else "link" if y > 2092 else "route" if y > 2030 else "ctl" if y > 1788 else "turn" if y > 1737 else "mgt" if y > 1633 else "blk" if y > 1114 else "boot" if y > 890 else "dat" if y > 129 else "bottom")
area, n = defaultdict(float), Counter()
for x, y, a, m, name in cells:
    z = zone(float(y)); area[z] += float(a); n[z, kind(m)] += 1
print("zone      registers buffers  logic    um2"); [print(f"{z:8s} {n[z,'reg']:9d} {n[z,'buf']:8d} {n[z,'logic']:7d} {area[z]:7.0f}") for z in ("top", "link", "route", "ctl", "turn", "mgt", "blk", "boot", "dat", "bottom")]
nets = sorted((l.split(None, 6) for l in open(f"{out}/nets.txt")), key=lambda r: -float(r[0]))
print("wire (half the box):", round(sum(float(r[0]) for r in nets) / 1e6, 3), "m in", len(nets), "nets; longest:"); [print(f"  {float(r[0]):6.0f} um {r[1]:>4s} pins  {r[6].strip()[:90]}") for r in nets[:12]]
from PIL import Image, ImageDraw
k = 1.6; im = Image.new("RGB", (int(W * k) + 1, int(H * k) + 1), "white"); d = ImageDraw.Draw(im)
for b in blocks: d.rectangle([b["x"] * k, (H - b["y"] - b["height"]) * k, (b["x"] + b["width"]) * k, (H - b["y"]) * k], fill="#e4e4e4", outline="#888888"); d.text((b["x"] * k + 6, (H - b["y"] - b["height"]) * k + 6), b["name"], fill="#444444")
col = {"reg": "#d03020", "buf": "#2060c0", "logic": "#20a040"}
for x, y, a, m, name in sorted(cells, key=lambda c: kind(c[3]) == "reg"):
    px, py = float(x) * k, (H - float(y)) * k; d.rectangle([px, py - 0.6, px + max(0.6, float(a) / 0.27 * k), py], fill=col[kind(m)])
im.save(f"{out}/{step}.png"); print(f"{out}/{step}.png")
