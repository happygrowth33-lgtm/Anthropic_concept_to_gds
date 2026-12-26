#!/usr/bin/env python3
"""Measured beside calculated: every run of results/perf_channel.json and what the two models of the repository say about its settings.

  python tb/perf/compare.py            the table; results/perf_compare.json
  python tb/perf/compare.py md         the same and more as tables for docs/notes/notes_perf.md

channel   model/channel.c through model/package_model.py: one channel in time steps, the same experts, pauses, ring, pinned experts as in the run; while attention
          runs, the ring gets what the measured controller leaves (rates of results/hbm_efficiency.json) when attention takes its bytes evenly over the pause.
          Link 192 GB/s, the rate that all models of the package count with; channel_219 is the same with the 219.4 GB/s that the circuits of the link carry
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
SPLIT = {"m4": [1, 3, 1, 1], "v41f": [2, 3, 2, 3]}       # of the activation RAMs, as the product has it (tb/engine/test_speed.py)
RTL_LINK = 219430.0                                     # B/us: what the link of both dies really carries at 1 GHz (docs/handover/link.md); the models count 192 GB/s, the 3.07 TB/s of a stack


def measured():
    """The rows of the simulation, the whole layers first."""
    return sorted(json.loads((RES / "perf_channel.json").read_text()), key=lambda r: (r["setting"]["model"] != "v41f", -r["setting"]["experts"], r["name"]))


def channel(s, rate=pm.LINK):
    """The channel model with the settings of a run: enough layers for a steady state, the run's pauses behind the first one again and again. rate: of the link, B/us."""
    m, n, warm = pm.MODELS[s["model"]], 40, 16
    port = json.loads((ROOT / "results/hbm_efficiency.json").read_text())[pm.HBM_RUN]
    rd, wr = (port[k][w] * 1e3 for k, w in (("read_only", "read"), ("write_only", "write")))
    us = [p / 1000 for p in s["pause_cycles"]]
    left = [max(0.05, 1 - b * 4096 / rd / t) for b, t in zip(s["attention_blocks"], us)]          # of HBM's time during the pause
    us, left = (us[1:] or us) * n, (left[1:] or left) * n
    fresh = (s["experts"] - s["resident"]) * sum(m.size)
    link = min(rate, s.get("planes", 128) * 4096 * 1000 / s["tr"])              # with 3 us the planes are slower than the link
    r = pm.channel(us[:n], s["experts"], hbm=(rd, wr), ring=s["ring_words"] * 256.0, link=link, tr=s["tr"] / 1000, dt=min(0.25, fresh / link / 1000), warm=warm, m=m, pins=s["resident"], share=left[:n])
    return dict(layer_us=r["layer_us"], useful_gbs=fresh / r["layer_us"] / 1000, staged=r["staged"], ring_max_layers=r["ring"] / fresh)


@lru_cache(None)
def step(model):
    m = mf.load(FILES[model])
    m["moe"]["act"] = "fp4"
    s = Step(m, 114400, 128, Package())
    return s, s.best()["layers"][1:]


def layer(s, borders):
    """The layers of a whole step that the measured ones of a run stand for, those with their pauses: mean time, rate over all of them."""
    if s["resident"] or s["tr"] != 2000 or s["shift_pm"]:
        return None
    st, rows = step(s["model"])
    found = []
    for att in s["pause"][-borders:]:
        gap = att * rows[0].read
        x = min(rows, key=lambda r: abs(r.gap - gap))
        if abs(x.gap / gap - 1) > 0.01:
            return None
        found.append(x)
    k, us = s["experts"] / ALL, sum(x.us for x in found)
    return dict(layer_us=us * k / len(found), useful_gbs=sum(x.read for x in found) / us * pm.LINK / 1000, ring_max_layers=max(x.ring / (x.read * st.stream) for x in found))


def per_cent(a, b):
    return None if not b else round(100 * (a / b - 1), 2)


def kinds(runs):
    """Every measured layer beside the layer of the step with the same pause: [{run, model, kind, experts, measured and calculated us, difference in us}]."""
    out = []
    for r in runs:
        s = r["setting"]
        if s["resident"] or s["tr"] != 2000 or s["shift_pm"] or s.get("spaces", SPLIT[s["model"]]) != SPLIT[s["model"]] or s["experts"] < 8:
            continue
        rows = step(s["model"])[1]
        for k, us in list(enumerate(r["layer_us"], 1))[s["layers"] - 1 - r["borders"]:] or [(0, r["layer_us_mean"])]:      # a single layer: from the start of its pause, with an empty ring
            gap = s["pause"][k] * rows[0].read
            x = min(rows, key=lambda x: abs(x.gap - gap))
            if abs(x.gap / gap - 1) < 0.01:
                want = x.us * s["experts"] / ALL
                out.append(dict(run=r["name"], model=s["model"], kind=x.kinds[-1], experts=s["experts"], layer=k, us=us, calculated=round(want, 2), more_us=round(us - want, 2)))
    return out


def whole(rows):
    """The step of a model with the measured layers in place of the calculated ones. A layer of all 96 experts counts as measured; one with fewer experts is scaled: a part of its
    time does not grow with their number (from the last choice to the first weights at the tiles, from the last weights to the last sum). That part comes from the kind that was
    measured with two numbers of experts."""
    out = {}
    for model in dict.fromkeys(r["model"] for r in rows):
        mine, fixed = [r for r in rows if r["model"] == model], None
        mean = {}                                       # (kind, experts): us
        for key in dict.fromkeys((r["kind"], r["experts"]) for r in mine):
            mean[key] = float(np.mean([r["us"] for r in mine if (r["kind"], r["experts"]) == key]))
        for kind in dict.fromkeys(k for k, _ in mean):
            sizes = sorted(e for k, e in mean if k == kind)
            if len(sizes) > 1 and sizes[-1] == ALL:
                a, b = sizes[-2:]
                fixed = (b * mean[kind, a] - a * mean[kind, b]) / (b - a)
        st, _ = step(model)
        best, more, n, by = st.best(), 0.0, 0, {}
        for x in best["layers"][1:]:
            kind = x.kinds[-1]
            size = max((e for k, e in mean if k == kind), default=0)
            if not size or (size != ALL and fixed is None):
                continue
            us = mean[kind, ALL] if size == ALL else (mean[kind, size] - fixed) * ALL / size + fixed
            by[kind] = dict(experts=size, us=round(us, 1), calculated=round(x.us, 1), difference_pct=per_cent(us, x.us))
            n, more = n + 1, more + us - x.us
        out[model] = dict(step_ms_calculated=round(best["us"] / 1000, 3), layers=len(best["layers"]), layers_replaced=n, fixed_us=fixed and round(fixed, 1), more_ms=round(more / 1000, 3),
                          step_ms_with_measured_layers=round((best["us"] + more) / 1000, 3), difference_pct=per_cent(best["us"] + more, best["us"]), kinds=by)
    return out


def markdown(out, rows, steps):
    runs = {r["name"]: r for r in measured()}
    pc = lambda v: "" if v is None else f"{v:+.1f} %"
    print("\n| Run | Model, experts (pinned) | Borders, window | Pause, us | Layer, us: measured | channel model | with 219.4 GB/s on the link | step model | Useful GB/s: measured | channel model | with 219.4 GB/s |")
    print("|---" * 11 + "|")
    for x in out:
        m, c, s = x["measured"], x["channel"], x.get("step")
        two = lambda k, c=c: f"{c['calculated'][k]:.1f} ({pc(c['difference_pct'][k])})"
        f = x["channel_219"]
        print(f"| {x['name']} | {x['model']}, {x['experts']} ({x['resident']}) | {x['borders']}, {x['window_us']:.0f} us | {np.mean(x['pause_us'][-x['borders']:]):.1f} | {m['layer_us']:.1f} | {two('layer_us')} | {two('layer_us', f)} | "
              + (f"{s['calculated']['layer_us']:.1f} ({pc(s['difference_pct']['layer_us'])})" if s else "-") + f" | {m['useful_gbs']:.1f} | {two('useful_gbs')} | {two('useful_gbs', f)} |")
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
    print("\n| Run | Model, kind of layer | Experts | Layer, us: measured | step model | difference, us |")
    print("|---" * 6 + "|")
    for r in rows:
        print(f"| {r['run']}, layer {r['layer']} | {r['model']}, {r['kind']} | {r['experts']} | {r['us']:.1f} | {r['calculated']:.1f} | {r['more_us']:+.1f} |")
    print("\n| Model, kind of layer | Measured with | A layer of 96 experts, us | step model | difference |")
    print("|---" * 5 + "|")
    for m, x in steps.items():
        for k, v in x["kinds"].items():
            print(f"| {m}, {k} | {v['experts']} experts | {v['us']:.1f} | {v['calculated']:.1f} | {pc(v['difference_pct'])} |")
        print(f"| **{m}, whole step** | {x['layers_replaced']} of {x['layers']} layers | {1000 * x['step_ms_with_measured_layers']:.0f} | {1000 * x['step_ms_calculated']:.0f} | {pc(x['difference_pct'])} |")


def main():
    out = []
    for r in measured():
        s, by = r["setting"], {}
        got = dict(layer_us=r["layer_us_mean"], useful_gbs=r["useful_gbs"], staged=r["staged"], ring_max_layers=r["ring_max_layers"])
        for name, c in (("channel", channel(s)), ("channel_219", channel(s, RTL_LINK)), ("step", layer(s, r["borders"]))):
            if c:
                by[name] = dict(calculated={k: round(v, 4) if isinstance(v, float) else v for k, v in c.items()}, difference_pct={k: per_cent(got[k], c[k]) for k in got if k in c})
        out.append(dict(name=r["name"], model=s["model"], experts=s["experts"], borders=r["borders"], window_us=round(r["window_cycles"] / 1000, 1), pause_us=r["pause_us"], read_us=r["read_us"], tr=s["tr"],
                        shift_pm=s["shift_pm"], resident=s["resident"], measured=got, stack_tbs=round(got["useful_gbs"] * 16 / 1000, 3), **by))
        print(f"{r['name'][:36]:36s} {s['model']:4s} {s['experts']:3d} experts ({s['resident']} pinned), {r['borders']} borders, window {r['window_cycles'] / 1000:.0f} us")
        for name, c in [("measured", dict(calculated=got, difference_pct={}))] + list(by.items()):
            print(f"    {name:11s}" + "".join(f"  {k} {c['calculated'][k]:9.4g}" + (f" ({c['difference_pct'][k]:+.2f} %)" if c["difference_pct"].get(k) is not None else " " * 11) for k in got if k in c["calculated"]))
    rows = kinds(measured())
    steps = whole(rows)
    for m, x in steps.items():
        print(f"{m}: step {x['step_ms_calculated']:.2f} ms calculated, {x['step_ms_with_measured_layers']:.2f} ms with {x['layers_replaced']} of {x['layers']} layers as measured ({x['difference_pct']:+.2f} %), "
              f"fixed part of a layer {x['fixed_us']} us", x["kinds"])
    dump = lambda v: "[" + ",\n  ".join(json.dumps(x) for x in v) + "]"
    (RES / "perf_compare.json").write_text('{"runs": ' + dump(out) + ',\n "layers": ' + dump(rows) + ',\n "step": ' + json.dumps(steps) + "}\n")
    if "md" in sys.argv[1:]:
        markdown(out, rows, steps)


if __name__ == "__main__":
    main()
