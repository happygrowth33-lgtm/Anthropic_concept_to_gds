#!/usr/bin/env python3
"""Quick estimate of a block: its finished clock, power and area predicted from the state after the clock tree, an eighth of the
processor time of a whole layout.  quick.py [text] [--json file] [--fit]

How it learns: every finished layout has gone through the same steps, and OpenROAD stores clock, power and area after each of them.
For every step and quantity ONE factor (median of finished / then) is taken from all finished blocks; no curve, no gradient. The error
that is printed is honest: each block is predicted with the factor of the OTHER blocks. A new finished layout moves the factors by itself.
Clock: between registers of the block at the typical corner. Power: the flow's standard activity, not that of a real workload. "mw" is that of the
logic, "mem_mw" what the stand-ins of the memories charge for one access in every cycle, used or not: an upper limit, taken as it is."""
import glob, json, os, re, statistics as st, sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lay import HOME as LAY                                                     # the folder with runs/ and plan/
# name in the JSON, file; the last step that is there counts
STEPS = [("synthesis", "floorplan", "2_1_floorplan"), ("placement", "detailedplace", "3_5_place_dp"), ("clock tree", "cts", "4_1_cts"), ("global routing", "globalroute", "5_1_grt")]
KEYS = dict(mhz=("timing__fmax__clock:clk", 1e-6), mw=("power__total", 1e3), cell_um2=("design__instance__area__stdcell", 1), macro_um2=("design__instance__area__macros", 1), cells=("design__instance__count__stdcell", 1))


REPORT = {"synthesis": "2_floorplan_final", "placement": "3_detailed_place", "clock tree": "4_cts_final", "global routing": "5_global_route", "finish": "6_finish"}


def memories(path):
    """mW of the memories in the power table of a report (its line "Macro"); our own hard macros have no power in their timing models"""
    if not path.exists(): return 0.0
    m = re.findall(r"^ *Macro +[0-9.e+-]+ +[0-9.e+-]+ +[0-9.e+-]+ +([0-9.e+-]+) +[0-9.]+%", path.read_text(errors="replace"), re.M)
    return 1e3 * float(m[-1]) if m else 0.0


def read(run):
    """{step: {quantity: value}} of one run, "finish" among them when its layout is done"""
    out = {}
    for base in glob.glob(f"{run}/logs/*/*/base"):
        for name, js, file in [*STEPS, ("finish", "finish", "6_report")]:
            p = Path(base, file + ".json")
            if not p.exists(): continue
            try: d = json.loads(p.read_text())
            except ValueError: continue                                         # just being written
            v = {k: d[f"{js}__{key}"] * f for k, (key, f) in KEYS.items() if d.get(f"{js}__{key}")}
            if "mhz" not in v and d.get(f"{js}__timing__fmax"): v["mhz"] = d[f"{js}__timing__fmax"] * 1e-6      # its clock has another name
            if v.get("mw"): v["mem_mw"] = memories(Path(str(base).replace("/logs/", "/reports/"), REPORT[name] + ".rpt")); v["mw"] = max(v["mw"] - v["mem_mw"], 0.0)
            if v.get("mw") and v.get("cell_um2"): out[name] = v
            if name == "finish" and not Path(str(base).replace("/logs/", "/results/"), "6_final.gds").exists(): out.pop("finish", None)
    return out


def cpu(run):
    """processor time (s) up to and with every step"""
    t, out = 0.0, {}
    for l in sorted(glob.glob(f"{run}/logs/*/*/base/*.log")):
        for m in re.finditer(r"CPU time: user ([\d.]+) sys ([\d.]+)", open(l, errors="replace").read()): t += float(m[1]) + float(m[2])
        for name, _, file in [*STEPS, ("finish", "finish", "6_report")]:
            if os.path.basename(l)[:3] <= file[:3]: out[name] = t
    return out


def fit(done):
    """{step: {quantity: (factor, median error, worst error)}}; done: {block: {step: ...}} with one run per block"""
    out = {}
    for name, _, _ in STEPS:
        for k in ("mhz", "mw", "cell_um2"):
            f = [d["finish"][k] / d[name][k] for d in done.values() if name in d and k in d[name] and k in d["finish"]]
            if len(f) < 4: continue
            e = sorted(abs(st.median(f[:i] + f[i + 1:]) / x - 1) for i, x in enumerate(f))
            out.setdefault(name, {})[k] = (st.median(f), st.median(e), e[-1], len(f))
    return out


def main():
    a = sys.argv[1:]; js = a.pop(a.index("--json") + 1) if "--json" in a else None; only_fit = "--fit" in a; text = next((x for x in a if not x.startswith("--")), "")
    runs = {p.parent.name: p.parent for p in sorted(LAY.glob("runs/*/src"), key=lambda p: p.stat().st_mtime) if not re.search(r"\.(check|sim)$|_syn$", p.parent.name)}
    older = {Path(p).name: Path(p) for p in json.loads((LAY / "plan/quick_older.json").read_text())} if (LAY / "plan/quick_older.json").exists() else {}
    data = {r: read(p) for r, p in {**older, **runs}.items()}; block = lambda r: re.sub(r"_asap7_.*", "", r)
    done = {}
    for r, d in data.items():
        if "finish" in d and "clock tree" in d: done[block(r)] = d                 # the newest run of a block
    F = fit(done); rows = []
    for r, d in data.items():
        if r in older or text not in r: continue
        step = next((n for n, _, _ in reversed(STEPS) if n in d and n in F), None)
        if not step: continue
        v = d[step]; g = lambda k: v[k] * F[step][k][0] if k in v and k in F[step] else None
        row = dict(run=r, block=block(r), step=step, cells=v.get("cells"), mhz=g("mhz"), mw=g("mw"), mem_mw=v.get("mem_mw", 0.0), cell_um2=g("cell_um2"), macro_um2=v.get("macro_um2", 0), finished=d.get("finish"), aim_mhz=round(1e6 / int(re.search(r"_asap7_(\d+)", r)[1])))
        rows.append(row)
    if js: Path(js).write_text(json.dumps(dict(factors={s: {k: dict(factor=round(x[0], 4), error_median=round(x[1], 4), error_worst=round(x[2], 4), blocks=x[3]) for k, x in q.items()} for s, q in F.items()}, blocks=rows), indent=1))
    print(f"Calibrated on {len(done)} finished blocks: {' '.join(sorted(done))}\n\n| After | clock x | error median / worst | power x | error | cell area x | error |\n|---|---|---|---|---|---|---|")
    for s, q in F.items(): print(f"| {s} | " + " | ".join(f"{q[k][0]:.3f} | {100 * q[k][1]:.1f} / {100 * q[k][2]:.1f} %" for k in ("mhz", "mw", "cell_um2") if k in q) + " |")
    if only_fit: return
    print("\n| Block (run) | after | cells | clock MHz (aim) | power of the logic mW | of the memories, upper limit mW | cells um2 | memories, blocks um2 | finished: MHz, mW |\n|---|---|---|---|---|---|---|---|---|")
    for x in rows:
        f = x["finished"]; print(f"| {x['run']} | {x['step']} | {x['cells'] or 0:,.0f} | {x['mhz'] or 0:,.0f} ({x['aim_mhz']}) | {x['mw'] or 0:.1f} | {x['mem_mw']:.1f} | {x['cell_um2'] or 0:,.0f} | {x['macro_um2']:,.0f} | " + (f"{f.get('mhz', 0):,.0f}, {f.get('mw', 0):.1f} |" if f else "|"))


if __name__ == "__main__": main()
