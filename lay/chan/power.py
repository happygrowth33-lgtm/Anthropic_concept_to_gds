#!/usr/bin/env python3
"""Power of a block over all levels from the sign-offs of its parts: power.py <run> [TT|SS|FF]
The sign-off of a run has the power of its own cells and memories; the inside of its hard macros is in their sign-offs and is added here,
as often as the macro stands in the finished netlist. busy: new random data on every bus in every cycle (more than any real traffic);
idle: only the clock moves. Milliwatts, without glitches."""
import json, re, sys
from pathlib import Path
L = Path(__file__).resolve().parent.parent
KIND = ("Sequential", "Combinational", "Clock", "Macro")

def own(run, corner):
    out, mode = {}, None
    for l in open(L / f"runs/{run}/signoff_{corner}.txt"):
        if l.startswith("POWER "): mode = l.split()[1]
        w = l.split()
        if mode and w and w[0] in KIND: out.setdefault(mode, {})[w[0]] = 1e3 * float(w[4])
    return out

def tree(run, corner, depth=0, times=1, rows=None):
    """[depth, block, run, how often, own busy, own idle] of the run and of everything below it"""
    rows = [] if rows is None else rows
    job = json.load(open(L / f"jobs/{run}.json")); block = job["block"]
    try: p = own(run, corner)
    except FileNotFoundError: p = None
    rows.append([depth, block, run, times, p])
    macros = [Path(m) if m.startswith("/") else L / "runs" / m for m in str(job["kv"].get("MACROS", "")).split()]
    net = L / f"runs/{run}/results/asap7/{block}/base/6_final.v"
    text = net.read_text() if macros and net.exists() else ""
    for m in macros:
        name = m.name if (m / "run").exists() or not (L / f"jobs/{m.name}.json").exists() else json.load(open(L / f"jobs/{m.name}.json"))["block"]
        n = len(re.findall(rf"^\s*{name}\s+\S", text, re.M)) or 1
        sub = (m / "run").read_text().strip() if (m / "run").exists() else m.name
        if (L / f"jobs/{sub}.json").exists(): tree(sub, corner, depth + 1, times * n, rows)
        else: rows.append([depth + 1, name, "outline, no power", times * n, None])
    return rows

if __name__ == "__main__":
    corner = sys.argv[2] if len(sys.argv) > 2 else "TT"
    total = {"busy": 0.0, "idle": 0.0}; kinds = {}
    print(f"{'mW at ' + corner:34}{'times':>6}{'busy each':>11}{'idle each':>11}{'busy all':>11}{'idle all':>11}")
    for d, block, run, n, p in tree(sys.argv[1], corner):
        if p is None: print(f"{'  ' * d + block:34}{n:6}   missing: {run}"); continue
        b, i = (sum(p[m].values()) for m in ("busy", "idle"))
        for k, v in p["busy"].items(): kinds[k] = kinds.get(k, 0) + n * v
        total["busy"] += n * b; total["idle"] += n * i
        print(f"{'  ' * d + block:34}{n:6}{b:11.2f}{i:11.2f}{n * b:11.1f}{n * i:11.1f}   {run}")
    print(f"{'sum':34}{'':6}{'':22}{total['busy']:11.1f}{total['idle']:11.1f}   busy by kind: " + ", ".join(f"{k} {v:.1f}" for k, v in kinds.items()))
