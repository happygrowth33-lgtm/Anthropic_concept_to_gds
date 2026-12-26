#!/usr/bin/env python3
"""The reference of the compute die: plays a step table on real data and says for every record which bytes it writes where.

Written from soc.md sections 6 to 11, never from RTL. The numbers are the exact ones of the circuits: attention tile tb/attn/ref.py, expert engine tb/engine/ref_engine.py and tb/m4.py, vector unit tb/vec/ref.py.

  data = random_data(model, seed)            weights, gains, lists .. as plain arrays, not cut and not permuted
  mem  = load(table, data)                   the memory of all halves, the flash, request tables, as a loader would leave them
  log  = run(table, mem, steps, order=None)  plays the records; order = seed: records start, store and count in a random order that the counters allow. The result must not depend on it.

A record starts when its counters allow it; then it reads. All it stores must be there when its ADD arrives: `log.writes` holds (step, record, node, die, half, first unit, bytes), `log.reads` the same with a number of units.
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
    d = dict(model=m, seed=seed, embed=bf(r.normal(size=(V, D))), num=r.integers(0, V, (R, q)), len=r.integers(18, 180, R), freq=np.array(mktable.Maker(m, z).frequencies()), deps=(0, 0))
    per = 16 if e["weight"] == "fp4_16" else 32
    fp4 = lambda o, i: (M4.random_codes(r, (o, i)), M4.random_scales(r, (o, i // 16), 0x38, 0x48) if per == 16 else M4.mxfp4_scale(r.integers(6, 10, (o, i // 32)), 16))
    d.update({k: [] for k in ("ga", "gq", "gk", "gm", "wk", "wr", "bias", "old", "lists", "g", "u", "d")})
    for l in range(L):
        d["ga"].append(gain(D)); d["gq"].append(gain(key, 1.3)); d["gk"].append(gain(stored, 1.3)); d["gm"].append(gain(D))
        if a.get("q_rank"):
            for k, v in (("wqa", e4(a["q_rank"], D)), ("gr", gain(a["q_rank"])), ("wqb", e4(H * key, a["q_rank"])), ("woa", e4(a["out_groups"], a["out_rank"], H * val // a["out_groups"])), ("wob", e4(D, a["out_groups"] * a["out_rank"]))): d.setdefault(k, []).append(v)
        else:
            d.setdefault("wq", []).append(e4(H * key, D)); d.setdefault("wo", []).append(e4(D, H * val))
        d["wk"].append(e4(stored, D)); d["wr"].append(e4(e["experts"], D)); d["bias"].append(r.integers(-1 << 20, 1 << 20, e["experts"]))
        d["old"].append([ATT.to_e4m3(1.3 * r.normal(size=(n, stored))) for n in d["len"]])
        d["g"].append([fp4(e["width"], e["input"]) for _ in range(e["experts"])]); d["u"].append([fp4(e["width"], e["input"]) for _ in range(e["experts"])]); d["d"].append([fp4(e["input"], e["width"]) for _ in range(e["experts"])])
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
    """half[d, h] = bytes of a half, address = units of 64 bytes as in the records; flash[stack][channel] = pages of 4 KiB, page number of a lane times 4 plus lane; table[d, h] = request table"""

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
            for l in range(L): m.put(d, h, r["base"] * BLOCK + l * t.model["layer"][t.kinds[l]]["attention"]["stored"] // 4 * r["cap"] * BLOCK, np.asarray(data["old"][l][rho], np.uint8))
    write_requests(t, m)
    numbers = np.zeros(z.tokens, "<u4")
    for k, (d, h) in enumerate(halves):
        n = np.asarray(data["num"])
        numbers[z.token(d, h, np.arange(n.size))] = n.ravel()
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
    items = np.full((z.lines, r["line"] * 8), (1 << 21) - 1, "<u8")
    items[:li.shape[0] * li.shape[1], :li.shape[2]] = li.reshape(-1, li.shape[2]) & (1 << 21) - 1
    for d, h in m.half: m.put(d, h, r["base"], items)


def put_matrix(t, m, r, w):
    """cuts a matrix [outputs, inputs] (or [group, outputs, inputs]) into the shares of a region of the plan; share fs = (2 d + h) N + mi, outputs one after the other, missing outputs and inputs are zero"""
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


def expert_weights(t, m, st, l_page, l_res, e, f):
    """gate, up, down of expert e of a stack, read from flash or from the residents. f: constants"""
    z, c = t.die, t.shape_e
    d, h = divmod(st, z.H)
    out, k = [], c["per"] // 2
    for kind in (0, 1):
        g, u, inp = c["grps"][kind], c["units"][kind], c["lines"][kind] * 64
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
    def __init__(s, t, mem, order=None):
        z = t.die
        s.t, s.z, s.m, s.r = t, z, mem, random.Random(order) if order is not None else None
        s.nodes = {}
        for d in range(z.D):
            for x, y in [(x, y) for _, _, _, x, y in z.tile_nodes(d)]: s.nodes[d, x, y] = NS(kind="tile", d=d, x=x, y=y)
            for x in range(1, z.vecs + 1): s.nodes[d, x, z.vec_y] = NS(kind="vec", d=d, x=x, y=z.vec_y)
            for h, (x, y) in enumerate(z.engine): s.nodes[d, x, y] = NS(kind="eng", d=d, x=x, y=y, h=h, act=np.zeros((z.act_words, 128), np.uint8), scale=np.zeros((z.act_words, 8), np.uint8), cho=[])
            s.nodes[d, *z.ctl] = NS(kind="ctl", d=d, x=z.ctl[0], y=z.ctl[1])
        for n in s.nodes.values(): n.id, n.cnt, n.queue, n.busy = (n.d, n.x, n.y), [0] * 64, [], []
        s.weights, s.rec = {}, [(e, U.pack_entry(e)) for e in t.entries]
        s.log = NS(reads=[], writes=[], act=[], flash=[], choices=[], tokens=[], order=[])

    # -- what a record may do
    def get(s, d, h, a, n):
        s.log.reads.append((s.step, s.no, s.at, d, h, int(a), int(n)))
        return s.m.get(d, h, int(a), int(n))

    def put(s, d, h, a, b):
        s.out.append((d, h, int(a), np.ascontiguousarray(b).view(np.uint8).ravel().copy()))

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
                s.log.order.append((n, no, x.id))
                after = getattr(s, kind)(x, f)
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
        assert not wire and not any(q.queue for q in s.nodes.values()), f"step {n} stands still: {len(wire)} records are not sent, waiting: {[(q.id, q.queue[0][0]) for q in s.nodes.values() if q.queue]}"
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
        d, ht, v = z.cut(T)
        if f["keep"]: X = node.bank[f["bank"]]                          # still there
        else: X = np.stack([s.get(node.d, k, f["xbase"] + l * f["xstep"] + fs * f["xshare"], beats) for k, l in zip(ht, v)])
        node.bank = {**getattr(node, "bank", {}), f["bank"]: X}
        y = (E4[w] @ E4[X].T).T                                         # [rows, outputs], units of 2^-18, exact
        b = round_out(np.rint(y).astype(np.int64), 18, f["rexp"], f["e4"]).reshape(len(T), -1)
        for r in range(len(T)):
            for i in range(0, b.shape[1], 256):                         # word w = outputs 128 w .. in BF16, 256 w .. in E4M3
                for dd in range(z.D) if f["both"] else [d[r]]: s.put(dd, ht[r], f["dest"] + v[r] * f["tstep"] + fs * f["lstep"] + i // 64, b[r, i:i + 256])

    def tile_att(s, node, f):
        z, (h, c, p) = s.z, s.where(node.x, node.y)
        table = s.m.table[node.d, h]
        assert f["chosen"] and f["srca"] and f["causal"] and not (f["srcb"] or f["chains"] or f["p1"] or f["kconv"] or f["kevery"]) and (f["kesize"], f["beats1"], f["voff"], f["outs"], f["unit"]) == (4, 3, 1, 192, 4), "today's tile cannot do this"
        q = f["q1"] + 1
        for ch in z.att_share(f, c, p, lambda n: table[n] is not None and table[n].live):
            req, on = table[ch["rho"]], np.flatnonzero(ch["head"] >= 0)
            tau, v = int(ch["tau"][on[0]]), int(ch["line"][on[0]])
            assert (ch["tau"][on] == tau).all()
            kb, n1 = U.line_units(f["beats1"] + 1), f["outs"] * (1 if f["e4"] else 2)
            vb = U.line_units(ceil(n1, 64))
            Q = np.stack([s.get(node.d, h, f["qbase"] + v * f["qstep"] + j * kb, f["beats1"] + 1) for j in ch["head"][on]])
            own = req.len + tau                                         # the token's own entry, the last one it sees
            items = s.get(node.d, h, f["list"] + v * f["listep"] + 4 * ch["g"] * f["lgstep"], ceil(f["top"] * 8, 64)).view("<u8")[:f["top"]]
            base = (req.base + (f["koff"] + ch["g"] * f["kstep"]) * req.cap) * BLOCK
            blocks, lens = [], []
            for u in (items & (1 << 21) - 1).tolist():
                if u << f["unit"] > own: continue                       # behind its own entry: nothing is read
                blocks.append(s.get(node.d, h, base + (u << f["unit"]) * f["kesize"], f["kesize"] << f["unit"]).reshape(16, 256))
                lens.append(min(own + 1 - (u << f["unit"]), 16))
            o, _ = ATT.attend(Q, blocks, lens, f["c"], f["k"])          # BF16 [heads, values]
            o = o.astype(np.int64)
            if f["e4"]: b = bf16_e4m3(o, f["rexp"])
            else: b = b2(np.where(o & 0x7F80, o + (f["rexp"] << 7), 0)).reshape(len(o), -1)
            for i, j in enumerate(ch["head"][on]): s.put(node.d, h, f["dest"] + v * f["tstep"] + int(j) * vb + ch["part"] * f["lstep"], np.concatenate([b[i], np.zeros(vb * 64 - n1, np.uint8)]))

    # -- vector tile
    def vec_run(s, node, f):
        prog, tok, flags, par, at = U.unpack_args(f)
        c = U.unpack_par(prog, s.get(node.d, 0, par, 4))
        lines = U.groups_of(s.z, tok, node.x - 1)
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
        for u in v:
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
            T = s.z.token(d, h, v)
            num = s.get(d, 0, at.numbers, U.up(ceil(s.z.tokens * 4, 64), 4)).view("<u4")[T] & 0xFFFFF
            live = [r is not None for r, _, _ in s.request(d, h, v, s.t.q)]
            b = np.zeros((len(v), c.D * 2), np.uint8)
            for k in np.flatnonzero(live): b[k] = s.get(d, 0, at.table + int(num[k]) * c.tstep, ceil(c.D * 2, 64))[:c.D * 2]
            s.store(d, h, at.out, v, c.rstep, b)

    def prog_forward(s, node, c, at, flags, groups):
        d, sent = node.d, []
        gain = s.gains(d, at.gain, c.D)
        for h, v in groups:
            T = s.z.token(d, h, v)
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
            if flags & U.FLAG["act"]: sent.append((T, c4.reshape(len(v), -1, 128).astype(np.uint8), sc.reshape(len(v), -1, 8).astype(np.uint8)))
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
            y = VEC.from_bf16(s.result(d, h, at.y, v, c))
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
            live = np.array([r is not None for r, _, _ in s.request(d, h, v, s.t.q)])
            T = s.z.token(d, h, v)
            item = gate.astype(np.uint64) | pick.astype(np.uint64) << np.uint64(16) | np.arange(c.k).astype(np.uint64) << np.uint64(27) | T[:, None].astype(np.uint64) << np.uint64(32) | np.uint64(1 << 45)
            item = np.where(live[:, None], item, np.uint64(0))
            s.store(d, h, at.choices, v, c.cstep, item.astype("<u8"))
            sent += [(int(T[k]), i, int(pick[k, i]), int(gate[k, i])) for k in np.flatnonzero(live) for i in range(c.k)]
        no = s.no
        def arrive():                                                   # the last choice of a sender carries the mark; a sender without a token sends a mark alone
            for e in s.nodes.values():
                if e.kind != "eng": continue
                e.cho += [(*x, i == len(sent) - 1) for i, x in enumerate(sent)] or [(None, 0, 0, 0, True)]
            s.log.choices.append((s.step, no, node.id, sent))
        return arrive

    def prog_sample(s, node, c, at, flags, groups):
        d = node.d
        assert at.step == s.step & 0xFFFF, "the event would carry another step"
        for h, v in groups:
            lg = s.result(d, h, at.logits, v, c)[:, :c.vocab]
            best = VEC.value(lg).argmax(1)                              # of equal ones the lowest number
            num = s.get(d, 0, at.numbers, U.up(ceil(s.z.tokens * 4, 64), 4)).view("<u4")
            for i, (r, tau, _) in enumerate(s.request(d, h, v, c.q)):
                T = int(s.z.token(d, h, v[i]))
                good = tau + 1 < c.q and int(num[int(s.z.token(d, h, v[i] + 1))] & 0xFFFFF) == int(best[i])
                s.log.tokens.append((s.step, s.no, node.id, T, int(best[i]) if r is not None else 0, int(good and r is not None)))

    # -- expert engine
    def eng_layer(s, node, f):
        z, t, c = s.z, s.t, s.t.consts
        st = z.H * node.d + node.h
        first = st * t.per_stack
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
            if c["nf"]: s.log.flash += [(s.step, s.no, st, ch, lane, f["page"], c["nf"] * sum(t.shape_e["pages"])) for lane in range(4)]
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
    """what the program of the controller does after a good step (play.c, requests()): accepted drafts, lengths, token numbers of the next step. tokens: {T: (number, accepted)}"""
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
                T = [int(z.token(d, h, rho * q + i)) for i in range(q)]
                a = 1
                while a < q and tokens[T[a - 1]][1]: a += 1
                new[T[0]] = tokens[T[a - 1]][0]
                e.len, e.acc = e.len + a, a
                e.live = int(e.len + q <= e.cap << 10)
        m.put(d, 0, r["base"], new)


def run(t, mem, steps=1, order=None, first=0, follow=True):
    """plays steps; -> log. follow: between two steps lengths and token numbers move on as the controller does it"""
    p = Play(t, mem, order)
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
    a = a.parse_args()
    t = mktable.make(a.model, "demo", a.waves, a.layers, a.reuse)
    data = random_data(a.model, a.seed)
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
