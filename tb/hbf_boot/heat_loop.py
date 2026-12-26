#!/usr/bin/env python3
"""The stack as one heat capacity and one resistance: its values and where they come from, the registers of the heat control, and a fast
model of both together. test_hbf_therm.py takes the same tables and cases for hbf_therm itself.

  python tb/hbf_boot/heat_loop.py                    all cases, other gains and slower sensors with the fast model
  python tb/hbf_boot/heat_loop.py node [<folder>]    the values of STACK from model/heat.py and results/heat.json in that folder

results/hbf_boot_heat_loop.json has one row for each case: how = "RTL" from `run.py therm` (16 dies) and `run.py therm NCH=8`, how = "fast
model" from here. The fast model has the integers of hbf_therm.sv, one controller for all channels, which see the same temperature, and
steps of 1 us; it ends with 1 if a row of the RTL with the same name differs by more than 0.1 K or 1 %.
"""
import fcntl
import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "results/hbf_boot_heat_loop.json"
HOT = 85                                                # C: up to here data are promised for a day, OCP HBF, table 33

# ---------------------------------------------------------------- everything that is assumed about the stack, and nothing of it elsewhere
# One node stands for the hottest place of the flash. Calculated, nothing of it has been measured. name: (value, unit, source)
NODE = "model/heat.py and results/heat.json, by `heat_loop.py node`"
STACK = {
    "dies": (16, "with a channel of 192 GB/s for each", "OCP HBF 0.7.0, table 2"),
    "cool_c": (35.0, "C, liquid at the stack: 30 C at the inlet + 5 K", "results/heat.json, values.coolant"),
    "static_w": (25.8, "W, always there, as heat of the flash: base die at rest and the compute die beside it", NODE),
    "read_pj_bit": (12.75, "pJ per bit read, as heat of the flash: 8 in the flash, the rest base die, link and wires", NODE),
    "res_k_w": (0.57, "K/W. With it the middle of the 400 draws comes out, 0.61 TB/s at 85 C", NODE),
    "cap_j_k": (0.214, "J/K. With it and 0.507 K/W (every value at its middle), 85 C are reached after 28.7 ms at full speed from the state without reads; "
                       "with the 0.57 K/W above after 26.9 ms", NODE),
}
# The registers of the control, TTTEMP, THCFG, THPER, THGAP and WRCFG: the values after a reset, which test_hbf_therm.py compares with hbf_csr_pkg.sv.
# name: (value, unit and reason)
REGS = {
    "rtt": (80, "C"),
    "ltt": (84, "C: the control settles 0.5 C above it, and data are promised for a day only up to 85 C"),
    "stt": (100, "C"),
    "shut": (105, "C, the end of the operating range, 9.1"),
    "step": (128, "1/65536 of the full rate per 0.5 C and period: from here on the term that makes the channels equal never outweighs 0.5 C"),
    "prop": (173, "1/1024 of the full rate per 0.5 C"),
    "period": (100, "us"),
    "gap_min": (21, "ns between two pages of a channel, 195 GB/s"),
    "gap_max": (2048, "ns"),
    "max_prog": (128, "planes of a channel that may program at a time"),
}
EIGHT = dict(dies=8, static_w=13.7, read_pj_bit=12.48, cap_j_k=0.386)
CASES = {                                               # what differs from the tables above; the first one of each height is the base case
    "16 dies, middle of the draws": {},
    "16 dies, upper end of 80 % of the draws": dict(res_k_w=0.47),
    "16 dies, lower end of 80 % of the draws": dict(res_k_w=0.68),
    "16 dies, lower end of 80 % of the draws, step 83": dict(res_k_w=0.68, step=83),
    "16 dies, middle of the draws, old reset values": dict(ltt=85, step=16, prop=16),
    "8 dies, middle of the draws": dict(EIGHT, res_k_w=0.377),
    "8 dies, every value at its middle": dict(EIGHT, res_k_w=0.333),
}


def case(name):
    return {k: v[0] for k, v in (STACK | REGS).items()} | CASES[name]


def allowed(c):
    """TB/s that keep the stack at 85 C."""
    return ((HOT - c["cool_c"]) / c["res_k_w"] - c["static_w"]) / (8 * c["read_pj_bit"])


def store(name, how, c, sources, command, *, first_max_c, above_85_ms, settled_min_c, settled_max_c, tbs, sensor_ms=0.1, **more):
    """One row for each name and way."""
    row = dict(name=name, how=how, res_k_w=c["res_k_w"], static_w=c["static_w"], read_pj_bit=c["read_pj_bit"], cap_j_k=c["cap_j_k"], cool_c=c["cool_c"],
               dies=c["dies"], ltt=c["ltt"], step=c["step"], prop=c["prop"], sensor_ms=sensor_ms, first_peak_k=round(first_max_c - c["ltt"], 2),
               above_85_ms=above_85_ms, settled_c=round((settled_min_c + settled_max_c) / 2, 2), settled_max_c=round(settled_max_c, 2), tbs=round(tbs, 4),
               tbs_allowed=round(allowed(c), 4), **more, sources=sources, command=command)
    with open(FILE, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        rows = [r for r in json.loads(f.read() or "[]") if (r["name"], r["how"]) != (name, how)] + [row]
        f.truncate(0)
        f.write("[\n" + ",\n".join(" " + json.dumps(r) for r in sorted(rows, key=lambda r: (r["how"] != "RTL", r["name"]))) + "\n]\n")
    return row


# ---------------------------------------------------------------- the fast model
def loop(c, sensor_ms=0.1, late=400, end=700):
    """From the liquid's temperature with all the traffic to `end` ms after the first throttling; settled: from `late` ms on."""
    full = 65535
    limited = lambda x: min(full, max(0, x))
    want = 4096 / 192.0                                 # ns between two pages of a channel that the host asks for
    page_w = c["dies"] * 4096 * 8 * c["read_pj_bit"] * 1e-3             # W x ns
    t, gap, total, tj, begun, n, wait, new_gap = c["cool_c"], 0.0, full, 0, None, 0, 0, 0.0
    ltt, sensor, a, b = 2 * c["ltt"], round(1000 * sensor_ms), 1e-6 / c["cap_j_k"], 1e-6 / c["cap_j_k"] / c["res_k_w"]
    top, hot, lo, hi, work, us = 0.0, 0, 1e9, 0.0, 0.0, 0
    while begun is None or us - begun < 1000 * end:
        ns = max(want, gap)
        t += a * (c["static_w"] + page_w / ns) - b * (t - c["cool_c"])
        us += 1
        if us % sensor == 0:
            tj = int(2 * t)
        if begun is None:
            begun = us if tj >= ltt else None
            n = 0
            continue
        if n == 0:                                      # one step of hbf_therm.sv
            e = tj - ltt
            total = limited(total + (full - total >> 9) - c["step"] * e)
            share = limited(total - 64 * c["prop"] * e)
            new_gap, wait = min(c["gap_max"], (c["gap_min"] << 16) // share if share else 1 << 32), 40
        n = (n + 1) % c["period"]
        wait -= 1
        if wait == 0:                                   # the bench has one cycle for 1 us, so a step takes 40 us there
            gap = new_gap
        if us - begun < 100_000:
            top, hot = max(top, t), hot + (t > HOT)
        elif us - begun >= 1000 * late:
            lo, hi, work = min(lo, t), max(hi, t), work + 1 / ns
    return dict(first_max_c=top, above_85_ms=round(hot / 1000, 1), settled_min_c=lo, settled_max_c=hi, tbs=c["dies"] * 4096 * work / (end - late) / 1e6,
                ms_to_ltt=round(begun / 1000, 1), sensor_ms=sensor_ms)


def node(folder):
    """STACK from the two-dimensional model: what 1 W in the flash does at the hottest place, all other heat in the same terms, and the capacity
    that gives the same time. The resistance is then raised or lowered until the rates of the draws come out."""
    sys.path.insert(0, str(folder / "model"))
    import heat as h
    stored = json.loads((folder / "results/heat.json").read_text())
    for dies, start in ((16, "16 dies, 3.072 TB/s, from rest"), (8, "8 dies, 1.536 TB/s, from rest")):
        p = {k: (v[0] * dies / 16, v[1]) for k, v in h.power().items()}
        half_die = h.HALF_DIE_W * h.W / 16.5
        _, maps, flash = h.section("drawn", dies=dies, inset=h.PHY_INSET, die=True)
        best = h.lasting(maps, flash, dies, p=p, always={"die": half_die})
        k = {n: float(m[2:dies + 2][best["at"]]) for n, m in maps.items()}                      # K per W of each part
        fixed = k["channels"] * p["channels"][0] + (k["phy"] + k["die phy"]) * p["phy"][0] + k["die"] * half_die
        each = k["flash"] * 8 * (8 + h.HAUL * (dies + 1) / 2) + k["channels"] * p["channels"][1] + (k["phy"] + k["die phy"]) * p["phy"][1]     # K per TB/s
        res, end = k["flash"], fixed + each * 0.192 * dies
        cap = stored["time"][start] / 1000 / res / math.log((end - fixed) / (end - 50))
        static, pj = fixed / res, each / res / 8
        print(f"{dies} dies: static_w {static:.1f}, read_pj_bit {pj:.2f}, cap_j_k {cap:.3f}, res_k_w {res:.3f} with every value at its middle ({best['tbs']} TB/s)")
        for q in ("10 %", "50 %", "90 %"):
            tbs = stored["draws"][f"{dies} dies"][q]
            print(f"   {q} of the draws are below {tbs} TB/s: res_k_w {50 / (static + 8 * pj * tbs):.3f}")


def main():
    if sys.argv[1:2] == ["node"]:
        return node(Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT)
    made_from = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:8]
    todo = [(name, {}, 0.1) for name in CASES]
    base, low = "16 dies, middle of the draws", "16 dies, lower end of 80 % of the draws"
    todo += [(base, dict(step=s, prop=p), 0.1) for s, p in ((83, 173), (128, 255), (255, 173), (255, 255))]
    todo += [(low, dict(step=s, prop=p), 0.1) for s, p in ((100, 173), (128, 255), (255, 255))]
    todo += [(base, {}, ms) for ms in (1, 2, 3, 10)] + [(base, dict(prop=255), 3)]
    bad = 0
    rtl = {r["name"]: r for r in json.loads(FILE.read_text()) if r["how"] == "RTL"} if FILE.exists() else {}
    for name, other, sensor in todo:
        c = case(name) | other
        title = ", ".join([name] + [f"{k} {v}" for k, v in other.items()] + ([f"sensor every {sensor} ms"] if sensor != 0.1 else []))
        r = store(title, "fast model", c, made_from, "python tb/hbf_boot/heat_loop.py", **loop(c, sensor))
        text = f"{title}: +{r['first_peak_k']} K, {r['above_85_ms']} ms above 85 C, then {r['settled_c']} C, {r['tbs']} of {r['tbs_allowed']} TB/s"
        if x := rtl.get(title):
            off = max(abs(x["first_peak_k"] - r["first_peak_k"]), abs(x["settled_c"] - r["settled_c"])), abs(x["tbs"] / r["tbs"] - 1)
            text += f"; RTL differs by {off[0]:.2f} K and {100 * off[1]:.2f} %"
            bad += off[0] > 0.1 or off[1] > 0.01
        print(text, flush=True)
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
