#!/usr/bin/env python3
"""Every bus on the way of the data: how wide it is, what it can carry, what the models need, and what other widths would do to the speed.

  python model/bus_widths.py            the table and the sweep over all model files (minutes);
                                        writes results/bus_widths.json, docs/bus_widths.md and docs/img/bus_widths.svg
  python model/bus_widths.py --check    half a minute of processor time: reads the widths from the RTL and the plan again, repeats the table, every row of the
                                        sweep for the two main models and two rows for all files; fails if something differs
  python model/bus_widths.py --mesh     runs the cycle model of the memory plane again before the sweep (some minutes more)

Widths come from the lines of the RTL (`rtl/`) where a bus is declared, or from the plan (`docs/design/soc.md`) where nothing is built yet.
What the models need comes from the step model (`model/step`): the chain of every layer is played again with a record of what moves when.
Rates called measured are RTL simulations in `results/`.
Units: bytes and microseconds inside, GB/s outside. 1 byte per cycle at 1 GHz = 1 GB/s.
"""
import argparse
import copy
import ctypes
import json
import math
import os
import re
import subprocess
import sys
import textwrap
from collections import namedtuple
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from step import chain as base_chain
from step import modelfile as mf
from step import step as base_step
from step.chain import HEAD, TILES, VECTOR, Chain
from step.package import PAGE, PORTS, ROOT, Package
from step.step import Experts, Step

MODELS = ("minimax-m4", "deepseek-v4.1-flash")
CONTEXTS = (8000, 114400, 294000)
OUT, DOC, PICTURE = ROOT / "results/bus_widths.json", ROOT / "docs/bus_widths.md", ROOT / "docs/img/bus_widths.svg"
NEVER = 1e18
INVENTED = tuple(p.stem for p in (mf.FOLDER / "future").glob("*.toml"))                     # model files without a published model behind them
BRANCH = "not on main yet, branch work/cpu-mesh-dma"


def later(path):
    """A path for the page, with a word if the file comes in a later commit."""
    return f"`{path}`" + ("" if (ROOT / path).exists() else f" ({BRANCH})")


# ------------------------------------------------------------------------------------------------ the package with its widths
@dataclass(frozen=True)
class Wires(Package):
    """The package of the step model with the widths of its buses in bits. With these values it gives the same numbers as the step model. Two model files (ergo,
    nemotron-3-ultra) take up to 0.02 % longer: their late second parts go up the ring link with 224 GB/s, and the step model counts the 248 that HBM writes."""
    plane: int = 2048                       # memory plane: data bits of a link
    second: int = 576                       # second plane
    core: int = 2048                        # core-die bus of a flash channel and its decoders, data bits
    read_ports: int = 4                     # read ports of a flash channel, 512 bits each
    ring_bits: int = 1792                   # ring link, to HBM
    down_bits: int = 0                      # ring link, back from HBM; 0: as wide as the way there
    ring_ways: int = 2                      # 1: both ways share one set of wires
    near_bits: int = 1792                   # near link, words from HBM
    lanes_x: int = 8                        # chain of the activations: words of 16 activations per cycle (plan 8, RTL 4)
    act_bits: int = 576                     # activations into the store of a stack, per cycle (plan 576, RTL 288)
    sums_bits: int = 256                    # sums of a stack
    strip: int = 2048                       # words of the strip and of the two expert tiles of a channel
    reached: float = 0.0                    # share of a link's width that the network reached in RTL at full load; 0: what the cycle model gives


def fed(p, kind):
    """Share of its speed at which an attention tile gets its words from the memory plane: cycle model, or the rate of the RTL for the two kinds that fill the
    links (64 bytes per cycle and tile are all that 1,024 bits can bring)."""
    x, best = (MESH["tile_busy"][str(w)][kind] for w in (p.plane, 2048))
    return max(x, min(best, p.reached * p.plane / 1024)) if p.reached and kind in ("own blocks", "words for 4 tiles") else x


class WideChain(Chain):
    """The records of a layer; a narrow memory plane makes the tiles wait. `flows`: for every record bytes read from HBM, out of the ports, into the vector
    tiles, for the other die, written; share of its time in which the busiest line between the attention tiles and the operand port of a tile are taken; 1 if
    its words go to several tiles."""

    def __init__(s, step, *key):
        s.flows, s.asked, s.copied = [], {}, False
        super().__init__(step, *key)
        s.act *= max(1.0, 576 / min(step.p.act_bits, step.p.second))                       # a packet of 128 activations needs so many cycles

    def vector(s, steps, read, written, far=0.0, normed=0.0):
        p, into, n = s.p, read + s.add_bytes, len(s.records)
        steps_ = steps + s.add_steps
        super().vector(steps, read, written, far, normed)
        if len(s.records) == n:
            return
        s.flows.append((s.tok * read, s.tok * into, s.tok * into, s.tok * far, s.tok * written, 0.0, 0.0, 0.0))
        # the time of the step model with another number than 256 bytes per cycle
        if p.plane != 2048 or s.step.net < NEVER:
            word, thirds = p.plane / 8, math.ceil(8 * s.sets / 3) / (8 * s.sets / 3)
            row = max(into * i * (8 - i) / 16 / p.row + far * i / 8 for i in range(1, 9))
            cycles = s.tok / p.dies * max(steps_ * thirds / p.lanes, normed * thirds / (4 * p.lanes), max(into, written) / (8 * word), row / word)
            t = max(cycles * 1e-3 / p.clock / p.speed("vector"), s.tok * into / s.step.net)  # and all words come out of the ports
            unit, load, _, _, *rest = s.records[n]
            s.records[n] = unit, load, t, t, *rest

    def record(s, unit, load, work, last, operands, data, bridge, store):
        if unit == TILES:
            reads = data - store * s.w_as_r
            slow, line = s.slower(work, reads)
            s.flows.append((reads, reads + operands, 0.0, bridge, store, line, min(1.0, load * s.busy / (last * s.cycle)) if last else 0.0, float(s.copied)))
            work, last = work * slow, last * slow
        super().record(unit, load, work, last, operands, data, bridge, store)

    def products(s, *names):
        s.copied = True
        super().products(*names)
        s.copied = False

    def attention(s, reads, *more):
        for y in reads:                                                                     # requests to the ports: one per 4 KiB, or one per chosen piece
            k, unit = mf.entries(y["cand"], s.ctx), y["cand"].get("unit", 1)
            pieces = k * y["bytes"] / 4096 if y["shared"] or unit * y["bytes"] % 4096 == 0 else k / unit
            s.asked[len(s.records)] = s.asked.get(len(s.records), 0.0) + pieces * (1 if y["shared"] else s.q) * s.requests
        super().attention(reads, *more)

    def slower(s, work, reads):
        """How much longer a record of the attention tiles takes on a memory plane of other width, and the share of its busiest line. Products: every beat needs
        64 bytes of weights, which go to several tiles at once; attention and searches: every tile reads blocks of its own. The step model counts what 2,048
        bits give."""
        if not work:
            return 1.0, 0.0
        need = reads / (work * 1e3 * s.p.clock * s.p.dies * s.p.tiles)                      # bytes per cycle and tile if every word went to one tile
        kind = "own blocks" if not s.copied or need > 32 else "words for 4 tiles" if need > 10 else "words for 8 tiles"
        got, best = fed(s.p, kind) * 64, MESH["tile_busy"]["2048"][kind] * 64
        want = min(need, best) if kind == "own blocks" else best                            # bytes per cycle that every tile takes in
        return max(1.0, want / got), min(1.0, want / got) * MESH["busiest"][str(s.p.plane)][kind]


class WideExperts(Experts):
    """The experts of a layer with the widths of the ring link, the chain of the activations, the sums and the strip."""

    def __init__(s, step, kind, q):
        p = step.p
        s.up_rate = min(p.ring_bits / 8, p.strip / 8, 256) * 1e3 * p.clock * step.channels
        super().__init__(step, kind, q)
        s.b_rate *= min(p.down_bits or p.ring_bits, 2048, p.strip) / 1792                   # words of 2,048 bits over the wires of the ring link
        s.slow = max(1 / s.b_rate, 1 / step.rd)
        s.network *= 8 / p.lanes_x
        s.results *= 256 / p.sums_bits
        s.ways = [(more, again, rate * min(1.0, p.strip / 2048)) for more, again, rate in s.ways]
        s.rings = s.sizes()

    def _late(s, ring):
        """Second parts that come late go to HBM and back over the ring link: the formula of the step model with the rates of the link where these are lower."""
        t = s.step
        s.step = SimpleNamespace(stream=t.stream, rd=min(t.rd, s.b_rate), wr=min(t.wr, s.up_rate))
        try:
            return super()._late(ring)
        finally:
            s.step = t

    def time(s, gap, ring, work=0.0):
        t, stay, best, p = s.step, s.all - s.fresh, None, s.step.p
        ring = np.minimum(ring, np.maximum(0.0, gap - work) * min(t.stream, s.up_rate))
        late, stall = s._late(ring)
        rest = (s.fresh - ring) / t.stream + stall
        rest = np.maximum(rest, np.minimum(ring * s.slow + rest - s.places / t.stream, (s.fresh - s.places) * s.slow))
        for more, again, rate in s.ways:
            b, up = ring + late + stay + again * s.all, more * s.fresh + late               # out of HBM and into it while the experts are computed
            hbm = (b + s.data) / t.rd + up / t.wr + s.sums
            link = b / s.b_rate if p.ring_ways == 2 else b / s.b_rate + up / s.up_rate
            left = np.maximum(np.maximum(rest, np.maximum(link, up / s.up_rate)), np.maximum(hbm, max((1 + again) * s.all / rate, s.network)))
            best = (left, hbm) if best is None else (np.minimum(best[0], left), np.where(left < best[0], hbm, best[1]))
        return np.maximum(np.maximum(work + s.read, s.results), gap + np.maximum(best[0], s.beside + 2.5 * t.latency)), best[1]


# ------------------------------------------------------------------------------------------------ the chain with a limit of the network and a log
def core():
    """chain.c of the step model with two additions: the network takes at most `net` bytes per us out of the HBM ports, and every step of the loop can be
    written down. Each place in the source is looked for; if chain.c has changed there, this stops."""
    src, new, lib = base_chain.HERE / "chain.c", ROOT / "build/model/bus_chain.c", ROOT / "build/model/bus_chain.so"
    text = src.read_text()
    for old, more in (
            ("static int play(int n,", "static double net = NEVER, *note = 0;\nstatic int notes = 0, most = 0;\n"
             "void bus_set(double limit, double *log, int size) { net = limit, note = log, most = size, notes = 0; }\nint bus_notes(void) { return notes; "
             "}\n\n"),
            ("        if (fill > 0) fill = min(stream, wr * max(0, 1 - sum / rd));",
             "        if (sum > net) {                    // reads and, as they are few, the time of the writes\n"
             "            for (int i = 0; i < 3; i++) gets[i] *= net / sum;\n            sum = net;\n        }\n"),
            ("        t += d, ring += fill * d;",
             "        if (note && notes < most) {\n            double *o = note + 13 * notes++;\n"
             "            o[0] = d, o[1] = fill, o[2] = gets[0], o[3] = tile->wave >= 0 ? gets[1] : 0, o[4] = vec->wave >= 0 ? gets[2] : 0;\n"
             "            for (int u = 0; u < 2; u++) {\n                run_t *r = &run[u];\n"
             "                o[5 + u] = r->wave >= 0 && r->store > 1 ? r->port : 0, o[7 + u] = r->wave >= 0 && r->bridge > 1 ? r->way : 0;\n"
             "                o[9 + u] = r->wave >= 0 ? pos[r->wave] : -1;\n            }\n"
             "            o[11] = loads >= 0 ? pos[loads] : -1, o[12] = leaves >= 0;\n        }\n")):
        if text.count(old) != 1:
            raise SystemExit(f"model/step/chain.c has changed at: {old.strip()}")
        text = text.replace(old, more + old)
    if not lib.exists() or not new.exists() or new.read_text() != text:
        lib.parent.mkdir(parents=True, exist_ok=True)
        new.write_text(text)
        tmp = lib.with_suffix(f".{os.getpid()}")
        subprocess.run([os.environ.get("CC", "cc"), "-O2", "-shared", "-fPIC", "-o", tmp, new], check=True)
        tmp.replace(lib)
    c = ctypes.CDLL(str(lib))
    c.bus_set.argtypes = ctypes.c_double, ctypes.POINTER(ctypes.c_double), ctypes.c_int
    return c


CORE = core()

# cycles of a block of 4 KiB in a tile, tiles that get it
KINDS = {"own blocks": (64, 1), "M4 attention": (112, 1), "words for 4 tiles": (64, 4), "words for 8 tiles": (64, 8)}
# blocks of 4 KiB that a tile asks for in advance: the plan (soc.md 5.5). The attention tile of today has 8, those runs stand beside
SLOTS = 32
# slots, widths, ns: with more blocks under way it takes longer until the flow is steady
RUNS = ((SLOTS, (512,), 24000), (SLOTS, (1024, 2048, 4096), 9000), (8, (512, 1024, 2048, 4096), 3000))


@lru_cache(None)
def network():
    """The network study (studies/soc_noc/noc.py) as a module. It reads its arguments when it is imported."""
    import contextlib
    import io
    sys.path.insert(0, str(ROOT / "studies/soc_noc"))
    argv, sys.argv = sys.argv, ["noc.py", os.devnull, "none"]
    with contextlib.redirect_stdout(io.StringIO()):
        import noc
    sys.argv = argv
    sys.path.pop(0)
    return noc


def mesh_flow():
    """The memory plane with other widths along the columns (the way in from the ports) than along the rows, as a steady flow: load of the busiest link of each
    direction in per cent of what it carries, if every tile of half a die gets what it can use. Above 100 % the tiles wait."""
    noc, out = network(), []
    for kind, (cycles, share) in KINDS.items():
        for col, row in ((2048, 2048), (2048, 1024), (1024, 2048)):
            net, entries = noc.mesh("1y2048", cols=8, rows=4)
            net.F[:, [0, 2]], net.F[:, [1, 3]] = 2048 // col, 2048 // row
            order = [r * net.C + c for c in range(net.C) for r in range(net.R)]
            groups = [order[i:i + share] for i in range(0, len(order), share)]
            load = noc.path_loads(net, [(net.at(*e[:3]), g, 4096 / cycles / len(entries)) for x in entries for e in x for g in groups])
            out.append(dict(kind=kind, columns=col, rows=row, columns_pct=round(100 * float(load[:, [0, 2]].max())),
                            rows_pct=round(100 * float(load[:, [1, 3]].max()))))
    return out


def mesh_runs(runs=RUNS):
    """The memory plane at other widths: cycle model of the network study with half a die of the plan, 8 x 4 attention tiles and 16 ports of 200 GB/s.
    4,096 bits: the plane of 2,048 bits with twice as many cycles per ns, because that model has no links wider than a word."""
    noc, out = network(), []
    for n, bits, long in runs:
        for w in bits:
            for kind, (cycles, share) in KINDS.items():
                k = max(1, w // 2048)
                r = noc.attention(f"1y{min(w, 2048)}", cycles * k, share, hop=6 * k, credit=4 * k, depth=10, oq=4, hbm_lat=100 * k, T=long * k,
                                  warm=long * k * 7 // 15, seq=share > 1 or cycles == 64, slots=n,
                                  ctrl=noc.CTRL / k, cols=8, rows=4)
                out.append(dict(bits=w, slots=n, kind=kind, tile_busy=float(r["tile_busy"]), busiest=float(r["busiest_link"]),
                                latency=round(r["block_latency"] / k), from_ports_tbs=round(float(r["from_hbm_tbs"]) * k, 3),
                                pj=float(r["pj_per_bit"])))
                print(out[-1], flush=True)
    return out


def mesh_table(rows):
    """The runs with the slots of the plan by column, width and kind."""
    out = {}
    for r in rows:
        if r["slots"] == SLOTS:
            for c in ("tile_busy", "busiest", "from_ports_tbs", "pj"):
                out.setdefault(c, {}).setdefault(str(r["bits"]), {})[r["kind"]] = r[c]
    return out


MESH = mesh_table(json.loads(OUT.read_text()).get("mesh", [])) if OUT.exists() else {}


def play(table, waves, par, caps, shares, lags=None, net=NEVER, log=None):
    """As step.chain.play, with the limit of the network; with `log` the steps of a single run are returned as well."""
    d, at = ctypes.c_double, lambda a: a.ctypes.data_as(ctypes.POINTER(ctypes.c_double))
    lags = lags or (base_chain.LAGS if waves > 1 else base_chain.LAGS[:1])
    share, cap, lag = (x.ravel().astype(np.float64) for x in np.meshgrid(shares, caps, lags, indexing="ij"))
    out = np.zeros((len(cap), 6))
    note = np.zeros((40000, 13)) if log else None
    CORE.bus_set(net, at(note) if log else None, 40000)
    if CORE.plays(len(table), at(table), waves, (d * len(par))(*par), len(cap), at(cap), at(share), (ctypes.c_int * len(lag))(*map(int, lag)), at(out)):
        raise RuntimeError("the chain stands still")
    found = np.column_stack([out, cap]).reshape(len(shares), -1, 7)
    return (found, note[:CORE.bus_notes()]) if log else found


class WideStep(Step):
    """The step model on a package of `Wires`."""

    def __init__(s, m, ctx, n, p=Wires(), skew=0.0):
        super().__init__(m, ctx, n, p, skew)
        ports = PORTS * p.hbm
        # what is narrower than the link holds the flash back
        s.stream = min(s.stream, min(p.core, 512 * p.read_ports, p.strip) / 8 * 1e3 * p.clock * s.channels)
        s.up = min(s.stream, min(p.ring_bits, p.strip, 2048) / 8 * 1e3 * p.clock * s.channels)     # what the ring link takes of the stream
        # 0.97: share of a link's cycles that the mesh keeps under full load (soc.md 5.1)
        exit_ = min(p.plane / 8 * 0.97, p.near_bits / 8)
        s.net = NEVER if exit_ * p.clock * 1e3 * ports >= s.rd else exit_ * p.clock * 1e3 * ports

    def end(s):
        """A draft model that is counted by its products waits for a narrower network, too: the same formula with the rate of its words."""
        (t, busy), p, dr = super().end(), s.p, s.m["draft"]
        if s.q == 1 or s.drafts or "like" in dr:
            return t, busy
        rate = p.halves * (p.tiles // 2) * 8192e3 * p.clock * p.speed("tiles") * p.tile_use * 0.85
        tiles = s.n * dr["tokens"] * dr.get("macs", dr.get("layers", 5) * sum(map(s.products, s.order)) / len(s.order)) / rate
        slow = max(1.0, MESH["tile_busy"]["2048"]["words for 4 tiles"] / fed(p, "words for 4 tiles"))
        return t + (max(tiles * slow, s.draft_weights() / min(s.rd, s.net)) - max(tiles, s.draft_weights() / s.rd)), busy

    def keep(s, make, *key):
        return super().keep({Experts: WideExperts, Step.gaps: WideStep.gaps}.get(make, make), *key)

    def chain(s, *key):
        if key not in s.chains:
            s.chains[key] = WideChain(s, *key)
        return s.chains[key]

    def setting(s, kinds, waves, q):
        parts = [s.chain(k, waves, q, i == 0) for i, k in enumerate(kinds)]
        table = parts[0].table if len(parts) == 1 else np.concatenate([c.table for c in parts])
        act, leave = 0.0, 0
        for i, c in enumerate(parts):
            if s.ops[c.kind]["experts"]:
                act, leave = c.act, sum(len(x.table) for x in parts[:i]) + c.leave
        p = s.p
        return parts, table, (s.latency, act, leave, s.rd, s.wr, s.up, s.bridge, p.store * 1e3 * PORTS * p.hbm * p.clock * p.speed("ports"))

    def gaps(s, kinds, waves, q, caps, shares):
        _, table, par = s.setting(kinds, waves, q)
        return play(table, waves, par, caps, shares, net=s.net)

    def layer(s, kinds, q, before=0.0, work=0.0):
        x, best = s.keep(Experts, kinds[-1], q), None
        for waves in s.tries(q):
            r = s.keep(Step.gaps, kinds, waves, q, tuple(x.rings), s.p.shares)
            gap, ring = r[:, :, 0] + before, np.minimum(r[:, :, 1] + before * s.up, r[:, :, 6])
            us, hbm = x.time(gap, ring, work)
            i, k = us.argmin(axis=1), np.arange(len(us))
            new = np.column_stack([us[k, i], gap[k, i], ring[k, i], np.full(len(k), waves), r[k, i, 2:6]])
            new[:, 6] += hbm[k, i]
            best = new if best is None else np.where(new[:, :1] < best[:, :1], new, best)
        return best


# ------------------------------------------------------------------------------------------------ what moves when
FLOWS = ("flash", "ring_in", "ring_out", "out", "vec", "store", "made", "way", "way_vec", "hbm", "hbm_rd", "hbm_wr", "act", "chain", "sums", "down", "fields",
         "tile", "vector", "inside", "rows", "own", "fed")
# Bytes per us of the whole package: read from flash; into the ring; out of it; out of the ports into the memory plane; into the vector tiles; written into the
# ports, and the part
# that the attention tiles make; to the other die, one way, and the part that comes from the vector tiles; busy share of HBM; its bytes; activations into the
# store of a stack; words
# of the chains; sums; store of the down results, one way. Requests per us. Shares of time: attention tiles, vector tiles, busiest line between the attention
# tiles, operand ports.
# Bytes into the attention tiles: blocks of their own, words that several of them get
Phase = namedtuple("Phase", "us flows")


class Replay:
    """The best order of a step played again: a list of phases with constant rates."""

    def __init__(s, step):
        s.step, s.phases, p = step, [], step.p
        s.result = step.best()
        i = p.shares.index(s.result["share"])
        rows = list(step.layers())
        seen, first = {}, None
        for k, (row, layer) in enumerate(zip(rows, s.result["layers"])):
            if k == 0:
                s.phases += s.before(row, s.result["end"], s.result["held"] if p.plan == "pause" else 0.0, i)
            elif row not in seen:
                seen[row] = s.layer(*row, 0.0, 0.0, i, layer.us)
                s.phases += seen[row]
            else:
                s.phases += seen[row]
        last = next((k for k, kind in enumerate(reversed(step.order)) if step.ops[kind]["experts"]), len(step.order))
        if last:
            s.phases += s.alone(*step.order[-last:], q=step.q)
        s.phases.append(Phase(max(s.result["us"] - sum(x.us for x in s.phases), 0.0), {}))     # time that writes of the flash take and no pause holds
        s.us = np.array([x.us for x in s.phases])
        s.rates = np.array([[x.flows.get(f, 0.0) for f in FLOWS] for x in s.phases])

    # -------------------------------------------- a chain
    def chain(s, kinds, waves, q, cap, share, lag, hold=0.0):
        """Phases of the work between two layers of experts, from the log of the chain."""
        t, p = s.step, s.step.p
        parts, table, par = t.setting(kinds, waves, q)
        _, log = play(table, waves, par, (cap,), (share,), (lag,), t.net, True)
        flows = np.array([f for c in parts for f in c.flows]).reshape(-1, 8)
        asked = np.zeros(len(table))
        at = 0
        for c in parts:
            for k, v in c.asked.items():
                asked[at + k] = v
            at += len(c.table)
        # us that a record runs
        runs = {u: np.bincount(log[log[:, u] >= 0, u].astype(int), weights=log[log[:, u] >= 0, 0], minlength=len(table)) for u in (9, 10, 11)}
        act = next((c for c in parts if t.ops[c.kind]["experts"]), None)
        packet = 72 * act.tok * math.ceil(act.e["input"] / 128) * (1 if t.form(act.kind)["act"] == "fp4"
            else 2) / act.act if act is not None and act.act else 0.0
        out = []
        for d, fill, g0, g1, g2, p0, p1, w0, w1, r0, r1, r2, leaves in log:
            f = dict.fromkeys(FLOWS, 0.0)
            f["flash"] = f["ring_in"] = fill
            for r, u in ((int(r0), 9), (int(r1), 10)):
                if r >= 0:
                    n = waves / max(runs[u][r], 1e-9)
                    reads, into, vec, far, written = flows[r, :5] * n
                    f["out"] += into - (table[r, 4] * n if u == 9 else 0.0)
                    f["hbm_rd"] += reads
                    f["vec"] += vec
                    f["way"] += far
                    f["way_vec"] += far * (u == 10)
                    f["store"] += written
                    f["hbm_wr"] += written
                    f["made"] += written * (u == 9)
                    f["fields"] += asked[r] * n if asked[r] else reads / 4096
                    f["tile" if u == 9 else "vector"] = 1.0
                    f["inside"] += flows[r, 5]
                    f["rows"] += flows[r, 6]
                    if u == 9:
                        f["fed" if flows[r, 7] else "own"] += 64e3 * p.clock * p.dies * p.tiles if flows[r, 7] else reads
            if r2 >= 0 and runs[11][int(r2)] > 0:
                x = table[int(r2), 4] * waves / runs[11][int(r2)]
                f["out"] += x
                f["hbm_rd"] += x
                f["fields"] += x / 4096
            f["hbm"] = (g0 + g1 + g2) / t.rd + fill / t.wr
            f["hbm_wr"] += fill
            f["act"] = packet if leaves else 0.0
            out.append(Phase(d, f))
        return out

    def alone(s, *kinds, q):
        t = s.step
        us, waves, lag = min((x[0], w, k) for w in t.tries(q) for k, x in enumerate(t.gaps(kinds, w, q, (0.0,), (1.0,))[0]))
        return s.chain(kinds, waves, q, 0.0, 1.0, lag)

    # -------------------------------------------- a layer of experts
    def pick(s, kinds, q, before, work, i):
        """The order of the waves and the ring that the step model chose for a layer: waves, size of the ring, order, gap, bytes in the ring."""
        t, best = s.step, None
        x = t.keep(Experts, kinds[-1], q)
        for waves in t.tries(q):
            r = t.keep(Step.gaps, kinds, waves, q, tuple(x.rings), t.p.shares)[i]
            gap, ring = r[:, 0] + before, np.minimum(r[:, 1] + before * t.up, r[:, 6])
            us, _ = x.time(gap, ring, work)
            j = int(us.argmin())
            if best is None or us[j] < best[0]:
                lags = len(r) // len(x.rings)
                best = us[j], waves, r[j, 6], j % lags, gap[j], ring[j]
        return best

    def layer(s, kinds, q, before, work, i, whole):
        us, waves, cap, lag, gap, ring = s.pick(kinds, q, before, work, i)
        return s.chain(kinds, waves, q, cap, s.step.p.shares[i], lag) + s.experts(kinds[-1], q, gap, ring, work, max(us, whole))

    def experts(s, kind, q, gap, ring, work, us):
        """The phase of the experts: first while the rest of the stream arrives, then without it. What has no fixed moment is spread over the whole phase, so
        its rate is the lowest that does not make the layer longer."""
        t, x, p, e = s.step, s.step.keep(Experts, kind, q), s.step.p, s.step.form(kind)
        ring = min(ring, max(0.0, gap - work) * min(t.stream, x.up_rate))
        late, stall = map(float, x._late(ring))
        rest, left = (x.fresh - ring) / t.stream + stall, max(us - gap, 1e-6)
        ways = []
        for more, again, rate in x.ways:
            b, up = ring + late + x.all - x.fresh + again * x.all, more * x.fresh + late
            ways.append((max(rest, b / x.b_rate, (b + x.data) / t.rd + up / t.wr + x.sums, (1 + again) * x.all / rate, x.network), b, up, again))
        _, b, up, again = min(ways)
        tok, digits, real = t.n * q, 1 if e["act"] == "fp4" else 2, e["experts"] / (e["experts"] + e.get("zero", 0))
        pairs = tok * e["choices"] * real
        f = dict(ring_out=b / left, ring_in=up / left, out=x.data / left, hbm_rd=(b + x.data) / left, hbm_wr=up / left,
                 chain=pairs * digits * (e["input"] + e["width"]) / 16 * 9 / left,
                 sums=tok * t.sums / left, down=2 * pairs * e["input"] / left, fields=x.data / 4096 / left)
        f["hbm"] = min(1.0, ((b + x.data) / t.rd + up / t.wr + x.sums) / left)
        f["hbm_rd"] += f["down"]
        f["hbm_wr"] += f["down"] + f["sums"]
        rest = min(rest, left)
        both = Phase(rest, f | dict(flash=(x.fresh - ring) / max(rest, 1e-6))), Phase(left - rest, f)
        return [x for x in both if x.us > 1e-6]

    def before(s, row, end, held, i):
        """End of the step before: output matrix, draft model, control; then the first layer. The ring of the first layer fills meanwhile, once the flash has
        written."""
        t, kinds, q = s.step, row[0], row[1]
        us, waves, cap, lag, gap, ring = s.pick(kinds, q, end, held, i)
        phases = s.alone(HEAD, q=t.q)
        if t.q > 1 and not t.drafts:
            dr = t.m["draft"]
            if "like" in dr:
                phases += s.alone(*[dr["like"]] * dr.get("layers", 5), q=dr["tokens"])
            else:
                spent = sum(x.us for x in phases) + sum(x.us for x in s.alone(HEAD, q=dr["tokens"])) + t.p.control
                long = max(end - spent, 1e-3)
                w = t.draft_weights() / long
                phases += [Phase(long, dict(out=w, hbm_rd=w, hbm=w / t.rd, fields=w / 4096, tile=1.0))]
            phases += s.alone(HEAD, q=dr["tokens"])
        phases += [Phase(max(end - sum(x.us for x in phases), 0.0), {})]
        full, out, at = min(cap, max(0.0, end - held) * t.up), [], 0.0
        for x in phases:                                                                    # the flash fills the ring after its writes
            a, b = max(at, held), min(at + x.us, held + full / t.up)
            share = max(0.0, b - a) / x.us if x.us else 0.0
            more = dict(flash=t.up * share, ring_in=t.up * share, hbm_wr=x.flows.get("hbm_wr", 0.0) + t.up * share,
                        hbm=min(1.0, x.flows.get("hbm", 0.0) + t.up * share / t.wr))
            out.append(Phase(x.us, x.flows | more))
            at += x.us
        out += s.chain(kinds, waves, q, max(cap - full, 0.0), t.p.shares[i], lag)
        return out + s.experts(kinds[-1], q, gap, ring, 0.0, us)

    # -------------------------------------------- means and windows
    def mean(s, flow):
        return float(s.us @ s.rates[:, FLOWS.index(flow)] / s.us.sum())

    def peak(s, *flows, window=1000.0, weights=None):
        """Highest mean over `window` us of a step that repeats itself, of the sum of the flows. The largest mean begins or ends where a phase begins."""
        rate = sum(w * s.rates[:, FLOWS.index(f)] for f, w in zip(flows, weights or [1.0] * len(flows)))
        us, rate = np.tile(s.us, 3), np.tile(rate, 3)
        t = np.concatenate([[0.0], np.cumsum(us)])
        total = np.concatenate([[0.0], np.cumsum(us * rate)])
        one = s.us.sum()
        if window >= one:
            return float(s.us @ rate[:len(s.us)] / one)
        begin = np.concatenate([t[(t >= one) & (t < 2 * one)], t[(t >= one) & (t < 2 * one)] - window])
        return float(((np.interp(begin + window, t, total) - np.interp(begin, t, total)) / window).max())


# ------------------------------------------------------------------------------------------------ widths out of the sources
SOC = "docs/design/soc.md"
# circuit that puts 7 words of 2,048 bits into 8 beats, for the ring link and the near link
PACKED = "rtl/soc/beat_pack.sv", "o_d", 1792


PACKAGES = "rtl/hbf/hbf_pkg.sv", "rtl/attn/attn_pkg.sv", "rtl/engine/eng_pkg.sv", "rtl/soc/mesh_pkg.sv"


def number(root, text, name):
    """Value of a parameter of an RTL file or of a package, or of a sum of them."""
    name = str(name).strip()
    if re.fullmatch(r"[\d\s+*/()-]+", name):
        return int(eval(name.replace("/", "//")))                                           # digits and signs only
    if re.fullmatch(r"\w+", name):
        for t in (text, *((root / x).read_text() for x in PACKAGES if (root / x).exists())):
            if m := re.search(rf"\b(?:parameter|localparam)\s+(?:int\s+)?{name}\s*=\s*([^,;\n]+?)\s*(?:[,;)]|//|\n)", t):
                return number(root, t, m[1])
        raise SystemExit(f"parameter {name} not found")
    return number(root, text, re.sub(r"[A-Za-z_]\w*", lambda m: str(number(root, text, m[0])), name))


def declared(root, path, name):
    """(bits, line) of a port or signal in an RTL file: product of its ranges at the first declaration. "NAME=": the value of a parameter."""
    text = (root / path).read_text()
    if name.endswith("="):
        m = re.search(rf"\b(?:parameter|localparam)\s+(?:int\s+)?{name[:-1]}\s*=", text)
        if not m:
            raise SystemExit(f"{path}: parameter {name[:-1]} is not there any more")
        return number(root, text, name[:-1]), text.count("\n", 0, m.start()) + 1
    for n, line in enumerate(text.splitlines(), 1):
        if m := re.search(rf"\b(?:input|output|logic|wire)\b[^\[;()=]*((?:\[[^\[\]]+\]\s*)+)(?:\w+\s*,\s*)*{name}\b", line.split("//")[0]):
            return math.prod(number(root, text, a) - number(root, text, b) + 1 for a, b in re.findall(r"\[([^\[\]:]+):([^\[\]]+)\]", m[1])), n
    raise SystemExit(f"{path}: {name} is not declared there any more")


def planned(root, path, pattern):
    """(number, line) of the first match in a text; the group of the pattern is the number."""
    text = (root / path).read_text()
    if not (m := re.search(pattern, text)):
        raise SystemExit(f"{path}: does not say any more: {pattern}")
    words = dict(one=1, two=2, three=3, four=4, six=6, eight=8, sixteen=16)
    if not (n := words.get(m[1]) or (m[1].replace(",", "").isdigit() and int(m[1].replace(",", "")))):
        raise SystemExit(f"{path}: no number in: {m[0]}")
    return n, text.count("\n", 0, m.start(1)) + 1


def stored(file, *keys):
    """A value of a file in results/; a dict among the keys picks the row of a list that has these values."""
    d = json.loads((ROOT / "results" / file).read_text())
    for k in keys:
        d = next(x for x in d if all(x.get(a) == b for a, b in k.items())) if isinstance(k, dict) else d[k]
    return d


# ------------------------------------------------------------------------------------------------ the buses
@dataclass(frozen=True)
class Bus:
    key: str
    name: str
    count: int                              # of them in the package
    width: tuple                            # (file, name of the signal or pattern in a text, bits): the first is shown, all are checked
    carries: float                          # GB/s of data each way, overhead taken off
    over: str                               # what the overhead is
    need: object                            # function (replay, mean or peak) -> GB/s of one of them
    limit: str                              # what limits it
    seen: tuple = ()                        # ((GB/s, what), ...) measured in RTL
    fixed: str = ""                         # the standard that fixes the width
    plan: bool = False                      # the width stands only in the plan
    today: float = 0.0                      # GB/s that the RTL of today carries, if that is less
    share: object = None                    # function (replay, mean or peak) -> share of the time, where GB/s do not say it
    clock: str = "1 GHz"
    bits: str = ""                          # how the width is shown, if not as the first one of `width`


def lines(vin, far):
    """Weights of two flows on every line of a row of eight nodes: one that is spread over the row and comes from ports spread over it, one that leaves at its
    end."""
    return [(vin * e * (8 - e) / 64, far * e / 8) for e in range(1, 9)]


def per(flow, count):
    return lambda r, how: getattr(r, how)(flow) / count / 1e3


def most(r, how, *cases):
    """The largest of several sums of flows in GB/s: each case is a dict flow -> weight."""
    f = (lambda c: r.peak(*c, weights=list(c.values()))) if how == "peak" else (lambda c: sum(w * r.mean(k) for k, w in c.items()))
    return max(map(f, cases)) / 1e3


def plane_lines(r, how):
    """GB/s on the busiest lines of the memory plane: exit of a port, between the attention tiles, row 6 with the vector tiles, rows 5 and 7 with the
    results."""
    die, word = r.step.p.dies, r.step.p.plane / 8
    return {"exits of the ports": most(r, how, dict(out=1 / 64)), "between the attention tiles": most(r, how, dict(inside=word * 1e3)),
            "row 6 with the vector tiles": most(r, how, *(dict(vec=a, way_vec=b) for a, b in lines(1 / die, 1.0))),
            "rows 5 and 7 with the results": most(r, how, *(dict(store=a / die, way=b / 2 - a) for a, b in lines(0.5, 1.0)))}


def second_line(r, how):
    """GB/s of data on a line of the second plane if activations, sums and the busiest quarter of requests and acknowledgements met on it."""
    return most(r, how, dict(act=64 / 72, sums=1 / 4, fields=64 / 4 / 4, store=64 / 256 / 4 / 4))


def flash_writes(r, how):
    """GB/s that a channel programs: new keys and values, and blocks that are written again. In the busiest millisecond 64 pages are under way."""
    pages, _ = r.step.flash_work()
    top = r.step.p.units * PAGE / r.step.p.program / 1e3
    return pages * PAGE / r.result["us"] / 1e3 if how == "mean" else min(top, pages * PAGE / 1e6)


def ports_of(p):
    """Result ports of an attention tile that belong to the cycles between two outputs."""
    return 8 if p.least <= SLOW8 else 4 if p.least <= SLOW4 else 2


def buses(p=Wires()):
    """All buses with the widths of the package `p`; the lines that are read from the sources are those of the plan. Files under rtl/soc/ are looked at when
    they are there."""
    link = stored("link_bandwidth.json", "cases", "read_bursts_4_ports", "read_GBps")
    joined = lambda stage: max(x["hbf_gbs"] for x in stored("link_slice.json") if x["ucie"] == 1 and x["die_gbs"] == 256 and x["stage"] == stage)
    hbm, die = stored("hbm_efficiency.json", "9375_slow"), stored("hbf_die_rate.json", "python tb/hbf_die/run.py stack NCH=2")
    speed = {x["model"]: x for x in stored("engine_speed.json") if x["route"] == "even" and x["stand_ins"]}
    write = stored("hbf_wr_rate.json", "python tb/hbf_wr/run.py rate PL_LG=7 BLK_LG=10 LB_W=6 STAGES=4", "rows")
    flash, half = per("flash", 64), p.strip / 2048
    hbf, npu, soc = "rtl/hbf/", "rtl/npu/", lambda text, bits: (SOC, text, bits)
    return [
        Bus("core", "Core-die bus, flash dies to base die", 64, ((hbf + "hbf_base_die_ch.sv", "nq_data", 2304), (hbf + "hbf_base_die_ch.sv", "ni_data", 2304)),
            p.core / 8, "256 of the 2,304 bits are check bits",
            flash, "128 planes give 262 GB/s at 2 us", base_die()),
        Bus("decode", "Decoders of the error correction, four in a channel", 256,
            ((hbf + "hbf_ecc_dec.sv", "o_data", 512), (hbf + "hbf_rd_core.sv", "dq_data", 1024)), p.core / 32, "", per("flash", 256),
            "one word of 64 bytes per cycle"),
        Bus("ports", "Read ports of a channel, four AXI ports of 512 bits (AXI over UCIe)", 64,
            ((hbf + "hbf_channel.sv", "r_data", 2048), ("rtl/link/npu_link_host.sv", "r_data", 2048)), 64.0 * p.read_ports, "", flash,
            "64 GB/s a port, so all four are needed", ((die["read pages, four ports"], "four ports"), (die["read pages, one port"], "one port")),
            "HBF: 1, 2 or 4 ports of 512 bits", bits="4 x 512"),
        Bus("ucie", "Link to the flash stack: UCIe module of 64 lanes at 32 GT/s, a flit of 2,048 bits per cycle", 64,
            ((hbf + "hbf_base_die_ch.sv", "r_lp_data", 2048),
            ("rtl/link/hbf_link_dev.sv", "lp_data", 2048), (npu + "npu_flash_end.sv", "r_pl_data", 2048)), p.link, "the standard counts 75 % of 256 GB/s",
                flash, "the 64 lanes",
            ((link, "both link ends"), (joined(0), "with the reader"), (joined(1), "with staging and attention")), "HBF: 64 lanes, 32 GT/s at most"),
        Bus("strip", "Words of a strip: readers, staging, both expert tiles", 64,
            ((npu + "npu_strip.sv", "hw_data", 2048), (npu + "npu_strip.sv", "ul_d_i", 2048), ("rtl/weight_stage.sv", "i_data", 2048),
            (npu + "npu_hbm_end.sv", "hw_d", 2048), (npu + "npu_rd_core.sv", "l_d", 2048)), 256.0 * half, "", flash, "one word of 256 bytes per cycle",
                ((speed["m4"]["useful_gbs"], "M4; the bench gives 192"),)),
        Bus("ring_up", "Ring link, experts on their way to HBM", 64, (soc(r"256-byte words in beats of ([\d,]+) bits", 1792), PACKED),
            min(p.ring_bits / 8, 256.0 * half), "7 words in 8 beats", per("ring_in", 64),
            "HBM takes 256 GB/s if it only writes", packed(), plan=True),
        Bus("ring_down", "Ring link, experts back from HBM", 64, (soc(r"256-byte words in beats of ([\d,]+) bits", 1792), PACKED),
            min((p.down_bits or p.ring_bits) / 8, 256.0 * half), "7 words in 8 beats", per("ring_out", 64),
            "HBM gives 200 GB/s if it only reads", packed(), plan=True),
        Bus("copies", "Copies between flash and HBM (DMA), words from flash", 64, (("rtl/soc/chan_dma.sv", "fw_data", 2048),), 256.0, "", flash_writes,
            "the link, and HBM serves it after everything else", copied(), plan=True),
        Bus("hbm", "HBM port of 8 pseudo-channels", 64, (("rtl/hbm/hbm_ctrl.sv", "hw_data", 2048), ("rtl/hbm/hbm_ctrl.sv", "kd_data", 2048)), 230.0,
            "reads 200, writes 256 GB/s, both at once 230",
            lambda r, how: r.peak("hbm_rd", "hbm_wr") / 64e3 if how == "peak" else (r.mean("hbm_rd") + r.mean("hbm_wr")) / 64e3,
            "bank groups of HBM4 (reads), word per cycle (writes)",
            ((hbm["read_only"]["read"], "reads"), (hbm["write_only"]["write"], "writes")), "HBM4: 256 pins a port",
            share=lambda r, how: getattr(r, how)("hbm")),
        Bus("near", "Near link, words from HBM to the network", 32, (soc(r"to the node, words \| ([\d,]+) \+", 1792), PACKED), p.near_bits / 8,
            "7 words in 8 beats", per("out", 64), "HBM gives 200 GB/s", packed(), plan=True),
        Bus("near_up", "Near link, results into a port", 32, (soc(r"to the end, writes \| ([\d,]+) \+", 512),), p.store, "", per("store", 64),
            "four beats per word", plan=True),
        Bus("plane", "Memory plane of the network, its busiest line", 1, (soc(r"Memory plane: ([\d,]+) bits of data", 2048),
            ("rtl/soc/mesh_node.sv", "MD=", 2048)), p.plane / 8 * 0.97, "3 % for the change of clock between tiles",
            lambda r, how: max(plane_lines(r, how).values()), "one word per cycle and line", meshed(p.plane), plan=True),
        Bus("second", "Second plane, its busiest line", 1, (soc(r"Second plane: (\d+) \+ 58", 576), ("rtl/soc/mesh_node.sv", "SD=", 576)), p.second / 9 * 0.97,
            "64 of 72 bytes, 3 % for the change of clock", second_line, "one packet per cycle and line", plan=True),
        Bus("tile_in", "Words into an attention tile", 128, (("rtl/attn/attn_tile.sv", "kd_data", 2048),), 256.0, "",
            lambda r, how: 64 * getattr(r, how)("tile"), "the tile uses 64 bytes per cycle"),
        Bus("tile_op", "Operands into the rows of an attention tile", 128, (("rtl/attn/attn_tile.sv", "x_data", 512),), float(p.operand), "",
            lambda r, how: r.step.p.operand * getattr(r, how)("rows"), "one word of 64 bytes per cycle"),
        Bus("result", "Result ports of an attention tile", 128, (("rtl/attn/attn_tile.sv", "NR=", 64),
            soc(r"\*Correction of 26 December: (\w+) ports of 16 rows", 8)), 2.0 * ports_of(p), "", per("made", 128),
            "one sum per cycle and port, room for two outputs a port", ported(), plan=True, today=4.0, bits="8 x 52 (today 2 x 52)"),
        Bus("bridge", "Bridge to the other die, memory words", 2, (soc(r"sends memory words \(([\d,]+) bits", 2117),), p.bridge,
            "250 of 256 bytes of a flit, 2,048 of 2,117 bits", per("way", 1), "one UCIe module each way", plan=True),
        Bus("bridge2", "Bridge to the other die, small packets", 2, (soc(r"(\d+) GB/s of small packets each way", 188),), 188.0 * p.bridge / 236,
            "three packets in a flit",
            lambda r, how: most(r, how, dict(act=32 / 72, sums=1 / 4, way=64 / 256)), "one UCIe module each way", plan=True, bits="3 x 634"),
        Bus("act", "Activations into the store of a stack", 4, (("rtl/engine/expert_engine.sv", "xw_data", 288), soc(r"131,072 words of (\d+) bits", 576)),
            min(p.act_bits, p.second) / 8, "scales counted", per("act", 1),
            "a packet of 128 activations per cycle", plan=True, today=36.0, bits="576 (today 288)"),
        Bus("chain", "Chain of the activations past the expert tiles of a stack", 4,
            (("rtl/engine/eng_xnet.sv", "dn_data_o", 288), ("rtl/engine/eng_xnet.sv", "up_data_o", 288), soc(r"chain of (\d+) lanes \| 8 lanes", 4)),
            9.0 * p.lanes_x,
            "scales counted", per("chain", 4), "eight words of 72 bits per cycle, four today",
            tuple((round(36 * speed[k]["chain_out"], 1), f"{n}, four lanes, need of the bench") for k, n in (("m4", "M4"), ("v41f", "V4.1-Flash"))), plan=True,
            today=36.0, bits="8 x 72 (today 4 x 72)"),
        Bus("sums", "Sums of the experts of a stack to HBM", 4, ((npu + "npu_strip.sv", "o_data", 256), soc(r"chain of (\d+) bits to 16 channels", 256)),
            p.sums_bits / 8 * 31 / 32, "places for words under way", per("sums", 4),
            "16 words a port under way", plan=True),
        Bus("down", "Results of the down matrices, strip to HBM and back", 64, ((npu + "npu_edge_b.sv", "pd_d", 128), (npu + "npu_strip.sv", "pw_data", 512)),
            16.0, "", per("down", 64), "a beat of 128 bits per cycle"),
        Bus("write", "Writes to flash, four lanes of 128 bits", 64, (("rtl/link/npu_link_host.sv", "wr_d", 512), (npu + "npu_rd_core.sv", "wr", 516)), 51.2,
            "an address word for every four of data", flash_writes,
            "the flash: 64 pages of 4 KiB in 75 us", ((write["tPROG 75 us"]["GB_per_s"], "into the flash"),
                                                      *written(), (die["write pages, four ports"], "link, four ports")), bits="4 x 128"),
        Bus("regs", "Registers: chain past the strips, sideband of the link", 64,
            ((npu + "npu_channel.sv", "ca_i", 32), (hbf + "hbf_base_die_ch.sv", "r_lp_cfg", 32)), 0.1, "one access at a time", lambda r, how: 0.0,
            "sideband of UCIe: 800 Mb/s", clock="1 GHz; sideband 800 MHz"),
        Bus("host", "Link to the host", 1, (soc(r"AXI4, (\d+) bits, 48-bit", 512),), 64.0, "", lambda r, how: r.step.n * 64 / r.result["us"] / 1e3,
            "a word of 64 bytes per cycle; matters only when a model is loaded", plan=True),
    ]


def base_die():
    """Rates of the base die at faster links, measured once for this page and kept in its file (bench tb/hbf_top with other rates of the link)."""
    return tuple((x["stripe_gbs"], "whole channel, link without limit") for x in kept("base_die") if not x["link_gbs"])


def packed():
    """Rate of the circuit that packs words of 2,048 bits into 1,792, if every cycle brings a word."""
    return tuple((x["arrived_gbs"], "packed words, one offered in every cycle") for x in kept("links") if x["pattern"] == "always a word")


ANY = "all 16 ports of a half at once, each to any of its 32 tiles: out of "                 # how the bench of the network names its rates
OFFER = "all 16 ports of a half offer 200 GB/s each, to any of the 32 tiles: out of "


def meshed(bits):
    """Rates of the network in RTL (bench of the network, rows mesh_rtl): out of a port that sends alone, out of one of all that send as much as they can, and
    out of the slowest if all offer what HBM can give."""
    rows = {x["what"]: x["value"] for x in kept("mesh_rtl") if x.get("width_bits") == bits and x["unit"] == "GB/s"}
    alone = [v for k, v in rows.items() if k.startswith("one memory port")][:1]
    return tuple([(v, "a port alone") for v in alone] + [(round(rows[k], 1), what) for k, what in ((ANY + "one port", "a port, all at full load"),
        (OFFER + "the slowest port", "slowest port, all offer 200")) if k in rows])


def copied():
    """What the DMA moved in RTL while nothing else wanted the channel (bench of the DMA, rows dma_rtl)."""
    out = {}
    for x in kept("dma_rtl"):
        if x["unit"] == "GB/s" and x["what"].startswith("flash") and "alone" in x["what"] and "first page" not in x["what"]:
            out.setdefault(x["what"].split(",")[0].replace("->", "to"), round(x["value"], 1))
    return tuple((v, k) for k, v in out.items())


def written():
    """The fastest writes of the DMA in RTL: twice the pages at a time over the same wires."""
    rows = [x for x in kept("dma_rtl") if x["what"].startswith("HBM -> flash alone") and "128 pages at a time" in x["what"]]
    return ((round(max(x["value"] for x in rows), 1), "with 128 pages at a time"),) if rows else ()


def ported():
    """What the result ports of a tile of 128 rows gave in RTL (bench of the attention tile, rows result_ports): 128 sums of two bytes for every output."""
    return tuple((round(256 / x["cycles_per_output"], 1), f"with {x['ports']} ports") for x in kept("result_ports") if x["inputs"] == 64)


KEPT = "base_die", "links", "result_ports", "hbm_shares", "mesh_rtl", "dma_rtl", "whole_package", "mesh"


def kept(key):
    """Rows that --mesh or a bench has left in the results file: they are carried on, not computed again."""
    return json.loads(OUT.read_text()).get(key, []) if OUT.exists() else []


def widths(root=ROOT, rows=None):
    """Reads every width again. Returns the places with their lines and the list of differences."""
    places, wrong = {}, []
    for b in rows or buses():
        for path, name, bits in b.width:
            if path.startswith("rtl/soc/") and not (root / path).exists():
                continue
            got, line = planned(root, path, name) if path == SOC else declared(root, path, name)
            places.setdefault(b.key, []).append((path, line, "" if path == SOC else name.rstrip("="), got))
            if got != bits:
                wrong.append(f"{path}:{line}: {'the plan' if path == SOC else name} has {got:,}, the table of bus widths {bits:,} ({b.name})")
    return places, wrong


# ------------------------------------------------------------------------------------------------ what a width costs
@lru_cache(None)
def geometry():
    """Formulas and densities of the area study of the network (studies/soc_arch/geo2.py), read, not copied."""
    import contextlib
    import io
    sys.path.insert(0, str(ROOT / "studies/soc_arch"))
    with contextlib.redirect_stdout(io.StringIO()):
        import geo2
    sys.path.pop(0)
    return geo2


@lru_cache(None)
def outline(name):
    """Width and depth in mm of a block of the drawn compute die (flow/plan/npu_die.json)."""
    d = json.loads((ROOT / "flow/plan/npu_die.json").read_text())
    b = next(b for part in ("blocks", "strip") for b in d[part] if b["name"].startswith(name))
    return b["w"], b["h"]


# mm2 of one plane of a node of the network with its four links, at 60 % filling: synthesis of rtl/soc/mesh_node.sv at 2,116 bits, equal slices of 128 bits
NODE = {512: 0.034, 1024: 0.061, 2048: 0.116, 4096: 0.226}
NODES = 88                                  # of a die: 64 attention tiles, 8 vector tiles, 16 at the memory ports
FIT = 114                                   # planes of the published size that fit on a flash die (docs/design/planes.md)
FLIP = 0.86                                 # um2 of a register bit with its share of the wire (studies/soc_arch/geo5.py)
TILE_X = 1.27                               # mm, width of an attention tile (studies/soc_arch/geo5.py)
CUT = 5.094 * 25815                         # tracks of the narrowest place of the ring and near links: under the FP4 block (flow/plan/npu_die.json, cuts)
EDGE = 33.0                                 # mm, the edge of the die at which the bridge lies (flow/plan/npu_die.json, d = 24.9 of 26 mm)


def costs(p):
    """What the widths cost on one compute die: mm2 of cells and RAM (as in the area study), wires and the share of the tracks at the narrowest place of a
    bus."""
    g, regs = geometry(), lambda bits, places: bits * places * FLIP / g.DENS / 1e6
    side, second = 2 * (p.plane + 71), 2 * (p.second + 61)
    ring, near = p.ring_ways * (p.ring_bits + 60), p.store * 8 + 43 + p.near_bits + 16
    module = math.prod(outline("link to the other die")) + math.prod(outline("UCIe adapter"))
    tracks = (side + second) / TILE_X / g.M6
    out = {
        "plane": (72 * g.router(p.plane, 68) + 16 * (g.router(p.plane, 68) + g.router(p.plane, 68, 2)), side, tracks),
        "second": (72 * g.router(p.second, 58) + 16 * (g.router(p.second, 58) + g.router(p.second, 58, 4)), second, tracks),
        "ring": (32 * (regs(p.ring_ways * p.ring_bits, 16) + 64 * (p.ring_bits + 60 + 2048) * g.RAM / 1e6), 32 * ring, (16 * ring + 8 * near) / CUT),
        "near": (32 * (regs(near, 16) + (32 * 2080 + 64 * 2054) * g.RAM / 1e6), 16 * near, (16 * ring + 8 * near) / CUT),
        # share of the edge towards the other die
        "bridge": (p.bridge / 236 * 2 * module, 0, p.bridge / 236 * 2 * outline("link to the other die")[0] / EDGE),
        "chain": (2 * regs(2 * p.lanes_x * 88, 16), 2 * p.lanes_x * 88, 0.0),
        "act": (0.0, p.act_bits, 0.0),
        "sums": (2 * regs(p.sums_bits, 16), p.sums_bits, 0.0),
        "strip": (0.0, 2 * p.strip, 2 * p.strip / (0.642 * (g.M6 + g.M7))),
        "result": (0.0, 0, 0.0),
    }
    return {k: dict(mm2=round(a, 3), wires=int(w), tracks=round(x, 3)) for k, (a, w, x) in out.items()}


def beside(p):
    """Share of the tracks at the narrowest place if the links of the network run beside the tiles: eight channels on M4 and M6, which take their height from
    the ring and near links."""
    c = costs(p)
    return c["ring"]["tracks"] + 8 * (c["plane"]["wires"] + c["second"]["wires"]) / CUT


def result_ports(n):
    """mm2 of cells and RAM per die for n result ports in each of the 64 attention tiles: attn_yport after synthesis and its FIFO of 128 sums."""
    y = stored("attn_synth.json", "modules", "attn_yport", "area_um2")
    return 64 * n * (y / geometry().DENS + 128 * 52 * geometry().RAM) / 1e6


PJ = dict(flash=8.0, link=0.3, phy=0.9, wire=0.0277)       # pJ per bit (model/explore.py), wire: per bit and mm with a register every 0.8 mm (studies/soc_arch)
MM_RING, MM_NEAR, MM_CHAIN = 12.6, 22.6, 5.2                # mean ways of the links (studies/soc_arch/wires.txt), half a chain of 16 strips


def energy(r):
    """J of a step in what depends on the buses: memories, links between chips, wires and routers; and what stands still for the time of a step. Without the
    arithmetic, which no width changes."""
    import explore
    import package_model
    p, us, hbm = r.step.p, r.result["us"], package_model.HBM
    bits = lambda *f: 8 * sum(r.mean(x) for x in f) * us
    word = MESH["pj"][str(p.plane)]
    parts = dict(
        flash=bits("flash") * (PJ["flash"] + PJ["link"]),
        hbm=bits("hbm_rd") * (hbm["pj_read"] + PJ["phy"]) + bits("hbm_wr") * (hbm["pj_write"] + PJ["phy"]),
        ring=bits("ring_in", "ring_out") * (1 + 60 / p.ring_bits) * MM_RING * PJ["wire"],
        near=(bits("out") * (1 + 8 / p.near_bits) + bits("store") * 1.02) / 2 * MM_NEAR * PJ["wire"],
        network=(bits("own", "vec", "store") * word["own blocks"] + bits("fed") * word["words for 8 tiles"]) * (1 + 68 / 2048),
        bridge=bits("way") * 2 * PJ["link"], chain=(bits("chain") + bits("act") * 4) * MM_CHAIN * PJ["wire"])
    rest = p.hbm * explore.HBM_PC * hbm["rest_w"] + p.flash * explore.PE * explore.FP4[2] + p.dies * p.tiles * 128 * explore.FP8[2]        # W without any work
    return {k: v / 1e12 for k, v in parts.items()} | dict(still=rest * us / 1e6)


# ------------------------------------------------------------------------------------------------ the sweep
# cycles per output with 2, 4 and 8 result ports, measured in the RTL of the tile with 128 rows (result_ports in the results file)
SLOW2, SLOW4, SLOW8 = 75.2, 36.4, 17.7
LINK = 219.4                                # GB/s that both link ends carry (results/hbf_die_rate.json)
# name, bus it belongs to, changes of the package
SWEEP = [
    ("As planned", "", {}),
    ("Memory plane 512 bits", "plane", dict(plane=512)),
    ("Memory plane 1,024 bits", "plane", dict(plane=1024)),
    ("Memory plane 4,096 bits", "plane", dict(plane=4096)),
    ("Second plane 288 bits", "second", dict(second=288)),
    ("Second plane 1,152 bits", "second", dict(second=1152)),
    ("Ring link 896 bits each way", "ring", dict(ring_bits=896)),
    ("Ring link 896 bits to HBM, 1,792 back", "ring", dict(ring_bits=896, down_bits=1792)),
    ("Ring link 1,792 bits to HBM, 896 back", "ring", dict(down_bits=896)),
    ("Ring link 2,048 bits each way", "ring", dict(ring_bits=2048)),
    ("Ring link, one set of 1,792 wires for both ways", "ring", dict(ring_ways=1)),
    ("Near link, words 896 bits", "near", dict(near_bits=896)),
    ("Near link, words 2,048 bits", "near", dict(near_bits=2048)),
    ("Near link, results 256 bits", "near_up", dict(store=32.0)),
    ("Near link, results 1,024 bits", "near_up", dict(store=128.0)),
    ("Bridge with one UCIe module instead of two", "bridge", dict(bridge=118.0)),
    ("Bridge with four UCIe modules", "bridge", dict(bridge=472.0)),
    ("Chain of the activations 4 lanes (RTL of today)", "chain", dict(lanes_x=4)),
    ("Chain of the activations 16 lanes", "chain", dict(lanes_x=16)),
    ("Activations into the store 288 bits (RTL of today)", "act", dict(act_bits=288)),
    ("Sums of the experts 128 bits", "sums", dict(sums_bits=128)),
    ("Sums of the experts 512 bits", "sums", dict(sums_bits=512)),
    ("Operands of an attention tile 256 bits", "tile_op", dict(operand=32)),
    ("Operands of an attention tile 1,024 bits", "tile_op", dict(operand=128)),
    ("Attention tile with 2 result ports (RTL of today)", "result", dict(least=SLOW2)),
    ("Attention tile with 4 result ports", "result", dict(least=SLOW4)),
    ("Attention tile with 8 result ports (plan)", "result", dict(least=SLOW8)),
    ("Strip words 1,024 bits, expert tiles half as fast", "strip", dict(strip=1024)),
    ("Core-die bus and decoders 1,024 bits", "core", dict(core=1024)),
    ("Core-die bus and decoders 4,096 bits", "core", dict(core=4096)),
    ("Read ports of a flash channel: 2", "ports", dict(read_ports=2)),
    ("Flash link used at 219.4 GB/s", "ucie", dict(link=LINK)),
]
PAIRS = [
    ("Flash link at 219.4 GB/s, ring link 2,048 bits", dict(link=LINK, ring_bits=2048)),
    ("Flash link at 219.4 GB/s, bridge with four modules, operands 1,024 bits", dict(link=LINK, bridge=472.0, operand=128)),
    # 102 GB/s a port (rows mesh_rtl of the results file)
    ("Memory plane 1,024 bits, as fast as its RTL at full load", dict(plane=1024, reached=round(102 / 128, 3))),
    ("Memory plane 1,024 bits, near link words 896 bits", dict(plane=1024, near_bits=896)),
    ("Memory plane 1,024 bits, second plane 288 bits", dict(plane=1024, second=288)),
    ("Memory plane 1,024 bits, one set of wires for the ring link", dict(plane=1024, ring_ways=1)),
    ("Memory plane 4,096 bits, operands 1,024 bits", dict(plane=4096, operand=128)),
    ("Bridge with four modules, results 1,024 bits into a port", dict(bridge=472.0, store=128.0)),
    ("Results 256 bits into a port, sums 128 bits", dict(store=32.0, sums_bits=128)),
    ("Widths of today's RTL: 2 result ports, chain 4 lanes, store 288 bits", dict(least=SLOW2, lanes_x=4, act_bits=288)),
    ("Widths of today's RTL, flash link at 219.4 GB/s", dict(link=LINK, least=SLOW2, lanes_x=4, act_bits=288)),
]
LASTING = 0.60                              # TB/s that a stack of 16 flash dies can be read with for hours at 85 C (results/heat.json)
HOURS = ("As planned", "Memory plane 1,024", "Second plane 288", "Ring link 896 bits to HBM", "Ring link 1,792 bits to HBM, 896", "Near link, words 896",
         "Bridge with one", "Attention tile with 2", "Strip words", "Core-die bus and decoders 1,024",
         "Read ports of a flash", "Flash link used")
# rows that --check calculates again for all model files; the two main models are checked in every row
SOME = ("Attention tile with 2 result ports (RTL of today)", "Flash link used at 219.4 GB/s")


def requests(m, ctx):
    return min(128, WideStep(m, ctx, 128).most()[0])


def speed(m, ctx, n, p):
    s = WideStep(m, ctx, n, p)
    return n * s.accept / s.best()["us"] * 1e6


SHOWN = dict(ring=("ring_up", "ring_down"), bridge=("bridge", "bridge2"), core=("core", "decode"))         # rows of the table that belong to a bus of the sweep


def replay(name, ctx, p=Wires()):
    m = mf.load(name)
    return Replay(WideStep(m, ctx, requests(m, ctx), p))


def used(bus, r):
    """(mean, busiest millisecond) of a bus in GB/s, and the share of what it can carry."""
    a, b = bus.need(r, "mean"), bus.need(r, "peak")
    return (a, b), ((bus.share(r, "mean"), bus.share(r, "peak")) if bus.share else (a / bus.carries, b / bus.carries))


def extra(p):
    """mm2 of the result ports of the attention tiles, against the eight of the plan."""
    return result_ports(ports_of(p)) - result_ports(8)


def price(p):
    """mm2, wires and tracks of a die with these widths, against the plan."""
    new, plain = costs(p), costs(Wires())
    return dict(mm2_a_die=round(sum(new[k]["mm2"] - plain[k]["mm2"] for k in new) + extra(p), 2),
                wires={k: [plain[k]["wires"], new[k]["wires"]] for k in new if new[k]["wires"] != plain[k]["wires"]},
                tracks_pct={k: [round(100 * plain[k]["tracks"]), round(100 * new[k]["tracks"])] for k in new if new[k]["tracks"] != plain[k]["tracks"]})


def sweep(rows, names, contexts=(8000, 114400), full=True):
    """tok/s of the package for every row: the two main models at three contexts, and the mean of the changes over all model files in per cent. full: use, costs
    and energy as well."""
    models = {n: mf.load(n) for n in names}
    cases = [(n, c, k) for n, m in models.items() for c in (CONTEXTS if n in MODELS else contexts) if (k := requests(m, c))]
    base, out = {(n, c): speed(models[n], c, k, Wires()) for n, c, k in cases}, []
    for name, bus, change in rows:
        p = Wires(**change)
        v = {(n, c): speed(models[n], c, k, p) for n, c, k in cases}
        gain = {x: 100 * (v[x] / base[x] - 1) for x in v}
        row = dict(name=name, bus=bus, change=change, tok_s={n: [round(v[n, c]) for c in CONTEXTS] for n in MODELS},
                   gain_pct={n: [round(gain[n, c], 1) for c in CONTEXTS] for n in MODELS})
        if len(models) > len(MODELS):
            row["mean_pct"] = [round(float(np.mean([g for (n, c), g in gain.items() if c == ctx])), 1) for ctx in contexts]
            order = sorted(gain.items(), key=lambda x: x[1])
            row["lose_most"] = [(n, c, round(g, 1)) for (n, c), g in order[:3] if g < -0.05]
            row["win_most"] = [(n, c, round(g, 1)) for (n, c), g in order[:-4:-1] if g > 0.05]
        if full:
            rs, which = {n: replay(n, 114400, p) for n in MODELS}, SHOWN.get(bus, (bus,))
            shares = {n: {b.key: 100 * used(b, r)[1][1] for b in buses(p)} for n, r in rs.items()}
            row["use_pct"] = {n: round(max(x[k] for k in which)) for n, x in shares.items()} if bus else {}
            row["busiest"] = {n: [max(x, key=x.get), round(max(x.values()))] for n, x in shares.items()}
            parts = {n: energy(r) for n, r in rs.items()}
            row["joule_a_step"] = {n: round(sum(x.values()), 1) for n, x in parts.items()}
            row |= price(p)
            if not change:
                row["joule_parts"] = {n: {k: round(v, 2) for k, v in x.items()} for n, x in parts.items()}
        out.append(row)
    return out


def four_bits():
    """The two widths on the way of the activations if these have 4 bits, as today's engine wants them: change of the speed in per cent."""
    out = []
    for n in MODELS:
        m = copy.deepcopy(mf.load(n))
        m["moe"]["act"] = "fp4"
        for name, bus, change in SWEEP:
            if bus in ("act", "chain") and "RTL of today" in name:
                v = [(speed(m, c, k, Wires(**change)), speed(m, c, k, Wires())) for c in CONTEXTS for k in [requests(m, c)]]
                out.append(dict(name=name, model=n, gain_pct=[one(100 * (a / b - 1)) for a, b in v]))
    return out


def limits():
    """What holds the step up: one part 25 % faster at a time, at both rates of the flash link. The link itself never gets more than the 256 GB/s of the buses
    before and behind it."""
    parts = [("Link to the flash stacks", "")] + [(name, key) for name, key in (("HBM ports", "hbm"), ("Attention tiles", "tiles"), ("Vector tiles", "vector"),
        ("Bridge to the other die", "bridge"),
                                                                                ("Results into the HBM ports", "ports"), ("Latencies", "latency"))]
    out, base = [], {}
    for link in (Wires.link, LINK):
        for name, key in parts:
            row = dict(part=name, link_gbs=link, gain_pct={})
            for n in MODELS:
                m = mf.load(n)
                for c in CONTEXTS:
                    k = requests(m, c)
                    v = base.setdefault((n, c, link), speed(m, c, k, Wires(link=link)))
                    p = Wires(link=link, faster=((key, 1.25),)) if key else Wires(link=1.25 * link)
                    row["gain_pct"].setdefault(n, []).append(one(100 * (speed(m, c, k, p) / v - 1)))
            out.append(row)
    return out


def hours():
    """The same widths when a stack may only be read as fast as it can be cooled: every expert from flash, and with as many experts in spare HBM as are best."""
    from step.step import best_pins
    out, base, kept_in = [], {}, {}
    for name, _, change in [r for r in SWEEP if r[0].startswith(HOURS)]:
        row = dict(name=name, change=change, tok_s={}, gain_pct={})
        for n in MODELS:
            m = mf.load(n)
            for kind in ("from flash", "experts in spare HBM"):
                for c in CONTEXTS:
                    k = requests(m, c)
                    if (n, kind, c) not in kept_in:
                        q = best_pins(m, c, k, Package(cool=LASTING)) if kind != "from flash" else Package()
                        kept_in[n, kind, c] = dict(pins=q.pins, ring=q.ring)
                    v = speed(m, c, k, Wires(cool=LASTING, **kept_in[n, kind, c], **change))
                    row["tok_s"].setdefault(n, {}).setdefault(kind, []).append(round(v))
                    row["gain_pct"].setdefault(n, {}).setdefault(kind, []).append(one(100 * (v / base.setdefault((n, kind, c), v) - 1)))
        out.append(row)
    return out


# ------------------------------------------------------------------------------------------------ the results as a file
def one(x, digits=1):
    return float(f"{x:.{digits}f}")


@lru_cache(None)
def missing():
    """Files of the table that come in a later commit, by bus."""
    out = {}
    for b in buses():
        for path, *_ in b.width:
            if not (ROOT / path).exists():
                out.setdefault(b.key, []).append(f"{path} ({BRANCH})")
    return out


def where(places, key):
    return [f"{path}:{line}" + (f" ({name}, {bits:,})" if name else "") for path, line, name, bits in places.get(key, [])] + missing().get(key, [])


def ways(r):
    """Both directions of the ring link at once: share of the step in per cent, how full one set of wires would be then, and in the fullest phase of all."""
    full = [(x.us, x.flows.get("ring_in", 0.0) / 64e3, x.flows.get("ring_out", 0.0) / 64e3) for x in r.phases]
    both, room = [(us, a + b) for us, a, b in full if min(a, b) > 1], r.step.p.ring_bits / 8
    time = sum(us for us, _ in both)
    return dict(both_ways_pct=round(100 * time / sum(us for us, _, _ in full)), both_full_pct=round(100 * sum(us * x for us, x in both) / room / time) if both
                else 0,
                fullest_pct=round(100 * max(a + b for _, a, b in full) / room))


def table(p=Wires()):
    """The buses with what they need: a list of dicts, and the steps that they are taken from."""
    rs, steps = {n: {c: replay(n, c, p) for c in CONTEXTS} for n in MODELS}, {}
    for n, x in rs.items():
        for c, r in x.items():
            s, us = r.step, r.result["us"]
            busy = [float(b / us) for b in r.result["busy"]]
            steps.setdefault(n, {})[str(c)] = dict(requests=s.n, step_ms=one(us / 1e3, 2), tok_s=round(s.n * s.accept / us * 1e6),
                                                   tbs_a_stack=one(r.mean("flash") / p.flash / 1e6, 2),
                                                   attention_tiles_busy=[one(busy[0], 3), one(r.mean("tile"), 3)],
                                                   hbm_busy=[one(busy[2], 3), one(r.mean("hbm"), 3)], ring_link=ways(r))
    rows, out = buses(p), []
    places, wrong = widths(rows=rows)
    for b in rows:
        need, use = {}, {}
        for n, x in rs.items():
            for c, r in x.items():
                a, s = used(b, r)
                need.setdefault(n, {})[str(c)], use.setdefault(n, {})[str(c)] = [one(v) for v in a], [round(100 * v) for v in s]
        out.append(dict(key=b.key, name=b.name, in_the_package=b.count, bits=b.bits or f"{b.width[0][2]:,}", clock=b.clock, where=where(places, b.key),
                        planned=b.plan, carries_gbs=one(b.carries), overhead=b.over, need_gbs=need, use_pct=use,
                        need_is="calculated from the replay of the step",
                        measured=[dict(gbs=v, what=w) for v, w in b.seen], limited_by=b.limit, standard=b.fixed) | (dict(carries_today_gbs=b.today) if b.today
                        else {}))
    return out, steps, wrong


# ------------------------------------------------------------------------------------------------ the page
SHORT = {"minimax-m4": "M4", "deepseek-v4.1-flash": "V4.1-Flash"}


def md(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(str(x) for x in r) + " |" for r in rows]) + "\n"


def fold(text):
    """Paragraphs of a text in lines of at most 160 characters; tables stay as they are."""
    lines = lambda x: textwrap.wrap(" ".join(x.split()), 160, break_long_words=False, break_on_hyphens=False)
    return "\n\n".join(x if x.lstrip().startswith("|") else "\n".join(lines(x)) for x in text.split("\n\n")).rstrip("\n") + "\n"


def three(v, f="{:.0f}"):
    return " \\| ".join(f.format(x + 0.0) for x in v)                                        # + 0.0 turns -0.0 into 0.0


def number_of(d, key):
    return next(r for r in d["buses"] if r["key"] == key)


def found(d, name):
    rows = d["sweep"] + d["pairs"]
    return next((r for r in rows if r["name"] == name), None) or next(r for r in rows if r["name"].startswith(name))


def table_buses(d):
    rows = []
    for r in d["buses"]:
        seen = "; ".join(f"{x['gbs']:g} {x['what']}" for x in r["measured"]) or "-"
        today = f" (today {r['carries_today_gbs']:g})" if "carries_today_gbs" in r else ""
        rows.append((r["name"], r["bits"], "<br>".join(r["where"]) or "planned, no file yet", r["clock"], f"{r['carries_gbs']:g}{today}", r["overhead"] or "-",
                     seen, r["limited_by"], r["standard"] or "-"))
    return md(("Bus", "Bits", "Where the width stands", "Clock", "Carries, GB/s", "Overhead taken off", "Measured in RTL, GB/s", "What limits it",
               "Fixed by a standard"), rows)


def table_needs(d):
    rows = []
    for r in d["buses"]:
        cell = lambda n: (three([r["need_gbs"][n][str(c)][0] for c in CONTEXTS], "{:.1f}"), three([r["need_gbs"][n][str(c)][1] for c in CONTEXTS], "{:.1f}"),
                          "**" + three([r["use_pct"][n][str(c)][1] for c in CONTEXTS]) + "**")
        rows.append((short(r["name"]), f"{r['carries_gbs']:g}", *cell(MODELS[0]), *cell(MODELS[1])))
    return md(("Bus, one of them", "Carries, GB/s", "M4, mean", "M4, busiest ms", "use, %", "V4.1-Flash, mean", "V4.1-Flash, busiest ms", "use, %"), rows)


def table_sweep(rows):
    out = []
    for r in rows:
        tracks = "; ".join(f"{a} to {b}" for a, b in {tuple(x) for x in r["tracks_pct"].values()}) or "-"
        wires = sum(b - a for a, b in r["wires"].values())
        plain = not r["change"]
        gain = lambda n: three(r["tok_s"][n], "{:,.0f}") if plain else three(r["gain_pct"][n], "{:+.1f}")
        out.append((r["name"], gain(MODELS[0]), gain(MODELS[1]), "0" if plain else three(r.get("mean_pct", []), "{:+.1f}"), three(r["use_pct"].values())
                    if r["use_pct"] else "-",
                    "-" if plain or not wires else f"{wires:+,}", tracks, f"{r['mm2_a_die']:+.1f}" if abs(r["mm2_a_die"]) >= 0.05 else "-" if plain else "0",
                    three(r["joule_a_step"].values(), "{:.1f}")))
    return md(("Width", "M4, tok/s: 8K \\| 114K \\| 294K, change in %", "V4.1-Flash, change in %", "Mean of all model files, 8K \\| 114K",
               "Use of this bus, busiest ms, M4 \\| V4.1-Flash, %", "Wires", "Tracks at its narrowest place, %",
               "mm² per die", "J per step, M4 \\| V4.1-Flash"), out)


def table_limits(d):
    return md(("25 % faster", *(f"{SHORT[n]}, change in %" + f", link at {g:g} GB/s" for g in sorted({r["link_gbs"] for r in d["limits"]}) for n in MODELS)),
              [(p, *(three(r["gain_pct"][n], "{:+.1f}") for r in sorted(d["limits"], key=lambda r: r["link_gbs"]) if r["part"] == p for n in MODELS))
               for p in dict.fromkeys(r["part"] for r in d["limits"])])


def table_hours(d):
    rows = []
    for r in d["hours"]:
        cell = lambda n, k: three(r["gain_pct"][n][k], "{:+.1f}") if r["change"] else three(r["tok_s"][n][k], "{:,.0f}")
        rows.append((r["name"], *(cell(n, k) for n in MODELS for k in ("from flash", "experts in spare HBM"))))
    return md(("Width", "M4, every expert from flash, tok/s: 8K \\| 114K \\| 294K, change in %", "M4, experts in spare HBM",
               "V4.1-Flash, every expert from flash", "V4.1-Flash, experts in spare HBM"), rows)


def table_mesh(d):
    return md(("Width of the memory plane", "Blocks ahead", "What the tiles read", "Tiles busy", "Busiest link", "Time for a block, ns", "pJ per bit"),
              [(f"{r['bits']:,}", r["slots"], r["kind"], f"{100 * r['tile_busy']:.0f} %", f"{100 * r['busiest']:.0f} %", f"{r['latency']:,}", f"{r['pj']:.2f}")
               for r in d["mesh"]])


def table_flow(d):
    at = {(r["kind"], r["columns"], r["rows"]): f"{r['columns_pct']} \\| {r['rows_pct']}" for r in d["mesh_flow"]}
    cases = [(2048, 2048), (2048, 1024), (1024, 2048)]
    return md(("What the tiles read", *(f"{a:,} bits along the columns, {b:,} along the rows" for a, b in cases)),
              [(k, *(at[k, a, b] for a, b in cases)) for k in KINDS])


def text_measured(d):
    """The cycle model of the memory plane beside the rates that the bench of the network measured, as far as they are there."""
    rate = lambda bits, which: next((x["value"] for x in d["mesh_rtl"] if x.get("width_bits") == bits and x["what"] == which), None)
    wide, half, low, lower = (rate(b, ANY + who) for who in ("one port", "the slowest port") for b in (2048, 1024))
    all_in = rate(2048, OFFER + "the slowest port")
    if not (wide and half and low and lower):
        return "Not all rates of the RTL are there yet.\n"
    model = next(r["from_ports_tbs"] for r in d["mesh"] if r["bits"] == 1024 and r["slots"] == SLOTS and r["kind"] == "own blocks") * 1e3 / 16
    need, mean = number_of(d, "near")["need_gbs"][MODELS[1]]["114400"][1], lambda name: three([-x for x in found(d, name)["mean_pct"]], "{:.1f}")
    return (f"**Beside its RTL.** In the bench of the network all ports send as much as they can, every word to any one tile of their half (table above). Out "
            f"of a port come {wide:.0f} GB/s with 2,048 bits and\n"
            f"{half:.0f} GB/s with 1,024 bits, out of the slowest port {low:.0f} and {lower:.0f}. HBM can give 200, and V4.1-Flash asks for {need:.0f} in its "
            f"busiest millisecond (mean of all ports).\n" +
            (f"If every port offers the 200 GB/s of HBM, 2,048 bits bring everything through, {all_in:.0f} GB/s out of the slowest port too. So 2,048 bits are "
             f"enough and 1,024 are not.\n" if all_in else "") +
            f"The cycle model is more careful than the RTL, {model:.0f} GB/s with 1,024 bits, because its tiles read whole blocks of 4 KiB and have 32 of them "
            f"under way at most. With the rate of the RTL\n"
            f"a plane of 1,024 bits would cost the mean {mean('Memory plane 1,024 bits, as fast')} % instead of {mean('Memory plane 1,024 bits')} %.\n")


def table_beside(d):
    """Widths that free tracks if the network has to run beside the tiles."""
    rows = [found(d, n) for n in ("As planned", "Memory plane 1,024 bits", "Second plane 288", "Ring link, one set", "Memory plane 1,024 bits, second",
                                  "Memory plane 1,024 bits, one set")]
    gain = lambda v, r: "0" if not r["change"] else three(v, "{:+.1f}")
    return md(("Width", "Tracks at the narrowest place, %, network over the tiles", "network beside the tiles", "M4, change in %, 8K \\| 114K \\| 294K",
               "V4.1-Flash", "Mean of all model files, 8K \\| 114K"),
              [(r["name"], round(100 * costs(p)["ring"]["tracks"]), round(100 * beside(p)), *(gain(r["gain_pct"][n], r) for n in MODELS),
                gain(r["mean_pct"], r)) for r in rows for p in [Wires(**r["change"])]])


def text_one_set(d):
    """What one set of wires for both ways of the ring link would need."""
    a, b = (d["steps"][n]["114400"]["ring_link"] for n in MODELS)
    regs = 21                                                                               # on the longest ring link (docs/design/soc.md, section 6.2)
    beats = math.ceil(regs * b["both_full_pct"] / (100 - b["both_full_pct"]))               # each way, if every turn of the wires leaves them empty once
    return (f"One set of wires for both ways of the ring link frees more and costs no speed in the step model: M4 moves experts both ways at once in "
            f"{a['both_ways_pct']} % of a step, V4.1-Flash in "
            f"{b['both_ways_pct']} %, and then fills one set to {b['both_full_pct']} %. The time to turn the wires is not counted: with {regs} registers on "
            f"the longest way every turn leaves about {regs} cycles empty, so the wires "
            f"have to carry {beats} beats ({beats * 7 // 8} words, {beats * 7 / 8 / 16:.1f} pages) one way before they turn.\n")


def signed(v):
    return "0" if abs(v) < 0.05 else f"{v:+.1f}"


def paged(d, name, model):
    """The runs of a change in the simulation of the whole package (rows whole_package) with the first draw of the experts, the fastest first."""
    return sorted((x for x in d["whole_package"] if x["change"] == name and x["model"] == model and x.get("draw", 1) == 1), key=lambda x: -x["tok_s"])


def table_whole(d):
    """The changes that count, in the step model of this page and in the simulation that moves every page."""
    names = list(dict.fromkeys(x["change"] for x in d["whole_package"]))
    if not names:
        return "Nothing yet.\n"

    def step(name, m):
        r = next((r for r in d["limits"] if r["part"] == name and r["link_gbs"] == Wires.link), None) or \
            next((r for r in d["sweep"] + d["pairs"] if r["name"] == name), None)
        return signed(r["gain_pct"][m][2]) if r else "-"

    def page(name, m):
        x, y = paged(d, name, m), paged(d, plan, m)
        new = [] if not x else [f"{w} {x[0][k]:g}" for k, w in (("k_share", "`k_share`"), ("ring_of_a_layer", "ring")) if x[0][k] != y[0][k]]
        return "-" if not x else signed(x[0]["gain_pct"]) + (f" ({', '.join(new)})" if new else "")
    plan = names[0]
    return md(("Change", "M4: step model, %", "M4: page by page, %", "V4.1-Flash: step model, %", "V4.1-Flash: page by page, %"),
              [("as planned, tok/s", *(y for m in MODELS for y in (f"{d['steps'][m]['294000']['tok_s']:,}", f"{paged(d, plan, m)[0]['tok_s']:,}")))] +
              [("Flash link 25 % faster" if n.startswith("Link to") else "HBM 25 % faster" if n.startswith("HBM") else n,
                *(y for m in MODELS for y in (step(n, m), page(n, m)))) for n in names[1:]])


def text_whole(d):
    """What the page-by-page simulation says beside its table."""
    x, plan = paged(d, "Flash link used at 219.4 GB/s", MODELS[0]), paged(d, "As planned", MODELS[0])
    old = next((100 * (y["tok_s"] / z["tok_s"] - 1) for y in x for z in plan if y["k_share"] == z["k_share"] == plan[0]["k_share"] != x[0]["k_share"]
                and y["ring_of_a_layer"] == z["ring_of_a_layer"]), None)                     # the same settings with the faster link and without
    far = paged(d, "Link to the flash stacks", MODELS[0])
    draws = [y["gain_pct"] for y in d["whole_package"] if y["change"] == "Flash link used at 219.4 GB/s" and y["model"] == MODELS[1] and "draw" in y]
    each = "; ".join(f"{SHORT[m]} `k_share` {y[0]['k_share']}, ring {y[0]['ring_of_a_layer']:g}" for m in MODELS for y in [paged(d, "As planned", m)] if y)
    return (f"`k_share` is the part of HBM that the attention tiles are sure of, in 1/256; ring is the room in HBM for experts on their way, in parts of what "
            f"a layer reads from flash. As planned: {each}." +
            ("" if old is None else f" A faster link needs another share: with the {plan[0]['k_share']} that is best at 192 GB/s M4 "
             f"{'loses' if old < 0 else 'gains'} {abs(old):.1f} % at 219.4 GB/s, with {x[0]['k_share']} it gains {x[0]['gain_pct']:.1f} %.") +
            ("" if not draws else f" With {len(draws) + 1} draws of the experts V4.1-Flash gains "
             f"{', '.join(f'{g:+.1f}' for g in [paged(d, 'Flash link used at 219.4 GB/s', MODELS[1])[0]['gain_pct'], *draws])} %.") +
            ("" if not far or far[0]["gain_pct"] > 0 else f" With 240 GB/s M4 was slower than with 192 at every share that was tried "
             f"({', '.join(str(k) for k in sorted({y['k_share'] for y in far}))}): the ring then asks HBM for more than it can write beside the reads of the "
             f"attention tiles. Few settings were tried, and the link can always run slower.") +
            f"\n\nTwo rows of the table say less than the others. **Memory plane**: only the rate out of each port is lower there, as measured in RTL; the "
            f"network itself, with words that wait behind each other, is not in this simulation. **Ring link with 896 bits back**: it ran with the share and "
            f"the ring of the plan, and nobody looked for better ones. The link at 219.4 GB/s showed how much such settings can hide, so this loss is an upper "
            f"limit.\n")


def lasting(case):
    """V4.1-Flash for hours, 294K tokens, as many experts in HBM as are best for this case: a row of the step model's own results."""
    return stored("whole_step.json", dict(model=MODELS[1], ctx=294, case=case + "heat limit, pinned experts"))


def table_ports(d):
    """Two, four and eight result ports side by side: what counts for the decision."""
    names = {n: next(a for a, _, c in SWEEP if c.get("least") == s) for n, s in ((2, SLOW2), (4, SLOW4), (8, SLOW8))}
    rows = {n: found(d, a) for n, a in names.items()}
    cycles = {x["ports"]: x["cycles_per_output"] for x in d["result_ports"] if x["inputs"] == 64}
    toks = lambda n, m: three(rows[n]["tok_s"][m], "{:,.0f}")
    more = lambda n, m: "-" if n == 2 else three([100 * (a / b - 1) for a, b in zip(rows[n]["tok_s"][m], rows[2]["tok_s"][m])], "{:+.1f}")

    def single(n, m):
        x, two = (paged(d, names[k], m) for k in (n, 2))
        x = x or (paged(d, "As planned", m) if n == 8 else [])                              # eight ports hold nothing up in the step model
        if not x:
            return "not run"
        gain = f"{100 * (x[0]['tok_s'] / two[0]['tok_s'] - 1):+.1f}".replace("-0.0", "+0.0")
        return f"{x[0]['tok_s']:,}" + (f" ({gain} %)" if n > 2 else "")
    return md(("", "2 ports (today)", "4 ports", "8 ports (plan)"),
              [("Cycles for an output in RTL, tile of 128 rows", *(f"{cycles[n]:.1f}" for n in names)),
               ("A product runs at full speed from so many inputs on", *(f"{64 * math.ceil(cycles[n]):,}" for n in names))] +
              [row for m in MODELS for row in (
                  (f"**{SHORT[m]}**, step model, tok/s: 8K \\| 114K \\| 294K", *(toks(n, m) for n in names)),
                  (f"{SHORT[m]}, change against today, %", *(more(n, m) for n in names)),
                  (f"{SHORT[m]}, page by page, 294K, tok/s", *(single(n, m) for n in names)))] +
              [("**Mean of all model files**, against a tile without this limit, %: 8K \\| 114K", *(three(rows[n]["mean_pct"], "{:+.1f}") for n in names)),
               ("mm² per die more than today, calculated", *("-" if n == 2 else f"{result_ports(n) - result_ports(2):+.2f}" for n in names)),
               ("Wires for the sums of a tile", *(f"{53 * n}" for n in names)),
               ("Layouts to be made again", "-", "`attn_head`, `attn_trunk`, `attn_group`", "the same, and a new way for every second port")])


def text_ports(d):
    """What stands behind the table of the result ports."""
    two, hour = found(d, "Attention tile with 2"), next(r for r in d["hours"] if r["name"].startswith("Attention tile with 2"))
    gain = lambda n: 100 * (found(d, f"Attention tile with {n}")["tok_s"][MODELS[1]][2] / two["tok_s"][MODELS[1]][2] - 1)
    page = {n: (paged(d, next(a for a, _, c in SWEEP if c.get("least") == s), MODELS[1]) or [None])[0] for n, s in ((2, SLOW2), (4, SLOW4), (8, SLOW8))}
    worst = {n: (c, g) for n, c, g in reversed(two["lose_most"])}                             # each file once, with its larger loss
    most = " and ".join(f"{mf.load(n)['model']['name']} ({-g:.0f} % at {c / 1e3:.0f}K)" for n, (c, g) in sorted(worst.items(), key=lambda x: x[1][1]))
    parts = "" if not all(page.values()) else (f"Four ports bring V4.1-Flash {gain(4):+.1f} of {gain(8):+.1f} % in the step model and "
        f"{100 * (page[4]['tok_s'] / page[2]['tok_s'] - 1):+.1f} of {100 * (page[8]['tok_s'] / page[2]['tok_s'] - 1):+.1f} % page by page, all at 294K. ")
    plan, now = lasting(""), lasting("two result ports per attention tile, ")
    return (f"\n{parts}The change counts for hours, too: today's two ports cost V4.1-Flash {100 * (1 - now['tok_s'] / plan['tok_s']):.1f} % at 294K, "
            f"{now['tok_s_user']} instead of {plan['tok_s_user']} tok/s per user (`results/whole_step.json`). There the number of experts that stay in HBM is "
            f"chosen again for two ports, {now['pins']} instead of {plan['pins']} for each layer and stack. With the {plan['pins']} of the plan, "
            f"as in the table for hours below, it is {three([-x for x in hour['gain_pct'][MODELS[1]]['experts in spare HBM']], '{:.1f}')} %. "
            f"With two ports {most} lose most. "
            f"M4 was not run page by page with eight ports; the table repeats its run without a limit there.\n")


def table_network(rows):
    """What the bench of the network measured (rows mesh_rtl): rates out of a port for each width, and what is lost where a word changes the clock between two
    tiles."""
    port, clocks, link = {}, {}, []
    for x in rows:
        what, unit, bits = x["what"], x["unit"], x.get("width_bits")
        if unit == "GB/s":
            port.setdefault(what, {})[bits] = x["value"]
        elif unit == "words/cycle" and what.startswith("full load, all 32 ports"):              # the same traffic in both halves, counted in words of all ports
            port.setdefault(ANY + "one port", {}).setdefault(bits, x["value"] * bits / 8 / 32)
        elif unit == "%":
            traffic, part = what.removeprefix("full load, ").split(": ")
            clocks.setdefault(traffic, {})["second" if part.startswith("second") else "bare" if "without wires" in part else "memory"] = x["value"]
        elif what.startswith("one link"):
            link.append((int(re.search(r"wires of (\d+) ps", what)[1]), x["value"]))
    order = sorted(port, key=lambda k: (not k.startswith("one"), not k.startswith("16"), "offer" in k, k))
    out = ["GB/s out of a memory port at 1 GHz, every node with its own clock; HBM can give 200:\n\n" +
           md(("Traffic", "2,048 bits", "1,024 bits", "512 bits"), [(k, *(f"{port[k][b]:.0f}" if b in port[k] else "-" for b in (2048, 1024, 512)))
               for k in order])]
    if clocks:
        short_of = [f"{v['memory']:.1f} % ({k})" for k, v in clocks.items() if v.get("memory", 100) < 97]
        out.append("The same mesh with one clock for all nodes would carry a little more. Share that is left with a clock of its own in every node, in per "
                   "cent, all nodes sending as much as they can; the plan counts with 97:\n\n" +
                   md(("Traffic", "Memory plane", "Memory plane without the delay of the wires", "Second plane"),
                      [(k, *(f"{v[x]:.1f}" if x in v else "-" for x in ("memory", "bare", "second"))) for k, v in clocks.items()]) +
                   (f"\nBelow the 97 %: {', '.join(short_of)}.\n" if short_of else ""))
    if link and all(v == 1 for _, v in link):
        out.append(f"One link alone carries a word in every cycle with wires of 0 to {max(p for p, _ in link):,} ps each way.\n")
    wires = "memory plane, wires 500 ps between columns, 300 ps between rows"
    late = {x["what"]: x["value"] for x in rows if x["unit"] == "cycles" and x["what"].endswith(wires)}
    way, more = (next((v for k, v in late.items() if k.startswith(w)), None) for w in ("cycles per link", "cycles from socket"))
    if way and more:
        out.append(f"A word takes {way:.1f} cycles per link with wires of 500 and 300 ps (the plan counts 6) and {more:.1f} more from socket to socket.\n")
    return "\n".join(out)


def table_rates(d):
    """What benches measured for this page. The rows are carried on in the results file."""
    out = []
    if d["base_die"]:
        out.append("**Base die**: one complete channel, 128 planes, a sense of 2 µs, reads of whole pages through four ports. The link model takes as much as "
                   "the column says.\n\n" +
                   md(("Link takes, GB/s", "Pages from all planes in turn, GB/s", "Pages in runs, GB/s", "The planes could give, GB/s"),
                      [(x["link_gbs"] or "no limit", f"{x['stripe_gbs']:g}", f"{x['runs_gbs']:g}", f"{x['planes_give_gbs']:g}") for x in d["base_die"]]))
    if d["links"]:
        out.append(f"**Ring link and near link**: the circuit that packs 7 words of 2,048 bits into 8 beats of 1,792 ({later('rtl/soc/beat_pack.sv')}), 16 "
                   "registers as wire, 60,000 cycles for each row, every word compared. The end of a link with its credits is not built yet.\n\n" +
                   md(("How the words come", "Offered, GB/s", "Arrived, GB/s", "Beats in use", "Longest queue before the link, words"),
                      [(x["pattern"], f"{x['offered_gbs']:g}", f"{x['arrived_gbs']:g}", f"{x['beats_pct']:g} %", x["queue_words"]
                        if x["arrived_gbs"] > x["came_gbs"] - 1 else "grows without end") for x in d["links"]]))
    if d["result_ports"]:
        ports, inputs = sorted({x["ports"] for x in d["result_ports"]}), sorted({x["inputs"] for x in d["result_ports"]})
        at = {(x["ports"], x["inputs"]): x["cycles_per_output"] for x in d["result_ports"]}
        out.append("**Attention tile** of 128 rows, a matrix product with 40 outputs, every sum compared: cycles for an output. The rows need a cycle for "
                   "every 64 inputs.\n\n" +
                   md(("Result ports", *(f"{i:,} inputs" for i in inputs)), [("rows alone", *(i // 64 for i in inputs))] + [(p,
                       *(f"{at[p, i]:g}" if (p, i) in at else "-" for i in inputs)) for p in ports]))
    if d["hbm_shares"]:
        out.append("**HBM port** (controller in RTL with the HBM4 model): the ring takes the flash stream, the attention tiles read blocks of 4 KiB at random "
                   "places as fast as they can.\n\n" +
                   md(("`k_share` of the controller", "Ring offered 192 GB/s: written \\| read", "Ring offered 219.4 GB/s: written \\| read"),
                      [(x["k_share"], f"{x['before'][0]:g} \\| {x['before'][1]:g}", f"{x['now'][0]:g} \\| {x['now'][1]:g}") for x in d["hbm_shares"]]))
    if d["mesh_rtl"]:
        out.append(f"**Network** in RTL ({later('rtl/soc/mesh_node.sv')}, bench of the network): " + table_network(d["mesh_rtl"]))
    if d["dma_rtl"]:
        out.append(f"**Copies between flash and HBM** ({later('rtl/soc/chan_dma.sv')}, bench of the DMA: the strip with its readers and the DMA between "
                   "models of both memories, 128 planes). On 26 December, at 13:28 and 14:06 UTC, the circuit was repaired twice because pages of a window "
                   "came late. The last column says which rows were measured before that:\n\n" +
                   md(("What", "Measured", "Needed", "Circuit"), [(x["what"].replace("->", "to"), f"{x['value']:.4g} {x['unit']}", x.get("needed") or "-",
                                                                   x.get("circuit") or "-") for x in d["dma_rtl"]]) +
                   "\nThe window with 1 % and 128 pages gave the same rate before and after the repairs. In all these runs nobody reads from the ring in HBM, "
                   "and in those with windows the weights only reach the staging memories. So the rows show what the windows cost the flash side, not a race "
                   "for HBM. "
                   "A run of pages comes at the rate of the link. Lists reach less over the same wires, because eight orders are under way at most. It is not "
                   "the width either that limits the writes: 128 pages at a time bring twice as much as 64 over the same lanes, which could carry 51 GB/s. "
                   "Beside writes the weights wait for planes that program, not for a wire. `share` = 1 is the setting for copies beside a running step.\n")
    return "\n".join(out) or "Nothing yet.\n"


def short(name):
    """The name of a bus without what explains it. Two buses of one kind keep the words that tell them apart."""
    first, *more = re.split(", |: ", name)
    return f"{first}, {more[0]}".replace("experts on their way", "experts") if first in ("Ring link", "Near link", "Bridge to the other die") else first


def picture(d, ctx=114400):
    """Use of every bus in the busiest millisecond as horizontal bars, readable on light and dark ground."""
    rows = sorted(((r["name"], [r["use_pct"][n][str(ctx)][1] for n in MODELS], bool(r["standard"])) for r in d["buses"]), key=lambda x: -max(x[1]))
    left, wide, top, step, thick = 372, 440, 112, 27, 9
    high = top + step * len(rows) + 52
    x = lambda v: left + wide * v / 100
    bar = lambda y, v, k: (f'<path class="s{k}" d="M{left},{y}h{max(x(v) - left - 4, 0):.1f}q4,0 4,4v{thick - 8}q0,4 -4,4h-{max(x(v) - left - 4, 0):.1f}z"/>'
                           if v >= 2 else
                           f'<rect class="s{k}" x="{left}" y="{y}" width="{max(x(v) - left, 1):.1f}" height="{thick}"/>')
    text = lambda px, y, s, cls="", more="": f'<text x="{px}" y="{y}"{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}{more}>{s}</text>'
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 {high}" width="900" height="{high}" role="img" aria-labelledby="t d">',
           "<title id=\"t\">Use of every bus in the busiest millisecond of a step</title>",
           f"<desc id=\"d\">{'; '.join(f'{n}: M4 {a} %, V4.1-Flash {b} %' for n, (a, b), _ in rows)}</desc>",
           "<style>",
           "svg{--ground:#ffffff;--ink:#191919;--soft:#666666;--grid:#e7e7e7;--base:#c2c2c2;--one:#257de0;--two:#f47230}",
           "@media (prefers-color-scheme: dark){svg{--ground:#191919;--ink:#efefef;--soft:#9c9c9c;--grid:#303030;--base:#474747;--one:#338ced;--two:#e76624}}",
           "text{font:13px system-ui,-apple-system,'Segoe UI',sans-serif;fill:var(--ink)}.h{font-size:18px;font-weight:600}.q{fill:var(--soft)}"
           ".v{font-size:11px;font-variant-numeric:tabular-nums;stroke:var(--ground);stroke-width:4px;paint-order:stroke}",
           ".g{stroke:var(--grid);stroke-width:1}.b{stroke:var(--base);stroke-width:1}"
           ".l{stroke:var(--soft);stroke-width:1.5;stroke-dasharray:6 4}.s0{fill:var(--one)}.s1{fill:var(--two)}",
           "</style>", f'<rect width="900" height="{high}" fill="var(--ground)"/>',
           text(24, 32, "How much of each bus the models use", "h"),
           text(24, 54, f"Busiest millisecond, 128 requests of {ctx:,} tokens, per cent of what the bus carries (calculated). * fixed by a standard", "q"),
           '<rect class="s0" x="24" y="69" width="12" height="12" rx="3"/>', text(42, 80, "MiniMax M4"),
           '<rect class="s1" x="140" y="69" width="12" height="12" rx="3"/>', text(158, 80, "DeepSeek V4.1-Flash")]
    bottom = top + step * len(rows)
    for v in (0, 25, 50, 75, 100):
        out.append(f'<line class="{"b" if v == 0 else "l" if v == 100 else "g"}" x1="{x(v):.1f}" y1="{top - 8}" x2="{x(v):.1f}" y2="{bottom}"/>')
        out.append(text(f"{x(v):.1f}", bottom + 20, f"{v} %" if v < 100 else "100 % = all it can carry", "q", ' text-anchor="middle"' if v < 100
                        else ' text-anchor="middle"'))
    for i, (name, (a, b), std) in enumerate(rows):
        y = top + step * i
        out.append(text(left - 12, y + 14, short(name) + " *" * std, "", ' text-anchor="end"'))
        for k, v in enumerate((a, b)):
            out += [bar(y + k * (thick + 2), v, k), text(f"{x(v) + 6:.1f}", y + k * (thick + 2) + 9, f"{v:g}", "v")]
    return "\n".join(out + ["</svg>"]) + "\n"


def times(rows, ratio):
    """Rows of the sweep that change one width by this factor. One set of wires for both ways is no other width."""
    plan = Wires()
    return [r for r in rows if len(r["change"]) == 1 and all(k != "ring_ways" and getattr(plan, k) and v / getattr(plan, k) == ratio
                                                             for k, v in r["change"].items())]


def answer(d):
    """The ten lines at the top of the page, with the numbers of the results file."""
    top = lambda key: "{} \\| {}".format(*(number_of(d, key)["use_pct"][n]["114400"][1] for n in MODELS))
    change = lambda v: three(v, "{:+.1f}")
    loss = lambda v: three([0.0 - x for x in v], "{:.1f}")                                   # behind "costs" and "loses"; a gain would show with a minus
    of = lambda name, n: found(d, name)["gain_pct"][MODELS[n]]
    mean = lambda name: found(d, name)["mean_pct"]
    mm = lambda name: abs(found(d, name)["mm2_a_die"])
    toks = lambda name, n: f"{found(d, name)['tok_s'][MODELS[n]][1]:,}"                      # tokens per second at 114,400 tokens
    hour = lambda name, n, kind: next(r for r in d["hours"] if r["name"].startswith(name))["gain_pct"][MODELS[n]][kind]
    ports = {x["ports"]: x["cycles_per_output"] for x in d["result_ports"] if x["inputs"] == 1024}
    base = next((x["stripe_gbs"] for x in d["base_die"] if not x["link_gbs"]), None)
    joule = found(d, "As planned")["joule_parts"][MODELS[0]]
    wires = sum(joule[k] for k in ("ring", "near", "network", "bridge", "chain"))
    fullest = max(x["ring_link"]["fullest_pct"] for n in MODELS for x in d["steps"][n].values())
    cut, packs = found(d, "Ring link, one set")["tracks_pct"]["ring"], [x["arrived_gbs"] for x in d["links"] if x["pattern"] == "always a word"]
    seen = (f" The circuit that packs their words carries {packs[0]:.0f} GB/s in RTL, enough for the whole rate of the flash link; the link itself, with its "
            f"registers and credits, is not built yet.") if packs and packs[0] > LINK else ""
    half, twice = ([[r["mean_pct"][i] for r in times(d["sweep"], x)] for i in (0, 1)] for x in (0.5, 2))
    still = max([0.0] + [-x for r in d["hours"] if r["change"] for v in r["gain_pct"][MODELS[0]].values() for x in v])
    wider = max([0.0] + [x for r in d["sweep"] if r["bus"] in ("plane", "second", "ring", "near", "near_up", "bridge", "chain", "sums", "tile_op")
                         for n in MODELS for x in r["gain_pct"][n]])
    more = lambda part, n: next(r for r in d["limits"] if r["part"].startswith(part) and r["link_gbs"] == Wires.link)["gain_pct"][MODELS[n]]
    rest = max(x for r in d["limits"] if r["link_gbs"] == Wires.link and not r["part"].startswith("Link") for x in r["gain_pct"][MODELS[0]])
    worst = lambda name: found(d, name)["lose_most"][0]
    called = lambda name: mf.load(worst(name)[0])["model"]["name"]
    at = lambda name, n: next((x["gain_pct"] for x in paged(d, name, MODELS[n])), None)      # page by page, at 294K
    fast, wide, more_hbm = ([at(name, n) for n in (0, 1)] for name in ("Flash link used at 219.4 GB/s", "Link to the flash stacks", "HBM ports"))
    share = next((x["k_share"] for x in paged(d, "Flash link used at 219.4 GB/s", MODELS[0])), None)
    brings = lambda v: f"{v:+.1f} %" if v > 0 else "nothing"
    single = "" if None in fast + wide + more_hbm else (
        f" In the simulation of single pages (294K) the link brings M4 {fast[0]:+.1f} % at {LINK} GB/s and {brings(wide[0])} at 240 GB/s with the settings "
        f"that were tried, 25 % more HBM {more_hbm[0]:+.1f} %.")
    next_ = "" if None in fast + wide + more_hbm else f" (in the simulation of single pages {more_hbm[1]:+.1f} and {wide[1]:+.1f} %, at 294K)"
    slower = "" if None in fast else (f" In the simulation of single pages it is less, {fast[0]:+.1f} and {fast[1]:+.1f} % at 294K, and M4 needs a new share "
                                      f"of HBM for it (`k_share` {share}).")
    two = "Attention tile with 2 result ports (RTL of today)"
    for_hours = 100 * (1 - lasting("two result ports per attention tile, ")["tok_s"] / lasting("")["tok_s"])
    pages = "" if at(two, 1) is None else f"; {-at(two, 1):.1f} % in the simulation of single pages, 294K"
    slow, slowest = (at(f"Memory plane 1,024 bits, {x}", 1) for x in ("as fast as its RTL at full load", "every port as slow as the slowest"))
    ports_only = "" if slow is None or slowest is None else (f" In the simulation of single pages, which knows no network but only the slower ports, "
                                                             f"V4.1-Flash loses {-slow:.1f} to {-slowest:.1f} % and M4 nothing.")
    back = [at("Ring link 1,792 bits to HBM, 896 back", n) for n in (0, 1)]
    unset = "" if None in back else (f" (page by page at most {-back[0]:.0f} and {-back[1]:.0f} %, with 896 bits on the way back and the settings of the plan)")
    four = {(x["name"], x["model"]): x["gain_pct"] for x in d["four_bits"]}
    bits4 = four["Activations into the store 288 bits (RTL of today)", MODELS[1]]
    rest_, warm = (stored("heat.json", "time", f"16 dies, 3.072 TB/s, from {x}") for x in ("rest", "the liquid temperature"))
    part = (rest_ + warm) / 2 / d["steps"][MODELS[0]]["114400"]["step_ms"]                   # of a step of M4
    ways_ = {4: "a quarter", 5: "a fifth", 3: "a third"}
    saved = (NODE[2048] - NODE[1024]) * NODES
    in_mean = " \\| ".join(str(number_of(d, "hbm")["use_pct"][n]["114400"][0]) for n in MODELS)
    count = d["about"]["model_files"]
    lines = [
        f"**The widths of the plan are right, three widths of today's circuits are too small** (lines 4 and 6). Half the width of any bus in the sweep costs "
        f"the mean of all {count} model files ({count - len(INVENTED)} real, {len(INVENTED)} invented) {loss([max(max(x) for x in half)])} to "
        f"{loss([min(min(x) for x in half)])} %, twice the width brings at most {max(max(x) for x in twice):.1f} %.",
        f"**Bottleneck today: the link to the flash stacks**, counted with the 192 GB/s per channel that the HBF standard promises. In the busiest millisecond "
        f"M4 \\| V4.1-Flash use {top('ucie')} % of it, but only {top('core')} % of the "
        f"buses before and behind it. 25 % more would bring M4 {change(more('Link', 0))} % (8K \\| 114K \\| 294K tokens), 25 % more of anything else at most "
        f"{rest:+.1f} %.{single}",
        f"**Next: the HBM port.** {top('hbm')} % of its time is taken in the busiest millisecond ({in_mean} % in the mean), and HBM4 fixes its width. "
        f"V4.1-Flash is there already: 25 % more HBM would bring it {change(more('HBM', 1))} %, 25 % more link {change(more('Link', 1))} %{next_}. "
        f"No bus that we could widen on the chip brings either model more than {wider:.1f} %.",
        f"**First change, {mm(two):.2f} mm² per die: eight result ports in the attention tile** (`NR` = 16 in `rtl/attn/attn_tile.sv`, today 64). Today's two "
        f"cost V4.1-Flash {loss(of(two, 1))} % ({toks(two, 1)} instead of {toks('As planned', 1)} tok/s at 114K{pages}), for hours "
        f"{for_hours:.1f} % (294K), the mean {loss(mean(two))} %, M4 nothing. In RTL an output then takes {ports[8]:.1f} cycles instead "
        f"of {ports[2]:.1f}. `attn_head`, `attn_trunk` and `attn_group` then have to be laid out again. What counts for the decision, with four ports beside "
        f"it, stands under \"Eight result ports instead of two\".",
        f"**Second change, 0 mm², for bursts only: count with the whole rate of the link.** Both ends carry {LINK} GB/s in "
        f"RTL{f', the base die behind them {base:g}' if base else ''}. M4 {change(of('Flash link used', 0))} %, V4.1-Flash {change(of('Flash link used', 1))} "
        f"% (at 114K {toks('As planned', 0)} to {toks('Flash link used', 0)} and {toks('As planned', 1)} to {toks('Flash link used', 1)} tok/s), "
        f"mean of all files {change(mean('Flash link used'))} % (8K \\| 114K).{slower} For hours it brings nothing: heat allows {LASTING:.2f} TB/s per stack, "
        f"and full speed lasts {rest_:.0f} to {warm:.0f} ms, {ways_[round(1 / part)]} of an M4 step. It needs our own base die, and with the {FIT} planes that "
        f"fit on a flash die a sense of at most {FIT * PAGE / LINK / 1e3:.1f} µs; at 3 µs the gain is zero.",
        f"**Third change, for 8-bit activations: their way.** 576 bits into the store (`xw_data` in `rtl/engine/expert_engine.sv`, today 288): V4.1-Flash "
        f"loses {loss(of('Activations into the store', 1))} % without it. Eight lanes of the chain (`eng_xnet.sv`, today four): the mean loses "
        f"{loss(mean('Chain of the activations 4'))} % without them, the two main models nothing. Both belong to 8-bit activations (step 13 of the plan), "
        f"which today's engine cannot take; with 4-bit activations 288 bits cost V4.1-Flash {loss(bits4)} %. All three widths of today together cost "
        f"V4.1-Flash {loss(of('Widths of today', 1))} % ({toks('Widths of today', 1)} tok/s at 114K), the mean {loss(mean('Widths of today'))} %, M4 nothing.",
        f"**The network keeps 2,048 and 576 bits.** A memory plane of 1,024 bits saves about {saved:.0f} mm² per die ({mm('Memory plane 1,024'):.0f} by the "
        f"area formula of the plan, {saved:.1f} with the synthesised node), but costs M4 "
        f"{loss(of('Memory plane 1,024', 0))} %, V4.1-Flash {loss(of('Memory plane 1,024', 1))} % and the mean "
        f"{loss(mean('Memory plane 1,024'))} % (with the rate of its RTL at full load {loss(mean('Memory plane 1,024 bits, as fast'))} %).{ports_only} Open is "
        f"where its wires go: if not over the tiles, they share the tracks of the ring and near links and fill {100 * beside(Wires()):.0f} %, with 1,024 bits "
        f"{100 * beside(Wires(plane=1024)):.0f} %; the plan allows 60 %.",
        f"**The ring link keeps 1,792 bits in both directions.** 896 would cost M4 {loss(of('Ring link 896 bits each', 0))} %, V4.1-Flash "
        f"{loss(of('Ring link 896 bits each', 1))} %{unset}.{seen} Both ways together never fill more than {fullest} % of one of them: one set of wires would "
        f"cost no speed and fill {cut[1]} instead of {cut[0]} % of the tracks, if our cell library had a driver that can let go of a wire.",
        f"**Nothing is so wide that a cut would pay.** Least used are the copies ({top('copies')} %, on the wires of the weights), the writes to flash "
        f"({top('write')} %), the down results ({top('down')} %) and the results into a memory port "
        f"({top('near_up')} %). Half of the last frees {16 * 256:,} wires per die ({100 * 8 * 256 / CUT:.1f} % of the tracks) and costs the mean "
        f"{loss(mean('Near link, results 256'))} %, {called('Near link, results 256')} {-worst('Near link, results 256')[2]:.0f} %. "
        f"Energy is no reason either: all buses on the chip take {wires:.0f} J of an M4 step, memories, links and standby {sum(joule.values()) - wires:.0f} J.",
        f"**For hours heat counts, not width.** At {LASTING:.2f} TB/s per stack none of the "
        f"{sum(1 for r in d['hours'] if r['change'] and not r['name'].startswith('Flash link'))} smaller widths that were tried costs M4 more than {still:.1f} "
        f"%. V4.1-Flash then lives from experts in spare HBM, and the ring link carries them back: with 896 bits it loses "
        f"{loss(hour('Ring link 1,792 bits to HBM, 896', 1, 'experts in spare HBM'))} %.",
    ]
    return "\n".join(f"{i}. {x}" for i, x in enumerate(lines, 1)) + "\n"


def write(name, text, page):
    """The page with the part between the marks of `name` replaced."""
    start, end = f"<!-- {name} -->\n", f"<!-- end of {name} -->"
    if page.count(start) != 1 or page.count(end) != 1:
        raise SystemExit(f"{DOC.relative_to(ROOT)}: the marks of '{name}' are missing")
    return page[:page.index(start) + len(start)] + text + page[page.index(end):]


def page(d, text):
    for name, part in (("answer", answer(d)), ("buses", table_buses(d)), ("needs", table_needs(d)), ("limits", table_limits(d)),
                       ("sweep", table_sweep(d["sweep"])), ("pairs", table_sweep(d["pairs"])), ("hours", table_hours(d)), ("network", table_mesh(d)),
                       ("measured", fold(text_measured(d))), ("flow", table_flow(d)), ("beside", table_beside(d)), ("one_set", fold(text_one_set(d))),
                       ("rates", fold(table_rates(d))), ("whole", table_whole(d) + "\n" + fold(text_whole(d))),
                       ("ports", table_ports(d) + "\n" + fold(text_ports(d)))):
        text = write(name, part, text)
    return text


def same(a, b, path=""):
    """Differences between two results. No chance is in the calculation, so every number has to come out again exactly as it is stored."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [x for k in sorted(set(a) | set(b)) for x in (same(a[k], b[k], f"{path}/{k}") if k in a and k in b
                                                             else [f"{path}/{k}: only in one of them"])]
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)) and len(a) == len(b):
        return [x for i, (u, v) in enumerate(zip(a, b)) for x in same(u, v, f"{path}/{i}")]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return [] if abs(a - b) <= 1e-9 * abs(a) else [f"{path}: {a} stored, {b} now"]
    return [] if a == b else [f"{path}: {a!r} stored, {b!r} now"]


def check(root):
    """Widths of the sources against the table, the table and the sweep against a new calculation, page and picture against the file."""
    d, faults = json.loads(OUT.read_text()), []
    places, wrong = widths(root)
    print(f"{sum(map(len, places.values()))} widths read again in {len({p for x in places.values() for p, *_ in x})} files, {len(wrong)} differ")
    faults += wrong
    rows, steps, _ = table()
    keep = lambda r: {k: v for k, v in r.items() if k != "where"}                            # a line may move, a width may not
    new = same([keep(r) for r in d["buses"]], [keep(r) for r in rows]) + same(d["steps"], steps)
    moved = sum(r["where"] != where(places, r["key"]) for r in d["buses"])
    print(f"table of {len(rows)} buses calculated again, {len(new)} numbers differ" + (f"; the lines of {moved} buses have moved, --page writes them again"
        if moved else ""))
    faults += new
    for n, x in steps.items():
        for c, r in x.items():
            for what in ("attention_tiles_busy", "hbm_busy"):
                a, b = r[what]
                if abs(a - b) > 0.01:
                    faults.append(f"{n}, {c} tokens: {what} is {a} in the step model and {b} in its replay")
    rows = SWEEP + [(a, "", c) for a, c in PAIRS]
    again = [r | price(Wires(**r["change"])) for r in sweep(rows, MODELS, full=False)]       # every row for the two main models, with its area and wires
    means = {r["name"]: r["mean_pct"] for r in sweep([r for r in rows if r[0] in SOME], list(mf.names()), full=False)}       # some for all model files
    new = []
    for r in again:
        old, r = found(d, r["name"]), r | ({"mean_pct": means[r["name"]]} if r["name"] in means else {})
        new += same({k: old[k] for k in r}, r, r["name"])
    new += same(d["four_bits"], four_bits(), "4-bit activations")
    print(f"{len(again)} rows of the sweep and the rows with 4-bit activations calculated again, {len(new)} numbers differ")
    faults += new
    if root == ROOT:
        text = DOC.read_text()
        if page(d, text) != text:
            faults.append(f"{DOC.relative_to(ROOT)} does not show the numbers of {OUT.relative_to(ROOT)}: run model/bus_widths.py --page")
        if not PICTURE.exists() or PICTURE.read_text() != picture(d):
            faults.append(f"{PICTURE.relative_to(ROOT)} does not show the numbers of {OUT.relative_to(ROOT)}: run model/bus_widths.py --page")
    for x in faults[:40]:
        print("FAIL", x)
    print("fail" if faults else "pass")
    return bool(faults)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--check", action="store_true", help="read the widths again, repeat the table and the sweep, fail if something differs")
    a.add_argument("--root", default=ROOT, help="with --check: read the widths from another copy of the repository")
    a.add_argument("--mesh", action="store_true", help="run the cycle model of the memory plane again")
    a.add_argument("--page", action="store_true", help="only write page and picture again from the results file")
    a.add_argument("--part", nargs="+", choices=("table", "limits", "sweep", "pairs", "hours"), help="calculate only these parts again")
    a.add_argument("--rates", nargs="*", default=(), metavar="KEY=FILE", help=f"rates measured by benches, lists of dicts, for the keys {', '.join(KEPT[:-1])}")
    a = a.parse_args()
    if a.check:
        sys.exit(check(Path(a.root).resolve()))
    d = json.loads(OUT.read_text()) if OUT.exists() else {}
    if a.mesh or not d.get("mesh"):
        d["mesh"] = mesh_runs()
        MESH.update(mesh_table(d["mesh"]))
    for x in a.rates:
        key, file = x.split("=", 1)
        d[key] = json.loads(Path(file).read_text())
    d |= {k: d.get(k, []) for k in KEPT}
    names = [m for m in mf.names()]
    parts = dict(table=lambda: dict(zip(("buses", "steps"), table()[:2])), limits=lambda: dict(limits=limits()), sweep=lambda: dict(sweep=sweep(SWEEP, names)),
                 pairs=lambda: dict(pairs=sweep([(x, "", c) for x, c in PAIRS], names)), hours=lambda: dict(hours=hours()))
    for name in () if a.page else a.part or parts:
        d |= parts[name]()
        print(f"{name} done", flush=True)
    places, wrong = widths()                                                                 # lines of the sources may have moved since the table was made
    if wrong:
        raise SystemExit("\n".join(wrong))
    for r in d["buses"]:
        r["where"] = where(places, r["key"])
    d["about"] = dict(what="widths, rates and needs of every bus on the way of the data; sweep of the widths", written_by="model/bus_widths.py",
                      units="GB/s, 1 GB = 1e9 bytes; busiest = busiest millisecond of a step",
                      requests=128, contexts=CONTEXTS, model_files=len(names))
    d["costs_a_die"], d["mesh_flow"] = costs(Wires()), mesh_flow()
    if "four_bits" not in d or not a.page:
        d["four_bits"] = four_bits()
    d = {k: d[k] for k in ("about", "steps", "buses", "limits", "costs_a_die", "sweep", "pairs", "four_bits", "hours", "mesh_flow", *KEPT)}
    OUT.write_text(json.dumps(d, indent=1) + "\n")
    d = json.loads(OUT.read_text())
    DOC.write_text(page(d, DOC.read_text()))
    PICTURE.parent.mkdir(exist_ok=True)
    PICTURE.write_text(picture(d))
    print(f"{OUT.relative_to(ROOT)}, {DOC.relative_to(ROOT)} and {PICTURE.relative_to(ROOT)} written")


if __name__ == "__main__":
    main()
