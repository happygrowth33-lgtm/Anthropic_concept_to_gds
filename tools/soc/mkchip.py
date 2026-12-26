#!/usr/bin/env python3
"""Step tables at product size: the files of studies/soc_arch/models on the chip of dies.toml, 128 requests on two dies. Records, sizes and addresses, no data.

  python tools/soc/mkchip.py minimax-m4 --context 114400 --waves 2 [--layers 6]        prints records per layer, memory, shapes
  make(model, context, waves, layers) -> Table, as from mktable.make (same image, same counters); .notes: what had to be done otherwise than the rules or the
  time model say

The operations of a layer come from studies/soc_models/modelfile.py (expand), the same list that the time model play.py uses, so both speak of the same work.
What stands here is their form as records: shapes, slices, rounds, places, order.
Programs of the vector tiles are named by what they read and write (rules.py, STREAMS): enough for places, order and time, not for their numbers. Drafts are
missing: the model files give only the sum of their products."""
import argparse
import math
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "studies/soc_models"))
import modelfile as mf                                                  # noqa: E402
import mktable as MK                                                    # noqa: E402
import rules as U                                                       # noqa: E402
from mktable import ALL, LAST, Maker, rect_of, rect_sizes                     # noqa: E402
from rules import BLOCK, ceil, line_units, up                           # noqa: E402

MODELS = HERE.parents[1] / "studies/soc_arch/models"
WRITE, BOTH, PART, LIST, RING = (U.STREAM_FLAG[k] for k in ("write", "both", "part", "list", "ring"))
SLOW = ("slow", 2 * 32 + 20, 4, "first set of the wave: idle if s < slow")      # proposed for tile_mat (free bits of w2), used with low_end = True only
OWN_BEATS, OWN_SIZE = 8, 12e6                                           # weights once per die: matrices up to 8 beats or below 12 million products (play.py)
# the care of the flash (sw/ctl/care.c): 256-byte words that it needs in every port; its part of the reads beside the stream, 1 = 1 GB/s per channel
CARE = dict(words=2 * 8 * 128 * 16 + 64, share=1)
# for the choice of shapes: time of a record at the controller, HBM and bridge in MB per us, steps of the vector tiles per us and die, words into them in MB per
# us
US = dict(record=0.3, hbm=12.8e6 * .97 / 1e6, link=0.236, lanes=384e3, row6=1.536)


def bf16(x): return struct.unpack("<I", struct.pack("<f", x))[0] >> 16


def rnd(o): return 32 if o <= 32 else 64 if o <= 64 else up(o, 128)     # numbers in BF16 of a share


if "slow" not in U.REC["tile_mat"]:                                      # started as a program this file is loaded twice, the second time by table_time.py
    U.R.REC["tile_mat"].append(SLOW)
    U.REC["tile_mat"]["slow"] = SLOW[1:3]
    U.R.check("tile_mat", U.R.REC["tile_mat"], 512)                     # nothing overlaps


class Chip(Maker):
    def __init__(s, model, context=114400, waves=1, layers=None, requests=128, reuse=True, gaps=True, low_end=False, care=True, lead=None, **k):
        """gaps: results of the attention are filled up to 64, 128 or 256 bytes per head, as section 7 says; low_end: assume a field that names the first set of
        a wave (not in the rules);
        care: the pause of the flash at the end of a step belongs to its care, see make(); lead: number of the stage for which the first record of the experts
        waits"""
        m = mf.load(MODELS / f"{model}.toml") if isinstance(model, str) else model
        m["run"], m["exp"] = dict(requests=requests // 4, resident=0), {}
        s.context, s.ops, s.gaps, s.low_end, s.notes = context, mf.expand(m), gaps, low_end, []
        z = U.die("chip")
        q, R = 1 + m["draft"]["tokens"], requests // 4
        super().__init__(m, z, 1, layers, reuse, **k)
        # waves: whole sets, whole requests. Section 14 asks for sets x 32 = a multiple of q; it is enough that no living request lies across the border, so
        # numbers of requests are left out there
        per, need = z.slot_set, ceil(R, waves)
        s.waves, s.first, at, left = [], [], 0, R
        while left:
            n, rho = min(need, left), ceil(at * per, q)
            sets = ceil((rho + n) * q, per) - at
            s.waves.append((at, at + sets - 1)); s.first.append((rho, n))
            at, left = at + sets, left - n
        assert at <= z.sets and s.first[-1][0] + s.first[-1][1] <= z.requests, "more sets or requests than the die has"
        if at * per > up(R * q, per): s.notes.append(f"{len(s.waves)} waves need request numbers with gaps ({s.first}) and {at} sets in place of {ceil(R * q, per)}")
        s.streams, s.life = m.get("residual", {}).get("streams", 1), None
        s.care, s.lead = m.get("care") if care else None, lead

    # -- a wave and its lines. With own = 1 a tile works on pairs of sets, so regions hold whole pairs
    def region(s, name, layer, line, fmt, pieces=1, outs=0, wave=None):
        keep = s.waves
        s.waves = [(a & ~1, b | 1) for a, b in s.waves]
        r = super().region(name, layer, line, fmt, pieces, outs, wave)
        if s.life is not None: r["stage"] = s.life                      # a branch that runs beside later stages may take no place that they still use
        s.waves = keep
        return r

    # -- memory of the lists: one request behind the other, all layers of a request behind each other. koff counts in 4 bytes per token = blocks per 1,024
    # tokens
    def kv_units(s):
        s.cap = ceil(s.context + 64, 1024)
        s.lists, koff, foff = {}, 0, 0
        for l, k in enumerate(s.kinds):
            o, e = s.ops[k], {}
            for a in o["attend"]:
                c = a["cand"]
                n = 8 if a["key"] == 512 else 4                         # units of an entry in E4M3
                if c["from"] == "window":
                    e["win"] = dict(foff=foff, wring=8, wesize=n, win=c["count"]); foff += 256 * n // BLOCK
                elif s.m["layer"][k]["attention"].get("compress"):      # own list of this layer: FP4, a scale per 16, 112 units per block
                    every = s.m["layer"][k]["attention"]["compress"]
                    e["sel"] = dict(koff=koff, kevery=every.bit_length() - 1, kconv=1, kesize=n); koff += ceil(1024 // every, 112 // n)
                elif a["bytes"] == 256: e["sel"] = dict(koff=koff, kevery=0, kconv=0, kesize=n); koff += 64
                else: e["sel"] = next(s.lists[i]["sel"] for i in range(l - 1, -1, -1) if "sel" in s.lists[i])      # entries that another layer has made
            for x in o["scan"]:
                n = x["dim"] // 64
                if s.m["layer"][k]["index"].get("own", True): e["idx"] = dict(koff=koff, kevery=x["every"].bit_length() - 1,
                        kconv=1 if x["fmt"] == "fp4_16" else 2, kesize=n); koff += ceil(1024 // x["every"], (112 if x["fmt"] == "fp4_16" else 120) // n)
                else: e["idx"] = next(s.lists[i]["idx"] for i in range(l - 1, -1, -1) if "idx" in s.lists[i])
            s.lists[l] = e
        s.kv_step, s.fixed_blocks = koff, foff
        return (koff * s.cap + foff) * BLOCK

    # -------------------------------------------------------------------------------------------------- matrices
    def own(s, *names):
        t = [s.t[n] for n in names if n in s.t]
        return all(x["i"] / x["g"] / 64 <= OWN_BEATS for x in t) or sum(mf.macs(x) for x in t) < OWN_SIZE

    def fit(s, names, inputs, outs, groups, own, e4, both=0):
        """shape for matrices with the same operands: (tiles of a rectangle, slices, turns, [numbers of a share], beats). The weights lie in memory once, cut
        for one shape, so all waves use the same: the one with the shortest time by the rules of the model, record by record, all waves together"""
        key = s.l, *names
        if key in s.cuts: return s.cuts[key]
        z, best, line = s.z, None, ceil(ceil(inputs, groups), 64)
        for sl in range(ceil(line, 128), 2 if e4 else 65):              # results in E4M3 are operands of the next matrix as they are, nobody adds slices
            beats = line // sl
            if line % sl or sl > 1 and (beats % 4 or not beats): continue      # a slice begins at a word of 256 bytes, and the last one ends with the line
            for N in rect_sizes(z):
                F, rects = (z.H if own else z.H * z.D) * N, z.tiles // N
                if groups > 1 and (F > groups or groups % F): continue
                turns = groups // F if groups > 1 else 1
                size = [rnd(ceil(ceil(o, groups), 1 + e4)) * (1 + e4) if groups > 1 else rnd(ceil(ceil(o, F), 1 + e4)) * (1 + e4) for o in outs]
                t = 0
                for w, (a, b) in enumerate(s.waves):
                    if own: a, b = a >> 1, b >> 1
                    n, tok = b - a + 1, 4 * s.first[w][1] * s.q         # sets (pairs with own), living tokens of the wave in the package
                    packed = a == 0 or s.low_end
                    rounds = (ceil(n * sl, rects) if packed else sl * ceil(n, rects)) * turns
                    recs = (sum(len(s.rounds(i, n, a, rects)) for i in range(sl)) if packed else sl * ceil(n, rects)) * turns * len(outs)
                    comp, load = sum(size) * beats / 950, 128 * beats / 1000
                    read = 4 * N * turns * sum(size) * beats * 64 * rounds / 1e6
                    add = max((sl - 1) * sum(outs) / US["lanes"], 2 * sl * sum(outs) / 1e6 / US["row6"]) * tok / 2 if sl > 1 else 0
                    # bytes per direction of the bridge: a die makes results for all tokens (own: for its own), half of them or all go to the other die
                    cross = 0 if own and not both else sum(size) / (1 + e4) * (1 if e4 and not both else 2) * F * turns / 2 * sl * tok / 2 / 1e6
                    t += max(load + (rounds - 1) * max(comp, load) + comp, read / US["hbm"], recs * US["record"], cross / US["link"]) + add + 1e-3 * recs
                if best is None or t < best[0]: best = t, N, sl, turns, size, beats
        assert best, f"no shape for {names}: {inputs} inputs in {groups} groups"
        s.cuts[key] = best[1:]
        return best[1:]

    def rounds(s, i, n, a, rects):
        """first set of every record of slice i when slices work side by side"""
        return [a - i * n + r * rects for r in range(ceil((i + 1) * n, rects)) if (r + 1) * rects > i * n]

    def mats(s, names, x, own=None, e4=False, both=0, run=None):
        """records for matrices with the same operands -> {name: region of the results}. run = (n, bytes): of every `bytes` operands only the first n count"""
        z, l = s.z, s.l
        names = [n for n in names if n in s.t]
        own = s.own(*names) if own is None else own
        t = [s.t[n] for n in names]
        groups, wide = t[0]["g"], t[0]["i"] if run is None else t[0]["i"] // run[0] * run[1]
        N, slices, turns, size, beats = s.fit(names, wide, [m["o"] for m in t], groups, own, e4, both)
        gx, gy = rect_of(z, N)
        rects, F = z.tiles // N, (z.H if own else z.H * z.D) * N
        (a, b), out, rows = s.waves[s.w], {}, z.line_set
        if own: a, b = a >> 1, b >> 1
        n = b - a + 1
        for nm, m, outs in zip(names, t, size):
            su, bstep = ceil(outs * (1 if e4 else 2), 64), ceil(outs * beats, BLOCK)
            w = s.fix(f"w_{nm}", l, bstep * BLOCK * (z.H if own else 1) // (z.H if own else 1) * N * turns * slices, fmt="e4m3", inputs=wide, outputs=m["o"],
                    groups=groups, slices=slices, N=N, outs=outs, beats=beats, bstep=bstep, turns=turns, F=F, run=run, own=int(own))
            dense, shares = su % 4 == 0, F * turns
            y = s.region(f"y_{nm}", l, su * shares if dense else su, "e4m3" if e4 else "bf16", pieces=slices if dense else slices * shares,
                    outs=outs * shares if dense else outs)
            y.update(numbers=m["o"], slices=slices, own=int(own))
            out[nm] = (w, y, su, bstep, dense, y["lstep"] if not dense else su)
        for sl in range(slices):
            for hh in range(turns):
                i = sl * turns + hh
                first = s.rounds(i, n, a, rects) if a == 0 or s.low_end else [a + r * rects for r in range(ceil(n, rects))]
                for f0 in first:
                    for nm, outs in zip(names, size):
                        w, y, su, bstep, dense, lstep = out[nm]
                        s.tile("tile_mat", [x, w], [y], gx=gx, gy=gy, own=int(own), e4=int(e4), sfirst=f0, slast=b, base=w["base"] + i * N * bstep * BLOCK,
                                beats1=beats - 1, bstep=bstep, wconv=0, outs=outs, rexp=0, xshare=x.get("share", 0) if groups > 1 else 0,
                               xbase=x["base"] + sl * beats + (hh * F * x["share"] if groups > 1 else 0), xstep=x["step"], tstep=y["step"], lstep=lstep,
                               dest=y["base"] + (sl * y["lstep"] + hh * F * lstep if dense else i * F * lstep), both=both,
                               **(dict(slow=a) if s.low_end else {}))
        s.shapes.setdefault((s.kind, "+".join(names)), (N, slices, turns, size, beats, own))
        return {nm: v[1] for nm, v in out.items()}

    def tile(s, kind, reads, writes, both=0, own=0, **f):
        """`both` of a record is a field; whether the other die has to hear of it follows from it and from own"""
        r = s.record(kind, reads, writes, bank=0, keep=0, own=own, **f) if kind == "tile_mat" else s.record(kind, reads, writes, bank=0, keep=0, **f)
        r.f["both"], r.both = both, int(both or kind == "tile_mat" and not own)
        return r

    # -------------------------------------------------------------------------------------------------- vector tiles
    def run_(s, prog, streams, nums=0, steps=0, act=0, cho=0, wait2=None, add=None, both=None, reads=(), writes=()):
        """a program at product size: streams = [(region or first unit, units per line, flags)]; steps of 32-bit numbers and numbers through norm_rope_q8 per
        token"""
        z, (a, b) = s.z, s.waves[s.w]
        lst, rs, ws = [], list(reads), list(writes)
        for r, size, flags in streams:
            many = r.get("pieces", 1) > 1
            lst.append((r["base"], r["step"], r["lstep"] if many else 0, int(size), r["pieces"] if many else 1, flags))
            (ws if flags & WRITE else rs).append(r)
        block = U.pack_streams(nums, steps, act, cho, lst)
        s.calls += 1
        if block not in s.par: s.par[block] = len(s.par)
        base = s.fixed["par"]["base"] + 4 * s.par[block]
        parts = min(z.clusters, (b - a + 1) * z.H)
        # else four tokens share a word, or entries of a list do
        single = prog not in ("route", "rotate") and all(r["step"] >= 4 for r, _, f in streams if f & WRITE)
        far = int(any(f & BOTH for *_, f in streams)) if both is None else both
        return [s.record("vec_run", rs, ws, wait2=wait2, add=add, both=far, unit=u, prog=U.ENTRY_POINT[prog],
                args=U.pack_args(prog, (a, b - a + 1, u, parts), base, {}, U.FLAG["single"] if single else 0)) for u in range(parts)]

    def operands(s, name, n, *users):
        """a region for operands in E4M3 of the matrices `users`: on both dies unless every die has their weights"""
        x = s.region(name, s.l, line_units(ceil(n, 64)), "e4m3")
        return x, WRITE | (0 if s.own(*users) else BOTH)

    @staticmethod
    # a result as the tiles have laid it down
    def read(y): return (y, line_units(ceil(y["outs"] * (1 if y["fmt"] == "e4m3" else 2), 64)) if y["pieces"] > 1 else y["line"], 0)

    # -------------------------------------------------------------------------------------------------- the step
    def once(s):
        s.shapes, s.dep, s.life, s.calls, s.at, s.cuts = {}, (0, 0), None, 0, {}, {}
        super().once()
        # blocks hold places: equal ones of the first pass, where all places are 0, differ later
        s.used["par"] = s.calls + 2

    def stage(s):
        super().stage()
        s.at[s.w, s.stage_no] = s.next                                  # what this stage adds to

    def finish(s):
        """the flash and its care. The end of every eng_layer is told to the controller, too: it stands in the row of the vector tiles. The first one waits for
        a stage of the chains before it, so that the time from the begin of a step to the first read is known;
        the engines stand in columns and rows that with the vector tiles name only real nodes, but also tiles: so this stage needs a counter that nobody else
        uses"""
        first = min(s.engines, default=None) if hasattr(s, "engines") else None
        if s.care and first is not None:
            for rec, _ in s.engines.values(): rec.also.add("ctl")
            if s.lead is not None:                                      # a record of the engine has one wait only: the last wave
                b = s.at[len(s.waves) - 1, s.lead]
                assert b.cls == {"vec"}, "the first record of the experts can only wait for what a vector tile waits for"
                b.own = LAST
                b.cls.add("eng")
                s.engines[first][0].wait = b
        super().finish()

    def chain(s, w):
        z = s.z
        s.w, s.l, s.stages, s.stage_no, s.next, s.kind, s.t = w, None, [], -1, None, None, {}
        s.chains.append(s.stages)
        line = ceil(s.D * 2, 64)
        s.stage()
        s.l = 0
        if s.care: s.fix("care", None, CARE["words"] * 4 * z.ports, align=z.ports * BLOCK, whole=True)
        r = s.region("r", 0, line * s.streams, "bf16")
        table = s.fix("embed", None, s.V * line, fmt="bf16", half=0)
        s.vec("embed", dict(numbers=s.fixed["numbers"]["base"], table=table["base"], out=r["base"]), dict(D=s.D, tstep=line, rstep=line * s.streams, q=s.q),
                [s.fixed["numbers"], table], [r])
        add = dict(r=r, ys=[], choices=None, wait2=None)
        for l, kind in enumerate(s.kinds):
            s.l, s.kind, s.t = l, kind, {x["n"]: x for x in s.ops[kind]["matrix"]}
            add = s.block(add)
        s.l, s.kind, s.t = len(s.kinds), "head", dict(head=dict(n="head", i=s.D, o=s.V, g=1, w="fp8", a="fp8", x=1))
        x = s.start(add, "xh", "head", store=False)
        s.stage()
        y = s.mats(["head"], x)["head"]
        s.stage()
        s.vec("sample", dict(logits=y["base"], numbers=s.fixed["numbers"]["base"]), dict(vocab=s.V, q=s.q, **MK.pieces(y)), [y, s.fixed["numbers"]], [],
                add=s.end_barrier, both=1)

    def start(s, add, name, *users, store=True, act=0):
        """results into the residual, norm, operands of the next matrices. With hyper-connections two programs with a small matrix between them. -> region of
        the operands"""
        D, z, line = s.D, s.z, ceil(s.D * 2, 64)
        n = s.streams
        x, flags = None, 0
        sums = [(*s.read(y)[:2], PART if y["name"] == "sums" else 0) for y in add["ys"]]
        if add["choices"]: sums.append((add["choices"], add["choices"]["step"], 0))      # says which stacks have a sum for the token
        adds = sum(y["pieces"] if y["name"] != "sums" else 4 * (1 - .75 ** s.moe["choices"]) for y in add["ys"])
        r0 = add["r"]
        s.stage()
        r = s.region(f"r{name}", s.l, line * n, "bf16") if store and add["ys"] else r0
        if n == 1:
            x, flags = s.operands(name, D, *users)
            g = s.gain(f"gain_{name}", D)
            s.run_("start", [(r0, line, 0), *sums] + ([(r, line, WRITE)] if r is not r0 else []) + [(x, x["step"], flags)], nums=D, steps=int(D * adds),
                    act=act, reads=[g], wait2=add["wait2"])
        # weights of the streams from all streams, 20,480 -> 24 numbers; then the mix is the operand
        else:
            mix, keep = f"mix_{name}", s.t                              # every sublayer has weights of its own
            s.t = {**s.t, mix: dict(n=mix, i=n * D, o=n * (n + 2), g=1, w="fp8", a="fp8", x=1)}
            m, mf_ = s.operands(f"m{name}", n * D, mix)
            # two sublayers, half of the work before and half behind the matrix; two numbers in BF16 per step
            half = int(.25 * (.5 * s.vec_of["mix"] + s.vec_of["add"])) if s.vec_of else n * D
            s.run_("streams", [(r0, line * n, 0), *sums] + ([(r, line * n, WRITE)] if r is not r0 else []) + [(m, m["step"], mf_)], nums=n * D,
                    steps=half + int(D * max(0, adds - 1)), wait2=add["wait2"])
            s.stage()
            y = s.mats([mix], m)[mix]
            s.t = keep
            s.stage()
            x, flags = s.operands(name, D, *users)
            s.run_("mixed", [(r, line * n, 0), s.read(y), (x, x["step"], flags)], nums=D, steps=half, act=act)
        s.r = r
        return x

    vec_of = property(lambda s: s.ops[s.kind]["vec"] if s.kind in s.ops else None)

    def block(s, add):
        """one layer, in the order of Play.chain of the time model"""
        z, t, op, l, D = s.z, s.t, s.ops[s.kind], s.l, s.D
        att, a = op["attend"], s.m["layer"][s.kind]["attention"]
        low = [n for n in ("q", "q_a", "kv", "compress", "index_w") if n in t] + (["index_q"] if "index_q" in t and "q_a" not in t else []) + (["index_k"]
                if "index_k" in t and t["index_k"]["i"] == D else [])
        x = s.start(add, "x", *low)
        s.stage()
        ys = s.mats(low, x)
        late = [n for n in ("q_b", "index_q", "index_k") if n in t and n not in ys]
        if late:                                                        # low-rank queries, index queries and keys: the results become operands after a norm
            of = {"q_b": "q_a", "index_q": "q_a", "index_k": "kv"}
            by = {}
            for n in late: by.setdefault(of[n], []).append(n)
            s.stage()
            ops = {src: s.operands(f"x_{src}", t[src]["o"], *ns) for src, ns in by.items()}
            s.run_("norm", [s.read(ys[src]) for src in by] + [(r, r["step"], f) for r, f in ops.values()], nums=sum(t[src]["o"] for src in by),
                    reads=[s.gain(f"gain_{src}", t[src]["o"]) for src in by])
            s.stage()
            for src, ns in by.items(): ys.update(s.mats(ns, ops[src][0]))
        # -- rotation, new entries, new index keys
        s.stage()
        H, kb = a["heads"], line_units(a["key"] // 64)
        q = s.region("query", l, H * kb, "e4m3")
        lst, e4 = s.lists[l], 1
        scans = op["scan"]
        out = [(q, q["step"], WRITE)]
        if scans:
            qi = s.region("query_i", l, scans[0]["heads"] * line_units(scans[0]["dim"] // 64), "e4m3")
            out.append((qi, qi["step"], WRITE))
        nums = sum(t[n]["o"] for n in ys if n in t)
        used = [ys[n] for n in ys if not (late and n in ("q_a",))]
        kv = s.fixed["kv"]
        fresh = [(dict(base=v["foff"] if k == "win" else v["koff"], step=0),
                v["wesize"] if k == "win" else ceil(v["kesize"] * (72 if v["kconv"] else 128), 128), f | (RING if k == "win" else LIST)) for k,
                v in lst.items() if k == "win" or op["grow"] for f in (0, WRITE)]
        s.run_("rotate", [s.read(y) for y in used] + out + fresh, nums=nums,
                steps=4 * (op["vec"]["act"] - (t.get("shared_d", {}).get("i", 0)) - (t.get("ffn_d", {}).get("i", 0))),
                reads=[s.gain("gain_q", a["key"]), s.gain("gain_k", a["stored"])])
        # -- index
        first, n = s.first[s.w]
        lists = None
        if scans:
            s.stage()
            lists = s.scan(scans[0], qi, first, n)
        elif any("sel" in v for v in [lst]): lists = s.last_lists[s.w]
        s.last_lists = {**getattr(s, "last_lists", {}), s.w: lists}
        # -- attention
        s.stage()
        o = s.attend(a, att, q, kb, lst, lists, first, n, both=0 if s.own("o" if "o" in t else "o_a") else 1)
        if "o_a" in t:
            s.stage()
            o.update(share=o["step"] // t["o_a"]["g"])
            y = s.mats(["o_a"], o, own=False, e4=True, both=0 if s.own("o_b") else 1)["o_a"]
            s.stage()
            y = s.mats(["o_b"], y)["o_b"]
        else:
            s.stage()
            y = s.mats(["o"], o, run=(a["value"], o["step"] // H * 64) if o["step"] // H * 64 != a["value"] else None)["o"]
        add = dict(r=s.r, ys=[y], choices=None, wait2=None)
        # -- a dense network
        if "ffn" in t:
            x = s.start(add, "xf", "ffn")
            return dict(r=s.r, ys=[s.gated("ffn", "ffn_d", x)], choices=None, wait2=None)
        # -- router, choices, experts; the shared expert works beside them
        e = s.moe
        x = s.start(add, "xr", "router", "shared", act=ceil(e["input"], 128) * (2 if e["act"] == "fp8" else 1))
        r = s.r
        s.stage()
        branch = s.now, s.stage_no                                      # the shared expert waits for the same operands
        lg = s.mats(["router"], x)["router"]
        s.stage()
        bias = s.fix("bias", l, up(ceil(e["experts"] * 4, 64), 4), fmt="s24", n=e["experts"])
        ch = s.region("choices", l, line_units(ceil(e["choices"], 8)), "cho")
        feeds = s.run_("route", [s.read(lg), (ch, ch["step"], WRITE)], steps=4 * e["experts"], cho=e["choices"], reads=[bias],
                wait2=next((s.turns[i] for i in range(l - 1, -1, -1) if s.turns[i].adds), None), add=s.turns[l], both=1)
        s.stage()
        ys = [s.engine(feeds)]
        if "shared" in t: ys.append(s.gated("shared", "shared_d", x, branch, s.sums[l]))
        return dict(r=r, ys=ys, choices=ch, wait2=s.turns[l])

    def gated(s, up_, down, x, branch=None, last=None):
        """a dense network, or the shared expert: two matrices with a gate between them. branch: (what it waits for, first stage that may still run beside it);
        last: the counter of the experts, to which its results add too"""
        t = s.t
        s.stage()
        if branch: s.now, s.life = branch
        y = s.mats([up_], x)[up_]
        s.stage()
        h, f = s.operands("h_" + up_, t[down]["i"], down)
        s.run_("gated", [s.read(y), (h, h["step"], f)], nums=t[down]["i"], steps=4 * t[down]["i"])
        s.stage()
        if last is not None: s.next = last
        y = s.mats([down], h)[down]
        s.life = None
        return y

    # -------------------------------------------------------------------------------------------------- index and attention
    def scan(s, x, q, first, n):
        """scores of all keys of a request, for all its tokens at once, one tile per request and part -> lists of units per token"""
        z, l, idx = s.z, s.l, s.lists[s.l]["idx"]
        beats, top, last = x["dim"] // 64, x["top"], s.w == len(s.waves) - 1
        keys = min(ceil(s.context, x["every"]), x["limit"] or 1 << 30)
        per_bank = 112 if x["fmt"] == "fp4_16" else 120
        best = None
        for Tg in range(ceil(s.q, max(1, 512 // (x["heads"] * beats))), s.q + 1):
            Tq = ceil(s.q, Tg)
            per = max(Tq * x["heads"] * beats, 128 * beats, Tq * per_bank / 2 / max(1, x["unit"] // x["every"]))
            for P in range(1, 17):
                if n * Tg * P % z.tiles and not last: continue          # a record has no last request: what it reaches must belong to this wave
                r = ceil(n * Tg * P, z.tiles)
                c = r * max(1, ceil(keys, P * per_bank)) * per + (0 if P == 1 else 2000)
                if best is None or c < best[0] * .999: best = c, r, P, Tg
        _, r, P, Tg = best
        line = line_units(ceil(top * 8, 64))
        parts = s.region("lists_p" if P > 1 else "lists", l, line, "items", pieces=P)
        sel = x["score"] == "max"
        signs = 0 if sel else s.fix("signs", l, 4, fmt="bits")["base"]
        same = dict(gx=0, gy=0, e4=0, max=int(sel), first=int(sel), q1=s.q - 1, glg=0, hg1=x["heads"] - 1, koff=idx["koff"], kevery=idx["kevery"],
                kconv=idx["kconv"], beats1=beats - 1, k1=top - 1, win=2 if sel else 1, limlg=(x["limit"] - 1).bit_length() if x["limit"] else 0,
                    qstep=q["step"], signs=signs, unit=max(1, x["unit"] // x["every"]).bit_length() - 1, gstep=0)
        for i in range(r):
            s.tile("tile_scan", [q, s.fixed["kv"]], [parts], **same, merge=0, tg1=Tg - 1, p1=P - 1, nfirst=first * Tg * P + i * z.tiles, qbase=q["base"],
                    sstep=0, tstep=parts["step"], lstep=parts["lstep"], dest=parts["base"])
        s.shapes.setdefault((s.kind, "scan"), (r, P, Tg))
        if P == 1: return parts
        s.stage()
        lists = s.region("lists", l, line, "items")
        Tg = next(g for g in range(1, s.q + 1) if last or n * g % z.tiles == 0)
        same["qstep"] = parts["step"]
        for i in range(ceil(n * Tg, z.tiles)):
            s.tile("tile_scan", [parts], [lists], **same, merge=1, tg1=Tg - 1, p1=P - 1, nfirst=first * Tg + i * z.tiles, qbase=parts["base"],
                    sstep=parts["lstep"], tstep=lists["step"], lstep=0, dest=lists["base"])
        return lists

    def attend(s, a, reads, q, kb, lst, lists, first, n, both):
        """all entries that a token looks at, its chosen units and its window, in one record per round"""
        z, H, l = s.z, a["heads"], s.l
        sel, win, x = lst.get("sel"), lst.get("win"), reads[0]
        C = 2 if H <= 64 else 1                                         # chains of 128 / C rows; every chain serves one token, all its heads
        need, last = s.q, s.w == len(s.waves) - 1
        best = None
        for N in rect_sizes(z):
            S = N * C // need
            per = z.tiles // N * S                                      # requests of a record
            if S and (n % per == 0 or last) and (best is None or per > best[0]): best = per, N
        per, N = best
        gx, gy = rect_of(z, N)
        vb = ceil(a["value"], 64)
        vb = line_units(vb) if s.gaps else vb
        o = s.region("o", l, H * vb, "e4m3")
        pick = next((y["cand"] for y in reads if y["cand"]["from"] == "select"), None)
        f = dict(srca=int(sel is not None), chosen=int(sel is not None), srcb=int(win is not None))
        if sel: f.update(koff=sel["koff"], kevery=sel["kevery"], kconv=sel["kconv"], list=lists["base"], listep=lists["step"],
                top=pick["count"] // pick.get("unit", 1), unit=(pick.get("unit", 1)).bit_length() - 1)
        if win: f.update(foff=win["foff"], win=win["win"], wring=win["wring"], wesize=win["wesize"])
        for i in range(ceil(n, per)):
            s.tile("tile_att", [q, s.fixed["kv"]] + ([lists] if sel else []), [o], both=both, gx=gx, gy=gy, e4=1, chains=C - 1, causal=1, q1=s.q - 1, glg=0,
                    tg1=need - 1, p1=0, hg1=H - 1, beats1=a["key"] // 64 - 1, kesize=a["stored"] // 64, voff=(a["stored"] - a["value"]) // 64, outs=a["value"],
                   nfirst=first + i * per, c=47274, k=25, rexp=0, qbase=q["base"], qstep=q["step"], tstep=o["step"], lstep=0, dest=o["base"], **f)
        s.shapes.setdefault((s.kind, "attention"), (N, per, ceil(n, per)))
        return o

    # -------------------------------------------------------------------------------------------------- experts, memory, table
    def engine(s, feeds):
        """as in Maker, but only layers with experts have pages"""
        at = s.l
        s.l_of = {l: i for i, l in enumerate(l for l, k in enumerate(s.kinds) if s.ops[k]["experts"])}
        if s.w == 0 and s.l_of[at] == 0: s.engines = {}
        z, i, e, c = s.z, s.l_of[at], s.moe, s.shape_e
        s.next = s.sums[at]
        if s.w == 0:
            u = up(ceil(s.D, 32), 4)                                    # the four stacks side by side in a line: kstep has 16 bits only
            sums = s.region("sums", at, u * s.stacks, "bf16", outs=s.D, wave=ALL)
            sums.update(pieces=s.stacks, lstep=u)
            rec = s.record("eng_layer", [], [sums], wait=None, both=1, steps="step", set=0, page=i * e["experts_flash"] * sum(c["pages"]),
                    res=z.ring_words + i * e["experts_hbm"] * sum(c["beats"]), layer=at, step=0, sbase=sums["base"], sstep=sums["step"], kstep=sums["lstep"],
                    abase=0, lasts=0, climg=bf16(e.get("limit", 0)), climu=bf16(e.get("limit", 0)))
            rec.wave, rec.feeds, s.engines[at] = ALL, [], (rec, sums)
        rec, sums = s.engines[at]
        rec.feeds += feeds
        rec.f["lasts"] += len(feeds) * z.vecs * z.D
        return sums

    def constants(s, half=0, die=0):
        """8-bit activations: two digits of a token in two rows, both tiles of a channel at the same part (section 11.3)"""
        two = int(s.moe["act"] == "fp8")
        return {**super().constants(half, die), "digits": two, "joined": two}

    def lay_out(s):
        real, s.z.places = s.z.places, 1 << 40
        try: out = super().lay_out()
        finally: s.z.places = real
        need = (s.top // BLOCK >> s.z.port_lg) * s.z.ports * 4096
        s.room = need / 1e9, real * s.z.ports * 4096 / 1e9
        if need > real * s.z.ports * 4096: s.notes.append(f"needs {s.room[0]:.1f} GB per half, a half has {s.room[1]:.1f}: with {s.context} tokens per request the lists do not fit without the pool of section 6.5")
        return out

    def table(s):
        t = super().table()
        for r in t.reqs: r["fbase"] = r["base"] + s.kv_step * s.cap
        t.notes, t.shapes, t.ops, t.first, t.room, t.context = s.notes, s.shapes, s.ops, s.first, s.room, s.context
        return t


def make(model, context=114400, waves=1, layers=None, care=True, **k):
    """With care: worn blocks of the flash are written again from the last sums of the experts over the end of the step to the first read of the next one. A
    page 0 needs an erase and a program in one piece, 3.08 ms (dies.toml). So the first record of the experts waits:
    for the first stage that cannot begin earlier than that, or, if experts come too early for it, for the last stage before the first choices. The time comes
    from the records before it (table_time.soonest), never from a guess."""
    import table_time as T
    c = Chip(model, context, waves, layers, care=care, **k)
    t = c.make()
    if not c.care or not hasattr(c, "engines"): return t
    z, first = c.z, min(c.engines)
    T.prepare(t)
    rec = c.engines[first][0]
    # (stage of the last wave, earliest time in us) before the first choices, if a vector tile waits for it
    ways = []
    last = len(c.waves) - 1
    for n in range(min(x.stage for x in rec.feeds)):
        b = c.at.get((last, n))
        if b is not None and b.adds and b.cls == {"vec"}: ways.append((n, T.soonest(t, [e.no for e in b.adds])))
    need = 64 * (z.erase + z.prog) / 1e3
    n, us = next((w for w in ways if w[1] >= need), ways[-1])
    c.lead = n
    t = c.make()
    ms = c.care
    lead = int(us * 1e3)
    t.care = dict(lead=lead, tail=round(ms["tail"] * 1e6), pause=lead + round(ms["hold"] * 1e6), may_wait=ms["may_wait"], share=CARE["share"],
            word=c.fixed["care"]["base"] // (z.ports * BLOCK) * 16)
    t.ways = ways
    return t


def per_layer(t):
    """records of a layer: {layer: {kind: number}}"""
    out = {}
    for e in t.entries: d = out.setdefault(e["layer"], {}); d[e["kind"]] = d.get(e["kind"], 0) + 1
    return out


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("model")
    a.add_argument("--context", type=int, default=114400)
    a.add_argument("--waves", type=int, default=1)
    a.add_argument("--layers", type=int)
    a.add_argument("--low-end", action="store_true", help="with the proposed field for the first set of a wave")
    a.add_argument("--show", action="store_true")
    a = a.parse_args()
    t = make(a.model, a.context, a.waves, a.layers, low_end=a.low_end)
    if a.show: MK.show(t)
    n = per_layer(t)
    print(f"{a.model}, {a.context} tokens, {len(t.waves)} waves {t.waves}{', field slow' if a.low_end else ''}, {len(t.kinds)} layers: {len(t.entries)} records, {len(t.setup)} packets before the first step, {len(t.image()) / 1e6:.2f} MB, {len(t.par)} parameter blocks, {t.room[0]:.1f} of {t.room[1]:.1f} GB per half")
    for k in dict.fromkeys(t.kinds): print(f"  layer {k:7s}: {sum(n[t.kinds.index(k)].values())} records {n[t.kinds.index(k)]}")
    for (k, what), v in t.shapes.items(): print(f"  {k:7s} {what:28s} {v}")
    for x in t.notes: print("  note:", x)
