#!/usr/bin/env python3
"""The channel of the package simulator beside the RTL runs of one whole channel (tb/perf, results/perf_channel.json), each with the registers of its run and with the limit on open lots of tokens:

    python3 model/sim/one_channel.py

Written by the engineer who checked the simulator (26 December 2026). Simulated is the mean over five draws of the choices; the last layer's pause stands for all. Return code 1 if one of the seven is more than 6 % off.
model/sim/check_parts.py plays the same runs without that limit; there the runs of M4 come out up to 15 % too short."""
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import ROOT, sim  # noqa: E402

PARTS = {"m4": dict(pages=[158, 79], grps=[20, 14], words=[504, 360], copy=112), "v41f": dict(pages=[48, 24], grps=[9, 10], words=[340, 153], copy=80)}
OLD = {"m24": ([1, 3, 1, 1], 1), "v24": ([2, 3, 2, 3], 2), "v96": ([2, 3, 2, 3], 2)}           # runs from before their rows had the registers
RUNS = "m24 m24_live2 m96 m96_spaces v24_default v24 v96".split()

if __name__ == "__main__":
    rows, worst = {r["name"]: r for r in json.loads((ROOT / "results/perf_channel.json").read_text())}, 0
    for name in RUNS:
        r = rows[name]; s = r["setting"]; spaces, lead = OLD[name] if name in OLD else (s["spaces"], s["lead"])
        k = dict(PARTS[s["model"]], ne=s["experts"], pins=s["resident"], all_experts=384, tokens=s["tokens"], choices=s["choices"], choose=s["tokens"] * s["choices"], rows=32, simple=0, share=s["k_share"] / 256, tr=s["tr"],
                 planes=s["planes"], ring=s["ring_words"], pauses=[s["pause_cycles"][-1] / 1000] * 4, blocks=[s["attention_blocks"][-1]] * 4, layers=4, retry=0.0, link=219.4, makers=1, spaces=spaces, live_lead=lead, t_open=100, retire=100,
                 gather=50, start=1700)
        t = statistics.mean((g["ends_us"][-1] - g["ends_us"][0]) / 3 for g in (sim("channel", **k, seed=i) for i in range(1, 6)))
        off = 100 * (t / r["layer_us_mean"] - 1); worst = max(worst, abs(off))
        print(f"{name:12s} {s['model']:5s} {s['experts']} experts, live and background spaces {spaces}, lead {lead}: simulated {t:7.1f} us, RTL {r['layer_us_mean']:7.1f}, {off:+5.1f} %", flush=True)
    sys.exit(worst > 6)
