#!/usr/bin/env python3
"""Measures what the network gets through and writes it as a flat list, one entry per number: what, width_bits, clock_ghz, value, unit, needed, log.

  python tb/soc/mesh/rates.py OUT.json [part ...]       parts: link hop load width512 width1024 width2048 (default: all); dense, uniform, groups: a part of load
Entries with the same `what` and width are replaced, so parts can be measured one after another. The whole results stand in OUT.log, one line of JSON for every run.
The mesh is the real one: 8 columns, 13 rows, nodes at x = 0 in rows 4, 6 and 8, every node on its own clock, phases moving by 1,760 ps. Wires: 500 ps between columns,
300 ps between rows (repeaters on M8 and M9). For the memory ports the upper half is enough (rows 0 to 5): their words never leave their half. Environment as in run.py."""
import json
import os
import sys
import time
from pathlib import Path

import run as bench

SIZE, HALF = {"nx": 8, "ny": 13, "wests": 336, "warm": 500}, {"nx": 8, "ny": 6, "wests": 16, "warm": 500}
WIRES = {"dx": 500, "dy": 300}


class Out:
    def __init__(self, path):
        self.path, self.log = Path(path), Path(path).with_suffix(".log")
        self.list = json.loads(self.path.read_text()) if self.path.exists() else []

    def run(self, kind, params, opts, env=os.environ):
        prog, rtl = bench.build(kind, params, env)
        t = time.time()
        code, res, text = bench.run(prog, {"seed": 1, **opts}, 1500)
        for r in res:
            with open(self.log, "a") as f:
                f.write(json.dumps({**r, **params, **opts, "seconds": round(time.time() - t, 1), "rtl": rtl, "date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}) + "\n")
        if code or not res: raise SystemExit(f"{kind} {params} {opts}: {text[-1500:]}")
        return res[-1]

    def add(self, what, value, unit, needed=None, width=2048, run_bits=64):     # run_bits: data bits of a word in the run. Words per cycle do not depend on the width, so most runs use short words
        self.list = [x for x in self.list if (x["what"], x["width_bits"]) != (what, width)]
        self.list.append({"what": what, "width_bits": width, "clock_ghz": 1.0, "value": round(value, 4), "unit": unit, "needed": needed, "run_bits": run_bits, "log": str(self.log)})
        self.path.write_text(json.dumps(self.list, indent=1) + "\n")
        print(f"{width:5} {what}: {value:.4g} {unit}" + (f" (needed {needed})" if needed is not None else ""), flush=True)


def link(o):
    for d in (0, 300, 500, 900, 1200, 1500):
        r = o.run("link", {}, {"mode": "rate", "delay": d})
        o.add(f"one link, words per cycle, worst of 20 phases, wires of {d} ps each way", r["words_per_cycle"], "words/cycle", 1.0 if d <= 900 else None)


def hop(o):
    for name, w in (("without wires", {"dx": 0, "dy": 0}), ("wires 500 ps between columns, 300 ps between rows", WIRES)):
        r = o.run("mesh", {}, {"mode": "hop", "words": 240, **SIZE, **w})
        o.add(f"cycles per link, memory plane, {name}", r["memory_cycles_per_hop"], "cycles", 6)
        o.add(f"cycles per link, second plane, {name}", r["second_cycles_per_hop"], "cycles", 6, 512)
        o.add(f"cycles from socket to socket on top of that, memory plane, {name}", r["memory_ends"], "cycles")


def load(o, only=""):
    for p, text, seeds in (("dense", "all 32 ports, every word for any one tile of their half", 1), ("uniform", "64 tiles, every word for any other tile", 1),
                           ("groups", "all nodes, words for any set of columns and rows", 4)):     # groups: few words with many copies, one run alone says little
        if only not in ("", p): continue
        opts = {"mode": "load", "pattern": p, **SIZE, "cycles": 3000}
        a, b, c = ([o.run("mesh", par, {**opts, **w, "seed": s}) for s in range(1, seeds + 1)] for par, w in (({}, WIRES), ({"ONE_CLOCK": 1}, {}), ({}, {})))
        mean = lambda rs, key="arrived_per_cycle": sum(r[key] for r in rs) / len(rs)
        o.add(f"full load, {text}: memory plane, arrived", mean(a), "words/cycle")
        o.add(f"full load, {text}: memory plane, share of the same mesh on one clock", 100 * mean(a) / mean(b), "%", 97)
        o.add(f"full load, {text}: the same without wires", 100 * mean(c) / mean(b), "%", 97)
        k = "second_arrived_per_cycle"
        o.add(f"full load, {text}: second plane, share of the same mesh on one clock", 100 * mean(a, k) / mean(b, k), "%", 97, 512)


def width(o, md):
    par = {"MD": md, "SD": 576, "SLICE": min(md, 1024)}
    env = {**os.environ, "VFLAGS": "--x-initial fast --x-assign fast"}  # a rate does not depend on what the registers hold at first; the program gets smaller
    for split, how in ((0, "every word for all 16"), (1, "every word for one of them, in turn")):
        r = o.run("mesh", par, {"mode": "port16", "ports": 1, "split": split, **HALF, **WIRES, "cycles": 2000}, env)
        o.add(f"one memory port to a block of 4 x 4 tiles, {how}: out of the port", r["gb_s_per_sender_at_1_ghz"], "GB/s", 200, md, md)
    r = o.run("mesh", par, {"mode": "port16", "ports": 16, "split": 1, **HALF, **WIRES, "cycles": 2000}, env)
    o.add("16 ports of one half at once, each to the 16 tiles of its block in turn: out of one port", r["gb_s_per_sender_at_1_ghz"], "GB/s", 200, md, md)
    r = o.run("mesh", par, {"mode": "load", "pattern": "dense", "planes": 1, **HALF, **WIRES, "cycles": 4000}, env)
    o.add("all 16 ports of a half at once, each to any of its 32 tiles: out of one port", r["gb_s_per_sender_at_1_ghz"], "GB/s", 200, md, md)
    o.add("all 16 ports of a half at once, each to any of its 32 tiles: out of the slowest port", r["least_of_one_sender"] * md / 8, "GB/s", 200, md, md)
    if md < 1600: return                                                # a word per cycle is not 200 GB/s
    r = o.run("mesh", par, {"mode": "load", "pattern": "dense", "planes": 1, "load": 100 * 1600 / md, **HALF, **WIRES, "cycles": 4000}, env)
    o.add("all 16 ports of a half offer 200 GB/s each, to any of the 32 tiles: out of one port", r["gb_s_per_sender_at_1_ghz"], "GB/s", 200, md, md)
    o.add("all 16 ports of a half offer 200 GB/s each, to any of the 32 tiles: out of the slowest port", r["least_of_one_sender"] * md / 8, "GB/s", 200, md, md)


def main():
    o = Out(sys.argv[1])
    parts = {"link": link, "hop": hop, "load": load, **{p: (lambda o, p=p: load(o, p)) for p in ("dense", "uniform", "groups")}, **{f"width{w}": (lambda o, w=w: width(o, w)) for w in (512, 1024, 2048)}}
    for p in sys.argv[2:] or [p for p in parts if p not in ("dense", "uniform", "groups")]: parts[p](o)


if __name__ == "__main__":
    main()
