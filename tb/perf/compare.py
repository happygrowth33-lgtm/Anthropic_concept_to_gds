#!/usr/bin/env python3
"""Measured beside calculated: every run of results/perf_channel.json and what the two models of the repository say about its settings.

  python tb/perf/compare.py            the table; results/perf_compare.json
  python tb/perf/compare.py md         the same and more as tables for docs/notes/notes_perf.md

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
import numpy as np                                      # noqa: E402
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
    link = min(pm.LINK, s.get("planes", 128) * 4096 * 1000 / s["tr"])          # B/us: with 3 us the planes are slower than the link
    r = pm.channel(us[:n], s["experts"], hbm=(rd, wr), ring=s["ring_words"] * 256.0, link=link, tr=s["tr"] / 1000, dt=min(0.25, fresh / link / 1000), warm=warm, m=m, pins=s["resident"], share=left[:n])
    return dict(layer_us=r["layer_us"], useful_gbs=fresh / r["layer_us"] / 1000, staged=r["staged"], ring_max_layers=r["ring"] / fresh)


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


def markdown(out):
    runs = {r["name"]: r for r in json.loads((RES / "perf_channel.json").read_text())}
    pc = lambda v: "" if v is None else f"{v:+.1f} %"
    print("\n| Run | Model, experts (pinned) | Borders, window | Pause, us | Layer, us: measured | channel model | step model | Useful GB/s: measured | channel model |")
    print("|---|---|---|---|---|---|---|---|---|")
    for x in out:
        m, c, s = x["measured"], x["channel"], x.get("step")
        two = lambda k: f"{c['calculated'][k]:.1f} ({pc(c['difference_pct'][k])})"
        print(f"| {x['name']} | {x['model']}, {x['experts']} ({x['resident']}) | {x['borders']}, {x['window_us']:.0f} us | {np.mean(x['pause_us'][-x['borders']:]):.1f} | {m['layer_us']:.1f} | {two('layer_us')} | "
              + (f"{s['calculated']['layer_us']:.1f} ({pc(s['difference_pct']['layer_us'])})" if s else "-") + f" | {m['useful_gbs']:.1f} | {two('useful_gbs')} |")
    names = ("link", "page_late", "nothing_ordered", "ring_full", "ring_full_more", "tile", "hbm", "hbm_old", "change")
    print("\n| Run | Word taken | " + " | ".join(n.replace("_", " ") for n in names) + " | last sum after the last word, us |")
    print("|---" * (len(names) + 3) + "|")
    for x in out:
        r = runs[x["name"]]
        k = r["cycles_without_word"]
        print(f"| {x['name']} | {100 * r['taken_share']:.1f} % | " + " | ".join(f"{100 * k[n]:.2f}" for n in names) + f" | {min(r['sum_after_word_us'][-x['borders']:]):.1f} to {max(r['sum_after_word_us'][-x['borders']:]):.1f} |")
    print("\n| Run | Staged: measured | channel model | Ring at its fullest, layers: measured | channel model | of its size | Into the ring, GB/s | Out of HBM | Attention in the pause | Writes waiting | Reads waiting | Block of attention, ns |")
    print("|---" * 12 + "|")
    for x in out:
        r, m, c = runs[x["name"]], x["measured"], x["channel"]["calculated"]
        h = r["hbm"]
        print(f"| {x['name']} | {m['staged']:.3f} | {c['staged']:.3f} | {m['ring_max_layers']:.3f} | {c['ring_max_layers']:.3f} | {100 * r['ring_max_share']:.0f} % | {h['write_gbs']:.1f} | {h['read_gbs']:.1f} | "
              f"{h['attention_gbs_in_pause']:.1f} | {100 * h['write_wait']:.2f} % | {100 * h['read_wait']:.2f} % | {h['attention_block_ns']:.0f} |")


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
    if "md" in sys.argv[1:]:
        markdown(out)


if __name__ == "__main__":
    main()
