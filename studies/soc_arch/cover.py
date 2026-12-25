"""The share formulas of the tile records, run over all tiles of both dies: every output of every token, and every head, part and token of every request, is made exactly once,
results of different tiles never touch, operands are read where the results before were written."""
from collections import Counter
RH = 4                                                                  # rows of tiles in a half
TH = 8 * RH                                                             # tiles of a half
def tiles(dies=(0, 1)):
    return [(d, h, c, p) for d in dies for h in (0, 1) for c in range(8) for p in range(RH)]
def rect(c, p, gx, gy):
    return (c % gx) + gx * (p % gy), (c // gx) + (8 // gx) * (p // gy), gx * gy          # place in the rectangle, number of the rectangle, tiles of a rectangle
def split(T): return T >> 6 & 1, T >> 2 & 1, (T >> 3) << 2 | T & 3                        # die, half, line v
def slot(d, h, u): return (u >> 5) << 7 | d << 6 | (u >> 2 & 7) << 3 | h << 2 | u & 3      # token number of slot u of a half
def matrix(O, gx, gy, own, live, nbytes, lstep, tstep, sets=16):
    """O outputs, live: set of token numbers. Returns the number of records and the bytes (units of 64) written."""
    N = gx * gy
    F = (2 if own else 4) * N
    outs = -(-O // F)
    if outs * nbytes not in (64, 128): outs = -(-outs * nbytes // 256) * 256 // nbytes      # filled up with zero weights
    per = TH // N
    made, place = Counter(), {}
    n = 0
    for sfirst in range(0, sets, per):
        n += 1
        for d, h, c, p in tiles():
            mi, gn, _ = rect(c, p, gx, gy)
            s = sfirst + gn
            if s >= sets: continue
            fs = (h if own else 2 * d + h) * N + mi
            for r in range(128):
                T = (s & 7) << 8 | (r >> 6) << 7 | d << 6 | r & 63 if own else s << 7 | r
                if T not in live: continue
                made[T, fs] += 1
                dd, hh, v = split(T)
                for i in range(outs * nbytes // 64):
                    a = (dd, hh, v * tstep + fs * lstep + i)
                    assert a not in place, ("two results in one place", a)
                    place[a] = (T, fs, i)
    assert len(made) == len(live) * F and max(made.values()) == 1, (len(made), len(live) * F)
    for (dd, hh, a), (T, fs, i) in place.items():                       # whole words: the four parts come from one tile
        w = [place.get((dd, hh, a & ~3 | k)) for k in range(4)]
        assert len({(x[1], x[0] >> 7, x[0] >> 6 & 1) for x in w if x}) == 1, "a word with parts of two tiles"
    return n, len(place)
def attention(heads, kv, q, R, C, gx, gy, P, vb, pstep, tstep, chosen=False):
    """R requests in every half. vb: units of 64 bytes of a result. Returns records, share of rows in use."""
    Hg, glg = -(-heads // kv), kv.bit_length() - 1
    assert kv == 1 << glg
    N = gx * gy
    Tc = 1 if chosen else 128 // C // Hg                                # a list of its own for every token: one token per chain
    Tg = -(-q // Tc)
    K = N * C
    S = K // Tg
    assert S >= 1
    lists = R * kv
    per = TH // N * S
    made, place, busy, n = Counter(), {}, 0, 0
    for nfirst in range(0, lists * P, per):
        n += 1
        for d, h, c, p in tiles():
            mi, gn, _ = rect(c, p, gx, gy)
            for ch in range(C):
                k = mi * C + ch
                if k // Tg >= S: continue
                nn = nfirst + gn * S + k // Tg
                part, L = nn % P, nn // P
                rho, g = L >> glg, L & kv - 1
                if rho >= R: continue
                for rr in range(128 // C):
                    j, tau = rr % Hg, k % Tg * Tc + rr // Hg
                    if rr // Hg >= Tc or tau >= q: continue
                    T = slot(d, h, rho * q + tau)
                    dd, hh, v = split(T)
                    assert (dd, hh) == (d, h)
                    head = g * Hg + j
                    if head >= heads: continue
                    busy += 1
                    made[T, head, part] += 1
                    for i in range(vb):
                        a = (d, h, v * tstep + head * vb + part * pstep + i)
                        assert a not in place, "two results in one place"
                        place[a] = (d, h, c, p, ch)
    assert len(made) == 4 * R * q * heads * P and max(made.values()) == 1, (len(made), 4 * R * q * heads * P)
    for (d, h, a), x in place.items():
        w = {place.get((d, h, a & ~3 | k)) for k in range(4)} - {None}
        assert len(w) == 1, "a word with parts of two tiles"
    return n, busy / (n * 4 * TH * 128)
def matrix_slices(O, I, gx, gy, slices, live, tstep, lstep, sets=8):
    """A matrix whose inputs are cut into slices, two bytes a number: record k makes slice k on the rectangles from k * sets on; every output of every token once per slice, sum of the inputs of all slices = all inputs."""
    N = gx * gy; F = 4 * N; per = TH // N; outs = -(-O // F); outs = -(-outs // 128) * 128 if outs not in (32, 64) else outs
    I1 = -(-I // slices // 64) * 64
    assert I1 * slices >= I and I1 <= 8192
    work = [(k, s) for k in range(slices) for s in range(sets)]          # the tool's list: slice after slice, set after set
    made, place, rec, rounds = Counter(), set(), 0, -(-len(work) // per)
    for k in range(slices):                                             # records of slice k: rectangle gn takes set sfirst + gn
        a = k * sets                                                    # place of set 0 of this slice in the list
        for r in range(a // per, (a + sets - 1) // per + 1):
            sfirst = r * per - a                                        # signed
            rec += 1
            for d, h, c, p in tiles():
                mi, gn, _ = rect(c, p, gx, gy)
                s = sfirst + gn
                if s < 0 or s > sets - 1: continue
                for t in range(128):
                    T = s << 7 | t
                    if T not in live: continue
                    fs = (2 * d + h) * N + mi
                    made[T, fs, k] += 1
                    dd, hh, v = split(T)
                    a0 = (dd, hh, k, v * tstep + fs * lstep)
                    assert a0 not in place; place.add(a0)
    assert len(made) == len(live) * F * slices and max(made.values()) == 1
    return dict(records=rec, rounds=rounds, share=outs, beats=I1 // 64)
def scan(H, kv, beats, q, Tg, R, P, live_q=None):
    """Index: H heads in 2^glg lists per token, one pass over the keys of a request for all of them. Every token, list and part once, results (8 bytes x items) do not touch."""
    glg = kv.bit_length() - 1; Hs = H // kv; assert Hs << glg == H
    Tq = -(-q // Tg); assert Tq * H * beats <= 512, "queries do not fit into the block buffer"
    made, place, n = Counter(), set(), 0
    gstep, lstep, tstep = 8, 8 * kv, 8 * kv * P                         # units of 64 bytes: list after list inside a part
    for nfirst in range(0, R * Tg * P, TH):
        n += 1
        for d, h, c, p in tiles():
            mi, gn, _ = rect(c, p, 1, 1)
            nn = nfirst + gn; part, m = nn % P, nn // P; tg, rho = m % Tg, m // Tg
            if rho >= R: continue
            for tau in range(tg * Tq, min(q, tg * Tq + Tq)):
                T = slot(d, h, rho * q + tau); dd, hh, v = split(T); assert (dd, hh) == (d, h)
                for g in range(kv):
                    heads = tuple(range(g * Hs, g * Hs + Hs))
                    for j in heads: made[T, j, part] += 1
                    for i in range(gstep):
                        a = (d, h, v * tstep + g * gstep + part * lstep + i); assert a not in place; place.add(a)
    assert len(made) == 4 * R * q * H * P and max(made.values()) == 1
    # merge: one slot per token group, reads part after part of the same token and list
    seen = Counter()
    for nfirst in range(0, R * Tg, TH):
        for d, h, c, p in tiles():
            nn = nfirst + rect(c, p, 1, 1)[1]; tg, rho = nn % Tg, nn // Tg
            if rho >= R: continue
            for tau in range(tg * Tq, min(q, tg * Tq + Tq)):
                v = split(slot(d, h, rho * q + tau))[2]
                for g in range(kv):
                    for part in range(P):
                        assert (d, h, v * tstep + part * lstep + g * gstep) in place
                        seen[d, h, v, g, part] += 1
    assert len(seen) == 4 * R * q * kv * P and max(seen.values()) == 1
    return n
def tokens(R, q): return {slot(d, h, u) for d in (0, 1) for h in (0, 1) for u in range(R * q)}
if __name__ == "__main__":
    t = tokens(32, 8)
    print("M4, 32 requests of 8 tokens per half:", len(t), "tokens, highest number", max(t))
    lines = {}
    for d in (0, 1):
        for h in (0, 1):
            for u in range(512):
                dd, hh, v = split(slot(d, h, u))
                assert (dd, hh) == (d, h) and (d, h, v) not in lines
                lines[d, h, v] = u
    print("every slot of every half has its own line:", len(lines))
    # matrices: outputs, rectangle, own, bytes per number, steps in units of 64 bytes
    print("W_Q 32,768 outputs, 4 tiles share a set:", matrix(32768, 2, 2, 0, t, 2, 64, 1024, sets=8))
    print("W_Q 32,768 outputs, 32 tiles share a set:", matrix(32768, 8, 4, 0, t, 2, 8, 1024, sets=8))
    print("W_O 7,168 outputs, pairs of tiles:", matrix(7168, 2, 1, 0, t, 2, 28, 224, sets=8))
    print("W_O 7,168 outputs, 8 tiles, 8,192 with zeros:", matrix(7168, 8, 1, 0, t, 2, 8, 256, sets=8))
    print("W_KV 256 outputs in E4M3, one tile per set, four tokens in a word:", matrix(256, 1, 1, 0, t, 1, 1024, 1, sets=8))
    for own in (0, 1):
        print("own", own, "11,264 outputs, 4 tiles, 704 or 1,408 filled up to 768 or 1,536:", matrix(11264, 2, 2, own, tokens(20, 5), 2, 24 if not own else 48, 384, sets=8 if own else 16))
    # attention: heads, KV heads, tokens of a request, requests per half, chains, rectangle, parts, result units, steps
    for name, a in (("M4", (128, 1, 8, 32, 1, 8, 1, 1, 8, 0, 1024)), ("M4 in two parts", (128, 1, 8, 32, 1, 8, 1, 2, 8, 1 << 20, 1024)), ("V3.2, 53 requests", (128, 1, 4, 14, 1, 4, 1, 4, 20, 1 << 20, 4096)),
                    ("48 heads in 8 groups, 8 tokens", (48, 8, 8, 32, 2, 1, 1, 1, 4, 0, 256)), ("the same, 12 requests, 4 parts", (48, 8, 8, 3, 2, 1, 1, 4, 8, 1 << 20, 512)),
                    ("V4.1-Flash", (64, 1, 6, 32, 1, 1, 4, 1, 16, 0, 1024)), ("96 heads in 8 groups, 4 tokens", (96, 8, 4, 32, 2, 1, 1, 1, 4, 0, 512)), ("M3, a chosen list for every token and key/value head", (64, 4, 4, 32, 2, 2, 1, 1, 4, 0, 256, True)), ("64 heads in 8 groups, 64 numbers", (64, 8, 8, 32, 2, 1, 1, 1, 2, 0, 128)),
                    ("24 heads in 2 groups", (24, 2, 4, 32, 2, 1, 1, 1, 8, 0, 256))):
        n, u = attention(*a)
        print(f"{name}: {n} records, {100 * u:.0f} % of the rows in use")
    print("W_Q of a model with 14,336 inputs in 2 slices, 4 tiles per set:", matrix_slices(16384, 14336, 2, 2, 2, t, 512, 32))
    print("8,192 inputs in 4 slices, one tile per set:", matrix_slices(4096, 8192, 1, 1, 4, t, 128, 32))
    for name, a in (("M4", (32, 1, 4, 8, 2, 32, 1)), ("M4 in 3 parts", (32, 1, 4, 8, 2, 5, 3)), ("V3.2", (64, 1, 2, 4, 1, 14, 4)), ("V4.1-Flash", (64, 1, 2, 6, 3, 32, 2)), ("M3, 4 lists per token", (4, 4, 2, 4, 1, 32, 2)), ("GLM-5.3-Flash", (16, 1, 4, 8, 1, 32, 1))):
        print(f"index {name}: {scan(*a)} records, every token, head and part once, merged lists found")
