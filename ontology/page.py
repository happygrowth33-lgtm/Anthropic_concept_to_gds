#!/usr/bin/env python3
"""Build the visual page from the ontology and the result files.

  python ontology/build.py && python ontology/page.py      writes ontology/index.html

page.html is the template. [[id]] or [[id:format]] in it is the value of that metric, so a
number in the text cannot drift from the run it came from. /*DATA*/ takes everything the
charts draw.
"""
import base64
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RES = ROOT / "results"

graph = json.loads((HERE / "graph.json").read_text())
obj = {o["id"]: o for o in graph["objects"]}
load = lambda name: json.loads((RES / name).read_text())
sys.path.insert(0, str(ROOT / "model"))
from explore import NAND, ROWS                  # noqa: E402


def pick(rows, **want):
    got = [r for r in rows if all(r.get(k) == v for k, v in want.items())]
    assert len(got) == 1, (want, len(got))
    return got[0]


# ------------------------------------------------------------------- roofline
roof = [dict(tok=r["tokens"], x=round(r["stack_tflops"] / (r["hbf_gbs"] * 0.016), 3), y=r["stack_tflops"], bw=round(r["hbf_gbs"] * 0.016, 3))
        for r in load("m4_ROWS32_roof.json")]
explore = load("explore.json")
base = [{k: r[k] for k in ("n", "nand", "util", "stack_tbs", "tok_s_user", "tok_s", "roof_user", "step_ms", "watt", "memory_watt", "mj_token", "hbf_stack_watt")}
        for r in explore if (r["hbf"], r["hbm"], r["f8"], r["ctx"]) == (4, 8, 2.5, 294)]
space = [[r["hbf"], r["hbm"], r["f8"], r["n"], r["nand"], r["tok_s_user"], r["tok_s"], r["util"], r["memory_watt"], r["mj_token"], int(bool(r.get("pareto")))]
         for r in explore if not r["fails"] and r["ctx"] == 294]
dropped = {}
for r in explore:
    for f in r["fails"]:
        dropped[f] = dropped.get(f, 0) + 1

# ---------------------------------------------------- one channel over time, 5 us means
def trace(att, stage):
    r = pick(load("m4_ROWS2_HA_W17_gap_a.json"), att=att, stage=stage)
    rows = r["trace"]
    n = 5
    return dict(tbs=r["stack_tbs"], us=len(rows), dt=n, rows=[[round(sum(x[k] for x in rows[i:i + n]) / len(rows[i:i + n])) for k in range(4)] for i in range(0, len(rows), n)])


# ------------------------------------------------------------------ layouts
IMG = ROOT / "ontology/img"
shots = []
for name, block, node, clock in (("lane7", "hbf_rd_lane", "asap7", 1000), ("lane2", "hbf_rd_lane", "gt2n", 900),
                                 ("fp47", "pe_row_fp4", "asap7", 1000), ("fp42", "pe_row_fp4", "gt2n", 1000)):
    f = IMG / f"{name}.webp"
    if f.exists():
        d = pick(load("layout.json"), block=block, node=node, clock_ps=clock)
        shots.append(dict(id=name, block=block, node=node, side=round(d["die_um2"] ** 0.5, 1), cells=d["cells"], tt=d["fmax_mhz_TT"], ss=d.get("fmax_mhz_SS"),
                          mw=d["power_busy_mw"], drc=d["route_drc"], src="data:image/webp;base64," + base64.b64encode(f.read_bytes()).decode()))

# evidence files are linked to the repository this copy was cloned from
url = subprocess.run(["git", "-C", ROOT, "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
repo = re.search(r"github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
repo = f"https://github.com/{repo[1]}" if repo else None

keep = {"source": ("name", "url", "read", "gave"), "decision": ("name", "by", "at", "quote", "effect", "before", "after", "moved"),
        "requirement": ("name", "why", "formula", "target", "unit", "status", "derived_from", "changed_by", "satisfied_by"),
        "component": ("name", "does", "state", "changed_by"), "scenario": ("name", "origin", "tr_us", "planes", "derived_from"),
        "metric": ("name", "unit", "basis", "value", "target", "ok", "measures", "under", "evidence", "reference", "below", "file"),
        "verification": ("name", "command", "found")}
data = dict(obj={t: [{"id": o["id"], **{k: o[k] for k in ks + ("short",) if k in o}} for o in graph["objects"] if o["type"] == t] for t, ks in keep.items()},
            nand={k: round(v * 0.016, 3) for k, v in NAND.items()}, peak=round(ROWS * 512 * 2 / 1e3, 1),      # TB/s per stack; TFLOPS per stack at 1 GHz
            repo=repo, roof=roof, base=base, space=space, dropped=dropped, designs=sum(r["ctx"] == 294 for r in explore),
            off=trace(0.235, 0), on=trace(0.235, 1), shots=shots)


def value(m):
    o = obj[m[1]]
    if o.get("value") is None:
        sys.exit(f"page.html uses {m[1]}, which has no value")
    return format(o["value"], m[2] or "g")


html = (HERE / "page.html").read_text()
html = re.sub(r"\[\[(\w+)(?::([^\]]+))?\]\]", value, html)
html = html.replace("/*DATA*/", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
(HERE / "index.html").write_text(html)
print(f"ontology/index.html {len(html) / 1024:.0f} KB, {len(space)} designs drawn, {len(shots)} layouts")
