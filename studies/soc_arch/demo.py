"""The share formulas with the sizes as parameters: the chip and the small demonstrator of section 18. Every output of every token and every head of every request is made exactly once,
results never touch, a 256-byte word has one writer, blocks and ports fit one to one.   python demo.py"""
from collections import Counter
from dataclasses import dataclass
@dataclass
class Size:
    die: int; vt: int; half: int; low: int; cols: int; rows_y: int; port: int; sets: int            # bits of the fields of T below the set; tiles of a half: columns, rows; log2 of the ports; sets of tokens
    @property
    def lg(z): return z.die + z.vt + z.half + z.low
CHIP, DEMO = Size(1, 3, 1, 2, 8, 6, 4, 16), Size(0, 1, 0, 2, 2, 2, 1, 4)
def cut(z, T):                                                          # die, half, line
    h = T >> z.low & (1 << z.half) - 1; d = T >> z.low + z.half + z.vt & (1 << z.die) - 1
    v = (T >> z.lg << z.vt | T >> z.low + z.half & (1 << z.vt) - 1) << z.low | T & (1 << z.low) - 1
    return d, h, v
def slot(z, d, h, u):
    lo, vt, s = u & (1 << z.low) - 1, u >> z.low & (1 << z.vt) - 1, u >> z.low + z.vt
    return (((s << z.die | d) << z.vt | vt) << z.half | h) << z.low | lo
def tiles(z): return [(d, h, c, p) for d in range(1 << z.die) for h in range(1 << z.half) for c in range(z.cols) for p in range(z.rows_y)]
def rect(z, c, p, gx, gy): return c % gx + gx * (p % gy), c // gx + z.cols // gx * (p // gy)
def once(z, place, made, n):
    assert len(made) == n and max(made.values()) == 1, (len(made), n)
    for d, h, a in place: assert len({place.get((d, h, a & ~3 | k)) for k in range(4)} - {None}) == 1, "a word with two writers"
def matrix(z, O, gx, gy, nbytes, lstep, tstep, live):
    N, D, H = gx * gy, 1 << z.die, 1 << z.half; F = D * H * N; per = z.cols * z.rows_y // N; outs = -(-O // F)
    if outs * nbytes not in (64, 128): outs = -(-outs * nbytes // 256) * 256 // nbytes
    made, place = Counter(), {}
    for sfirst in range(0, z.sets, per):
        for d, h, c, p in tiles(z):
            mi, gn = rect(z, c, p, gx, gy); s, fs = sfirst + gn, (H * d + h) * N + mi
            for r in range(1 << z.lg):
                T = s << z.lg | r
                if s >= z.sets or T not in live: continue
                made[T, fs] += 1; dd, hh, v = cut(z, T)
                for i in range(outs * nbytes // 64):
                    a = dd, hh, v * tstep + fs * lstep + i
                    assert a not in place, ("two results in one place", a)
                    place[a] = d, h, c, p
    once(z, place, made, len(live) * F)
    return len(place)
def attention(z, heads, kv, q, R, C, gx, gy, P, vb, pstep, tstep):
    Hg, rows = -(-heads // kv), 1 << z.lg; Tc = rows // C // Hg; assert Tc >= 1, "more heads than rows of a chain"
    Tg = -(-q // Tc); N = gx * gy; S = N * C // Tg; assert S >= 1
    made, place = Counter(), {}
    for nfirst in range(0, R * kv * P, z.cols * z.rows_y // N * S):
        for d, h, c, p in tiles(z):
            mi, gn = rect(z, c, p, gx, gy)
            for k in range(mi * C, mi * C + C):
                n = nfirst + gn * S + k // Tg; part, L = n % P, n // P; rho, g = L // kv, L % kv
                if k // Tg >= S or rho >= R: continue
                for r in range(rows // C):
                    j, tau = g * Hg + r % Hg, k % Tg * Tc + r // Hg
                    if r // Hg >= Tc or tau >= q or j >= heads: continue
                    T = slot(z, d, h, rho * q + tau); dd, hh, v = cut(z, T); assert (dd, hh) == (d, h)
                    made[T, j, part] += 1
                    for i in range(vb):
                        a = d, h, v * tstep + j * vb + part * pstep + i
                        assert a not in place, "two results in one place"
                        place[a] = d, h, c, p
    once(z, place, made, (1 << z.die + z.half) * R * q * heads * P)
    return len(place)
def port(z, b):
    if z.port == 4:
        p = 0
        for i in range(6, -1, -1): p = ((p & 7) << 1 ^ (3 if p & 8 else 0)) ^ (b >> 4 * i & 15)
        return p
    p = 0
    while b: p ^= b & (1 << z.port) - 1; b >>= z.port
    return p
for name, z in (("chip", CHIP), ("demonstrator", DEMO)):
    live = {slot(z, d, h, u) for d in range(1 << z.die) for h in range(1 << z.half) for u in range(z.sets << z.vt + z.low)}
    assert len(live) == z.sets << z.lg and len({(port(z, b), b >> z.port) for b in range(1 << 13)}) == 1 << 13
    full = 1 << z.lg
    if z is CHIP:                                                       # all shapes of the chip are in cover.py; here one of each kind with few tokens, to show that both scripts say the same
        few = {slot(z, d, h, u) for d in (0, 1) for h in (0, 1) for u in range(16)}
        r = matrix(z, 7168, 8, 1, 2, 8, 256, few), attention(z, 128, 1, 8, 2, 1, 8, 1, 1, 8, 0, 1024)
    else: r = (matrix(z, 512, 2, 2, 2, 4, 16, live), matrix(z, 256, 2, 1, 2, 4, 8, live), matrix(z, 64, 1, 1, 1, 64, 1, live), attention(z, 8, 1, 4, 8, 1, 2, 2, 1, 8, 0, 64), attention(z, 4, 1, 2, 16, 1, 1, 1, 1, 8, 0, 32), attention(z, 8, 2, 4, 4, 1, 2, 2, 1, 8, 0, 64),
              attention(z, 4, 1, 4, 4, 1, 2, 1, 2, 8, 32, 64))
    print(f"{name}: {full} rows, {len(live)} tokens, {1 << z.port} ports one to one; results in units of 64 bytes, each made once: {r}")
