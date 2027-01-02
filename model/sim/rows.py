#!/usr/bin/env python3
"""The runs of the package simulator that a second engineer has signed (26 December 2026), with the limit on open lots of tokens as the circuits have it (rtl/engine/eng_maker.sv).
The last five rows of rows.txt were added on 2 January 2027 (two and four result ports with 4-bit activations) and played once; the second engineer has not repeated those.

    python3 model/sim/rows.py                      all rows of model/sim/rows.txt into results/package_sim_checked.json (about an hour of one processor)
    python3 model/sim/rows.py check [NAME ...]     plays these rows (without a name: the six of the front page) and compares them with the stored ones; return code 1 if one differs
    python3 model/sim/rows.py try m4 3,4,1,2 live_lead=2 ctx=114688      one run by hand, nothing is stored

A run is: <m4|v41f|v41f-fp4> <none | live spaces of the first and second part, background spaces of both> [setting=value ...]. "none" switches the limit on open lots off. Settings are those of `Case` in
package_sim.py and of channel.h; ctx in tokens (114688, not 114); writes= means: nothing is written again; x_whole=1: HBM is read in whole blocks of 4 KiB; x_every=1: every score of a small index unit leaves the tile;
sum_r=10|14: no second store for sums at the HBM port (V4.1-Flash|M4); least=75.5|37.75: two|four result ports per attention tile instead of eight; retry: part of the pages that is read again;
ahead=1: the bound that keeps the channels of a stack together. v41f-fp4: expert tiles with 4-bit activations instead of the 8-bit ones of the model file."""
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import package_sim as ps  # noqa: E402
import records as rec  # noqa: E402

LIST, STORED = Path(__file__).with_name("rows.txt"), ps.ROOT / "results/package_sim_checked.json"
LOTS = {"m4": dict(makers=1, copy=112, t_open=100, retire=100, gather=50, live_lead=1, start=1700), "v41f": dict(makers=1, copy=80, t_open=100, retire=100, gather=50, live_lead=2, start=1700)}
NAME = {"m4": ps.M4, "v41f": ps.V41F}
FRONT = ("m4 planned", "v41f planned", "v41f-fp4 planned", "m4 today", "v41f-fp4 today", "v41f hours")


def play(line):
    model, spaces, *words = line.split()
    m, fp4 = model.removesuffix("-fp4"), model.endswith("-fp4")
    v = ps.values(words)
    more = {} if spaces == "none" else dict(LOTS[m], spaces=[int(x) for x in spaces.split(",")])
    rec.WHOLE, rec.EVERY = bool(v.pop("x_whole", 0)), bool(v.pop("x_every", 0))
    more.update({k: x for k, x in v.items() if not hasattr(ps.Case, k)})
    load = ps.mf.load
    if fp4:                                                                              # as line 22 of the model file with act = "fp4"
        ps.mf.load = lambda *a, **k: (lambda d: {**d, "moe": {**d["moe"], "act": "fp4"}})(load(*a, **k))
    try:
        case = replace(ps.BEST[NAME[m]], **{k: x for k, x in v.items() if hasattr(ps.Case, k)}, more=tuple(more.items())); r = ps.run(case)
    finally:
        ps.mf.load = load; rec.WHOLE = rec.EVERY = False
    return dict(model=NAME[m], act="fp4" if fp4 else "as in the model file", ctx=case.ctx // 1000, tokens=case.ctx, requests=case.requests, tok_s_user=round(r["user"], 2), tok_s=round(r["package"]), step_ms=round(r["step_us"] / 1000, 3),
                tbs=round(r["read_us"] * r["full"] * r["case"].link / 1000 * 16 / r["step_us"], 3), of_read=round(r["read_us"] * r["full"] / r["step_us"], 3))


def lines():
    for x in LIST.read_text().splitlines():
        if x.strip() and not x.startswith("#"):
            name, run = (y.strip() for y in x.split("|")); yield name, run


if __name__ == "__main__":
    what, names = (sys.argv[1] if len(sys.argv) > 1 else "all"), sys.argv[2:]
    if what == "try":
        print(json.dumps(play(" ".join(names)), indent=1)); sys.exit()
    if what == "check":
        have, bad = {r["name"]: r for r in json.loads(STORED.read_text())}, 0
        for name in names or FRONT:
            t, old = time.time(), have[name]; new = play(old["run"]); off = {k: (old[k], x) for k, x in new.items() if (abs(old[k] - x) > .0015 if isinstance(x, float) else old[k] != x)}; bad += bool(off)
            print(f"{name}: {new['tok_s_user']} tok/s per user, {new['tok_s']} per package, {'as stored' if not off else f'DIFFERS {off}'} ({time.time() - t:.0f} s)", flush=True)
        sys.exit(bad > 0)
    assert what == "all", __doc__
    rows = []
    for name, run in lines():
        rows.append(dict(name=name, run=run, **play(run))); print(rows[-1], flush=True)
    STORED.write_text("[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]\n")
