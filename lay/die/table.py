#!/usr/bin/env python3
"""Areas and power of the die as a table: out/table.txt and out/table.json.

  python3 table.py            after build.py; takes the newest finished run of every block

Areas come from the places in out/die.json. Power is what the sign-off of each layout reports at TT (0.70 V, 25 C) and 1 GHz: "busy" with
half of the input bits changing in every cycle, "idle" with inputs that stand still. At 3.07 TB/s per stack every channel moves 192 GB/s
in words of 256 bytes, so 75 % of the cycles are busy: idle + 0.75 x (busy - idle). What has no finished layout stands apart, with the
early estimate of flow/quick.py (plan/quick.json) if there is one: another activity (the flow's standard one), so it is not added up.
"""
import json
import re
import sys
from pathlib import Path

LAY = Path("$S/lay"); OUT = LAY / "die/out"
sys.path.insert(0, str(LAY / "flow")); sys.dont_write_bytecode = True
import lay

DUTY = 3.07e12 / 16 / 256e9
die = json.loads((OUT / "die.json").read_text()); W, H = die["die"]
plan = json.loads((LAY / "plan/channel.json").read_text())
used = json.loads((LAY / "die/runs.json").read_text())


def newest(block):
    """The newest run of a block that is through, without those that only try something."""
    runs = [p.parent for p in (LAY / "runs").glob(f"{block}_asap7_*/state") if p.read_text().startswith("done") and lay.rows(p.parent.name).get("power_busy_mw") and not p.parent.name.endswith((".check", "_syn"))]
    return max(runs, key=lambda r: (r / "signoff_TT.txt").stat().st_mtime).name if runs else None


out = []; say = out.append
say("Area of the die"); say(f"  {'':46s}{'mm2':>8s}{'% of the die':>14s}")
ring = 2 * 22 * (W + H - 44) / 1e6                              # seal ring and the edge outside it: 22 um
area = dict(die["area_mm2"]); area["seal ring and edge"] = round(ring, 3)
free = W * H / 1e6 - sum(area.values()); area["free"] = round(free, 2)
for k, a in sorted(area.items(), key=lambda x: (x[0] == "free", -x[1])): say(f"  {k:46s}{a:8.2f}{100 * a / (W * H / 1e6):14.1f}")
say(f"  {'die':46s}{W * H / 1e6:8.2f}{100.0:14.1f}")
sw, sh = plan["strip"]["width"], plan["strip"]["height"]
blocks = {n: b["width"] * b["height"] / 1e6 for n, b in plan["blocks"].items()}
say(f"\nOne strip, {sw} x {sh} um = {sw * sh / 1e6:.3f} mm2"); say(f"  {'':46s}{'mm2':>8s}{'% of the strip':>14s}")
for n, a in sorted(blocks.items(), key=lambda x: -x[1]): say(f"  {n:46s}{a:8.3f}{100 * a / (sw * sh / 1e6):14.1f}")
say(f"  {'between the blocks: wires, clock, free':46s}{sw * sh / 1e6 - sum(blocks.values()):8.3f}{100 - 100 * sum(blocks.values()) / (sw * sh / 1e6):14.1f}")

say(f"\nPower at TT 0.70 V, 1 GHz (reference clock 200 MHz), mW; load = {100 * DUTY:.0f} % of the cycles busy")
say(f"  {'part':28s}{'number':>7s}{'busy':>9s}{'idle':>9s}{'at load, all':>14s}  run")
total, missing, power = 0.0, [], {}
def line(name, n, run):
    global total
    r = lay.rows(run) if run else {}
    if "power_busy_mw" not in r: missing.append(name); return
    scale = 0.2 / (1000 / r.get("check_ps_TT", 1000)) if name == "hbf_die_aon" else 1.0      # its clock is 200 MHz at most
    b, i = r["power_busy_mw"] * scale, r["power_idle_mw"] * scale; p = n * (i + DUTY * (b - i)); total += p
    power[name] = dict(number=n, busy_mw=round(b, 2), idle_mw=round(i, 2), load_all_mw=round(p, 1), run=run)
    say(f"  {name:28s}{n:7d}{b:9.2f}{i:9.2f}{p:14.1f}  {run}")
for name, n in (("hbf_die_aon", 1), ("hbf_die_band_0", 4), ("hbf_die_band_1", 4), ("hbf_die_pins", 128)): line(name, n, used.get(name))
if used.get("hbf_base_die_ch"): line("hbf_base_die_ch", 16, used["hbf_base_die_ch"])
else:
    for n in blocks: line(n, 16, newest(n))
say(f"  {'sum of these':28s}{'':25s}{total:14.1f}")
quick = json.loads((LAY / "plan/quick.json").read_text()); order = ["synthesis", "placement", "clock tree", "global routing"]; early = {}
for name in list(missing):
    n = 16 if name in blocks else {"hbf_die_aon": 1, "hbf_die_pins": 128}.get(name, 4)
    b = [q for q in quick["blocks"] if q["block"] == name.removesuffix("_0").removesuffix("_1") and (not name.startswith("hbf_die_band") or f"_ODD{name[-1]}_" in q["run"])]
    if not b: continue
    q = max(b, key=lambda q: order.index(q["step"])); early[name] = dict(number=n, mw=round(q["mw"], 2), after=q["step"], run=q["run"]); missing.remove(name)
if early:
    say("\n  Without a finished layout: early estimate, mW at the block's own clock, standard activity; typical error " +
        ", ".join(f"{s} {100 * quick['factors'][s]['mw']['error_median']:.0f} %" for s in order if s in quick["factors"]))
    for k, e in early.items(): say(f"  {k:28s}{e['number']:7d}{e['mw']:9.2f}{'':9s}{e['number'] * e['mw']:14.1f}  after {e['after']}, {e['run']}")
if missing: say("  neither layout nor estimate: " + ", ".join(missing))
(OUT / "table.txt").write_text("\n".join(out) + "\n"); print("\n".join(out))
json.dump(dict(area_mm2=area, strip_mm2=blocks, power=power, sum_mw=round(total, 1), estimated=early, without_layout=missing), open(OUT / "table.json", "w"), indent=1)
