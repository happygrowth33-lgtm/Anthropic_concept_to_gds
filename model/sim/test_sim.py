#!/usr/bin/env python3
"""Tests of the package simulator itself: python3 model/sim/test_sim.py more | roof | planted (without a word: all; about three minutes of processor time)

more     more of any resource never makes a step longer
roof     with everything but the flash 20 times as fast a step takes as long as its pages need on the link
planted  the comparison with the circuits (check_parts.py) sees every one of the planted errors
"""
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_parts as cp  # noqa: E402
from package_sim import M4, V41F, Case, run  # noqa: E402

SHORT = {V41F: Case(model=V41F, share=224, ring=.33, part=8, steps=1, writes=""), M4: Case(model=M4, share=64, ring=.5, waves=2, part=64, steps=1, writes="")}
MORE = {"flash: 256 planes": dict(planes=256), "flash: tR 1 us": dict(tr=1.0), "link: 240 GB/s": dict(link=240.0), "HBM: columns 20 % faster": dict(more=(("ck", .8 / 2.34375),)),
        "HBM: rows twice as fast": dict(more=(("t_act", 4.5),)), "HBM: no refresh": dict(more=(("t_ref", 0),)), "ports: 128 GB/s from the network": dict(more=(("store", 128),)),
        "tiles and vector units 20 % faster": dict(more=(("cycle", .8),)), "expert tiles twice as fast": dict(more=(("a_ns", .5), ("b_ns", .5))), "second die: bridge ten times as wide": dict(more=(("bridge", 2360),)),
        "network without delay": dict(more=(("net", 0),)), "activations gathered at once": dict(more=(("gather", 0),))}
FAST = dict(ck=.02, t_act=.2, t_ref=0, net=0, cycle=.02, a_ns=.05, b_ns=.05, b_lat=0, bridge=1e9, gather=0, tres=0, store=1e9, port=.02, k_open=0, k_lat=0, k_turn=0, quiet=0, lat=0, back=0, tr=1, g_turn_wr=4,
            g_turn_rw=6)                                                          # HBM, tiles and vector units 20 to 50 times as fast as they are, no delays
# name: settings of the simulator; bug = n: another rule in the code
PLANTED = {"one page per plane instead of two": dict(bug=3), "pages only in order, no window": dict(win=1), "32 instead of 64 pages asked for per lane": dict(slots=32), "tR 10 % longer": dict(slower=1.1),
           "writes of the next layer do not wait for reads of this one": dict(bug=1), "ring gives its room back only when a whole expert is read": dict(bug=4), "tile B takes the newest part first": dict(bug=5),
           "no second pass for an expert with more tokens than rows": dict(bug=6), "HBM: a change of direction costs nothing": dict(bug=2), "HBM: no refresh": dict(t_ref=0), "HBM: rows open twice as fast": dict(t_act=4.5),
           "HBM: no guaranteed share": dict(share=0), "HBM: phases of writes half as long": dict(w_len=64), "link: 5 % more credits": dict(credits=1008), "link: pipelines 5 cycles shorter": dict(delay=10)}


def more():
    bad = 0
    for m, base in SHORT.items():
        b = run(base)["step_us"]
        print(f"{m}: {b / 1000:.3f} ms", flush=True)
        for name, v in MORE.items() if m == V41F else list(MORE.items())[2:5]:
            t = run(replace(base, **v))["step_us"]
            bad += t > 1.005 * b
            print(f"  {name:40s} {t / 1000:7.3f} ms {100 * (t / b - 1):+6.2f} %{'  LONGER' if t > 1.005 * b else ''}", flush=True)
    return bad


def roof():
    bad = 0
    for m, base in SHORT.items():
        r = run(replace(base, ring=.5, latency=0, control=0, more=tuple(FAST.items())))
        ideal = r["read_us"] * r["full"]
        bad += abs(r["step_us"] / ideal - 1) > .01
        print(f"{m}: everything but the flash 20 times as fast {r['step_us'] / 1000:.3f} ms, pages alone on the link {ideal / 1000:.3f} ms, {100 * (r['step_us'] / ideal - 1):+.2f} %", flush=True)
    return bad


def table(**more):
    """All rows of check_parts with other settings: errors of the rates."""
    real, cp.OUT[:] = cp.sim, []
    slow = more.pop("slower", 1)
    def sim(mode, **k):
        k = {**k, **{n: v for n, v in more.items() if (n in ("credits", "delay")) == (mode == "link")}}
        if slow != 1:
            k["tr"] = k.get("tr", 2000) * slow
        return real(mode, **k)
    cp.sim = sim
    try:
        cp.everything()
    finally:
        cp.sim = real
    return {(r["part"], r["source"], r["what"]): r["off"] for r in cp.OUT if r["off"] is not None}


def planted():
    good, missed = table(), 0
    for name, v in PLANTED.items():
        t = table(**v)
        worse = sorted(((abs(t[k]) - abs(good[k]), k) for k in t), reverse=True)
        seen = sum(d > .03 for d, _ in worse)                                  # rows whose error grows by more than 3 % of the measured value
        missed += not seen
        d, k = worse[0]
        print(f"  {name:62s} {'seen' if seen else 'MISSED'} in {seen:3d} of {len(t)} rows, most in {k[1]}: {k[2][:60]} {100 * good[k]:+.1f} -> {100 * t[k]:+.1f} %", flush=True)
    return missed


if __name__ == "__main__":
    bad = sum(dict(more=more, roof=roof, planted=planted)[w]() for w in (sys.argv[1:] or ("more", "roof", "planted")))
    sys.exit(f"{bad} tests failed" if bad else 0)
