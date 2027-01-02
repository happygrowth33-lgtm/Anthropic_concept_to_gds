#!/usr/bin/env python3
"""The reference of the compute die: plays a step table on real data and says for every record which bytes it writes where.

Written from soc.md sections 6 to 11, never from RTL. The numbers are the exact ones of the circuits: attention tile tb/attn/ref.py, expert engine
tb/engine/ref_engine.py and tb/m4.py, vector unit tb/vec/ref.py.

  data = random_data(model, seed)            weights, gains, lists .. as plain arrays, not cut and not permuted
  mem  = load(table, data)                   the memory of all halves, the flash, request tables, as a loader would leave them
  log  = run(table, mem, steps, order=None)  plays the records; order = seed: records start, store and count in a random order that the counters allow. The
      result must not depend on it.

A record starts when its counters allow it; then it reads. All it stores must be there when its ADD arrives: `log.writes` holds (step, record, node, die, half,
first unit, bytes), `log.reads` the same with a number of units.
Rounding: nearest, ties to even, everywhere; what rounds to zero is +0 in every format; BF16 and FP32 never become infinite, the largest number stays."""
import importlib.util
import random
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rules as U                                                       # noqa: E402
from rules import BLOCK, ceil                                           # noqa: E402


def part(name, path):
    s = importlib.util.spec_from_file_location(name, U.ROOT / path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


ATT, VEC, ENG, M4 = part("attn_ref", "tb/attn/ref.py"), part("vec_ref", "tb/vec/ref.py"), part("eng_ref", "tb/engine/ref_engine.py"), part("m4_ref", "tb/m4.py")
E4 = ATT.E4M3.astype(np.float64)                                        # sums of up to 8,192 products stay below 2^53: exact in float64
u2 = lambda b: np.ascontiguousarray(b).view("<u2").astype(np.int64)
b2 = lambda c: np.asarray(c, np.int64).astype("<u2").view(np.uint8)


# ------------------------------------------------------------------------------------------------------------ data
def random_data(model, seed=1, die="demo"):
    """Random numbers in the formats of the circuits. Shapes: weights [outputs, inputs]; one list entry per layer."""
    import mktable
    m = mktable.load_model(model) if isinstance(model, str) else model
    z, r = U.die(die) if isinstance(die, str) else die, np.random.default_rng([20261226, seed])
    L, D, V, q = len(mktable.schedule(m["model"]["layers"])), m["model"]["hidden"], m["model"]["vocab"], 1 + m["draft"]["tokens"]
    a, e, R = m["layer"]["moe"]["attention"], m["moe"], m["run"]["requests"]
    H, key, val, stored, top = a["heads"], a["key"], a["value"], a["stored"], a["reads"][0]["count"] // a["reads"][0]["unit"]
    e4 = lambda *s: ATT.to_e4m3(r.normal(size=s))
    bf = lambda x: VEC.from_float(x)
    gain = lambda n, rms=1.0: VEC.fp16_code(np.sqrt(n) * rms * r.uniform(0.7, 1.3, n))      # the unit divides by the root of the sum of squares
    d = dict(model=m, seed=seed, embed=bf(r.normal(size=(V, D))), num=r.integers(0, V, (R, q)), len=r.integers(18, 180, R),
            freq=np.array(mktable.Maker(m, z).frequencies()), deps=(0, 0))
    per = 16 if e["weight"] == "fp4_16" else 32
    fp4 = lambda o, i: (M4.random_codes(r, (o, i)),
            M4.random_scales(r, (o, i // 16), 0x38, 0x48) if per == 16 else M4.mxfp4_scale(r.integers(6, 10, (o, i // 32)), 16))
    d.update({k: [] for k in ("ga", "gq", "gk", "gm", "wk", "wr", "bias", "old", "lists", "g", "u", "d")})
    for l in range(L):
        d["ga"].append(gain(D)); d["gq"].append(gain(key, 1.3)); d["gk"].append(gain(stored, 1.3)); d["gm"].append(gain(D))
        if a.get("q_rank"):
            for k, v in (("wqa", e4(a["q_rank"], D)), ("gr", gain(a["q_rank"])), ("wqb", e4(H * key, a["q_rank"])),
                    ("woa", e4(a["out_groups"], a["out_rank"], H * val // a["out_groups"])), ("wob", e4(D, a["out_groups"] * a["out_rank"]))): d.setdefault(k,
                    []).append(v)
        else:
            d.setdefault("wq", []).append(e4(H * key, D)); d.setdefault("wo", []).append(e4(D, H * val))
        d["wk"].append(e4(stored, D)); d["wr"].append(e4(e["experts"], D)); d["bias"].append(r.integers(-1 << 20, 1 << 20, e["experts"]))
        d["old"].append([ATT.to_e4m3(1.3 * r.normal(size=(n, stored))) for n in d["len"]])
        d["g"].append([fp4(e["width"], e["input"]) for _ in range(e["experts"])]); d["u"].append([fp4(e["width"], e["input"])
                for _ in range(e["experts"])]); d["d"].append([fp4(e["input"], e["width"]) for _ in range(e["experts"])])
        li = np.full((R, q, top), (1 << 21) - 1)                       # a list with fewer units is filled up with units behind the end: they give nothing
        for rho in range(R):
            for tau in range(q):
                last = (d["len"][rho] + tau) // 16                      # the newest unit of this token, always chosen, and unit 0
                rest = r.permutation(np.arange(1, last))[:max(0, top - 2)] if last > 1 else np.array([], int)
                x = np.unique(np.concatenate([[0, last], rest]))[-top:]
                li[rho, tau, :len(x)] = x
        d["lists"].append(li)
    d["gh"], d["wh"], d["exp"] = gain(D), e4(V, D), m["exp"]
    return d


# ------------------------------------------------------------------------------------------------------------ memory
class Memory:
    """half[d, h] = bytes of a half, address = units of 64 bytes as in the records; flash[stack][channel] = pages of 4 KiB, page number of a lane times 4 plus
    lane; table[d, h] = request table"""

    def __init__(s, z, top):
        s.z, s.top = z, top
        s.half = {(d, h): np.zeros(top * 64, np.uint8) for d in range(z.D) for h in range(z.H)}
        s.flash, s.table, s.freq = {}, {(d, h): [None] * z.requests for d in range(z.D) for h in range(z.H)}, None

    def get(s, d, h, a, n): return s.half[d, h][a * 64:(a + n) * 64]

    def put(s, d, h, a, b):
        b = np.frombuffer(b, np.uint8) if isinstance(b, (bytes, bytearray)) else np.ascontiguousarray(b).view(np.uint8).ravel()
        s.half[d, h][a * 64:a * 64 + len(b)] = b

    def port(s, d, h, p, first=0, n=None):
        """bytes of a port, place after place (4 KiB each)"""
        n = (s.top // BLOCK >> s.z.port_lg) - first if n is None else n
        b = s.z.block(p, np.arange(first, first + n))
        return s.half[d, h].reshape(-1, 4096)[b]


def load(t, data):
    """puts everything where the plan wants it"""
    z, m = t.die, Memory(t.die, t.top)
    halves = list(m.half)
    here = lambda r: [k for k in halves if r.get("half") in (None, k[1])]
    one = lambda name, l, b: [m.put(d, h, t.region(name, l)["base"], b) for d, h in here(t.region(name, l))]
    one("image", None, t.image())
    for a, b in t.par.items(): [m.put(d, h, a, b) for d, h in here(t.region("par"))]
    line = ceil(t.D * 2, 64)
    e = np.zeros((t.V, line * 32), "<u2")
    e[:, :t.D] = data["embed"]
    one("embed", None, e)
    L = len(t.kinds)
    for l in range(L):
        for name, key in (("gain_a", "ga"), ("gain_q", "gq"), ("gain_k", "gk"), ("gain_m", "gm"), ("gain_r", "gr")):
            if key in data: one(name, l, np.asarray(data[key][l]).astype("<u2"))
        one("bias", l, np.asarray(data["bias"][l]).astype("<i4"))
        put_lists(t, m, data, l)
        for name, key in (("w_q", "wq"), ("w_qa", "wqa"), ("w_qb", "wqb"), ("w_kv", "wk"), ("w_o", "wo"), ("w_oa", "woa"), ("w_ob", "wob"), ("w_router", "wr")):
            if key in data: put_matrix(t, m, t.region(name, l), data[key][l])
    one("gain_h", L, np.asarray(data["gh"]).astype("<u2"))
    put_matrix(t, m, t.region("w_head", L), data["wh"])
    # requests: every half has the same number of them here
    rng = lambda k: slice(k * len(t.reqs), (k + 1) * len(t.reqs))
    for k, (d, h) in enumerate(halves):
        for rho, (r, n) in enumerate(zip(t.reqs, np.resize(data["len"], len(halves) * len(t.reqs))[rng(k)])):
            m.table[d, h][rho] = NS(base=r["base"], len=int(n), live=1, fbase=r["fbase"], cap=r["cap"], acc=0)
            for l in range(L): m.put(d, h, r["base"] * BLOCK + l * t.model["layer"][t.kinds[l]]["attention"]["stored"] // 4 * r["cap"] * BLOCK,
                    np.asarray(data["old"][l][rho], np.uint8))
    write_requests(t, m)
    numbers = np.zeros(z.tokens, "<u4")
    for k, (d, h) in enumerate(halves):
        n = np.asarray(data["num"])
        numbers[z.token(h, z.line(d, np.arange(n.size)))] = n.ravel()
    [m.put(d, 0, t.region("numbers")["base"], numbers) for d in range(z.D)]
    m.freq = [int(f) for f in data["freq"]]
    put_flash(t, m, data)
    return m


def write_requests(t, m):
    """the request tables at the start as the program of the controller reads them: 16 bytes per request, half after half"""
    for d in range(t.die.D):
        out = b""
        for h in range(t.die.H):
            for r in m.table[d, h]: out += bytes(16) if r is None else request_entry(r).to_bytes(16, "little")
        m.put(d, 0, t.region("requests")["base"], out)


def request_entry(r):
    f = {n: b for n, b, w, _ in U.R.REQTAB}
    return r.base << f["base"] | r.len << f["len"] | r.live << f["live"] | r.fbase << f["fbase"] | r.cap << f["cap"] | r.acc << f["acc"]


def put_lists(t, m, data, l):
    """the units that somebody has chosen: item = {unit 21 bits, score BF16 at bit 32}; rows of dead requests are all ones"""
    r, z = t.region("lists", l), t.die
    li = np.asarray(data["lists"][l])
    for d, h in m.half:
        items = np.full((z.lines, r["line"] * 8), (1 << 21) - 1, "<u8")
        items[z.line(d, np.arange(li.shape[0] * li.shape[1])), :li.shape[2]] = li.reshape(-1, li.shape[2]) & (1 << 21) - 1
        m.put(d, h, r["base"], items)


def put_matrix(t, m, r, w):
    """cuts a matrix [outputs, inputs] (or [group, outputs, inputs]) into the shares of a region of the plan; share fs = (2 d + h) N + mi, outputs one after the
    other, missing outputs and inputs are zero"""
    z = t.die
    w = np.asarray(w, np.uint8)
    F, N, outs, beats, step = r["F"], r["N"], r["outs"], r["beats"], r["bstep"] * BLOCK
    if r["groups"] == 1:
        if r["run"]:                                                    # operands with gaps: n of every `bytes`
            n, wide = r["run"]
            x = np.zeros((w.shape[0], w.shape[1] // n, wide), np.uint8)
            x[..., :n] = w.reshape(w.shape[0], -1, n)
            w = x.reshape(w.shape[0], -1)
        full = np.zeros((F * outs, r["slices"] * beats * 64), np.uint8)
        full[:w.shape[0], :w.shape[1]] = w
        parts = [[full[f * outs:(f + 1) * outs, i * beats * 64:(i + 1) * beats * 64] for f in range(F)] for i in range(r["slices"])]
    else:
        g = np.zeros((r["groups"], outs, beats * 64), np.uint8)
        g[:, :w.shape[1], :w.shape[2]] = w
        parts = [list(g[i * F:(i + 1) * F]) for i in range(r["turns"])]
    for (d, h) in m.half:
        for i, p in enumerate(parts):
            for mi in range(N): m.put(d, h, r["base"] + (i * N + mi) * step, p[(z.H * d + h) * N + mi])


# -- expert weights: on every channel layer after layer, expert after expert, gate and up before down; lane p owns every fourth page (tb/engine/net.py)
def expert_rows(t, kind, c):
    """outputs of this part that lie on channel c"""
    return np.concatenate([np.arange(32) + 32 * (g * t.die.nch + c) for g in range(t.shape_e["grps"][kind])])


def put_flash(t, m, data):
    z, c, s = t.die, t.shape_e, t.consts
    for (d, h) in m.half:
        st = z.H * d + h
        for ch in range(z.nch):
            lanes, words = [], []
            for l in range(len(t.kinds)):
                for e in range(s["nf"] + s["nr"]):
                    x = st * t.per_stack + e
                    gu = [VEC.join_gate_up(p, q) for p, q in zip(data["g"][l][x], data["u"][l][x])]
                    for kind, (w, sc) in enumerate((gu, data["d"][l][x])):
                        rows = expert_rows(t, kind, ch)
                        b = M4.pack_groups(np.asarray(w)[rows], np.asarray(sc)[rows])
                        if e < s["nf"]: lanes.append(M4.to_pages(b))
                        else: words.append(b.transpose(1, 0, 2).reshape(-1, 256))
            m.flash[st, ch] = np.concatenate(lanes, 1).reshape(4, -1, 4096)          # [lane][page of the lane]
            if words:                                                   # residents: 256-byte words in the low places of the port of this channel
                w = np.concatenate(words)
                at = z.ring_words + np.arange(len(w))
                b = z.block(z.ports - 1 - ch, at // 16)
                m.half[d, h].reshape(-1, 256)[b * 16 + at % 16] = w


def shape_of(f):
    """how an expert lies on a channel, only from eng_const, as the engine must find it: what the tool knows besides is not asked (it wrote the pages)"""
    two = lambda n, w: (f[n] & (1 << w) - 1, f[n] >> w)
    per, grps, units, pages, pad = 32 if f["s32"] else 16, two("grps", 6), two("units", 7), two("pages", 16), two("pad", 6)
    beats = tuple(g * u * (per // 2 + 1) for g, u in zip(grps, units))
    assert beats == tuple(64 * p - q for p, q in zip(pages, pad)), "groups, units, pages and pad of eng_const do not fit together"
    assert f["rdown"] == beats[0] and f["rwords"] == sum(beats), "rwords, rdown of eng_const are not the lengths of the parts"
    return dict(per=per, grps=grps, units=units, pages=pages, beats=beats)


def expert_weights(t, m, st, l_page, l_res, e, f):
    """gate, up, down of expert e of a stack, read from flash or from the residents. f: constants"""
    z, c = t.die, shape_of(f)
    d, h = divmod(st, z.H)
    out, k = [], c["per"] // 2
    for kind in (0, 1):
        g, u, inp = c["grps"][kind], c["units"][kind], c["units"][kind] * 8 * c["per"]
        O = 32 * g * z.nch
        w, s = np.zeros((O, inp), np.int64), np.zeros((O, inp // c["per"]), np.int64)          # not bytes: m4.scale_int shifts in the type of its input
        for ch in range(z.nch):
            if e < f["nf"]:
                p = l_page + e * sum(c["pages"]) + (c["pages"][0] if kind else 0)
                b = m.flash[st, ch][:, p:p + c["pages"][kind]].reshape(4, -1, 64)[:, :c["beats"][kind]]
            else:
                at = l_res + (e - f["nf"]) * sum(c["beats"]) + (c["beats"][0] if kind else 0) + np.arange(c["beats"][kind])
                b = m.half[d, h].reshape(-1, 256)[z.block(z.ports - 1 - ch, at // 16) * 16 + at % 16].reshape(-1, 4, 64).transpose(1, 0, 2)
            x = b.reshape(4, g, u, k + 1, 64)
            sc = x[:, :, :, 0].reshape(4, g, u, 8, 8)                   # [lane, group, unit, scale, row]
            code = np.stack([x[:, :, :, 1:] & 15, x[:, :, :, 1:] >> 4], -1).reshape(4, g, u, k, 8, 16)
            rows = expert_rows(t, kind, ch).reshape(g, 4, 8)
            code = code.transpose(1, 0, 4, 2, 3, 5).reshape(g, 4, 8, inp)
            w[rows], s[rows] = code, sc.transpose(1, 0, 4, 2, 3).reshape(g, 4, 8, -1)
        if kind == 0:
            mat, i = VEC.gate_up_rows(O // 2)
            for j in (0, 1):
                a, b = np.zeros((O // 2, inp), np.int64), np.zeros((O // 2, s.shape[1]), np.int64)
                a[i[mat == j]], b[i[mat == j]] = w[mat == j], s[mat == j]
                out.append((a, b))
        else: out.append((w, s))
    return out


# ------------------------------------------------------------------------------------------------------------ arithmetic of the tiles
def round_out(v, frac, exp, e4):
    """whole numbers v x 2^(exp-frac) -> bytes of BF16 or E4M3 numbers"""
    if e4: return VEC.to_e4m3((v < 0).astype(np.int64), np.abs(v), np.int64(exp - frac)).astype(np.uint8)
    return b2(VEC.from_fixed(v, frac, 8, exp)).reshape(*v.shape, 2)


def bf16_e4m3(c, exp):
    """BF16 codes x 2^exp -> E4M3"""
    s, e, m = VEC.unpack(c, 8)
    return VEC.to_e4m3(s, m, e - 134 + exp).astype(np.uint8)


def to_bf16(x):
    """FP32 -> BF16, the largest finite number instead of infinity"""
    c = VEC.from_float(np.asarray(x, np.float64))
    return np.where(c & 0x7FFF >= 0x7F80, c & 0x8000 | 0x7F7F, c)


# ------------------------------------------------------------------------------------------------------------ the play
class Play:
    def __init__(s, t, mem, order=None, trace=False):
        z = t.die
        s.t, s.z, s.m, s.r = t, z, mem, random.Random(order) if order is not None else None
        s.nodes = {}
        for d in range(z.D):
            for x, y in [(x, y) for _, _, _, x, y in z.tile_nodes(d)]: s.nodes[d, x, y] = NS(kind="tile", d=d, x=x, y=y)
            for x in range(1, z.vecs + 1): s.nodes[d, x, z.vec_y] = NS(kind="vec", d=d, x=x, y=z.vec_y)
            first = {(p.xm, p.ym): U.unpack_record("eng_const", p.data)["first"] for p in t.setup_of(d) if p.kind == "REC"}
            for h, (x, y) in enumerate(z.engine): s.nodes[d, x, y] = NS(kind="eng", d=d, x=x, y=y, h=h, act=np.zeros((z.act_words, 128), np.uint8),
                    scale=np.zeros((z.act_words, 8), np.uint8), cho=[], first=first[1 << x, 1 << y])      # the only constant that differs from stack to stack
            s.nodes[d, *z.ctl] = NS(kind="ctl", d=d, x=z.ctl[0], y=z.ctl[1])
        for n in s.nodes.values(): n.id, n.cnt, n.queue, n.busy = (n.d, n.x, n.y), [0] * 64, [], []
        s.weights, s.rec = {}, [(e, U.pack_entry(e)) for e in t.entries]
        s.log = NS(reads=[], writes=[], act=[], flash=[], choices=[], tokens=[], order=[], traffic=[])
        s.trace, s.turn = trace, {}                                     # turn: words of a collector are used in turn, per engine and port

    # -- what a record may do
    def get(s, d, h, a, n):
        s.log.reads.append((s.step, s.no, s.at, d, h, int(a), int(n)))
        if s.trace and s.at[2] == s.z.vec_y: s.ask("VEC", d, h, a, n)   # where a word goes in the RAM is up to the program
        return s.m.get(d, h, int(a), int(n))

    def put(s, d, h, a, b):
        s.out.append((d, h, int(a), np.ascontiguousarray(b).view(np.uint8).ravel().copy()))

    # -- packets of a record on a node, only with trace = True
    def ask(s, kind, d, h, a, n, to=None, place=None, members=0, group=None):
        """requests for n units from unit a on, one field per block. to = (xm, ym) of those who get the answer; place(k, w): address of the first answer to
        field k, whose first word is word w of the run; group(k): number of the group"""
        if not s.trace: return
        z, first, end, k = s.z, int(a) >> 2, int(a) + n - 1 >> 2, 0
        w = first
        to = to or (1 << s.at[1], 1 << s.at[2])
        while w <= end:
            m, b = min(end, w | 15), w >> 4
            s.tr.ask.append(NS(port=(d, int(h), int(z.port(b))), word=int(z.place(b)) << 4 | w & 15, words=m - w + 1, kind=kind, xm=to[0], ym=to[1],
                    place=place(k, w - first) if place else None, members=members, gidx=group(k) if members else 0, conv=0,
                               data=s.m.get(d, int(h), w * 4, (m - w + 1) * 4).copy()))
            w, k = m + 1, k + 1

    def leave(s, node, kind, f):
        """what leaves the node at the end of a record: words of 256 bytes (engine: quarters of 64 bytes) and the ADD"""
        z, tr = s.z, s.tr
        if kind == "eng_layer":                                         # in the order token, group, channel; the words of a collector are used in turn
            for d, h, a, b in s.out:
                for i in range(0, len(b), 64):
                    u = a + i // 64
                    p = int(z.port(u >> 6))
                    if u & 3 == 0: s.turn[node.id, d, h, p] = s.turn.get((node.id, d, h, p), -1) + 1
                    tr.hwq.append(NS(port=(d, h, p), word=int(z.place(u >> 6)) << 4 | u >> 2 & 15, quarter=u & 3, coll=node.d * z.H + node.h,
                            cplace=s.turn[node.id, d, h, p] % 16, single=0, data=b[i:i + 64]))
        else:
            words = {}
            for d, h, a, b in s.out:
                for i in range(0, len(b), 64): words.setdefault((d, h, a + i // 64 >> 2), {})[a + i // 64 & 3] = b[i:i + 64]
            for (d, h, w), q in words.items():
                assert len(q) == 4, "a word is not written as a whole"
                # own place at the port: one per tile (5.5, the same numbers in every mesh), four per vector tile (free choice), other die: free choice
                own = None
                if node.kind == "tile" and d == node.d: h0, c, p = s.where(node.x, node.y); own = 32 * h0 + 8 * p + c
                tr.hwr.append(NS(port=(d, h, int(z.port(w >> 4))), word=int(z.place(w >> 4)) << 4 | w & 15, place=own, far=int(d != node.d),
                        data=np.concatenate([q[k] for k in range(4)])))
        if f.get("add_val"): tr.add = [NS(xm=f["add_xm"], ym=f["add_ym"], far=k, counter=f["add_cnt"], value=f["add_val"])
                for k in ([0, 1] if f["add_far"] == 2 else [f["add_far"]])]

    # -- a step
    def play(s, n):
        s.step = n
        for e in s.t.entries[-1:]: assert e["last"]
        wire = [i for i in range(len(s.rec))]
        flying = []                                                     # records that have started and not ended, ADDs on their way
        while True:
            # the controller sends in the order of the table and waits for a place
            while wire:
                e = s.rec[wire[0]][0]
                to = [s.nodes[d, x, y] for d in range(s.z.D) for x in range(10) if e["xm"] >> x & 1 for y in range(17) if e["ym"] >> y & 1]
                room = s.z.queues[U.CLASS[e["kind"]]][e["queue"]]
                if any(len(q.queue) + len(q.busy) >= room for q in to): break
                f = U.at_step(e, n)
                for q in to: q.queue.append((wire[0], e["kind"], f))
                wire.pop(0)
            can = [("run", q) for q in s.nodes.values() if q.queue and s.may_start(q)] + [("end", i) for i in range(len(flying))]
            if not can: break
            what, x = can[0] if s.r is None else s.r.choice(can)
            if what == "run":
                no, kind, f = x.queue.pop(0)
                x.busy.append(no)
                s.no, s.at, s.out = no, x.id, []
                if s.trace:
                    s.tr = NS(step=n, no=no, node=x.id, kind=kind, rec=U.pack_record(kind, f).to_bytes(64, "little"), ask=[], hwr=[], hwq=[], act=[], cho=[],
                            event=[], flash=[], add=[])
                    s.log.traffic.append(s.tr)
                s.log.order.append((n, no, x.id))
                after = getattr(s, kind)(x, f)
                if s.trace: s.leave(x, kind, f)
                flying.append(("store", x, no, f, s.out, after))
            else:
                k, node, no, f, out, after = flying.pop(x)
                if k == "store":                                        # everything is stored, then the node counts
                    for d, h, a, b in out:
                        s.m.put(d, h, a, b)
                        s.log.writes.append((n, no, node.id, d, h, a, b))
                    if after: after()
                    node.busy.remove(no)
                    for d in range(s.z.D):
                        if f.get("add_val", 0) and (f["add_far"] == 2 or (d != node.d) == (f["add_far"] == 1)):
                            to = [s.nodes.get((d, i, j)) for i in range(10) if f["add_xm"] >> i & 1 for j in range(17) if f["add_ym"] >> j & 1]
                            flying += [("add", q, no, f, None, None) for q in to if q]
                else: node.cnt[f["add_cnt"]] = node.cnt[f["add_cnt"]] + f["add_val"] & 0xFFFF
        assert not wire and not any(q.queue
                for q in s.nodes.values()), f"step {n} stands still: {len(wire)} records are not sent, waiting: {[(q.id, q.queue[0][0]) for q in s.nodes.values() if q.queue]}"
        assert all(s.nodes[d, *s.z.ctl].cnt[s.t.end[0]] == (n + 1) * s.t.end[1] & 0xFFFF for d in range(s.z.D)), "the counter for the end of the step is wrong"

    def may_start(s, q):
        no, kind, f = q.queue[0]
        ok = lambda c, v: U.signed16(q.cnt[c] - v) >= 0
        if not ok(f.get("wait_cnt", 0), f.get("wait_val", 0)) or not ok(f.get("wait2_cnt", 0), f.get("wait2_val", 0)): return False
        if q.kind == "eng" and kind == "eng_layer": return sum(c[-1] for c in q.cho) >= f["lasts"]      # the sums begin when all choices of the layer are there
        return True

    # -- attention tile
    def where(s, x, y): return next((h, c, p) for h, c, p, i, j in s.z.tile_nodes(0) if (i, j) == (x, y))

    def tile_mat(s, node, f):
        z, (h, c, p) = s.z, s.where(node.x, node.y)
        x = z.mat_share(f, node.d, h, c, p)
        if x is None: return
        mi, fs, T = x
        beats, outs = f["beats1"] + 1, f["outs"]
        w = s.get(node.d, h, (f["base"] // BLOCK + mi * f["bstep"]) * BLOCK, outs * beats).reshape(outs, beats * 64)
        if s.trace: s.ask_matrix(node, f, h, c, p, mi, fs, T)
        d, ht, v = z.cut(T)
        if f["keep"]: X = node.bank[f["bank"]]                          # still there
        else: X = np.stack([s.get(node.d, k, f["xbase"] + l * f["xstep"] + fs * f["xshare"], beats) for k, l in zip(ht, v)])
        node.bank = {**getattr(node, "bank", {}), f["bank"]: X}
        y = (E4[w] @ E4[X].T).T                                         # [rows, outputs], units of 2^-18, exact
        b = round_out(np.rint(y).astype(np.int64), 18, f["rexp"], f["e4"]).reshape(len(T), -1)
        for r in range(len(T)):
            for i in range(0, b.shape[1], 256):                         # word w = outputs 128 w .. in BF16, 256 w .. in E4M3
                for dd in range(z.D) if f["both"] else [d[r]]: s.put(dd, ht[r], f["dest"] + v[r] * f["tstep"] + fs * f["lstep"] + i // 64, b[r, i:i + 256])

    def ask_matrix(s, node, f, h, c, p, mi, fs, T):
        """group reads of a matrix record, 6.4: weights by all rectangles of the half, operands by all tiles of the die that work on this set"""
        z, gx, gy, beats, tag = s.z, 1 << f["gx"], 1 << f["gy"], f["beats1"] + 1, f["tag"]
        gn = z.rect(c, p, gx, gy)[1]
        rows = lambda ok, hs: sum(1 << y for hh in hs for q, y in enumerate(z.tile_y[hh]) if ok(q))
        A = U.R.ADDR
        s.ask("BLK", node.d, h, (f["base"] // BLOCK + mi * f["bstep"]) * BLOCK, f["outs"] * beats,
                (sum(2 << k for k in range(z.cols) if k % gx == mi % gx), rows(lambda q: q % gy == mi // gx, [h])),
              lambda k, w: U.put_bits(A["BLK"], word=0, seq=(tag & 3) << 5 | k & 31, chm=1, g=1), U.rects_at_work(z, f),
              lambda k: 2 << 13 | mi << 7 | (tag & 3) << 5 | k & 31)
        if f["keep"]: return
        wide = z.cols // gx
        to = (sum(2 << k for k in range(z.cols) if k // gx == gn % wide), rows(lambda q: q // gy == gn // wide, range(z.H)))
        lay = 0 if beats == 1 else 1 if beats == 2 else 2
        per = 4 >> lay
        d, ht, v = z.cut(T)
        half = z.lg - z.half                                            # bits of the row without the half
        # row code from the row itself, set from the token of the row: with own = 1 on two dies rows r and r + 64 have the same low bits of the line
        code = z.cut(np.arange(len(T)))[2]
        assert mi < 32 and beats <= 128                                 # 5 bits of a share, 2 bits of a piece + 1 (0 = weights)
        for r in range(0, len(T), per):
            ln, row, set_ = int(v[r]) & (1 << half) - 1, int(ht[r]) << half | int(code[r]), int(T[r]) >> z.lg
            s.ask("OPR", node.d, ht[r], f["xbase"] + v[r] * f["xstep"] + fs * f["xshare"], beats if lay == 2 else 4, to if f["xshare"] == 0 else None,
                  lambda k, w: U.put_bits(A["OPR"], word=4 * w, row=row, bank=f["bank"], lay=lay), z.H * gx * gy if f["xshare"] == 0 else 0,
                  lambda k: 1 << 14 | k + 1 << 12 | (tag & 3) << 10 | set_ << 6 | ln)

    def tile_att(s, node, f):
        z, (h, c, p) = s.z, s.where(node.x, node.y)
        table = s.m.table[node.d, h]
        assert f["chosen"] and f["srca"] and f["causal"] and not (f["srcb"] or f["chains"] or f["p1"] or f["kconv"] or f["kevery"]) and (f["kesize"],
                f["beats1"], f["voff"], f["outs"], f["unit"]) == (4, 3, 1, 192, 4), "today's tile cannot do this"
        q = f["q1"] + 1
        for ch in z.att_share(f, node.d, c, p, lambda n: table[n] is not None and table[n].live):
            req, on = table[ch["rho"]], np.flatnonzero(ch["head"] >= 0)
            tau, v = int(ch["tau"][on[0]]), int(ch["line"][on[0]])
            assert (ch["tau"][on] == tau).all()
            kb, n1 = U.line_units(f["beats1"] + 1), f["outs"] * (1 if f["e4"] else 2)
            vb = U.line_units(ceil(n1, 64))
            Q = np.stack([s.get(node.d, h, f["qbase"] + v * f["qstep"] + j * kb, f["beats1"] + 1) for j in ch["head"][on]])
            own = req.len + tau                                         # the token's own entry, the last one it sees
            A = U.R.ADDR
            for r, j in zip(on, ch["head"][on]): s.ask("OPR", node.d, h, f["qbase"] + v * f["qstep"] + j * kb, f["beats1"] + 1, None, lambda k,
                    w: U.put_bits(A["OPR"], word=4 * w, row=int(r) + ch["chain"] * (z.rows >> f["chains"]), bank=f["bank"], lay=2))
            s.ask("BLK", node.d, h, f["list"] + v * f["listep"] + 4 * ch["g"] * f["lgstep"], ceil(f["top"] * 8, 64), None, lambda k,
                    w: U.put_bits(A["BLK"], word=w & 15, chm=1 << ch["chain"], lst=1))
            items = s.get(node.d, h, f["list"] + v * f["listep"] + 4 * ch["g"] * f["lgstep"], ceil(f["top"] * 8, 64)).view("<u8")[:f["top"]]
            base = (req.base + (f["koff"] + ch["g"] * f["kstep"]) * req.cap) * BLOCK
            blocks, lens = [], []
            for u in (items & (1 << 21) - 1).tolist():
                if u << f["unit"] > own: continue                       # behind its own entry: nothing is read
                s.ask("BLK", node.d, h, base + (u << f["unit"]) * f["kesize"], f["kesize"] << f["unit"], None, lambda k,
                        w: U.put_bits(A["BLK"], word=0, seq=(len(blocks) + k) % 32, chm=1 << ch["chain"]))
                blocks.append(s.get(node.d, h, base + (u << f["unit"]) * f["kesize"], f["kesize"] << f["unit"]).reshape(16, 256))
                lens.append(min(own + 1 - (u << f["unit"]), 16))
            o, _ = ATT.attend(Q, blocks, lens, f["c"], f["k"])          # BF16 [heads, values]
            o = o.astype(np.int64)
            if f["e4"]: b = bf16_e4m3(o, f["rexp"])
            else: b = b2(np.where(o & 0x7F80, o + (f["rexp"] << 7), 0)).reshape(len(o), -1)
            for i, j in enumerate(ch["head"][on]):
                x = np.concatenate([b[i], np.zeros(vb * 64 - n1, np.uint8)])
                for dd in range(z.D) if f["both"] else [node.d]: s.put(dd, h, f["dest"] + v * f["tstep"] + int(j) * vb + ch["part"] * f["lstep"], x)

    # -- vector tile
    def vec_run(s, node, f):
        prog, tok, flags, par, at = U.unpack_args(f)
        c = U.unpack_par(prog, s.get(node.d, 0, par, 4))
        lines = U.groups_of(s.z, tok, node.d, node.x - 1)
        n = 1 << s.z.low
        return getattr(s, "prog_" + prog)(node, NS(**c), NS(**at), flags, [(h, v + np.arange(n)) for h, v in lines])

    def lines(s, d, h, base, v, step, units, lstep=0, pieces=1):
        """lines v of a region, [tokens, bytes]; pieces of a line one after the other. Whole words are read."""
        n = len(v)
        out = np.zeros((n, pieces, units * 64), np.uint8)
        for i in range(pieces):
            a = base + int(v[0]) * step + i * lstep
            if step < 4:
                b = s.get(d, h, a, step * n).reshape(n, step * 64)
                out[:, i] = b[:, :units * 64]
            else:
                for k in range(n): out[k, i] = s.get(d, h, a + k * step, U.up(units, 4))[:units * 64]
        return out.reshape(n, -1)

    def store(s, d, h, base, v, step, b):
        """lines v, whole words, the rest of a line is zero"""
        b = np.ascontiguousarray(b).view(np.uint8).reshape(len(v), -1)
        line = np.zeros((len(v), U.line_units(ceil(b.shape[1], 64)) * 64 if step >= 4 else step * 64), np.uint8)
        line[:, :b.shape[1]] = b
        if step < 4: s.put(d, h, base + int(v[0]) * step, line)
        else:
            for k in range(len(v)): s.put(d, h, base + (int(v[0]) + k) * step, line[k])

    def request(s, d, h, v, q):
        """[(request entry or None, tau, position)] of lines v"""
        out = []
        for u in s.z.slot(v):
            rho, tau = divmod(int(u), q)
            r = s.m.table[d, h][rho] if rho < s.z.requests else None
            out.append((r, tau, r.len + tau) if r is not None and r.live else (None, tau, 0))
        return out

    def result(s, d, h, base, v, c):
        """numbers in BF16 that tiles have made, pieces side by side"""
        x = s.lines(d, h, base, v, c.tstep, ceil(c.outs * 2, 64), c.lstep, c.pieces)
        return u2(x).reshape(len(v), c.pieces, -1)[:, :, :c.outs].reshape(len(v), -1)

    def gains(s, d, a, n): return u2(s.get(d, 0, a, U.up(ceil(2 * n, 64), 4)))[:n]

    def prog_embed(s, node, c, at, flags, groups):
        d = node.d
        for h, v in groups:
            T = s.z.token(h, v)
            num = s.get(d, 0, at.numbers, U.up(ceil(s.z.tokens * 4, 64), 4)).view("<u4")[T] & 0xFFFFF
            live = [r is not None for r, _, _ in s.request(d, h, v, c.q)]
            b = np.zeros((len(v), c.D * 2), np.uint8)
            for k in np.flatnonzero(live): b[k] = s.get(d, 0, at.table + int(num[k]) * c.tstep, ceil(c.D * 2, 64))[:c.D * 2]
            s.store(d, h, at.out, v, c.rstep, b)

    def prog_forward(s, node, c, at, flags, groups):
        d, sent = node.d, []
        gain = s.gains(d, at.gain, c.D)
        for h, v in groups:
            T = s.z.token(h, v)
            r = u2(s.lines(d, h, at.r, v, c.rstep, ceil(c.D * 2, 64))).reshape(len(v), -1)[:, :c.D]
            if c.nadd:
                x = ENG.bf16(r)
                if c.per_stack:
                    ch = s.lines(d, h, at.choices, v, c.cstep, ceil(c.k, 8)).view("<i8").reshape(len(v), -1)[:, :c.k]
                    stack = np.where(ch >> 45 & 1, (ch >> 16 & 0x7FF) // c.per_stack, -1)
                for i in range(c.nadd):                                 # stacks 0, 1 .., slices 0, 1 ..: always the same order
                    on = (stack == i).any(1) if c.per_stack else np.ones(len(v), bool)
                    for k in np.flatnonzero(on):
                        y = u2(s.get(d, h, at.add + int(v[k]) * c.atstep + i * c.astride, ceil(c.D * 2, 64)))[:c.D]
                        x[k] = ENG.add(x[k], ENG.bf16(y))
                r = to_bf16(x)
            if flags & U.FLAG["store"]: s.store(d, h, at.r_out, v, c.rstep, b2(r))
            e8, sc, c4 = VEC.norm_rope(VEC.from_bf16(r), np.broadcast_to(gain, r.shape), (c.deps_e, c.deps_m))
            s.store(d, h, at.x, v, c.xstep, e8.astype(np.uint8))
            if flags & U.FLAG["act"]:                                   # a word of the store: 128 codes and a scale per 16 of them
                codes, scales = c4.reshape(len(v), -1, 128).astype(np.uint8), sc.reshape(len(v), -1, 8).astype(np.uint8)
                sent.append((T, codes, scales))
                if s.trace: s.tr.act += [NS(word=c.abase + int(x) * c.alen + i, codes=codes[k, i], scales=scales[k, i])
                        for k, x in enumerate(T) for i in range(c.D // 128)]
        def arrive():                                                   # ACT packets: 128 activations each, to the engines of both dies
            for e in s.nodes.values():
                if e.kind != "eng": continue
                for T, codes, scales in sent:
                    for k, x in enumerate(T):
                        a = c.abase + int(x) * c.alen
                        e.act[a:a + codes.shape[1]], e.scale[a:a + codes.shape[1]] = codes[k], scales[k]
                        s.log.act.append((s.step, no, node.id, e.id, a, codes.shape[1]))
        no = s.no
        return arrive if sent else None

    def prog_rope(s, node, c, at, flags, groups):
        d, L = node.d, 256
        gq, gk = s.gains(d, at.gain_q, L), s.gains(d, at.gain_k, L)
        for h, v in groups:
            q = s.result(d, h, at.yq, v, NS(pieces=c.qpieces, outs=c.qouts, tstep=c.qtstep, lstep=c.qlstep))[:, :c.heads * L]
            k = s.result(d, h, at.yk, v, NS(pieces=c.kpieces, outs=c.kouts, tstep=c.ktstep, lstep=c.klstep))[:, :L]
            out = np.zeros((len(v), c.heads * L), np.uint8)
            for i, (r, tau, pos) in enumerate(s.request(d, h, v, c.q)):
                if r is None: continue                                  # no request: the queries are zeros, no entry is written
                cs = VEC.angles(pos, s.m.freq)
                norm = lambda y, g: VEC.norm_rope(VEC.from_bf16(y), np.broadcast_to(g, y.shape), (c.deps_e, c.deps_m), cos=cs[0], sin=cs[1])[0].astype(np.uint8)
                out[i] = norm(q[i].reshape(c.heads, L), gq).ravel()
                s.put(d, h, (r.base + at.koff * r.cap) * BLOCK + pos * c.kesize, norm(k[i][None], gk))
            s.store(d, h, at.q, v, c.qstep, out)

    def prog_relay(s, node, c, at, flags, groups):
        d, n = node.d, c.pieces * c.outs
        g = s.gains(d, at.gain, n) if at.gain else None
        for h, v in groups:
            live = np.array([r is not None for r, _, _ in s.request(d, h, v, c.q)])
            y = np.zeros((len(v), n), np.int64)
            for k in np.flatnonzero(live): y[k] = s.result(d, h, at.y, v[k:k + 1], c)[0]
            y = VEC.from_bf16(y)
            y = np.where(y & 0x7F800, y + (c.exp << 11), 0)
            x = VEC.norm_rope(y, None if g is None else np.broadcast_to(g, y.shape), (c.deps_e, c.deps_m), plain=g is None)[0].astype(np.uint8)
            b = np.zeros((len(v), c.pieces, c.xlstep * 64), np.uint8)
            b[:, :, :c.outs] = x.reshape(len(v), c.pieces, c.outs)
            s.store(d, h, at.x, v, c.xstep, b)

    def prog_choose(s, node, c, at, flags, groups):
        d, sent = node.d, []
        bias = s.get(d, 0, at.bias, U.up(ceil(c.experts * 4, 64), 4)).view("<i4")[:c.experts]
        for h, v in groups:
            lg = s.result(d, h, at.logits, v, c)[:, :c.experts]
            pick, gate = VEC.route(VEC.from_bf16(lg), bias.astype(np.int64), c.k)
            live = np.array([r is not None for r, _, _ in s.request(d, h, v, c.q)])
            T = s.z.token(h, v)
            item = gate.astype(np.uint64) | pick.astype(np.uint64) << np.uint64(16) | np.arange(c.k).astype(np.uint64) << np.uint64(27) | T[:,
                    None].astype(np.uint64) << np.uint64(32) | np.uint64(1 << 45)
            item = np.where(live[:, None], item, np.uint64(0))
            s.store(d, h, at.choices, v, c.cstep, item.astype("<u8"))
            sent += [(int(T[k]), i, int(pick[k, i]), int(gate[k, i])) for k in np.flatnonzero(live) for i in range(c.k)]
        no = s.no
        # whole tokens in a packet, `last` with the last choice. Choice 0 of every packet names the sender by its token; nothing to send: a packet with sender
        # and mark alone
        if s.trace:
            c8 = lambda T, i, e, g, last: U.put_bits(U.R.FIELD64["CHO choice"], gate=g, expert=e, slot=i, token=T, last=int(last), valid=1)
            x, n = [c8(*q, i == len(sent) - 1) for i, q in enumerate(sent)], c.k * U.tokens_per_packet(c.k)
            s.tr.cho = [x[i:i + n] for i in range(0, len(x), n)] or [[U.put_bits(U.R.FIELD64["CHO choice"], token=U.sender(s.z, d, node.x - 1), last=1)]]
        # the last choice of a sender carries the mark; a sender without a token sends a mark alone
        def arrive():
            for e in s.nodes.values():
                if e.kind != "eng": continue
                e.cho += [(*x, i == len(sent) - 1) for i, x in enumerate(sent)] or [(None, 0, 0, 0, True)]
            s.log.choices.append((s.step, no, node.id, sent))
        return arrive

    def prog_sample(s, node, c, at, flags, groups):
        d, said = node.d, []
        assert at.step == s.step & 0xFFFF, "the event would carry another step"
        for h, v in groups:
            lg = s.result(d, h, at.logits, v, c)[:, :c.vocab]
            best = VEC.value(lg).argmax(1)                              # of equal ones the lowest number
            num = s.get(d, 0, at.numbers, U.up(ceil(s.z.tokens * 4, 64), 4)).view("<u4")
            for i, (r, tau, _) in enumerate(s.request(d, h, v, c.q)):
                T = int(s.z.token(h, v[i]))
                good = tau + 1 < c.q and int(num[int(s.z.token(h, s.z.line(d, s.z.slot(v[i]) + 1)))] & 0xFFFFF) == int(best[i])
                s.log.tokens.append((s.step, s.no, node.id, T, int(best[i]) if r is not None else 0, int(good and r is not None)))
                said.append(U.put_bits(U.R.EV_TOKEN, token=int(best[i]) if r is not None else 0, slot=T, accepted=int(good and r is not None)))
        if s.trace:                                                     # events of type 2, 13 tokens each, to the controller of the own die
            for i in range(0, len(said), 13):
                w = [U.put_bits(U.R.EVENT[:4], type=2, x=node.x, y=node.y, die=d), 0, at.step << 10] + (said[i:i + 13] + [0xFFFFFFFF] * 13)[:13]
                s.tr.event.append(b"".join(int(k).to_bytes(4, "little") for k in w))

    # -- expert engine
    def eng_layer(s, node, f):
        z, t, c = s.z, s.t, s.t.consts
        st, first = z.H * node.d + node.h, node.first
        assert not f["climg"] and not f["climu"], "limits of gate and up are not played: neither tb/vec/ref.py nor today's circuit (swiglu) knows them"
        n, marks = 0, 0
        while marks < f["lasts"]: marks += node.cho[n][-1]; n += 1
        cho, node.cho = node.cho[:n], node.cho[n:]
        by = {}
        for T, slot, e, g, _ in cho:
            if T is not None: by.setdefault(e, []).append((T, slot, g))
        D, down = t.D, {}
        hid = D // 128
        sg = lambda x: x - 64 if x > 31 else x
        ei, eo, ed = (sg(c["exp"] >> k & 63) for k in (0, 6, 12))
        for ch in range(z.nch):
            if c["nf"] and s.trace: s.tr.flash += [NS(channel=ch, lane=lane, page=f["page"], pages=c["nf"] * sum(t.shape_e["pages"])) for lane in range(4)]
            if s.trace: s.tr.tokens = {e - first: len(who) for e, who in sorted(by.items()) if first <= e < first + c["nf"] + c["nr"]}
            if c["nf"]: s.log.flash += [(s.step, s.no, st, ch, lane, f["page"], c["nf"] * sum(t.shape_e["pages"])) for lane in range(4)]
        assert all(slot <= c["ktop"] for _, slot, _, _, _ in cho), "a token has more choices than eng_const says"
        for e, who in sorted(by.items()):
            if not first <= e < first + c["nf"] + c["nr"]: continue
            key = st, f["page"], f["res"], e
            if key not in s.weights: s.weights[key] = expert_weights(t, s.m, st, f["page"], f["res"], e - first, c)
            gate, up_, dn = s.weights[key]
            a = np.array([f["abase"] + T * 64 for T, _, _ in who])
            x, sx = (np.stack([m[i:i + hid] for i in a]).reshape(len(a), -1).astype(np.int64) for m in (node.act, node.scale))
            g, u = (M4.matmul64(*w, x, sx).reshape(len(a), -1, 16) for w in (gate, up_))
            sa, act = VEC.swiglu(g, u, ei, eo)
            y = VEC.from_fixed(M4.matmul64(*dn, act.reshape(len(a), -1), sa), 20, 8, ed)
            for (T, slot, gt), row in zip(who, y): down[T, slot] = gt, row
        for T in sorted({T for T, _ in down}):
            slots = sorted(k for q, k in down if q == T)
            v = ENG.reduce(np.array([down[T, k][0] for k in slots]), np.stack([down[T, k][1] for k in slots]))
            d, h, ln = (int(i) for i in z.cut(T))
            s.put(d, h, f["sbase"] + ln * f["sstep"] + st * f["kstep"], b2(to_bf16(v.view(np.float32))))
            s.log.act.append((s.step, s.no, node.id, None, f["abase"] + T * 64, hid))


def between_steps(t, m, tokens):
    """what the program of the controller does after a good step (play.c, requests()): accepted drafts, lengths, token numbers of the next step. tokens: {T:
    (number, accepted)}"""
    z, q = t.die, t.q
    for d in range(z.D):
        r = t.region("numbers")
        num = m.get(d, 0, r["base"], r["units"]).view("<u4")
        new = num.copy()
        for T, (x, _) in tokens.items():
            if z.cut(T)[0] == d: new[T] = x
        for h in range(z.H):
            for rho, e in enumerate(m.table[d, h]):
                if e is None or not e.live: continue
                T = [int(z.token(h, z.line(d, rho * q + i))) for i in range(q)]
                a = 1
                while a < q and tokens[T[a - 1]][1]: a += 1
                new[T[0]] = tokens[T[a - 1]][0]
                e.len, e.acc = e.len + a, a
                e.live = int(e.len + q <= e.cap << 10)
        m.put(d, 0, r["base"], new)


# ------------------------------------------------------------------------------------------------------------ traffic: what a test bench of one node needs. log
# = run(.., trace=True)
# A record on a node: .rec (64 bytes, comes in), .ask (request fields: port (die, half, port), word, words, kind of the answer, xm, ym, place = addr of the
# first answer or None = free choice, members, gidx, data = the answer), .hwr (words out), .hwq (quarters out),
# .act, .cho, .event (packets out), .flash (pages read), .tokens (engine: expert of the stack -> number of its tokens), .add (ADDs out).
# These are all packets of the mesh. A memory node also serves its flash channel and the controller: link_traffic(), ctl_memory(), beside(). Order inside a list
# = the order of the formulas; a circuit may choose another one, except .act before .cho, .hwq and the last choice.
def tile_traffic(log, step, d, x, y): return sorted((r for r in log.traffic if (r.step, *r.node) == (step, d, x, y)), key=lambda r: r.no)
def vec_traffic(log, step, d, x, y): return tile_traffic(log, step, d, x, y)
def eng_traffic(log, step, d, x, y): return tile_traffic(log, step, d, x, y)


def eng_inputs(t, log, step, no):
    """engine adapter: .act and .cho (record, sender, packet) that reach every engine of both dies for the eng_layer record `no`: from all vector tiles, in any
    order between senders; of one sender .act before .cho.
    A packet carries no layer: the counters keep the layers apart (soc.md 9; here counter ORDER)"""
    l = t.entries[no]["layer"]
    r = [r for r in log.traffic if r.step == step and t.entries[r.no]["layer"] == l]
    return NS(act=[(q.no, q.node, p) for q in r for p in q.act], cho=[(q.no, q.node, p) for q in r for p in q.cho])


def port_traffic(t, log, step, d, h, p, no=None):
    """memory node: .ask (record, asker, field) as they may come in, .send one answer per single field or complete group: (field, number of askers), .hwr and
    .hwq (record, sender, word). no: only one record"""
    me, out = (d, h, p), NS(ask=[], send=[], hwr=[], hwq=[])
    groups = {}
    for r in log.traffic:
        if r.step != step or no is not None and r.no != no: continue
        for f in r.ask:
            if f.port != me: continue
            out.ask.append((r.no, r.node, f))
            if not f.members: out.send.append((r.no, f, 1)); continue
            g = groups.setdefault((r.no, f.gidx, f.word), [])
            assert not g or (g[0].word, g[0].words, g[0].place, g[0].xm, g[0].ym, g[0].members) == (f.word, f.words, f.place, f.xm, f.ym,
                    f.members), "members of a group ask for different things"
            g.append(f)
        out.hwr += [(r.no, r.node, w) for w in r.hwr if w.port == me]
        out.hwq += [(r.no, r.node, w) for w in r.hwq if w.port == me]
    for (no, gidx, _), g in groups.items():
        assert len(g) == g[0].members, f"record {no}: a group of {g[0].members} got {len(g)} requests"
        out.send.append((no, g[0], len(g)))
    return out


def link_traffic(t, log, step, d, h, p, no=None):
    """memory node: what the flash channel of its port wants over the link between the two (soc.md 11.2, first word at the lowest place of the port, 256 bytes
    each). None of it goes over the mesh, port_traffic does not know it.
    .residents (record, first word, words, times): experts that stay in HBM, once for every lot of tokens (eng_rows of a channel), only experts that a token has
    chosen; .down (record, writes, reads) of 64 bytes: the results of every choice go into the store and come back for the sum;
    .ring (record, words written, words read), both at most: a part is written only if it comes before its tokens or has more tokens than a lot, so the numbers
    depend on time. The other records of traffic do not"""
    z, c, words, out = t.die, t.consts, shape_of(t.consts)["beats"], NS(residents=[], down=[], ring=[])
    for r in log.traffic:
        if r.step != step or r.kind != "eng_layer" or r.node != (d, *z.engine[h]) or no is not None and r.no != no: continue
        f, lots = U.unpack_record("eng_layer", int.from_bytes(r.rec, "little")), {e: ceil(n, z.eng_rows) for e, n in r.tokens.items()}
        for e, n in lots.items():
            at = f["res"] + (e - c["nf"]) * sum(words)
            if e >= c["nf"]: out.residents += [(r.no, at, words[0], n), (r.no, at + words[0], words[1], n)]
        terms = sum(r.tokens.values()) * t.shape_e["grps"][1]
        out.down.append((r.no, terms, terms))
        out.ring.append((r.no, c["nf"] * sum(words), sum(n for e, n in lots.items() if e < c["nf"]) * sum(words)))
    return out                                                          # every channel of a stack gets the same: an expert lies in equal parts on all of them


def ctl_memory(t, follow=True, start=False):
    """what the controller of a die itself does in its half 0 in every step: [(first unit, units, write, what)]. It reads the entries as they are sent and
    writes the token numbers of the next step; start: what comes before the first step"""
    n, r = len(t.entries), {k: t.region(k) for k in ("image", "numbers", "requests")}
    out = [(r["image"]["base"], 2, 0, "head")] + ([(r["image"]["base"] + 2 * (1 + n), 2 * len(t.setup), 0, "setup")] if t.setup
            else []) + ([(r["requests"]["base"], r["requests"]["units"], 0, "requests")] if follow else []) if start else []
    return out + [(r["image"]["base"] + 2, 2 * n, 0, "entries")] + ([(r["numbers"]["base"], r["numbers"]["units"], 1, "numbers")] if follow else [])


def beside(t, log, step=0):
    """bytes of a step that are not in totals(): {(die, half, port): {what: bytes}}"""
    z, out = t.die, {}
    for d in range(z.D):
        for h in range(z.H):
            for p in range(z.ports):
                x = link_traffic(t, log, step, d, h, p)
                o = out[d, h, p] = {"residents read": 256 * sum(n * k for _, _, n, k in x.residents), "down written": 64 * sum(a for _, a, _ in x.down),
                        "down read": 64 * sum(b for _, _, b in x.down),
                                    "ring written, at most": 256 * sum(a for _, a, _ in x.ring), "ring read, at most": 256 * sum(b for _, _, b in x.ring),
                                    "controller reads": 0, "controller writes": 0}
                for a, n, w, _ in ctl_memory(t) if h == 0 else []: o["controller writes" if w else "controller reads"] += 64 * sum(int(z.port(u >> 6)) == p
                        for u in range(a, a + n))
    return out


def ctl_traffic(t, log, step):
    """controller: records out in the order of the table: (number, xm, ym, queue, 64 bytes), events in"""
    seen, out = set(), []
    for r in sorted((r for r in log.traffic if r.step == step), key=lambda r: r.no):
        if r.no not in seen: seen.add(r.no); e = t.entries[r.no]; out.append((r.no, e["xm"], e["ym"], e["queue"], r.rec))
    return NS(records=out, events=[(r.no, r.node, e) for r in log.traffic if r.step == step for e in r.event])


def request_packets(fields):
    """number of REQ packets if every packet waits for the next fields: up to one field per column, all to the same row of ports and with the same extra bits"""
    n, use = 0, None
    for f in fields:
        key = f.port[:2], f.row, f.xm, f.ym, f.kind, f.conv, f.members
        if use is None or use[0] != key or f.col in use[1]: n, use = n + 1, (key, set())
        use[1].add(f.col)
    return n


def totals(t, log, step=0):
    """traffic of a step: {kind of node: {what: number}} and the bytes that every port reads and writes"""
    z, out, ports = t.die, {}, {}
    for r in log.traffic:
        if r.step != step: continue
        for f in r.ask: x, y = z.port_node(f.port[1], f.port[2]); f.col, f.row = x, y
        k = r.kind if r.kind != "vec_run" else U.unpack_args(U.unpack_record(r.kind, int.from_bytes(r.rec, "little")))[0]
        o = out.setdefault(k, dict.fromkeys(("records", "fields", "REQ", "words in", "HWR", "HWQ", "ACT", "CHO", "events", "ADD"), 0))
        for n, v in (("records", 1), ("fields", len(r.ask)), ("REQ", request_packets(r.ask)), ("words in", sum(f.words for f in r.ask)), ("HWR", len(r.hwr)),
                ("HWQ", len(r.hwq)), ("ACT", len(r.act)), ("CHO", len(r.cho)), ("events", len(r.event)), ("ADD", len(r.add))): o[n] += v
    for d in range(z.D):
        for h in range(z.H):
            for p in range(z.ports):
                x = port_traffic(t, log, step, d, h, p)
                ports[d, h, p] = 256 * sum(f.words for _, f, _ in x.send), 256 * len(x.hwr) + 64 * len(x.hwq)
    return out, ports


def run(t, mem, steps=1, order=None, first=0, follow=True, trace=False):
    """plays steps; -> log. follow: between two steps lengths and token numbers move on as the controller does it; trace: keep all packets too (log.traffic)"""
    p = Play(t, mem, order, trace)
    for n in range(first, first + steps):
        if n == first:
            for q in p.nodes.values(): q.cnt = [0] * 64                 # the list `setup` does it
        p.play(n)
        if follow: between_steps(t, mem, {T: (x, ok) for s, _, _, T, x, ok in p.log.tokens if s == n})
    return p.log


if __name__ == "__main__":
    import argparse
    import time
    import mktable
    a = argparse.ArgumentParser()
    a.add_argument("model")
    a.add_argument("--waves", type=int, default=1)
    a.add_argument("--layers", type=int)
    a.add_argument("--steps", type=int, default=1)
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--orders", type=int, default=2)
    a.add_argument("--reuse", action="store_true")
    a.add_argument("--traffic", action="store_true")
    a = a.parse_args()
    t = mktable.make(a.model, "demo", a.waves, a.layers, a.reuse)
    data = random_data(a.model, a.seed)
    if a.traffic:
        log = run(t, load(t, data), 1, trace=True)
        out, ports = totals(t, log)
        print("on all nodes  " + " ".join(f"{k:>9s}" for k in next(iter(out.values()))))
        for k, o in out.items(): print(f"{k:13s} " + " ".join(f"{v:9d}" for v in o.values()))
        more = beside(t, log)
        for k, (r, w) in ports.items(): print(f"port {k}: {r} bytes read, {w} written over the mesh; beside it: "
                + ", ".join(f"{a} {b}" for a, b in more[k].items()))
        sys.exit()
    first = None
    for o in [None] + list(range(a.orders)):
        t0 = time.time()
        mem = load(t, data)
        log = run(t, mem, a.steps, o)
        got = {k: v.copy() for k, v in mem.half.items()}
        same = first is None or all((first[k] == got[k]).all() for k in got)
        first = first or got
        print(f"order {o}: {len(log.order)} records on nodes, {sum(len(w[-1]) for w in log.writes)} bytes written, {sum(r[-1] for r in log.reads) * 64} read, {len(log.tokens)} tokens, {time.time() - t0:.1f} s", "same memory" if same else "OTHER MEMORY")
        assert same
