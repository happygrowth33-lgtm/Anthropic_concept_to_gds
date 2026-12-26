#!/usr/bin/env python3
"""Measured beside calculated: every run of results/perf_channel.json and what the two models of the repository say about its settings.

  python tb/perf/compare.py            the table; results/perf_compare.json

channel   model/channel.c through model/package_model.py: one channel in time steps, the same experts, pauses, ring, pinned experts as in the run; while attention
          runs, the ring gets what the measured controller leaves (rates of results/hbm_efficiency.json) when attention takes its bytes evenly over the pause
step      model/step: the layer of a whole step with this pause (114,400 tokens of context, 128 requests, base package); only for runs with its pause and tr.
          Expert activations in FP4, as the circuit takes them: for DeepSeek the model file has FP8 in two digits, which the circuit does not have
Difference in per cent of the calculated value.
"""
import json
import os
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT / "model")]
import package_model as pm                              # noqa: E402
from step import modelfile as mf                        # noqa: E402
from step.package import Package                        # noqa: E402
from step.step import Step                              # noqa: E402

RES = Path(os.environ.get("RESULTS", ROOT / "results"))
FILES = {"m4": "minimax-m4", "v41f": "deepseek-v4.1-flash"}
ALL = 96                                                # experts of a layer on a stack


def channel(s):
    """The channel model with the settings of a run: enough layers for a steady state, the run's pauses behind the first one again and again."""
    m, n, warm = pm.MODELS[s["model"]], 40, 16
    port = json.loads((ROOT / "results/hbm_efficiency.json").read_text())[pm.HBM_RUN]
    rd, wr = (port[k][w] * 1e3 for k, w in (("read_only", "read"), ("write_only", "write")))
    us = [p / 1000 for p in s["pause_cycles"]]
    left = [max(0.05, 1 - b * 4096 / rd / t) for b, t in zip(s["attention_blocks"], us)]          # of HBM's time during the pause
    us, left = (us[1:] or us) * n, (left[1:] or left) * n
    fresh = (s["experts"] - s["resident"]) * sum(m.size)
    r = pm.channel(us[:n], s["experts"], hbm=(rd, wr), ring=s["ring_words"] * 256.0, tr=s["tr"] / 1000, dt=min(0.25, fresh / pm.LINK / 1000), warm=warm, m=m, pins=s["resident"], share=left[:n])
    return dict(layer_us=r["layer_us"], useful_gbs=r["util"] * pm.LINK / 1000, staged=r["staged"], ring_max_layers=r["ring"] / fresh)


@lru_cache(None)
def step(model):
    m = mf.load(FILES[model])
    m["moe"]["act"] = "fp4"
    s = Step(m, 114400, 128, Package())
    return s, s.best()["layers"][1:]


def layer(s):
    """The layer of a whole step that a run stands for: the one with its pause."""
    if s["resident"] or s["tr"] != 2000 or s["shift_pm"]:
        return None
    st, rows = step(s["model"])
    gap = s["pause"][-1] * rows[0].read
    x = min(rows, key=lambda r: abs(r.gap - gap))
    if abs(x.gap / gap - 1) > 0.01:
        return None
    k = s["experts"] / ALL
    return dict(layer_us=x.us * k, useful_gbs=x.read / x.us * pm.LINK / 1000, ring_max_layers=x.ring / (x.read * st.stream), kind=x.kinds[-1])


def per_cent(a, b):
    return None if not b else round(100 * (a / b - 1), 2)


def main():
    out = []
    for r in json.loads((RES / "perf_channel.json").read_text()):
        s, by = r["setting"], {}
        got = dict(layer_us=r["layer_us_mean"], useful_gbs=r["useful_gbs"], staged=r["staged"], ring_max_layers=r["ring_max_layers"])
        for name, c in (("channel", channel(s)), ("step", layer(s))):
            if c:
                by[name] = dict(calculated={k: round(v, 4) if isinstance(v, float) else v for k, v in c.items()}, difference_pct={k: per_cent(got[k], c[k]) for k in got if k in c})
        out.append(dict(name=r["name"], model=s["model"], experts=s["experts"], borders=r["borders"], window_us=round(r["window_cycles"] / 1000, 1), pause_us=r["pause_us"], read_us=r["read_us"], tr=s["tr"],
                        shift_pm=s["shift_pm"], resident=s["resident"], measured=got, stack_tbs=round(got["useful_gbs"] * 16 / 1000, 3), **by))
        print(f"{r['name'][:36]:36s} {s['model']:4s} {s['experts']:3d} experts ({s['resident']} pinned), {r['borders']} borders, window {r['window_cycles'] / 1000:.0f} us")
        for name, c in [("measured", dict(calculated=got, difference_pct={}))] + list(by.items()):
            print(f"    {name:9s}" + "".join(f"  {k} {c['calculated'][k]:9.4g}" + (f" ({c['difference_pct'][k]:+.2f} %)" if c["difference_pct"].get(k) is not None else " " * 11) for k in got if k in c["calculated"]))
    (RES / "perf_compare.json").write_text("[" + ",\n ".join(json.dumps(x) for x in out) + "]\n")


if __name__ == "__main__":
    main()
