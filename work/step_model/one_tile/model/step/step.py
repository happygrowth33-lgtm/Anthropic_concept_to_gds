"""A whole decode step: the chains between the layers of experts, the experts themselves, the end of the step, other work of the flash, memory.

Units: bytes and microseconds. 1 GB/s = 1e3 B/us.
"""
import math
from collections import namedtuple
from dataclasses import replace
from functools import lru_cache

import numpy as np

from . import flash
from . import modelfile as mf
from .chain import HEAD, TILES, VECTOR, Chain, play, up
from .package import PAGE, PORTS, Package

LARGEST = {1: 0.0, 2: 0.564, 3: 0.846, 4: 1.029, 5: 1.163, 6: 1.267, 7: 1.352, 8: 1.424}               # mean of the largest of n normal values, in sigma
Layer = namedtuple("Layer", "kinds gap ring read us")                   # layers up to these experts, us before them, bytes in the ring by then, us of the flash, us in all
TOKENS, STORE, REQUESTS = 2048, 131072, 64          # tokens in a step; words of 128 activations of 4 bits in the store of a stack; requests of half a die
# settings that change no record between two layers of experts: steps that differ only in them share their chains
ASIDE = dict(pins=0, ring=0.0, slots=0, planes=0, tr=0.0, link=0.0, cool=0.0, high=0, block=0, reads=0.0, program=0.0, erase=0.0, units=0, erases=0, cycles=0.0, plan="", aside=0,
             fp4=0, store=0.0, control=0.0, waves=0, shares=(), overlap=False)
CHAINS = {}


# ------------------------------------------------------------------ tokens per expert
def chances(experts, choices, skew):
    """Chance of each expert to be chosen by a token, the most popular first: `choices` winners of a race with weights 1 / rank^skew."""
    if not skew:
        return [choices / experts] * experts
    weight, low, high = [(i + 1) ** -skew for i in range(experts)], 0.0, 1e9
    for _ in range(100):
        x = (low + high) / 2
        low, high = (x, high) if sum(1 - math.exp(-x * w) for w in weight) < choices else (low, x)
    return [1 - math.exp(-low * w) for w in weight]


@lru_cache(None)
def passes(tokens, chance, rows):
    """An expert that each of `tokens` tokens chooses with this chance: chance of more tokens than a tile has rows; mean and variance of the passes after the first."""
    if chance >= 1 - 1e-12:
        n = math.ceil(tokens / rows) - 1
        return float(n > 0), n, 0.0
    mean, a, b = tokens * chance, math.log(chance), math.log1p(-chance)
    width = 12 * math.sqrt(mean) + 12
    more = first = second = 0.0
    for k in range(max(rows + 1, int(mean - width)), min(tokens, int(mean + width)) + 1):
        w = math.exp(math.lgamma(tokens + 1) - math.lgamma(k + 1) - math.lgamma(tokens - k + 1) + k * a + (tokens - k) * b)
        n = math.ceil(k / rows) - 1
        more, first, second = more + w, first + n * w, second + n * n * w
    return more, first, second - first * first


@lru_cache(None)
def crowd(tokens, choices, experts, stacks, rows, skew):
    """The busiest of the stacks, which ends the layer: share of its experts with more than one pass, further passes per expert, pairs of a token and an expert."""
    piles = [[] for _ in range(stacks)]                                 # neighbours in popularity go to different stacks
    for i, c in enumerate(chances(experts, choices, skew)):
        piles[i % stacks if i // stacks % 2 == 0 else stacks - 1 - i % stacks].append(round(c, 9))
    out = [0.0, 0.0, 0.0]
    for pile in piles:
        each = [passes(tokens, c, rows) for c in pile]
        more, again, pairs = sum(x[0] for x in each), sum(x[1] for x in each), tokens * sum(pile)
        spread = [sum(x[0] * (1 - x[0]) for x in each), sum(x[2] for x in each), tokens * sum(c * (1 - c) for c in pile)]
        found = [(a + LARGEST[min(stacks, 8)] * math.sqrt(max(v, 0.0))) for a, v in zip((more, again, pairs), spread)]
        out = [max(a, b) for a, b in zip(out, (found[0] / len(pile), found[1] / len(pile), found[2]))]
    return tuple(out)


# ----------------------------------------------------------------------- the experts
class Experts:
    """The experts of a layer. The flash stream fills the ring during the gap; then tile A computes what arrives and tile B what is in HBM, or one tile does both."""

    def __init__(s, step, kind, q):
        p, e, o = step.p, step.e, step.form(kind)
        s.step, tok = step, step.n * q
        per_group = e["experts"] / p.groups
        s.all = e["experts"] * mf.expert_bytes(step.m, o.get("weight_run", o["weight"]))
        s.fresh = s.all * (1 - min(p.pins, per_group) / per_group)      # comes from flash, the rest stays in HBM
        s.read = s.fresh / step.stream                                  # us that the flash needs
        s.places = p.slots / (2 * max(per_group - p.pins, 1)) * s.fresh # bytes from the oldest part in the ring to the newest one asked for, two parts per expert
        s.most = min(p.ring * s.fresh, s.places)
        rows, digits = (32, 1) if o["act"] == "fp4" else (16, 2)        # tokens that a tile holds, digits of an activation
        ns, there = 1e-3 / p.clock / p.speed("experts"), e["experts"] + e.get("zero", 0)
        s.ways = []
        for joined in range(1, p.fp4 + 1):                              # every tile of a channel for itself, or two together as one with twice the rows
            more, again, pairs = crowd(tok, e["choices"], there, p.groups, rows * joined, step.skew)
            s.ways.append((more, again, 256 * p.fp4 / joined / ns * step.channels))
        # sums of the down matrices lie in HBM: every pair of a token and an expert opens a row for reading and one per four groups of outputs for writing, 9 ns each
        groups = math.ceil(up(e["input"], 128) / 512)
        s.sums = pairs * 9 * (1 + (math.ceil(groups / 4) if groups >= 4 else 1)) * 1e-3 / p.speed("hbm")
        s.network = pairs * digits * (e["input"] + e["width"]) / 16 / 8 * ns                    # activations on their way to the tiles of a stack
        s.results = tok * step.sums / p.groups / 32 * ns                # sums leave a group at 32 bytes per cycle
        s.b_rate = 224 / ns * step.channels                             # HBM to tile B: 224 bytes per cycle and channel
        s.slow = max(1 / s.b_rate, 1 / step.rd)                         # us per byte that tile B takes out of the ring
        s.beside, s.data = step.chain(kind, 1, q, False).beside()
        s.rings = s.sizes()

    def sizes(s):
        """Sizes of the ring that can be best: so large that the rest of the stream takes as long as the slowest of the other parts, or all that has a place."""
        t, stay, out = s.step, s.all - s.fresh, {s.most}
        for more, again, rate in s.ways:
            fixed = max((1 + again) * s.all / rate, s.network, s.beside + 2.5 * t.latency)
            b = stay + again * s.all
            x = min(s.fresh - t.stream * fixed, *((s.read - c) / (a + 1 / t.stream) for a, c in
                    ((1 / s.b_rate, b / s.b_rate), (1 / t.rd, (b + s.data) / t.rd + more * s.fresh / t.wr + s.sums))))
            out |= {min(s.most, max(0.0, x)), min(s.most, max(0.0, x), s.places / t.stream / s.slow)}
        if t.p.fp4 == 1:                                                # stream and ring end together
            out.add(min(s.most, max(0.0, s.fresh - s.places)))
        return sorted(out)

    def single(s, ring, more, rate):
        """us from the end of the gap to the last expert with one tile per channel. It takes from the stream and from HBM (the ring, then `more` bytes of other experts)
        so that both end together. If the places of the ring are used up before, the stream stops until the oldest part has left it, again and again."""
        stream, hbm, live = s.step.stream, 1 / s.slow, s.fresh - ring

        def rates(live, old):
            """Bytes per us from the stream and from HBM: each gets its part of the tile, and what the other one cannot use."""
            x = np.minimum(stream, rate - np.minimum(old / np.maximum(1e-9, live + old) * rate, hbm))
            return x, np.minimum(hbm, rate - x)

        x, y = rates(live, ring + more)
        a = np.minimum(np.minimum(live / x, ring / np.maximum(y, 1e-9)), np.maximum(0.0, s.places - ring) / np.maximum(1e-9, x - y))
        live, ring = live - x * a, ring - y * a
        x, y = rates(live, ring + more)
        both = x * min(rate, hbm) / (x - y + min(rate, hbm))            # the stream runs and stops
        b = np.minimum(live, ring) / both
        live, old = live - b * both, ring - b * both + more
        return a + b + np.maximum(np.maximum(live / stream, old / hbm), (live + old) / rate)

    def time(s, gap, ring, work=0.0):
        """us of the layer, and of HBM's time after the gap, for arrays of gaps and of bytes in the ring. work: us of the gap in which the flash programs."""
        t, stay, best = s.step, s.all - s.fresh, None
        ring = np.minimum(ring, np.maximum(0.0, gap - work) * t.stream)
        rest = (s.fresh - ring) / t.stream                              # the stream waits if the places of older parts become free too slowly
        rest = np.maximum(rest, np.minimum(ring * s.slow + rest - s.places / t.stream, (s.fresh - s.places) * s.slow))
        for more, again, rate in s.ways:
            b = ring + stay + again * s.all
            hbm = (b + s.data) / t.rd + more * s.fresh / t.wr + s.sums
            tiles = np.maximum(rest, b / s.b_rate) if t.p.fp4 > 1 else s.single(ring, stay + again * s.all, rate)
            left = np.maximum(tiles, np.maximum(hbm, max((1 + again) * s.all / rate, s.network)))
            best = (left, hbm) if best is None else (np.minimum(best[0], left), np.where(left < best[0], hbm, best[1]))
        return np.maximum(np.maximum(work + s.read, s.results), gap + np.maximum(best[0], s.beside + 2.5 * t.latency)), best[1]


# ----------------------------------------------------------------------- the step
class Step:
    """One decode step of `n` requests with `ctx` tokens each: model `m` on package `p`. skew: how unevenly the experts are chosen, 1 / rank^skew."""

    def __init__(s, m, ctx, n, p=Package(), skew=0.0):
        s.m, s.ctx, s.n, s.p, s.e, s.skew = m, ctx, n, p, m.get("moe"), skew
        s.q = 1 + m["draft"]["tokens"]                                  # tokens computed per request
        s.ops, s.order, s.memo = mf.expand(m), mf.runs(m), {}
        s.ops[HEAD] = dict(matrix=[dict(n=HEAD, i=m["model"]["hidden"], o=m["model"]["vocab"], g=1, x=1, w=m["formats"].get("head", "bf16"), beside=False)],
                           attend=[], scan=[], state=[], vec=dict(gate=0, act=0, add=0, mix=0), experts=False, grow=0.0, once=0.0)
        s.accept, s.published = mf.accepted(m)
        s.channels, ports = p.channels, PORTS * p.hbm
        port, gain = 256 * p.clock, p.hbm_use * p.speed("hbm")          # a port moves a word of 256 bytes per cycle
        s.rd, s.wr = (min(x, port) * 1e3 * ports * gain for x in p.port)
        s.stream = p.channel * 1e3 * s.channels * p.speed("flash")
        s.bridge, s.latency = p.bridge * 1e3 * p.speed("bridge"), p.latency / p.clock / p.speed("latency")
        s.sums = 0.0                                                    # bytes per token that come back from the experts: one sum per group that worked for it
        if s.e:
            c = s.e["choices"]
            s.sums = 2 * s.e["input"] * (c if s.e.get("expert_norm") else p.groups * (1 - (1 - 1 / p.groups) ** c))
        s.streams = [k for k in s.order if s.ops[k]["experts"]] if s.e else []
        same = id(m), ctx, n, replace(p, **ASIDE, faster=tuple(x for x in p.faster if x[0] in ("tiles", "vector", "experts")))
        if same not in CHAINS and len(CHAINS) > 40:
            CHAINS.clear()
        s.chains = CHAINS.setdefault(same, (m, {}))[1]                  # with the model, so that its id stays its own
        s.drafts = s.streams[-1:] * (s.q - 1) if m["draft"]["kind"] == "mtp" else []            # every drafted token streams one more layer of experts

    def wave(s, waves, q):
        """Requests per half in a wave, sets of 128 tokens in it, waves, tokens of the package in one."""
        half = math.ceil(s.n / s.p.halves)
        some = math.ceil(half / waves)
        waves = math.ceil(half / some)
        return some, math.ceil(some * q * s.p.halves / 128), waves, s.n * q / waves

    def tries(s, q):
        """Numbers of waves that make a difference."""
        return sorted({s.wave(w, q)[2] for w in (1, 2, 3, 4, 6, 8, 12, 16) if w <= s.p.waves})

    def form(s, kind):
        """Formats of the experts of a layer."""
        return {**s.e, **s.m["layer"][kind].get("moe", {})}

    def keep(s, make, *key):
        if (make, *key) not in s.memo:
            s.memo[make, *key] = make(s, *key)
        return s.memo[make, *key]

    def chain(s, *key):
        """The records of a layer: kind, waves, tokens per request, whether it follows a layer of experts."""
        if key not in s.chains:
            s.chains[key] = Chain(s, *key)
        return s.chains[key]

    def gaps(s, kinds, waves, q, caps, shares):
        """What lies between two layers of experts: array [share of HBM, size of the ring x order of the waves] of the time from the last result of the one to the
        last activation for the other, the bytes in the ring by then, the busy time of attention tiles, vector tiles, HBM and bridge, the size of the ring.
        kinds: the layers in between and the one whose experts come next."""
        parts = [s.chain(k, waves, q, i == 0) for i, k in enumerate(kinds)]
        table = parts[0].table if len(parts) == 1 else np.concatenate([c.table for c in parts])
        act, leave = 0.0, 0
        for i, c in enumerate(parts):
            if s.ops[c.kind]["experts"]:
                act, leave = c.act, sum(len(x.table) for x in parts[:i]) + c.leave
        if s.p.overlap:                                                 # everything at once: the longest of the sums, and 10 us per layer
            tiles, vector = (table[table[:, 0] == u, 2].sum() * waves for u in (TILES, VECTOR))
            data, bridge = table[:, 4:6].sum() * waves / s.rd, table[:, 6].sum() * waves / s.bridge
            gap, out = max(tiles, vector, bridge, data, act * waves) + 12.5 * s.latency * len(kinds), []
            for c in caps:                                              # or so slowly that HBM has time for the whole stream, or for a full ring
                for g in (gap, max(gap, min(data / max(1e-9, 1 - s.stream / s.wr), data + c / s.wr))):
                    r = min(c, g * s.stream, (g - data) * s.wr)
                    out.append((g, r, tiles, vector, data + r / s.wr, bridge, c))
            return np.array([out] * len(shares))
        par = s.latency, act, leave, s.rd, s.wr, s.stream, s.bridge, s.p.store * 1e3 * PORTS * s.p.hbm * s.p.clock * s.p.speed("ports")
        return play(table, waves, par, caps, shares)

    def alone(s, *kinds, q):
        """A chain without experts at its end, in the fastest order: time and busy times."""
        r = min((x for w in s.tries(q) for x in s.gaps(kinds, w, q, (0.0,), (1.0,))[0]), key=lambda x: x[0])
        return r[0], r[2:6]

    def layer(s, kinds, q, before=0.0, work=0.0):
        """Shortest time of a layer of experts with what comes before it, for every share of HBM: rows of us, gap, bytes in the ring, waves, busy times.
        before: us of the end of the last step, work: us of it in which the flash programs."""
        x, best = s.keep(Experts, kinds[-1], q), None
        for waves in s.tries(q):
            r = s.keep(Step.gaps, kinds, waves, q, tuple(x.rings), s.p.shares)
            gap, ring = r[:, :, 0] + before, np.minimum(r[:, :, 1] + before * s.stream, r[:, :, 6])
            us, hbm = x.time(gap, ring, work)
            i, k = us.argmin(axis=1), np.arange(len(us))
            new = np.column_stack([us[k, i], gap[k, i], ring[k, i], np.full(len(k), waves), r[k, i, 2:6]])
            new[:, 6] += hbm[k, i]
            best = new if best is None else np.where(new[:, :1] < best[:, :1], new, best)
        return best

    # ------------------------------------------------ end of a step
    def products(s, k):
        """Products of a layer per token on the attention tiles, without those of a search."""
        o = s.ops[k]
        return sum(mf.macs(t) for t in o["matrix"]) + sum(4 * t["heads"] * t["key"] * t["value"] for t in o["state"]) + \
            sum(t["heads"] * (t["key"] + t["value"]) * mf.entries(t["cand"], s.ctx) for t in o["attend"])

    def end(s):
        """us from the last experts of a step to the first layer of the next one, and busy times: output matrix for the tokens computed, draft model, output matrix
        for the drafted tokens. A draft model with layers like those of the model runs as a chain, another one is counted by its products."""
        p, dr = s.p, s.m["draft"]
        t, busy = s.alone(HEAD, q=s.q)
        if s.q > 1 and not s.drafts:
            count = dr.get("layers", 5)
            if "like" in dr:
                a, b = s.alone(*[dr["like"]] * count, q=dr["tokens"])
            else:
                mean = lambda f: sum(f(k) for k in s.order) / len(s.order)
                rate = p.halves * (p.tiles // 2) * 8192e3 * p.clock * p.speed("tiles") * p.tile_use * 0.85        # products per us if 85 % of the shapes are filled
                tiles, read = s.n * dr["tokens"] * dr.get("macs", count * mean(s.products)) / rate, s.draft_weights() / s.rd
                a, b = max(tiles, read) + 8 * s.latency * count, np.array([tiles, 0, read, 0])
            c, d = s.alone(HEAD, q=dr["tokens"])
            t, busy = t + a + c, busy + b + d
        return t + p.control / p.clock / p.speed("latency"), busy

    # ------------------------------------------------ the whole step
    def flash_work(s):
        """Pages that a channel programs and blocks that it erases per step."""
        read = sum(s.keep(Experts, k, q).fresh for q, ks in ((s.q, s.streams), (1, s.drafts)) for k in ks) / PAGE / s.channels
        new = s.n * s.accept * s.m.get("kv", {}).get("flash", 0) / PAGE / s.channels
        return flash.duties(s.p, read, new)

    def operations(s):
        """Operations of the expert tiles in a step; a product and its sum count as two."""
        e = s.e
        real = e["choices"] * e["experts"] / (e["experts"] + e.get("zero", 0)) if e else 0.0           # choices that have weights
        return 2 * s.n * real * mf.expert_weights(s.m) * (s.q * len(s.streams) + len(s.drafts)) if e else 0.0

    def layers(s):
        """The layers of experts in their order: what lies before each, and tokens per request."""
        pending = ()
        for k in s.order:
            pending += (k,)
            if s.ops[k]["experts"]:
                yield pending, s.q
                pending = ()
        for k in s.drafts:
            yield (HEAD, k), 1

    def pauses(s, rows, kinds, end, held, warm):
        """Where the flash writes for `held` us of a step: for nothing where it waits with a full ring or for its heat to go, in whole programs of 75 us; then where
        the least time is missing for another one; what is left stops the stream before the first layer. us by which the second kind makes the step longer, us that
        are left. warm: us per us of reading that a layer lasts at least."""
        whole = s.p.program
        idle = lambda x, r: np.maximum(0.0, r[:, 1] - r[:, 2] / s.stream) + np.maximum(0.0, s.keep(Experts, x[0][-1], x[1]).read * warm - r[:, 0])
        start = idle(rows[0], s.layer(*rows[0], end))
        longer, left, free = np.zeros(len(start)), np.zeros(len(start)), [(rows[1:].count(x), idle(x, r)) for x, r in kinds.items()]
        for i, first in enumerate(start):
            rest = held - sum(n * (t[i] // whole) * whole for n, t in free)
            for cost, n in sorted((whole - t[i] % whole, n) for n, t in free):
                need = max(0.0, rest - first)
                k = min(n, int(need // whole) + (need % whole > cost))
                rest, longer[i] = rest - k * whole, longer[i] + k * cost
            left[i] = max(0.0, rest)
        return longer, left[:, None]

    def best(s):
        """The whole step with the share of HBM for attention that is best for it. layers: every layer in its order, its gap without the end of the last step.
        With a heat limit no layer is shorter than its bytes take at that rate; the writes of the flash then find more pauses."""
        p, (end, busy), rows = s.p, s.end(), list(s.layers())
        held = flash.held(p, *s.flash_work()) / p.speed("flash") if p.plan == "pause" else 0.0
        busy, total, read, out = np.zeros((len(p.shares), 4)) + busy, 0.0, 0.0, []
        kinds, longer, spare = {x: s.layer(*x) for x in dict.fromkeys(rows[1:])}, 0.0, 0.0
        warm = s.stream / (p.cool * 1e6 * p.speed("heat") * p.flash) if p.cool else 0.0         # us at the lasting rate per us at full speed
        if rows and held:
            longer, held = s.pauses(rows, kinds, end, held, warm)
        for i, x in enumerate(rows):
            r, need = s.layer(*x, end, held if np.ndim(held) else 0.0) if i == 0 else kinds[x], s.keep(Experts, x[0][-1], x[1]).read
            us = np.maximum(r[:, 0], need * warm)
            total, spare, busy, read = total + us, spare + us - r[:, 0], busy + r[:, 4:], read + need
            out.append(Layer(x[0], r[:, 1] - (end if i == 0 else 0.0), r[:, 2], need, us))
        total = total + longer
        last = next((i for i, k in enumerate(reversed(s.order)) if s.ops[k]["experts"]), len(s.order))
        if last:                                                        # layers behind the last experts, or a model without experts
            t, b = s.alone(*s.order[-last:], q=s.q)
            total, busy = total + t + (0.0 if rows else end), busy + b
        i = int(np.argmin(total - 1e-6 * spare + np.zeros(len(p.shares))))              # of equal ones the share that would also be fastest without a heat limit
        at = lambda x: float(np.broadcast_to(x, len(p.shares))[i])
        return dict(us=at(total), read=read, busy=busy[i], share=p.shares[i], end=end, held=at(np.ravel(held)),
                    layers=[Layer(x.kinds, *map(at, x[1:])) for x in out])

    def held_up(s, gap):
        """us of a step if attention held up every layer for `gap` us and left all of HBM to the ring."""
        total, end = 0.0, s.end()[0]
        for i, x in enumerate(s.layers()):
            e, g = s.keep(Experts, x[0][-1], x[1]), gap + end * (i == 0)
            total += float(e.time(g, np.minimum(e.rings, g * s.stream))[0].min())
        return total

    # ------------------------------------------------ memory
    def weights(s, k):
        """Bytes of the fixed weights of a layer in HBM, small matrices once per die."""
        c = s.chain(k, 1, s.q, False)
        return sum(mf.macs(t) // t["x"] * mf.BYTES[t["w"]] * (s.p.dies if not t["beside"] and c.in_both(t["n"]) else 1) for t in s.ops[k]["matrix"])

    def draft_weights(s):
        dr, count = s.m["draft"], s.m["draft"].get("layers", 5)
        if s.q == 1:
            return 0.0
        return dr["weights"] if "weights" in dr else count * (s.weights(dr["like"]) if "like" in dr else sum(s.weights(k) for k in s.order) / len(s.order))

    def memory(s):
        """GB of HBM and of flash that are taken once, and per request."""
        m, stored, kv, table = s.m, mf.schedule(s.m["model"]["layers"]), s.m.get("kv", {}), s.m.get("table", {})
        size = m["model"]["hidden"] * m["model"]["vocab"]
        x = {k: s.keep(Experts, k, s.q) for k in set(s.streams)}
        moe = [k for k in stored if k in x] + s.drafts[:1]
        hbm = sum(map(s.weights, stored)) + s.draft_weights() + size * (2 * s.p.dies + mf.BYTES[m["formats"].get("head", "bf16")])      # embeddings in every die
        hbm += sum(x[k].all - x[k].fresh for k in moe) + max((y.most for y in x.values()), default=0.0)
        if kv:
            each = kv["fixed"] + kv["per_token"] * s.ctx
        else:                                                           # states twice, so that a step can be repeated
            each = sum(s.ops[k]["grow"] * s.ctx + s.ops[k]["once"] + 2 * sum(t["heads"] * t["key"] * t["value"] * t["bytes"] for t in s.ops[k]["state"]) for k in s.order)
        return hbm / 1e9, each / 1e9, (sum(x[k].fresh for k in moe) + table.get("rows", 0) * table.get("bytes", 0)) / 1e9, kv.get("flash", 0) * s.ctx / 1e9

    def most(s):
        """The largest number of requests, and what sets it."""
        p, (hbm, each, hbf, own) = s.p, s.memory()
        by = {"HBM": (p.hbm_gb - hbm) / each if each else 1e9, "flash": (p.flash_gb - hbf) / own if own else 1e9 * (hbf <= p.flash_gb),
              "tokens in a step": TOKENS / s.q, "requests of a die": REQUESTS * p.halves}
        if s.e:
            digits = max(1 if s.form(k)["act"] == "fp4" else 2 for k in s.streams)
            by["activations"] = STORE / math.ceil(s.e["input"] / 128) / digits / s.q
        k = min(by, key=by.get)
        return max(0, int(by[k])), k


def spread(m, ctx, n, p, skew=0.0):
    """The step if every layer leaves out as many planes as the writes of the flash need: the smallest group that is enough, and its size."""
    for aside in (*range(2, 17, 2), *range(20, p.planes // 2 + 1, 4)):
        s = Step(m, ctx, n, replace(p, aside=aside, plan="spread"), skew)
        r = s.best()
        if flash.busy(p, *s.flash_work()) <= 0.9 * aside * r["us"]:
            break
    return s, r, aside


def best_pins(m, ctx, requests, p, skew=0.0):
    """The package with the number of experts in HBM, and the ring beside them, that give the most tokens per second with so many requests. If these have no
    place, with fewer: a smaller ring then leaves room for more of them."""
    if not m.get("moe"):
        return p
    few, seen = (p.shares[0], p.shares[-1]), {}

    def ways(pins):
        """((whether all requests have a place, requests per us), size of the ring)."""
        if pins not in seen:
            a = Step(m, ctx, requests, replace(p, pins=pins, ring=0.0), skew)
            hbm, each, _, _ = a.memory()
            fresh = max(a.keep(Experts, k, a.q).fresh for k in set(a.streams))               # 0: every expert is in HBM and needs no ring
            free = (p.hbm_gb - hbm - requests * each) * 1e9 / fresh if fresh else 1.0
            out = []
            for ring in (0.5,) if free >= 0.5 else (0.5, 0.3, 0.15, 0.05, *([math.floor(free * 1e3) / 1e3] if free > 0 else [])):
                q = replace(p, pins=pins, ring=ring, shares=few)
                if n := min(requests, Step(m, ctx, requests, q, skew).most()[0]):
                    out.append(((n == requests, n / Step(m, ctx, n, q, skew).best()["us"]), ring))
            seen[pins] = max(out, default=((False, 0.0), p.ring))
        return seen[pins][0]

    low, high = 0, m["moe"]["experts"] // p.groups
    while low < high:                                                   # so many experts have a place beside one request and the smallest ring
        mid = (low + high + 1) // 2
        low, high = (mid, high) if Step(m, ctx, requests, replace(p, pins=mid, ring=0.05), skew).most()[0] else (low, mid - 1)
    at, wide = max((low * k // 4 for k in range(5)), key=ways), max(1, low // 4)
    while wide > 1:
        wide = (wide + 1) // 2
        at = max((at, max(0, at - wide), min(low, at + wide)), key=ways)
    return replace(p, pins=at, ring=seen[at][1])
