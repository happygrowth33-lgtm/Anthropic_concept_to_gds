"""A decode step with its work in the real order: load from memory, compute, store into memory, then count.

What lies between two layers of experts is a chain of records. A record is a set of matrix products or an attention job on the attention tiles, or a
program on the vector tiles. It waits for the record before it, and up to four waves of tokens go through the chain at the same time. chain.c plays
them. Meanwhile the experts of the next layer come from flash and go to a ring in HBM; once the router scores are there they are computed at the rate
of the link and, beside it, from the ring.

What a record costs follows from the shapes: rectangles of tiles, outputs filled up to 32, 64 or whole 128, whole rounds of requests, operands loaded
at 64 bytes per cycle, weights read again in every round and by every wave.

Units: bytes and microseconds. 1 GB/s = 1e3 B/us.
"""
import ctypes
import math
import os
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import modelfile as mf

HERE = Path(__file__).resolve().parent
TILES, VECTOR = 0, 1                                                    # where a record runs
HEAD = "output matrix"                                                  # a chain of its own
SMALL = 12e6                                                            # products per token; matrices below stand in both dies
LAGS = (0, 1, 2, 3)                                                     # records that a wave stays behind the one before it: the best one is taken


def library():
    """chain.c as a shared library, built when it is missing or older than the source."""
    src, lib = HERE / "chain.c", HERE.parent.parent / "build/model/chain.so"
    if not lib.exists() or lib.stat().st_mtime < src.stat().st_mtime:
        lib.parent.mkdir(parents=True, exist_ok=True)
        tmp = lib.with_suffix(f".{os.getpid()}")
        subprocess.run([os.environ.get("CC", "cc"), "-O2", "-shared", "-fPIC", "-o", tmp, src], check=True)
        tmp.replace(lib)
    return ctypes.CDLL(str(lib))


CORE = library()


def play(table, waves, par, caps, shares):
    """The chain `table` for all shares of HBM, all sizes of the ring and some orders of the waves: array [share, size x order] of time, bytes in the ring,
    busy time of attention tiles, vector tiles, HBM, bridge, and the size of the ring."""
    d, at = ctypes.c_double, lambda a: a.ctypes.data_as(ctypes.POINTER(ctypes.c_double))
    lags = LAGS if waves > 1 else LAGS[:1]
    share, cap, lag = (x.ravel().astype(np.float64) for x in np.meshgrid(shares, caps, lags, indexing="ij"))
    out = np.zeros((len(cap), 6))
    if CORE.plays(len(table), at(table), waves, (d * len(par))(*par), len(cap), at(cap), at(share), (ctypes.c_int * len(lag))(*map(int, lag)), at(out)):
        raise RuntimeError("the chain stands still")
    return np.column_stack([out, cap]).reshape(len(shares), -1, 7)


# ------------------------------------------------------------------ work on the attention tiles
def up(x, k):
    return -(-x // k) * k


def places(tiles):
    """Rectangles of a columns x b rows that a half with 8 columns can be cut into: size -> how many. A row that does not fill a rectangle stays idle."""
    rows, out = tiles // 8, {}
    for a in (1, 2, 4, 8):
        for b in (1, 2, 3, 4, 6, 8, 12, 16):
            if b <= rows:
                out[a * b] = max(out.get(a * b, 0), 8 // a * (rows // b))
    return out


def filled(outs):
    """Outputs that a tile computes for `outs` wanted ones: 32, 64 or a multiple of 128."""
    return 32 if outs <= 32 else 64 if outs <= 64 else up(outs, 128)


@lru_cache(None)
def split(inputs, outs, groups, sets, p, own):
    """Matrices with the same inputs on `sets` sets of 128 tokens, for every way to cut the inputs into slices:
    (cycles, cycles of the load, cycles of the last round, how often the weights are read, rounds, slices).
    A tile makes some outputs from all inputs of its slice, 8,192 at most. A slice has rectangles of its own; the vector tiles add the results."""
    ways, tiles, least = [], p.tiles // 2, math.ceil(inputs / groups / 8192)
    work = math.ceil(sets / p.dies) if own else sets                    # own weights: every die takes its own tokens, else both dies share the outputs of all tokens
    for n in (least * k for k in (1, 2, 4, 8) if k <= p.slices):
        width = inputs // groups // n if groups > 1 else up(math.ceil(inputs / n), 64)
        if n > least and (groups > 1 or width < 256):
            break
        best = None
        for size, count in places(tiles).items():
            shares = (2 if own else p.halves) * size                    # tiles that divide the outputs among them
            again, made = (math.ceil(groups / shares), sum(filled(math.ceil(o / groups)) for o in outs)) if groups >= shares else \
                          (1, sum(filled(math.ceil(o / shares)) for o in outs))
            compute, load = made * max(p.least, math.ceil(width / 64)), 128 * width / p.operand
            rounds = math.ceil(work * n / count)
            cycles = rounds * again * max(compute, load)
            key = cycles + load + 1e-3 * rounds
            if best is None or key < best[0]:
                best = key, (cycles, load, compute, max(1, rounds / n), rounds * again, n)
        ways.append(best[1])
    return ways


@lru_cache(None)
def jobs(heads, kv, q, requests, chosen, p):
    """Attention of `requests` requests in a half: [(rounds, parts of a list)]. A chain of rows follows one list of keys: a request, a group of heads
    with the same keys and, if every token has chosen its own keys, one token."""
    tiles, per_group, best = p.tiles // 2, math.ceil(heads / kv), {}
    for chains in (c for c in (1, 2, 4) if c <= p.lists):
        together = 1 if chosen else 128 // chains // per_group          # tokens in one chain
        if not together or per_group > 128 // chains:
            continue
        turns = math.ceil(q / together)
        if turns <= chains:
            at_once = tiles * (chains // turns)
        else:
            at_once = max((n for size, n in places(tiles).items() if size * chains >= turns), default=0)
        if at_once:
            for parts in range(1, p.parts + 1):
                r = math.ceil(requests * kv * parts / at_once)
                best[parts] = min(r, best.get(parts, r))
    return [(r, parts) for parts, r in best.items()]


def fetched(n, unit, size):
    """Bytes at the rate of long reads that n chosen entries cost if they lie in pieces of `unit` entries. A port reads 512 bytes at least and opens a
    row every 9 ns, the time of 1,800 bytes."""
    piece = unit * size
    return n * size if piece % 4096 == 0 else n / unit * max(1800, 512 * math.ceil(piece / 512))


# --------------------------------------------------------------------- the chain of a layer
class Chain:
    """Records of one layer type for one wave of tokens, in the order in which they wait for each other. Amounts are given per token."""
    INPUT = ("q", "q_a", "k", "v", "kv", "gate", "g_a", "beta", "alpha", "f", "f_a", "compress", "index_w", "in")     # matrices that work on the normed input

    def __init__(s, step, kind, waves, q, first):
        p, m, op, e = step.p, step.m, step.ops[kind], step.m.get("moe")
        s.step, s.kind, s.p, s.m, s.q, s.ctx = step, kind, p, m, q, step.ctx
        s.per_half, s.sets, s.waves, s.tok = step.wave(waves, q)
        s.requests = step.n / s.waves                                   # of the package, in one wave
        s.cycle = 1e-3 / p.clock / p.speed("tiles")                     # us
        s.busy = s.cycle / p.tile_use
        s.rd, s.w_as_r = step.rd, step.rd / step.wr                     # a byte written takes the time of this many bytes read
        s.records, s.rounds, s.add_steps, s.add_bytes = [], [0, 0], 0.0, 0.0
        s.t = {x["n"]: x for x in op["matrix"] if not x["beside"]}
        s.D, s.op, s.vec, s.e = m["model"]["hidden"], op, op["vec"], e
        s.leave, s.act = 0, 0.0
        s.output(first) if kind == HEAD else s.build(bool(op["experts"] and e), first)
        s.table = np.array(s.records, dtype=np.float64).reshape(-1, 8)

    def cost(s, tiles, data, bridge, vector, once=0.0):
        """us of a record, to choose how the work is cut: cycles of the tiles, bytes of HBM and of the bridge beside them, us of the vector tiles after them,
        cycles that come once. Without the factors of `faster`, so that a faster part never changes the choice."""
        p, step, cycle = s.p, s.step, 1e-3 / s.p.clock
        return max(tiles * cycle / p.tile_use, data * p.speed("hbm") / step.rd, bridge * p.speed("bridge") / step.bridge) + once * cycle + vector

    # ------------------------------------------------ records
    def record(s, unit, load, work, last, operands, data, bridge, store):
        s.records.append((unit, load, work, last, operands, data, bridge, store))

    def in_both(s, *names):
        """Small matrices stand in both dies and every die works on its own tokens. All others stand once: each half makes a quarter of the outputs
        for all tokens, so the operands are needed in both dies and half of the results cross the bridge."""
        there = [s.t[n] for n in names if n in s.t]
        return s.p.dies == 1 or all(x["i"] / x["g"] / 64 <= s.p.own or sum(map(mf.macs, there)) < SMALL for x in there)

    def far(s, *names):
        return 0 if s.in_both(*names) else 1

    def vector(s, steps, read, written, far=0.0, normed=0.0):
        """A program on the vector tiles. Per token: FP32 steps, bytes read and written (far: those for the other die), numbers through the norm unit."""
        p = s.p
        hbm_read = read                                                 # without the slices: they are added while they are still in the ports
        steps, read, s.add_steps, s.add_bytes = steps + s.add_steps, read + s.add_bytes, 0.0, 0.0
        if steps + read + written <= 0:
            return
        thirds = math.ceil(8 * s.sets / 3) / (8 * s.sets / 3)           # three clusters share the eight tokens that a tile gets of a set
        row = max(read * i * (8 - i) / 16 / p.row + far * i / 8 for i in range(1, 9))      # bytes past the busiest place of the row of vector tiles
        cycles = s.tok / p.dies * max(steps * thirds / p.lanes, normed * thirds / (4 * p.lanes), max(read, written) / (8 * 256), row / 256)
        t = cycles * 1e-3 / p.clock / p.speed("vector")
        s.record(VECTOR, 0.0, t, t, 0.0, s.tok * (hbm_read + written * s.w_as_r), s.tok / p.dies * far, s.tok * written)
        s.rounds[VECTOR] += 3

    def products(s, *names):
        """Matrix products that wait for the same record. Those with the same inputs share the load."""
        p, by = s.p, {}
        for x in (s.t[n] for n in names if n in s.t):
            by.setdefault((x["i"], x["g"], 1 if x["n"].startswith("mix_") else x["x"]), []).append(x)
        if not by:
            return
        load = work = last = operands = data = bridge = store = 0.0
        for (inputs, groups, times), xs in by.items():
            both = s.in_both(*(x["n"] for x in xs))
            copies = p.dies if both else 1
            weights = sum(mf.macs(x) // x["x"] * mf.BYTES["fp8" if x["w"] == "fp32" else x["w"]] for x in xs) * copies
            outs, best = sum(x["o"] for x in xs), None
            for cycles, first, final, reads, rounds, n in split(inputs, tuple(x["o"] for x in xs), groups, s.sets, p.shape, both):
                cross = 0.0 if both or HEAD in names else 2 * outs * n * s.tok * (p.dies - 1) / p.dies ** 2
                add = max((n - 1) * outs / p.lanes, 2 * n * outs / (p.row * 256)) * s.tok / p.dies * 1e-3 / p.clock
                key = s.cost(cycles, weights * reads, cross, add, first)
                if best is None or key < best[0]:
                    best = key, cycles * s.busy, first * s.cycle, final * s.busy, weights * reads, rounds, cross, n
            _, t, first, last, read, rounds, cross, n = best
            s.add_steps += (n - 1) * outs
            s.add_bytes += 2 * (n - 1) * outs
            if not work:
                load = first
            work += t * times
            operands += s.tok * inputs * (1 if both else p.dies) * times
            data += (read + 2 * outs * n * s.tok * s.w_as_r) * times
            bridge += cross * times
            store += 2 * outs * n * s.tok * times
            s.rounds[TILES] += rounds * times
        s.record(TILES, load, work, last, operands, data, bridge, store)

    # ------------------------------------------------ parts of a layer
    def start(s, results, sums, *following):
        """Results of the sublayer before (bytes per token), or the sums of the experts, go into the residual streams; norm; operands of `following`."""
        D, far, n, side, read, written = s.D, s.far(*following), s.streams, s.side, results + sums + s.res_read, s.res_written
        mix = next((x for x in ("mix_fn", "mix_a") if x in s.t), None)
        if not mix:
            return s.vector(side, read, written + (1 + far) * D, far * D, D)
        f = s.far(mix)                                                  # weights of the streams are computed first
        s.vector(side / 2, read, written + (1 + f) * n * D, f * n * D, n * D)
        s.products(mix)
        if mix == "mix_a":
            s.products("mix_b")
        out = 2 * s.t["mix_fn" if mix == "mix_fn" else "mix_b"]["o"]
        s.vector(side / 2, s.res_read + out, (1 + far) * D, far * D, D)

    def between(s, names, steps, read, normed):
        """Results of the products before become operands of `names`."""
        n = sum({s.t[x]["i"] for x in names if x in s.t})
        if n:
            f = s.far(*names)
            s.vector(steps, read, (1 + f) * n, f * n, normed)

    def output(s, first):
        """Output matrix; every die looks at the outputs that it made, one FP32 step each (sampling with a temperature needs more)."""
        streams, far = s.m.get("residual", {}).get("streams", 1), s.far(HEAD)
        s.vector(0.0, 2 * s.D * streams + (s.step.sums if first else 0.0), (1 + far) * s.D, far * s.D, s.D), s.products(HEAD)
        s.vector(s.t[HEAD]["o"], 2 * s.t[HEAD]["o"], 0.0)

    def build(s, experts, first):
        op, v, e, t, r = s.op, s.vec, s.e, s.t, s.m.get("residual", {})
        sublayers = (bool(op["attend"] or op["state"]) + bool(experts or "ffn" in t)) or 1
        s.side = (0.5 * v["mix"] + v["add"]) / sublayers                # FP32 steps of the residual streams per sublayer; two products per step in BF16
        s.streams = r.get("streams", 1)
        s.res_read, s.res_written = (2 * s.D * r["blocks"], 2 * s.D) if r.get("kind") == "blocks" else (2 * s.D * s.streams,) * 2
        latent = e["input"] if experts and "latent_down" in t else 0
        sums, results = s.step.sums if e and first else 0.0, 0          # bytes per token that come back from the stacks
        if e and first and e.get("expert_norm"):
            s.add_steps += 3 * e["choices"] * e["input"]                # square, factor and sum of every result
        if first and "latent_up" in t:
            f = s.far("latent_up")
            s.vector(3 * e["input"], sums, (1 + f) * e["input"], f * e["input"], e["input"])
            s.products("latent_up")
            sums, results = 0.0, 2 * s.D
        if op["attend"] or op["state"]:
            two = any(n.startswith("second_") for n in t)
            for pre in (["second_"] if two else []) + [""]:
                s.sublayer(pre, two, results, sums)
                sums, results = 0.0, 2 * s.D
                if pre and pre + "ffn" in t:
                    f = t[pre + "ffn"]["o"]
                    s.start(results, 0.0, pre + "ffn"), s.products(pre + "ffn")
                    s.between([pre + "ffn_d"], 2 * f, 2 * f, f / 2), s.products(pre + "ffn_d")
        if "ffn" in t:
            f, inner = t["ffn"]["o"], t["ffn_d"]["i"]
            s.start(results, sums, "ffn"), s.products("ffn")
            s.between(["ffn_d"], 4 * inner, 2 * f, inner), s.products("ffn_d")
            sums, results = 0.0, 2 * s.D
        if experts:
            s.start(results, sums, "router", "latent_down")
            s.leave = len(s.records)                                    # the activations leave from here on, beside the router scores
            if latent:
                s.products("latent_down", "router"), s.vector(0.0, 2 * latent, 0.0, 0.0, latent)
            else:
                s.products("router")
            n = e["experts"] + e.get("zero", 0)
            s.vector(4 * n, 2 * n, 0.0)
            digits = 1 if s.step.form(s.kind)["act"] == "fp4" else 2
            s.act = s.tok * math.ceil(e["input"] / 128) * digits * 1e-3 / s.p.clock / s.p.speed("experts")

    def sublayer(s, pre, two, results, sums):
        """Attention, or a linear attention with its state, from the residual streams to the results in the hidden size."""
        op, v, t, q, D = s.op, s.vec, s.t, s.q, s.D
        low = [pre + n for n in s.INPUT] + [pre + "index_q"] * (pre + "q_a" not in t)
        if pre + "index_k" in t and t[pre + "index_k"]["i"] == D:
            low.append(pre + "index_k")
        if "message_down" in t and not pre:
            s.start(results, sums, "message_down"), s.products("message_down"), s.products("message_up"), s.between(low, 0.0, 2 * D, D)
        else:
            s.start(results, sums, *low)
        s.products(*low)
        made = sum(t[n]["o"] for n in low if n in t)
        late = [pre + n for n in ("q_b", "f_b", "g_b") if pre + n in t]
        late += [pre + "index_q"] * (pre + "q_a" in t and pre + "index_q" in t) + [pre + "index_k"] * (pre + "index_k" in t and pre + "index_k" not in low)
        if late:
            ranks = sum(t[n]["o"] for n in ("q_a", "kv", "second_q_a", "second_kv") if n in t and "q_b" in t)
            s.between(late, 0.0, 2 * made, ranks / (2 if two else 1)), s.products(*late)
            made = sum(t[n]["o"] for n in late)
        # queries, new keys and values, index queries in the formats of the tiles
        att = op["attend"]
        out = sum(x["heads"] * x["key"] for x in att[:1]) + sum(3 * x["heads"] * x["key"] for x in op["state"]) + sum(x["heads"] * x["dim"] for x in op["scan"])
        f = s.far(pre + "to_latent") if pre + "to_latent" in t else 0
        inner = t["ffn_d"]["i"] if "ffn_d" in t else 0
        s.vector(4 * (v["act"] - inner) / (2 if two else 1), 2 * made + op["grow"], (1 + f) * out + op["grow"], f * out, made)
        s.products(pre + "to_latent")
        if not pre:
            for x in op["scan"]:
                s.search(x)
        following = [n for n in (pre + "from_latent", pre + "o_a", pre + "o") if n in t][:1]
        if att:                                                         # reads that share one softmax are one job, a second attention is a job of its own
            s.attention(att[:1] if pre else att[1:] if two and len(att) > 1 else att, s.far(*following), pre + "from_latent" not in t)
        for x in op["state"]:
            s.states(x, s.far(*following))
        if pre + "from_latent" in t:
            s.products(pre + "from_latent")
            if v["gate"]:
                n, f = t[pre + "from_latent"]["o"], s.far(pre + "o")
                s.vector(3 * v["gate"], 4 * n, (1 + f) * n, f * n, n)
        s.products(pre + "o_a" if pre + "o_a" in t else pre + "o"), s.products(pre + "o_b")

    def search(s, x):
        """Scores of the index queries with every key, 112 to 128 keys at a time, whichever way of using the rows is fastest."""
        p, q, tiles = s.p, s.q, s.p.tiles // 2
        keys = min(s.ctx / x["every"], x["limit"] * q if x["limit"] else 1e18)
        block, beats = {"fp4_16": 112, "fp4_32": 120}.get(x["fmt"], 128), math.ceil(x["dim"] / 64)
        load, best = 128 * x["dim"] / p.operand, None
        for turns in range(math.ceil(q / max(1, min(q, 512 // (x["heads"] * beats)))), q + 1):
            together = math.ceil(q / turns)                             # tokens in one tile
            per_block = max(together * x["heads"] * beats, load, together * block / 2 / max(1, x["unit"] // x["every"]))
            for parts in range(1, p.parts + 1):
                rounds = math.ceil(s.per_half * turns * parts / tiles)
                cycles = rounds * max(1, math.ceil(keys / parts / block)) * per_block
                if best is None or cycles < best[0] * .999:
                    best = cycles, rounds, parts
        cycles, rounds, parts = best
        s.record(TILES, load * s.cycle, cycles * s.busy, cycles / rounds * s.busy, 0.0, s.requests * keys * x["bytes"] + s.tok * x["heads"] * x["dim"], 0.0, 0.0)
        s.rounds[TILES] += rounds + (parts > 1)

    def attention(s, reads, far, gate_here):
        """Softmax attention of every token with its keys and values; parts of a list and gates are put together on the vector tiles."""
        p, q, x, ctx = s.p, s.q, reads[0], s.ctx
        n = sum(mf.entries(y["cand"], ctx) for y in reads)
        chosen = any(not y["shared"] for y in reads)
        data = 0.0
        for y in reads:
            k = mf.entries(y["cand"], ctx)
            data += (k * y["bytes"] if y["shared"] else fetched(k, y["cand"].get("unit", 1), y["bytes"]) * q) * s.requests
        beats, out, gated = (x["key"] + x["value"]) / 64, x["heads"] * x["value"], bool(s.vec["gate"]) and gate_here
        best = None
        for rounds, parts in jobs(x["heads"], x["kv"], q, s.per_half, chosen, p.shape):
            one = max(math.ceil(n / parts) * beats, 128 * x["value"] / 8) + 200             # cycles of a round: keys and values, or eight divisions a cycle
            join = 0.0 if parts == 1 else max(parts * out / p.lanes, 2 * parts * out / (p.row * 256)) * s.tok / p.dies * 1e-3 / p.clock + p.latency / p.clock
            key = s.cost(rounds * one, data, 0.0, join)
            if best is None or key < best[0] * .999:
                best = key, rounds * one * s.busy, one * s.busy, parts, rounds
        _, t, last, parts, rounds = best
        joined = parts > 1 or gated
        made = out * (2 * parts if joined else 1 + far)                 # sums in BF16, or the finished result, in both dies if both need it
        s.record(TILES, 2 * x["key"] * 64 / p.operand * s.cycle, t, last, s.tok * x["heads"] * x["key"], data + s.tok * made * s.w_as_r,
                 0.0 if joined else s.tok / p.dies * far * out, s.tok * made)
        s.rounds[TILES] += rounds
        if joined:
            s.vector((parts * out if parts > 1 else 0) + 3 * s.vec["gate"] * gated, out * 2 * parts + 2 * out * gated, (1 + far) * out, far * out, out)

    def states(s, x, far):
        """Linear attention: every head has a matrix per request that is read, used and written in every step; for the accepted tokens it is updated."""
        p, out, size = s.p, x["heads"] * x["value"], x["heads"] * x["key"] * x["value"]
        products = s.step.n * (4 * s.q + 3 * s.step.accept) * size / s.waves
        t = products / (p.halves * (p.tiles // 2) * 8192) * s.cycle / 0.8                   # four of five cycles (estimated for a circuit that is still open)
        moved = s.requests * size * x["bytes"]
        s.record(TILES, 0.3, t, t / 4, s.tok * 3 * x["heads"] * x["key"], moved * (1 + s.w_as_r) + s.tok * 2 * out * s.w_as_r, 0.0, moved + 2 * out * s.tok)
        s.rounds[TILES] += 4
        s.vector(3 * s.vec["gate"], 4 * out, (1 + far) * out, far * out, out)

    def beside(s):
        """Time and HBM bytes of the shared experts, which run beside the routed ones."""
        t = data = 0.0
        for x in (x for x in s.op["matrix"] if x["beside"]):
            cycles, load, _, reads, _, _ = split(x["i"], (x["o"],), x["g"], s.sets, s.p.shape._replace(slices=1), False)[0]
            t += (cycles * s.busy + load * s.cycle) * x["x"]
            data += mf.macs(x) * mf.BYTES[x["w"]] * reads
        return t, data
