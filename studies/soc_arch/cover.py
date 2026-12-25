"""The share formulas of the tile records, run over all tiles of both dies: every output of every token, and every head, part and token of every request, is made exactly once,
results of different tiles never touch, operands are read where the results before were written."""
from collections import Counter
def tiles(dies=(0, 1)):
    return [(d, h, c, p) for d in dies for h in (0, 1) for c in range(8) for p in range(6)]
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
    per = 48 // N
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
def attention(heads, kv, q, R, C, gx, gy, P, vb, pstep, tstep, own_requests=None):
    """R requests in every half. vb: units of 64 bytes of a result. Returns records, share of rows in use."""
    Hg, glg = -(-heads // kv), kv.bit_length() - 1
    assert kv == 1 << glg
    N = gx * gy
    Tc = 128 // C // Hg
    Tg = -(-q // Tc)
    K = N * C
    S = K // Tg
    assert S >= 1
    lists = R * kv
    per = 48 // N * S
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
    return n, busy / (n * 192 * 128)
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
    print("W_Q 32,768 outputs, 16 tiles share a set:", matrix(32768, 8, 2, 0, t, 2, 16, 1024))
    print("W_O 7,168 outputs, pairs of tiles:", matrix(7168, 2, 1, 0, t, 2, 28, 224, sets=8))
    print("W_O 7,168 outputs, 8 tiles, 8,192 with zeros:", matrix(7168, 8, 1, 0, t, 2, 8, 256, sets=8))
    print("W_KV 256 outputs in E4M3, one tile per set, four tokens in a word:", matrix(256, 1, 1, 0, t, 1, 1024, 1, sets=8))
    for own in (0, 1):
        print("own", own, "11,264 outputs, 4 tiles, 704 or 1,408 filled up to 768 or 1,536:", matrix(11264, 2, 2, own, tokens(20, 5), 2, 24 if not own else 48, 384, sets=8 if own else 16))
    # attention: heads, KV heads, tokens of a request, requests per half, chains, rectangle, parts, result units, steps
    for name, a in (("M4", (128, 1, 8, 32, 1, 8, 1, 1, 8, 0, 1024)), ("M4 in two parts", (128, 1, 8, 32, 1, 8, 1, 2, 8, 1 << 20, 1024)), ("V3.2, 53 requests", (128, 1, 4, 14, 1, 4, 1, 4, 20, 1 << 20, 4096)),
                    ("48 heads in 8 groups, 8 tokens", (48, 8, 8, 32, 4, 1, 1, 1, 4, 0, 256)), ("the same, 12 requests, 4 parts", (48, 8, 8, 3, 4, 1, 1, 4, 8, 1 << 20, 512)),
                    ("V4.1-Flash", (64, 1, 6, 32, 1, 1, 3, 1, 16, 0, 1024)), ("96 heads in 8 groups, 4 tokens", (96, 8, 4, 32, 4, 1, 1, 1, 4, 0, 512)), ("64 heads in 8 groups, 64 numbers", (64, 8, 8, 32, 2, 1, 1, 1, 2, 0, 128)),
                    ("24 heads in 2 groups", (24, 2, 4, 32, 2, 1, 1, 1, 8, 0, 256))):
        n, u = attention(*a)
        print(f"{name}: {n} records, {100 * u:.0f} % of the rows in use")
