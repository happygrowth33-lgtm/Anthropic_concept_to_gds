"""What the programs of a vector tile compute, written once more from docs/design/tables.md (sections 2 and 3) and soc.md (7, 8, 10): rounding, order of the sums, what a token without a request gets, which words are written.
Arguments and parameter blocks have the names and places of tools/soc/rules.py. `python progs.py` compares every program record of both small models with tools/soc/soc_ref.py."""
import sys

import numpy as np

import refvec as F

U = F.module("rules", "tools/soc/rules.py")
VR = F.VR
SMALL, LARGE = np.float32(2.0**-126), np.finfo(np.float32).max


# ------------------------------------------------------------------------------------------------ 32-bit numbers: nearest, ties to even; below 2^-126 it is +0, never infinite
def tidy(x):
    x = np.asarray(x, np.float32)
    return np.where(np.abs(x) < SMALL, np.float32(0), np.clip(x, -LARGE, LARGE)).astype(np.float32)


def wide(code):
    """BF16 -> FP32; exponent 0 is zero"""
    c = np.asarray(code).astype(np.uint32)
    return np.where(c & 0x7F80, c << 16, 0).astype("<u4").view("<f4").astype(np.float32)


def plus(a, b):
    with np.errstate(all="ignore"): return tidy(a + b)


def narrow(x):
    """FP32 -> BF16: the upper half of the bits, rounded by the lower one"""
    b = tidy(x).view(np.uint32).astype(np.int64)
    c = (b >> 16) + (((b & 0xFFFF) > 0x8000) | ((b & 0xFFFF) == 0x8000) & (b >> 16 & 1 == 1))
    top = (c & 0x7F80) == 0x7F80                                        # rounding must not make it infinite
    return np.where(c & 0x7F80 == 0, 0, np.where(top, c & 0x8000 | 0x7F7F, c)).astype(np.int64)


u2 = lambda b: np.ascontiguousarray(b).view("<u2").astype(np.int64)
b2 = lambda c: np.asarray(c).astype("<u2").view(np.uint8)
ceil = lambda a, b: -(-a // b)


class Out:
    def __init__(s): s.write, s.act, s.cho, s.event, s.read, s.may = [], [], [], [], set(), set()                       # read: words it needs; may: words of lines without a request


class Tile:
    """die: rules.Die; get(half, first unit, units) -> bytes; table(half, rho) -> (base, len, live, cap) or None"""

    def __init__(s, die, d, x, get, table, freq, q=None):
        s.z, s.d, s.x, s.fetch, s.table, s.freq, s.q = die, d, x, get, table, freq, q

    def get(s, h, a, n):
        s.o.read |= {(h, w) for w in range(a >> 2, (a + n + 3) // 4)}
        return np.asarray(s.fetch(h, a, n))

    def run(s, prog, args, tag=0):
        """args: eight words"""
        a = [args >> 32 * i & 0xFFFFFFFF for i in range(8)]
        name = U.PROG_AT[prog]
        s.o = o = Out()
        z = s.z
        first, n, part, parts, flags = a[0] & 255, a[0] >> 8 & 255, a[0] >> 16 & 15, a[0] >> 20 & 15, a[0] >> 24
        at = dict(zip(U.PROG[name], a[2:]))
        w = np.asarray(s.get(0, a[1], 4)).copy().view("<i4")
        c = dict(zip(U.PAR[name], map(int, w)))
        if "q" not in c: c["q"] = s.q if s.q else int(w[len(U.PAR[name])])
        # groups of four tokens of this tile: sets rising, in each the halves
        groups, i = [], 0
        for se in range(first, first + n):
            for h in range(z.H):
                if parts and i % parts == part:
                    v0 = ((se << z.die | s.d) << z.vt | s.x - 1) << z.low
                    groups.append((h, [v0 + k for k in range(1 << z.low)]))
                i += 1
        getattr(s, name)(o, c, at, flags, groups)
        return o

    # -- helpers
    def request(s, h, v, q):
        """line v -> (place of its token in the request, position) or None"""
        z = s.z
        slot = v >> z.low + z.vt + z.die << z.low + z.vt | v & (1 << z.low + z.vt) - 1
        rho, tau = slot // q, slot % q
        t = s.table(h, rho) if rho < z.requests else None
        return (tau, t[1] + tau, t) if t and t[2] else None

    def token(s, h, v): return (v >> s.z.low << s.z.half | h) << s.z.low | v & (1 << s.z.low) - 1

    def lines(s, o, h, base, vs, step, rows):
        """rows: bytes per line, all of one length. Lines of 1 or 2 units stand side by side; longer ones begin at multiples of 4 units and are filled up with zeros to whole words"""
        n = len(rows[0])
        room = step * 64 if step < 4 else ceil(n, 256) * 256
        b = [bytes(r) + bytes(room - n) for r in rows]
        if step < 4: o.write.append((h, base + vs[0] * step, b"".join(b)))
        else: o.write += [(h, base + v * step, x) for v, x in zip(vs, b)]

    def result(s, h, base, v, pieces, outs, tstep, lstep, live=True):
        """the numbers that tiles have made for line v, piece by piece; a line that nobody asks for need not be read"""
        if not live:
            o, s.o = s.o, Out()
            x = s.result(h, base, v, pieces, outs, tstep, lstep)
            o.may |= s.o.read
            s.o = o
            return x
        out = []
        for i in range(pieces): out.append(u2(s.get(h, base + v * tstep + i * lstep, ceil(2 * outs, 64)))[:outs])
        return np.concatenate(out)

    def gain(s, a, n): return u2(s.get(0, a, ceil(2 * n, 64)))[:n]

    @staticmethod
    def exponent(y, e): return np.where(y & 0x7F800, y + (e << 11), 0)

    # -- programs
    def embed(s, o, c, at, flags, groups):
        for h, vs in groups:
            rows = []
            for v in vs:
                r = np.zeros(2 * c["D"], np.uint8)
                if s.request(h, v, c["q"]):
                    T = s.token(h, v)
                    n = int(s.get(0, at["numbers"] + T // 16, 1).copy().view("<u4")[T % 16]) & 0xFFFFF
                    r = s.get(0, at["table"] + n * c["tstep"], ceil(2 * c["D"], 64))[:2 * c["D"]]
                rows.append(r.tobytes())
            s.lines(o, h, at["out"], vs, c["rstep"], rows)

    def forward(s, o, c, at, flags, groups):
        D = c["D"]
        gain = s.gain(at["gain"], D)
        for h, vs in groups:
            res, e8, e4 = [], [], []
            for v in vs:
                r = u2(s.get(h, at["r"] + v * c["rstep"], ceil(2 * D, 64)))[:D]
                if c["nadd"]:
                    stacks = None
                    if c["per_stack"]:
                        it = s.get(h, at["choices"] + v * c["cstep"], ceil(c["k"], 8)).copy().view("<u8")[:c["k"]]
                        stacks = {(int(i) >> 16 & 0x7FF) // c["per_stack"] for i in it if int(i) >> 45 & 1}
                    x = wide(r)
                    for i in range(c["nadd"]):
                        if stacks is None or i in stacks: x = plus(x, wide(u2(s.get(h, at["add"] + v * c["atstep"] + i * c["astride"], ceil(2 * D, 64)))[:D]))
                    r = narrow(x)
                y, sc, q = VR.norm_rope(VR.from_bf16(r)[None], gain[None], (c["deps_e"], c["deps_m"]))
                res.append(b2(r).tobytes()); e8.append(y.astype(np.uint8).tobytes())
                if flags & 2:
                    sc, q = np.asarray(sc).ravel(), np.asarray(q).reshape(-1, 16).astype(np.uint8)
                    for i in range(D // 128):
                        b = b"".join((q[k, 0::2] | q[k, 1::2] << 4).tobytes() + bytes([int(sc[k])]) for k in range(8 * i, 8 * i + 8))
                        o.act.append((c["abase"] + s.token(h, v) * c["alen"] + i, b))
            if flags & 1: s.lines(o, h, at["r_out"], vs, c["rstep"], res)
            s.lines(o, h, at["x"], vs, c["xstep"], e8)

    def rope(s, o, c, at, flags, groups):
        L, H = 256, c["heads"]
        gq, gk = s.gain(at["gain_q"], L), s.gain(at["gain_k"], L)
        for h, vs in groups:
            rows = []
            for v in vs:
                r = s.request(h, v, c["q"])
                if r is None: rows.append(bytes(H * L)); continue
                _, pos, (base, _, _, cap) = r
                q = s.result(h, at["yq"], v, c["qpieces"], c["qouts"], c["qtstep"], c["qlstep"])[:H * L].reshape(H, L)
                k = s.result(h, at["yk"], v, c["kpieces"], c["kouts"], c["ktstep"], c["klstep"])[:L][None]
                co, si = VR.angles(pos, s.freq, 36)
                turn = lambda y, g: VR.norm_rope(VR.from_bf16(y), np.broadcast_to(g, y.shape), (c["deps_e"], c["deps_m"]), cos=co, sin=si)[0].astype(np.uint8).tobytes()
                rows.append(turn(q, gq))
                o.write.append((h, (base + at["koff"] * cap) * 64 + pos * c["kesize"], turn(k, gk)))
            s.lines(o, h, at["q"], vs, c["qstep"], rows)

    def relay(s, o, c, at, flags, groups):
        n = c["pieces"] * c["outs"]
        g = s.gain(at["gain"], n) if at["gain"] else None
        for h, vs in groups:
            room = c["xlstep"] * 64
            rows = []
            for v in vs:
                x = np.zeros(n, np.uint8)
                if s.request(h, v, c["q"]):
                    y = s.exponent(VR.from_bf16(s.result(h, at["y"], v, c["pieces"], c["outs"], c["tstep"], c["lstep"])), c["exp"])[None]
                    x = VR.norm_rope(y, None if g is None else g[None], (c["deps_e"], c["deps_m"]), plain=g is None)[0].astype(np.uint8)[0]
                rows.append(b"".join(x[i * c["outs"]:(i + 1) * c["outs"]].tobytes() + bytes(room - c["outs"]) for i in range(c["pieces"])))
            s.lines(o, h, at["x"], vs, c["xstep"], rows)

    def choose(s, o, c, at, flags, groups):
        E, K, sent = c["experts"], c["k"], []
        bias = s.get(0, at["bias"], ceil(4 * E, 64)).copy().view("<i4")[:E].astype(np.int64)
        for h, vs in groups:
            rows = []
            for v in vs:
                live = s.request(h, v, c["q"])
                x = s.result(h, at["logits"], v, c["pieces"], c["outs"], c["tstep"], c["lstep"], live)[:E]
                w = np.zeros(K, "<u8")
                if live:
                    pick, gate = VR.route(VR.from_bf16(x)[None], bias, K)
                    w[:] = [F.put(F.CHOF, gate=int(gate[0, i]), expert=int(pick[0, i]), slot=i, token=s.token(h, v), valid=1) for i in range(K)]
                    sent.append([int(i) for i in w])
                rows.append(w.tobytes())
            s.lines(o, h, at["choices"], vs, c["cstep"], rows)
        o.cho = sent                                                    # one list per token; the cut into packets and the mark `last` are looked at in check_choices

    def sample(s, o, c, at, flags, groups):
        z, said = s.z, []
        for h, vs in groups:
            for v in vs:
                r, T = s.request(h, v, c["q"]), s.token(h, v)
                x = s.result(h, at["logits"], v, c["pieces"], c["outs"], c["tstep"], c["lstep"], r)[:c["vocab"]]
                best = holds = 0
                if r:
                    val = np.where(x & 0x7F80, x & 0x7FFF, 0) * np.where(x & 0x8000, -1, 1)                                # BF16 numbers rise with their bits
                    best = int(np.flatnonzero(val == val.max())[0])
                    if r[0] + 1 < c["q"]:                               # the next draft of the same request
                        slot = v >> z.low + z.vt + z.die << z.low + z.vt | v & (1 << z.low + z.vt) - 1
                        t = s.token(h, int(z.line(s.d, slot + 1)))
                        holds = int(int(s.get(0, at["numbers"] + t // 16, 1).copy().view("<u4")[t % 16]) & 0xFFFFF == best)
                said.append(F.put({n: (b, w) for n, b, w, _ in F.R.EV_TOKEN}, token=best, slot=T, accepted=holds))
        for i in range(0, len(said), 13):
            w = [F.put(F.EVF, type=2, x=s.x, y=z.vec_y, die=s.d), 0, at["step"] << 10] + (said[i:i + 13] + [0xFFFFFFFF] * 13)[:13]
            o.event.append(np.array(w, "<u4").tobytes())


def words_of(write):
    """[(half, unit, bytes)] -> {(half, word of 256 bytes): bytes}"""
    out = {}
    for h, a, b in write:
        assert len(b) % 64 == 0, len(b)
        for i in range(0, len(b), 64): out.setdefault((h, a + i // 64 >> 2), {})[a + i // 64 & 3] = b[i:i + 64]
    return out


def compare(model, waves=1, layers=None, seed=1, steps=1):
    """every vec_run of a step of a small model: soc_ref and this file"""
    MK, SR = F.module("mktable", "tools/soc/mktable.py"), F.module("soc_ref", "tools/soc/soc_ref.py")
    t = MK.make(model, "demo", waves, layers)
    mem = SR.load(t, SR.random_data(model, seed))
    n, count = [0], {}
    old = SR.Play.vec_run
    def both(p, node, f):
        tile = Tile(t.die, node.d, node.x, lambda h, a, k: mem.get(node.d, h, a, k), lambda h, r: (lambda e: e and (e.base, e.len, e.live, e.cap))(mem.table[node.d, h][r]), mem.freq, t.q)
        o = tile.run(f["prog"], f["args"])
        after = old(p, node, f)
        name = U.PROG_AT[f["prog"]]
        count[name] = count.get(name, 0) + 1
        a, b = words_of(o.write), words_of([(h, u, x.tobytes()) for _, h, u, x in p.out])
        assert a == b, (name, "memory", len(a), len(b))
        want, codes = [], None
        for q in p.tr.act:                                              # the log of soc_ref (state of 26 December, 15:54) cuts the codes by blocks of 16 instead of by numbers: the first packet of a token has them all, the others none
            if q.codes.size: codes, first = q.codes.reshape(-1, 128), q.word
            k = codes[q.word - first]
            want.append((q.word, b"".join((k[16 * j:16 * j + 16:2] | k[16 * j + 1:16 * j + 16:2] << 4).astype(np.uint8).tobytes() + bytes([int(q.scales[j])]) for j in range(8))))
        assert sorted(o.act) == sorted(want), (name, "act", len(o.act), len(want))
        mark = 1 << F.CHOF["last"][0]
        assert [x for w in o.cho for x in w] == [x & ~mark for q in p.tr.cho for x in q if x >> F.CHOF["valid"][0] & 1], (name, "choices")
        assert o.event == p.tr.event, (name, "events")
        n[0] += 1
        return after
    SR.Play.vec_run = both
    try: log = SR.run(t, mem, steps, trace=True)
    finally: SR.Play.vec_run = old
    return n[0], count


if __name__ == "__main__":
    for m in ("demo_a", "demo_b"):
        for w in (1, 2): print(m, "waves", w, *compare(m, w, seed=w, steps=2))
