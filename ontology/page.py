#!/usr/bin/env python3
"""Build the visual page from the ontology and the result files.

  python ontology/build.py && python ontology/page.py      writes ontology/index.html

page.html is the template. [[id]] or [[id:format]] in it is the value of that metric or of an
entry of TEXT, so a number in the text cannot drift from the run it came from. /*DATA*/ takes everything the
charts draw.
"""
import base64
import html as web
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RES = ROOT / "results"

graph = json.loads((HERE / "graph.json").read_text())
for o in graph["objects"]:                        # the page shows a value that only compares beside the ones that count
    if o["type"] == "metric":
        o["reference"], o["measures"] = bool(o.get("compares")), o.get("measures", []) + o.get("compares", [])
obj = {o["id"]: o for o in graph["objects"]}
load = lambda name: json.loads((RES / name).read_text())
sys.path.insert(0, str(ROOT / "model"))
from explore import HBF_GB, NAND, PE, PE_MACS, PJ_HBF, PJ_WIRE   # noqa: E402
from package_model import F8, MODELS, roof_points   # noqa: E402


def pick(rows, **want):
    got = [r for r in rows if all(r.get(k) == v for k, v in want.items())]
    assert len(got) == 1, (want, len(got))
    return got[0]


# ------------------------------------------------------------------- roofline
roof = {m: roof_points(m) for m in MODELS}
explore = load("explore.json")
base = [{k: r[k] for k in ("model", "n", "nand", "split", "pins", "fails", "hbf_fill", "hbm_need", "util", "stack_tbs", "tok_s_user", "tok_s", "roof_user", "step_ms", "watt", "memory_watt", "mj_token", "hbf_stack_watt", "fp4_pflops")}
        for r in explore if (r["hbf"], r["hbm"], r["f8"], r["ctx"]) == (4, 8, F8, 294)]
space = {m: [[[r["hbf"], r["hbm"], r["f8"], r["n"], r["nand"], r["tok_s_user"], r["tok_s"], r["util"], r["memory_watt"], r["pins"], int(bool(r.get("pareto")))]
              for r in explore if not r["fails"] and r["ctx"] == 294 and r["model"] == m and r["split"] == s] for s in (0, 1)] for m in MODELS}
# published serving speeds: M4 report, section 3; DeepSeek's decode chart, 128 requests per GPU
PUB = {"m4": ("1,589", "Ascend 950DT, 100 tok/s per user"), "v41f": ("about 23,900", "decode only on 64 NVIDIA GPUs, 187 tok/s per user, context 131K")}
# HBF holds the experts, what else a model keeps there, and the part of the key/value cache that is not in HBM, for 128 requests of 294K tokens
models = {k: dict(gb=round(m.model_b / 1e9), extra=round(m.flash_extra / 1e9), stacks=-int(-(m.model_b + m.flash_extra + 128 * m.kv_flash(294)) // (HBF_GB * 1e9)),
                  fixed=round(m.fixed_w / 1e9, 1), kv=round(m.kv(294) / 1e9, 2), kvf=round(m.kv_flash(294) / 1e9, 3),
                  room=int((4 * HBF_GB * 1e9 - m.model_b - m.flash_extra) // m.kv_flash(294)) if m.kv_flash(294) else None, qtok=m.qtok, topk=m.topk, accept=m.accept, slot=round(m.model_b / m.experts / 1e9, 3), pub=PUB[k]) for k, m in MODELS.items()}
small = {k: min((r for r in explore if (r["model"], r["n"], r["nand"], r["ctx"], r["f8"], r["split"]) == (k, 128, "2us", 294, F8, 0) and not r["fails"]), key=lambda r: (r["interposer"], r["hbf"] + r["hbm"]))
         for k in MODELS}
dropped = {}                                      # reason: HBF or HBM too small, no room at the die edge or on the compute dies
for r in explore:
    for f in r["fails"] if r["split"] == 0 else ():
        f = f[:3] if f[:3] in ("HBF", "HBM") else "area" if f == "compute die area" else "edge"
        dropped[f] = dropped.get(f, 0) + 1

# ---------------------------------------------------- what heat allows for hours: W in the flash and in the base die of a stack
heat = load("heat.json")
hours, die = heat["headline_tbs"]["16 dies"], heat["ladder"]["base_die_w"]
hot = dict(tbs=hours, flash=hours * 8 * PJ_HBF, die=die["rest"] + hours * die["per_tbs"])
assert heat["section"]["2.4 pJ/bit"]["tbs"] < 3.072 / 2 and 0.17 < hours / 3.072 < 0.23, "page.html says less than half and about a fifth"

# ---------------------------------------------------- one channel over time, 5 us means
def trace(att, stage):
    r = pick(load("m4_ROWS2_HA_W17_gap_a.json"), att=att, stage=stage)
    rows = r["trace"]
    n = 5
    return dict(tbs=r["stack_tbs"], us=len(rows), dt=n, rows=[[round(sum(x[k] for x in rows[i:i + n]) / len(rows[i:i + n])) for k in range(4)] for i in range(0, len(rows), n)])


# ------------------------------------------------------------------ layouts
IMG = ROOT / "ontology/img"
shots = []
runs = [dict(r, variant=r.get("variant", "")) for r in load("layout.json")]
for name, title, block, node, clock, variant in (("lane7", "Read lane, 7 nm", "hbf_rd_lane", "asap7", 1000, ""),
                                                 ("fp47", "FP4 row with clock gates, 7 nm", "pe_row_fp4", "asap7", 800, "cg_hard"),
                                                 ("fp87", "FP8 row with clock gates, 7 nm", "fp8_row", "asap7", 860, "cg"),
                                                 ("lane2", "Read lane, 2 nm", "hbf_rd_lane", "gt2n", 900, ""),
                                                 ("fp42", "FP4 row, first version, 2 nm", "pe_row_fp4", "gt2n", 1000, "")):
    f = IMG / f"{name}.webp"
    if f.exists():
        d = pick(runs, block=block, node=node, clock_ps=clock, variant=variant)
        shots.append(dict(id=name, title=title, side=round(d["die_um2"] ** 0.5, 1), cells=d["cells"], tt=d["fmax_mhz_TT"], ss=d.get("fmax_mhz_SS"),
                          mw=d["power_busy_mw"] * clock / 1000, drc=d["route_drc"], src="data:image/webp;base64," + base64.b64encode(f.read_bytes()).decode()))

# evidence files are linked to the repository this copy was cloned from
url = subprocess.run(["git", "-C", ROOT, "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
repo = re.search(r"github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
repo = f"https://github.com/{repo[1]}" if repo else None
HOME = "https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds"
if repo and repo.lower() == HOME.lower(): repo = HOME      # GitHub takes both spellings; the page shall come out the same from every clone

keep = {"source": ("name", "url", "read", "gave"), "decision": ("name", "by", "at", "quote", "quote_en", "effect", "before", "after", "moved", "open"),
        "requirement": ("name", "why", "formula", "target", "unit", "status", "because", "older", "derived_from", "changed_by", "waits_for", "satisfied_by"),
        "component": ("name", "does", "state", "changed_by"), "scenario": ("name", "origin", "tr_us", "planes", "derived_from"), "load": ("name",), "workload": ("name",),
        "metric": ("name", "unit", "basis", "value", "target", "ok", "state", "pending", "measures", "under", "evidence", "reference", "below", "file"),
        "verification": ("name", "command", "found")}
data = dict(obj={t: [{"id": o["id"], **{k: o[k] for k in ks + ("short",) if o.get(k) not in (None, [])}} for o in graph["objects"] if o["type"] == t] for t, ks in keep.items()},
            nand={k: round(v * 0.016, 3) for k, v in NAND.items()}, peak=round(PE * PE_MACS * 2 / 1e3, 1),    # TB/s per stack; TFLOPS per stack at 1 GHz
            repo=repo, f8=F8, roof=roof, base=base, space=space, models=models, small=small, open=load("open_models.json"), stack_gb=HBF_GB, hot=hot, dropped=dropped, designs=sum((r["ctx"], r["split"]) == (294, 0) for r in explore),
            off=trace(0.235, 0), on=trace(0.235, 1), shots=shots,
            behind=load("link_slice.json"),
            link=[r | dict(spec=round(r["modules"] * r["gts"] * 6 / 1000, 3)) for r in load("link_stack.json")])      # a x64 module carries 64 lanes x 75 %


known = {o["id"] for os in data["obj"].values() for o in os}
if lost := {i for os in data["obj"].values() for o in os for k in ("under", "measures", "evidence", "derived_from", "changed_by", "waits_for", "satisfied_by") for i in o.get(k, []) if i not in known}:
    sys.exit(f"the page would not know the names of {', '.join(sorted(lost))}")

# ------------------------------------------------------------- the specification, statement by statement
sys.path.insert(0, str(HERE))
from coverage import NAMES, said   # noqa: E402
needs, count = [o for o in graph["objects"] if o["type"] == "need"], {}
for o in needs:
    for k, n in o.get("count", {}).items():
        count[k] = count.get(k, 0) + n
if not needs or not count:
    sys.exit("graph.json has no requirements of the specification: run python ontology/build.py")
SPEC = {"spec_statements": str(sum(count.values())), "spec_needs": str(len(needs)), "spec_said": said(count),
        "spec_rows": "\n".join("<tr>" + "".join(f"<td>{web.escape(str(x))}</td>" for x in (o["at"], o["text"], NAMES.get(o["state"], o["state"]) + (f": {o['why']}" if o["state"] in ("out", "part") else ""),
                                                                                      said(o.get("count", {})))) + "</tr>" for o in needs)}

TEXT = {"f8": F8, "wire_pj": PJ_WIRE, "wire_low": 0.15 / PJ_WIRE, "wire_high": 0.25 / PJ_WIRE,      # pJ per bit and mm, and how far the literature lies above it
        "heat_low": heat["lasting_tbs"]["16 dies"]["low"], "heat_high": heat["lasting_tbs"]["16 dies"]["high"],
        "burst": heat["time"]["16 dies, 3.072 TB/s, from rest"],                                       # ms until the hottest flash has 85 C
        **{f"step_{k}": pick(load("whole_step.json"), model=m, ctx=294, case="base")["step_ms"] for k, m in (("m4", "minimax-m4"), ("ds", "deepseek-v4.1-flash"))}}


def value(m):
    if m[1] in SPEC:
        return SPEC[m[1]]
    if m[1] in TEXT:
        return format(TEXT[m[1]], m[2] or "g")
    o = obj[m[1]]
    if o.get("value") is None:
        sys.exit(f"page.html uses {m[1]}, which has no value")
    if "changed after the run" in o.get("made", ""):       # build.py stops for nothing that only compares
        sys.exit(f"page.html uses {m[1]}, but {o['file']} was changed after its run")
    return format(o["value"], m[2] or "g")


html = (HERE / "page.html").read_text()
html = re.sub(r"\[\[(\w+)(?::([^\]]+))?\]\]", value, html)
html = html.replace("/*DATA*/", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
(HERE / "index.html").write_text(html)
print(f"ontology/index.html {len(html) / 1024:.0f} KB, {sum(len(k) for v in space.values() for k in v)} designs drawn, {len(shots)} layouts")
