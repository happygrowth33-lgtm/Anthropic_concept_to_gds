"""The records of a layer for the simulator: how the matrices, lists and programs of a model are cut into streams of blocks.

Data: shapes from model/step/models/*.toml (read with model/step/modelfile.py), sizes of the package from model/step/package.py, rules of the cut from docs/design/soc.md
(sections 6, 7, 9 to 13). No times and no formulas of model/step are used: a stream says what it reads, how many cycles of the tile a group of blocks feeds and what
it writes; the simulator finds out how long that takes.
"""
import math
from dataclasses import dataclass, field

from model.step import modelfile as mf

HALVES, TILES, CLUSTERS, PORTS = 4, 32, 12, 16                                    # of the package; per half die: attention tiles, clusters of the vector tiles, ports of HBM
MATRIX, LISTS, VECTOR, LEAVE, TIME, PAGES = range(6)
BLOCK, PIECE = 0, 1
WHOLE = EVERY = False      # sceptic: chosen entries come as whole blocks of 4 KiB (hbm_ctrl of today); every score of units below 8 keys is read (soc.md 9)
KEYS = {"fp4_16": 112, "fp4_32": 120}                                             # keys of the index in 8 KiB


def ceil(a, b=1):
    return math.ceil(a / b - 1e-9)


def filled(outs):
    """Outputs a tile computes for `outs` wanted ones: 32, 64 or whole 128 (docs/design/soc.md, 7)."""
    return 32 if outs <= 32 else 64 if outs <= 64 else 128 * ceil(outs, 128)


@dataclass

class Plan:
    """How a chain is run: waves of tokens, records a wave stays behind the one before, parts of the lists."""
    waves: int = 1
    lag: int = 0
    parts: int = 0                                                                # 0: as many as fill the tiles
    scan_parts: int = 0


@dataclass
class Rec:
    unit: int
    tag: str
    streams: int = 1
    over: int = 64
    dep: int = -1
    a: tuple = (0, 0, 0, 0, 0, 1)                                                 # groups, cycles and requests of a group, kind, random places, groups ahead
    b: tuple = (0, 0, 0, 0, 0, 1)
    pre: float = 0
    pre_cyc: float = 0
    fixed: float = 0
    bursts: float = 0
    words: float = 0
    rows: float = 0
    far: float = 0
    die: int = 0
    wait: float = 0


@dataclass
class Chain:
    """Records between two layers of experts. n: requests of the package; least: cycles of an output at least; latency: ns between two records."""
    m: dict
    ops: dict
    n: int
    ctx: int
    sums: float                                                                   # bytes of sums per token that come back from the experts
    latency: float = 470                                                          # ns: 0.8 us from the last product of a record to the first one of the next (docs/design/soc.md, 20, assumed); 330 of them
                                                                                  # are simulated in an idle machine: network, port and HBM on the way of the results and of the next blocks
    least: float = 1.0
    plan: Plan = field(default_factory=Plan)
    paging: str = ""                                                              # units of keys and values that are not in HBM: "", "wait" the layer waits for them, "ahead" chosen two layers before
    pages: float = 12                                                             # of them per channel and layer (docs/design/soc.md, 6.5: 205.9 MB per step)
    choose: float = 60000                                                         # cycles per layer of the program that looks up which units are there, on the busiest cluster (same place, counted by hand)
    recs: list = field(default_factory=list)
    q: int = 1

    # ------------------------------------------------------------- amounts of one wave
    def __post_init__(s):
        s.D = s.m["model"]["hidden"]
        r = s.m.get("residual") or {}
        s.streams = r.get("streams", 1)
        s.last = -1

    @property
    def requests(s):
        return s.n / s.plan.waves / HALVES                                        # of a half in a wave

    @property
    def tokens(s):
        return s.requests * s.q

    def add(s, r, dep=None):
        r.dep = s.last if dep is None else dep
        r.wait = r.wait or s.latency
        s.recs.append(r)
        return len(s.recs) - 1

    def both(s, xs):
        """Matrices with at most 8 beats, or with less than 12e6 products per token together, stand in both dies."""
        return all(x["i"] / x["g"] / 64 <= 8 for x in xs) or sum(mf.macs(x) for x in xs) < 12e6

    def far(s, *names):
        xs = [s.t[n] for n in names if n in s.t]
        return 0 if not xs or s.both(xs) else 1

    # ------------------------------------------------------------- records
    def vector(s, tag, steps, read, own, far=0.0, normed=0.0):
        """Program of the vector tiles, amounts per token: FP32 steps, bytes read, bytes written here and to the other die, numbers through the norm unit."""
        steps, read, s.more_steps, s.more_read = steps + s.more_steps, read + s.more_read, 0, 0
        if steps + read + own + far <= 0:
            return
        T = s.tokens
        each = max(steps / 16, normed / 64, max(read, own + far) / (256 / 3), read * CLUSTERS / 512)                      # cycles of a token on its cluster; the row of a die: 1,024 bytes per cycle
        n = max(1, ceil(T * read, 4096))                                          # 64 KiB of the memory of every cluster hold blocks that are on their way
        bursts = min(ceil(T), 64)
        words = T * (own + far) / 256 / bursts
        s.last = s.add(Rec(VECTOR, tag, a=(n, ceil(T, CLUSTERS) * each / n, T * read / 4096 / n, BLOCK, 0, 192), bursts=bursts if words else 0, words=words, rows=words / 16,
                           far=far / (own + far) if own + far else 0, die=1))

    def products(s, tag, *names, head=False):
        """Matrix products that wait for the same record. Those with the same inputs are one matrix; several go one after the other over the tiles."""
        by, dep = {}, s.last
        for x in (s.t[n] for n in names if n in s.t):
            by.setdefault((x["i"], x["g"]), []).append(x)
        for (inputs, groups), xs in by.items():
            own = s.both(xs)
            s.last = s.matrix(tag, inputs, groups, xs, own, dep, head)

    def matrix(s, tag, inputs, groups, xs, own, dep, head=False):
        shared, T = 2 if own else HALVES, HALVES * s.tokens                       # halves that divide the outputs among them
        sets, best = ceil(T / (2 if own else 1), 128), None
        weights = sum(mf.macs(x) // x["x"] * mf.BYTES["fp8" if x["w"] == "fp32" else x["w"]] for x in xs)
        for n in (ceil(inputs / groups, 8192) * k for k in (1, 2, 4, 8)):
            width = inputs // groups // n if groups > 1 else 64 * ceil(inputs / n, 64)
            if n > 8 or n > 1 and k_small(width, inputs, groups, n):
                break
            for size in (1, 2, 4, 8, 16, 32):
                count, shares = TILES // size, shared * size
                again = max(1, ceil(groups, shares))
                outs = [x["o"] / (groups if groups >= shares else shares) for x in xs]
                made, rounds = again * sum(map(filled, map(ceil, outs))), ceil(sets * n, count)
                cycles, load = made * max(s.least, ceil(width, 64)), 2 * width * again
                fetch = weights / shared * max(1, rounds / n) / rounds / (PORTS * 160)                      # cycles in which HBM brings the weights of a round, at 160 of its 200 GB/s
                cost = rounds * max(cycles, load, fetch) + load + (n - 1) * sum(x["o"] for x in xs) * T / 2 / 384
                if best is None or cost < best[0]:
                    best = cost, n, width, size, count, shares, again, outs, made, rounds, cycles, load
        _, n, width, size, count, shares, again, outs, made, rounds, cycles, load = best
        per_tile = weights / shared / n / size / 4096                             # blocks of a tile in a round
        blocks = weights / shared / 4096 * max(1, rounds / n) / rounds            # blocks of a half in a round: rectangles with the same slice take the same ones
        g = max(1, ceil(per_tile))
        inside = 1 if groups == 1 else max(1, min(groups / shared, size * again)) / groups          # part of the inputs that a half needs
        busy = min(count, sets * n / rounds)                                      # rectangles at work
        here = T / (2 if own else 1)                                              # tokens for which a half makes its share of the outputs
        words = here * n * size * again * sum(ceil(o, 128) for o in outs) / rounds
        bursts = max(1, round(made / 128))
        s.more_steps, s.more_read = s.more_steps + (n - 1) * sum(x["o"] for x in xs), s.more_read + 2 * (n - 1) * sum(x["o"] for x in xs)
        return s.add(Rec(MATRIX, tag, streams=rounds, a=(g, cycles / g, blocks / g, BLOCK, 0, 32), pre=busy * 128 * width * groups * inside / 4096, pre_cyc=load, bursts=bursts,
                         words=words / bursts, rows=words / bursts, far=0 if own or head else .5, die=1), dep)

    def counted(s, tag, macs, weights):
        """Products of which only the number is known, and the bytes of weights that they need: spread over all tiles, 85 % of the rows and columns filled (estimated)."""
        blocks, cycles = weights / HALVES / 4096, macs * HALVES * s.tokens / (HALVES * TILES * 8192) / .85
        g = ceil(blocks, TILES)
        s.last = s.add(Rec(MATRIX, tag, a=(g, cycles / g, blocks / g, BLOCK, 0, 32), pre=s.tokens * s.D / 4096, pre_cyc=2 * s.D, bursts=8, words=s.tokens * s.D / 1024, rows=s.tokens * s.D / 1024, far=.5, die=1))

    def start(s, results, sums, *following):
        """The results before go into the residual streams; norm; operands of the next matrices."""
        D, far, n, side, res = s.D, s.far(*following), s.streams, s.side, 2 * s.D * s.streams
        mix = "mix_fn" if "mix_fn" in s.t else None
        if not mix:
            return s.vector("residual, norm", side, results + sums + res, res + D, far * D, D)
        s.vector("residual, norm", side / 2, results + sums + res, res + n * D, s.far(mix) * n * D, n * D)
        s.products("mix weights", mix)
        s.vector("mix, norm", side / 2, res + 2 * s.t[mix]["o"], D, far * D, D)

    def head(s, sums=0.0):
        """Output matrix: every die looks at the outputs it made."""
        far = s.far("head")
        s.vector("norm", 0, 2 * s.D * s.streams + sums, s.D, far * s.D, s.D)
        s.products("output matrix", "head", head=True)
        o = s.t["head"]["o"]
        s.vector("sampling", o, 2 * o, 0)

    def set(s, kind, q):
        s.op, s.q = s.ops[kind], q
        s.t = {x["n"]: x for x in s.op["matrix"] if not x["beside"]}
        s.more_steps = s.more_read = 0

    def layer(s, kind, q, first):
        s.set(kind, q)
        op, t, D = s.op, s.t, s.D
        v, e = op["vec"], s.m.get("moe")
        s.side = (.5 * v["mix"] + v["add"]) / (1 + bool(op["experts"] or "ffn" in t))
        results, sums = (2 * D if first and e and e.get("shared") else 0), s.sums if first else 0
        low = [n for n in ("q", "q_a", "kv", "compress", "index_w", "index_k" if t.get("index_k", {}).get("i") == D else "", "index_q" if "q_a" not in t else "") if n in t]
        s.start(results, sums, *low)
        s.products("queries, keys, values", *low)
        made = sum(t[n]["o"] for n in low)
        late = [n for n in ("q_b", "index_q", "index_k") if n in t and n not in low]
        if late:                                                                  # q_a and kv were ranks: their results are operands of the next matrices
            n, f = sum({t[x]["i"] for x in late}), s.far(*late)
            s.vector("ranks, norm", 0, 2 * made, n, f * n, t["q_a"]["o"] + t["kv"]["o"])
            s.products("queries", *late)
            made = sum(t[n]["o"] for n in late)
        a = op["attend"]
        out = a[0]["heads"] * a[0]["key"] + sum(x["heads"] * x["dim"] for x in op["scan"])
        inner = t["ffn_d"]["i"] if "ffn_d" in t else 0
        s.vector("queries, new keys", 4 * (v["act"] - inner), 2 * made + op["grow"], out + op["grow"], 0, made)
        for x in op["scan"] if s.paging != "ahead" else []:
            s.search(x)
        if op["scan"] and s.paging == "wait":
            s.fetch()
        o = "o_a" if "o_a" in t else "o"
        s.attention(a, s.far(o))
        s.products("join heads", o)
        if "o_b" in t:                                                            # takes the results of the first one as they are, if no slices have to be added
            if s.more_steps:
                s.vector("add slices", 0, 0, t["o_b"]["i"], s.far("o_b") * t["o_b"]["i"], 0)
            s.products("join heads 2", "o_b")
        results = 2 * D
        if "ffn" in t:
            f = t["ffn"]["o"]
            s.start(results, 0, "ffn"), s.products("dense, up", "ffn")
            i, f2 = t["ffn_d"]["i"], s.far("ffn_d")
            s.vector("dense, function", 4 * i, 2 * f, i, f2 * i, i), s.products("dense, down", "ffn_d")
        if op["experts"]:
            s.start(results, 0, "router")
            before, T = s.last, s.tokens
            n, digits = e["experts"], 1 if s.act(kind) == "fp4" else 2
            packets = T * HALVES * ceil(e["input"], 128) * digits                 # 64 bytes each, one per cycle to all stacks
            blocks = T * e["input"] / 4096
            s.products("router", "router")
            s.vector("choices", 4 * n, 2 * n, 32, 0, 0)
            s.add(Rec(LEAVE, "activations", a=(ceil(blocks), packets / ceil(blocks), blocks / ceil(blocks), BLOCK, 0, 32)), before)
        return 2 * D

    def act(s, kind):
        return {**s.m["moe"], **s.m["layer"][kind].get("moe", {})}["act"]

    def search(s, x):
        """Every key of a request against the index queries of its tokens, all of them in one tile, 112 or 120 keys at a time."""
        q = s.q
        keys, block, beats = min(s.ctx / x["every"], x["limit"] * q if x["limit"] else 1e18), KEYS[x["fmt"]], ceil(x["dim"], 64)
        parts = s.plan.scan_parts or max(1, min(16, round(TILES / s.requests)))
        cycles = max(q * x["heads"] * beats, 256, q * block / 2 / (1 if EVERY and x["unit"] // x["every"] < 8 else max(1, x["unit"] // x["every"])))
        assert q * x["heads"] * beats <= 512, "the index queries of a request do not fit into one tile"
        s.last = s.add(Rec(LISTS, "index", streams=ceil(s.requests * parts), over=2, a=(ceil(keys / parts, block), cycles, block * x["bytes"] / 4096, BLOCK, 0, 16), pre=q * x["heads"] * x["dim"] / 4096,
                           pre_cyc=2 * x["dim"], fixed=200, bursts=1, words=1, rows=1))

    def fetch(s):
        """Which of the chosen units are in HBM, and the pages of the others from flash."""
        s.last = s.add(Rec(VECTOR, "units in HBM?", a=(1, s.choose / s.plan.waves, 0, BLOCK, 0, 1)))
        s.last = s.add(Rec(PAGES, "units from flash", a=(s.pages * PORTS / s.plan.waves, 0, 0, BLOCK, 0, 1)))

    def attention(s, reads, far):
        """Every token with its own list of keys and values: on a whole tile, or on 64 of its rows."""
        x, T = reads[0], s.tokens
        chains = 128 // x["heads"]
        slots, beats, out = TILES * chains, (x["key"] + x["value"]) / 64, x["heads"] * x["value"]
        parts = s.plan.parts or min((1, 2, 4, 8), key=lambda p: (ceil(ceil(T) * p, slots) / p, p))
        seg = []
        for y in reads:
            n, unit = mf.entries(y["cand"], s.ctx) / parts, y["cand"].get("unit", 1)
            if y["shared"] or unit * y["bytes"] >= 4096:                          # entries that lie together: whole blocks
                g = max(1, ceil(n * y["bytes"], 4096))
                seg.append((g, n * beats / g, n * y["bytes"] / 4096 / g, BLOCK, int(not y["shared"]), 32))
            else:
                g = ceil(n / unit)
                seg.append((g, unit * beats, max(1, unit * y["bytes"] / 512) if unit > 1 else 1, PIECE, 1, 64 // chains) if not WHOLE else (g, unit * beats, 1, BLOCK, 1, 32 // chains))          # a tile has 64 requests under way at most
        seg += [(0, 0, 0, 0, 0, 1)] * (2 - len(seg))
        joined = parts > 1
        made = out * (2 if joined else 1 + far) / 256
        s.last = s.add(Rec(LISTS, "attention", streams=ceil(T) * parts, over=2 // chains, a=seg[0], b=seg[1], pre=x["heads"] * x["key"] / 4096, pre_cyc=2 * x["key"] / chains * chains, fixed=200, bursts=1, words=made,
                           rows=made / 16, far=0 if joined else far / (1 + far), die=1))
        if joined:
            s.vector("join parts", parts * out, 2 * parts * out, out, far * out, out)

    def beside(s, kind, q):
        """Beside the routed experts: the shared ones, and the units of keys and values for a later layer."""
        s.set(kind, q)
        t = {x["n"]: x for x in s.op["matrix"] if x["beside"]}
        s.t = t
        if s.paging == "ahead":
            for x in s.op["scan"]:
                s.search(x)
            s.fetch()
            s.last = -1
        if not t:
            return
        s.products("shared expert, up", "shared")
        i = t["shared_d"]["i"]
        s.vector("shared expert, function", 4 * i, 2 * t["shared"]["o"], i, s.far("shared_d") * i, i)
        s.products("shared expert, down", "shared_d")

    def wait(s, tag, ns):
        s.last = s.add(Rec(TIME, tag, wait=ns))

    # ------------------------------------------------------------- text for the simulator
    def lines(s, number, tags):
        out = []
        for r in s.recs:
            v = [number, r.unit, r.streams, r.over, r.dep, *r.a, *r.b, r.pre, r.pre_cyc, r.fixed, r.bursts, r.words, r.rows, r.far, r.die, tags.setdefault(r.tag, len(tags)), r.wait]
            out.append("rec " + " ".join(f"{x:.9g}" for x in v))
        return out


def k_small(width, inputs, groups, n):
    """Slices of less than 256 inputs, or slices of grouped matrices beyond the least number, are not made."""
    return width < 256 or groups > 1 and n > ceil(inputs / groups, 8192)
