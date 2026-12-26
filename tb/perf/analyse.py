"""From the files of one run of tb_perf.sv to its numbers: rate, time of a layer, cycles without a word and why, ring, HBM.

The window runs from the end of layer SKIP - 1 (its last sum) to the end of the last one: every border between two layers in it is a complete one. One word is
256 bytes, one cycle 1 ns: words per cycle x 256 = GB/s.
"""
import json
import sys
from pathlib import Path

import numpy as np

WHY = ("live_only", "ring_only", "both", "dropped", "pad", "nothing_ordered", "link", "page_late", "ring_full", "ring_full_more", "tile", "hbm", "hbm_old", "change")


def table(path):
    lines = Path(path).read_text().split("\n")
    names = lines[0].split(",")
    rows = [ln.split(",") for ln in lines[1:] if ln.count(",") == len(names) - 1]
    a = np.array(rows, dtype=np.float64).reshape(-1, len(names))
    return {n: a[:, i] for i, n in enumerate(names)}


def run(work, shape, skip, checked=0):
    work = Path(work)
    head = json.loads((work / "run.json").read_text())
    s, b, la = head["setting"], table(work / "bins.csv"), table(work / "layers.csv")
    words, nf, n = sum(shape.beats), s["experts"] - s["resident"], len(la["layer"])
    skip = min(skip, n - 1)
    at = lambda name, t: float(np.interp(t, b["cycle"], b[name]))
    crossed = [float(np.interp((k + 1) * nf * words, b["taken"], b["cycle"])) for k in range(n)]                 # the last word of a layer has been taken
    ends = la["last_sum"]
    t0, t1 = (ends[skip - 1] if skip else la["pause"][0]), ends[n - 1]
    span, borders = t1 - t0, n - skip
    d = lambda name: at(name, t1) - at(name, t0)
    share = lambda x: round(x / span, 4)
    inside = (b["cycle"] >= t0) & (b["cycle"] <= t1)

    def after(name, t):                                 # us from t to the first line of bins.csv in which this count has grown, None without one
        k = np.searchsorted(b["cycle"], t)
        more = b["cycle"][k:][b[name][k:] > b[name][max(0, k - 1)]]
        return round(float(more[0] - t) / 1000, 1) if len(more) else None
    total = s["experts"] * words * borders              # words that a layer needs, pinned experts included
    pauses = float((la["first_choice"] - la["pause"])[skip:].sum())
    out = dict(
        setting=s,
        window_cycles=round(span), borders=borders, layers_of_the_model_per_window=round(span / (s["experts"] * words / 0.75), 3),
        useful_gbs=round(borders * nf * words * 256 / span, 2),                                                  # as in tb/engine/test_speed.py: whole layers between two ends of layers
        taken_gbs=round(d("taken") * 256 / span, 2),                                                             # words that the strip has taken in the window
        with_pinned_gbs=round(total * 256 / span, 2),
        layer_us=[round((ends[k] - ends[k - 1]) / 1000, 2) for k in range(1, n)], layer_us_mean=round(span / borders / 1000, 2),
        read_us=round(nf * words / 0.75 / 1000, 2),                                                              # of a layer at 192 GB/s
        pause_us=[round((a - b) / 1000, 2) for a, b in zip(la["first_choice"], la["pause"])],                      # as it was: longer than asked for if HBM gives the attention its words too late
        attention_read_us=[round((a - b) / 1000, 2) for a, b in zip(la["attention_read"], la["pause"])],         # from the start of the pause to the attention's last word
        after_last_choice_us=[round((ends[k] - la["last_choice"][k]) / 1000, 2) for k in range(n)],              # last choice of a layer to its last sum
        tile_b_after_us=[after("back", t) for t in la["last_choice"]],                                          # last choice of a layer to the first words from the ring at tile B, and
        tile_a_after_us=[after("live", t) for t in la["last_choice"]],                                          # to the first ones from the link at tile A; steps of one line of bins.csv
        sum_after_word_us=[round((ends[k] - crossed[k]) / 1000, 2) for k in range(n)],                           # last word of a layer from the flash to its last sum; negative: early
        taken_share=share(d("taken")),
        cycles_without_word={w: share(d(w)) for w in WHY[5:]},
        words_to={w: round(d(w) / max(1, d("taken")), 4) for w in WHY[:5]},
        staged=round((d("ring_only") + d("both")) / max(1, d("taken")), 4),                                      # part of the words that went into the ring
        ring_max=int(b["ring"][inside].max()), ring_max_share=round(b["ring"][inside].max() / s["ring_words"], 4), ring_max_layers=round(b["ring"][inside].max() / (nf * words), 4),
        ring_at_first_choice=[int(v) for v in la["ring_at_choice"]],
        hbm=dict(write_gbs=round(d("hw") * 256 / span, 1), read_gbs=round(d("hr") * 256 / span, 1), attention_gbs=round(d("k") * 256 / span, 1),
                 attention_gbs_in_pause=round(d("k") * 256 / max(1.0, pauses), 1), write_wait=share(d("w_wait")), read_wait=share(d("r_wait")),
                 attention_block_ns=round(d("k_time") / max(1, d("k_blocks")), 0)),
        flash=dict(beats_gbs=round(d("beats") * 64 / span, 2), page_late=share(d("late")), beat_held=share(d("held")), senses=round(d("senses")), pages=round(d("beats") / 64),
                   refresh=round(d("refresh")), corrected=round(d("fixed")), second_reads=round(d("uecc") / 64)),          # pages whose first read could not be corrected
        tile_a=share(d("live")), tile_b=share(d("back")), most_rows=head["end"]["m_rows"], sums=round(d("sums")), checked=checked, link=head["link"], cycles=head["end"]["cycles"],
        cycles_per_s=head["cycles_per_s"], cycles_per_cpu_s=head["cycles_per_cpu_s"])
    return out


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent.parent
    for p in ("tb", "tb/vec", "tb/engine"):
        sys.path.insert(0, str(root / p))
    from net import Shape
    from test_perf import MODELS
    where = Path(sys.argv[1])
    m = json.loads((where / "run.json").read_text())["setting"]["model"]
    print(json.dumps(run(where, Shape(*MODELS[m][:4]), int(sys.argv[2]) if len(sys.argv) > 2 else 1), indent=1))
