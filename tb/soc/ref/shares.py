"""The share formulas of soc.md section 7 and the address rule of 6.1, written a second time from the text: who makes which output of which token, from where, to where.

Everything is arrays: a record gives one line per (tile, row of the tile) and per unit of 64 bytes that it reads or writes. A place in memory is one number: unit | half << 31 | die << 32.
`check_*` look at all records that make one matrix or one attention together: every output of every live token and head exactly once, no unit written twice, every 256-byte word written by one tile, blocks and shares inside their steps.
`python tb/soc/ref/shares.py` runs shapes of the brief on the chip and on the small die."""
from dataclasses import dataclass

import numpy as np

I = np.int64


@dataclass(frozen=True)
class Size:
    die: int                                                            # bits of the fields of a token number T, from the top: set, die, vector tile, half, low
    vt: int
    half: int
    low: int
    cols: int                                                           # attention tiles of a half: columns, rows
    tall: int
    sets: int                                                           # sets of tokens
    plg: int                                                            # log2 of the ports of a half
    nch: int = 16                                                       # channels of a flash stack

    @property
    def lg(z): return z.die + z.vt + z.half + z.low                     # log2 of the rows of a tile = tokens of a set
    @property
    def rows(z): return 1 << z.lg
    @property
    def dies(z): return 1 << z.die
    @property
    def halves(z): return 1 << z.half
    @property
    def tiles(z): return z.cols * z.tall


CHIP = Size(1, 3, 1, 2, 8, 4, 16, 4, 16)
DEMO = Size(0, 1, 0, 2, 2, 2, 4, 1, 2)
get = lambda x, lsb, n: x >> lsb & (1 << n) - 1


# ------------------------------------------------------------------------------------------------------------------------------ tokens and addresses
def home(z, T):
    """token number -> die, half, line. v = {T[10:3], T[1:0]} on the chip: everything but the half, so the die is a bit of the line"""
    T = np.asarray(T, I)
    return get(T, z.low + z.half + z.vt, z.die), get(T, z.low, z.half), T >> z.low + z.half << z.low | get(T, 0, z.low)


def token(z, d, h, u):
    """slot u of a half -> token number: {u high, d, u middle, h, u low}"""
    u = np.asarray(u, I)
    return (((u >> z.low + z.vt) << z.die | d) << z.vt | get(u, z.low, z.vt)) << z.half + z.low | h << z.low | get(u, 0, z.low)


def port(z, b):
    """block -> port. 16 ports: b in digits of 4 bits as a polynomial over GF(16) with x**4 = x + 1, at x; fewer ports: XOR of the digits."""
    b = np.asarray(b, I)
    if z.plg != 4:
        p = np.zeros(b.shape, I)
        for i in range(0, 31, z.plg): p ^= get(b, i, z.plg)
        return p
    p = np.zeros(b.shape, I)
    for i in range(7):                                                  # digit i times x**i, one multiplication by x at a time
        n = get(b, 4 * i, 4)
        for _ in range(i): n = np.where(n & 8, (n << 1 ^ 0b10011) & 15, n << 1)
        p ^= n
    return p


def place(z, b):
    return np.asarray(b, I) >> z.plg


def whole(d, h, unit):
    return np.asarray(d, I) << 32 | np.asarray(h, I) << 31 | np.asarray(unit, I)


def grid(z):
    """all attention tiles: die, half, column, row in the half"""
    return (a.ravel() for a in np.meshgrid(range(z.dies), range(z.halves), range(z.cols), range(z.tall), indexing="ij"))


def signed(v, n): return v - (1 << n) if v >> n - 1 else v


def rect(z, R, c, p):
    gx, gy = 1 << R["gx"], 1 << R["gy"]
    return c % gx + gx * (p % gy), c // gx + z.cols // gx * (p // gy), gx * gy


# ------------------------------------------------------------------------------------------------------------------------------ matrix
def mat(z, R):
    """One tile_mat record. Every (tile, row) at work: arrays tile, row, T, fs (its share); shares F, outputs per share, tiles of a rectangle, rectangles at work."""
    d, h, c, p = grid(z)
    mi, gn, N = rect(z, R, c, p)
    s = signed(R["sfirst"], 8) + gn
    on = np.flatnonzero((s >= R.get("slow", 0)) & (s <= R["slast"]))    # slow: a field that is only proposed, 0 without it
    row = np.arange(z.rows)
    tile, r = (a.ravel() for a in np.meshgrid(on, row, indexing="ij"))
    if R["own"]:                                                        # the die is no longer part of the row: its bit of the row number is the lowest bit of the set
        assert z.die == 1
        below = z.lg - 1                                                # bits of T under the die
        T = ((s[tile] << 1 | r >> below) << 1 | d[tile]) << below | get(r, 0, below)
        fs, F = h[tile] * N + mi[tile], z.halves * N
    else:
        T = s[tile] << z.lg | r
        fs, F = (z.halves * d[tile] + h[tile]) * N + mi[tile], z.dies * z.halves * N
    return dict(tile=tile, row=r, T=T, fs=fs, F=F, N=N, mi=mi[tile], d=d[tile], h=h[tile], working=len(np.unique(gn[on])))


def mat_out(z, R, m=None, keep=None):
    """Units written: arrays (place in memory, tile, T, first output) one line per unit. keep: only these lines of mat()."""
    m = m or mat(z, R)
    nb = 1 if R["e4"] else 2
    units = R["outs"] * nb // 64
    assert units * 64 == R["outs"] * nb and (units in (1, 2) or units % 4 == 0), ("outputs of a share", R["outs"])
    k = slice(None) if keep is None else keep
    dd, hh, v = home(z, m["T"][k])
    at = R["dest"] + v * R["tstep"] + m["fs"][k] * R["lstep"]
    i = np.arange(units)
    f = lambda a: np.broadcast_to(a[:, None], (len(at), units)).ravel()
    out = whole(f(dd), f(hh), (at[:, None] + i).ravel()), f(m["tile"][k]), f(m["T"][k]), (m["fs"][k][:, None] * R["outs"] + i * (64 // nb)).ravel()
    if R["both"]: out = np.concatenate([out[0] ^ 1 << 32, out[0]]), *(np.concatenate([a, a]) for a in out[1:])
    return out


def mat_in(z, R, m=None, keep=None):
    """Units of operands read by every (tile, row): places [lines, beats] in the own die of the tile."""
    m = m or mat(z, R)
    k = slice(None) if keep is None else keep
    _, hh, v = home(z, m["T"][k])
    at = R["xbase"] + v * R["xstep"] + m["fs"][k] * R["xshare"]
    return whole(m["d"][k][:, None], hh[:, None], at[:, None] + np.arange(R["beats1"] + 1))


def mat_weights(z, R):
    """(first block of a share, blocks of a share): own half; every share of the half (mi) has blocks of its own."""
    per = {0: 64, 1: 112, 2: 120}[R["wconv"]]                           # beats in a block: 4 KiB as they are, or 14 or 15 words of codes that become two words each
    n = -(-R["outs"] * (R["beats1"] + 1) // per)
    N = (1 << R["gx"]) * (1 << R["gy"])
    assert R["base"] % 64 == 0, "weights start in the middle of a block"
    assert N == 1 or n <= R["bstep"], ("weights of two shares overlap", n, R["bstep"])
    return R["base"] // 64 + np.arange(N) * R["bstep"], n


def check_matrix(z, recs, outputs, live, slices=1):
    """recs: all records of one matrix. live: token numbers. slices: how many times every output is made, from different inputs. -> units written"""
    live = np.asarray(sorted(live), I)
    outs = [(mat(z, R), R) for R in recs]
    F = outs[0][0]["F"]
    assert all(m["F"] == F and R["outs"] * F >= outputs for m, R in outs), ("too few outputs", F, recs[0]["outs"], outputs)
    n = np.zeros((z.sets << z.lg, F), I)
    at, who = [], []
    for m, R in outs:
        k = np.flatnonzero(np.isin(m["T"], live))
        np.add.at(n, (m["T"][k], m["fs"][k]), 1)
        a, t, T, o = mat_out(z, R, m, k)
        at.append(a), who.append(t)
        mat_weights(z, R)
    assert (n[live] == slices).all(), ("an output is missing or made twice", np.unique(n[live]))
    return one_writer(np.concatenate(at), np.concatenate(who))


def one_writer(at, who):
    """No unit twice, a 256-byte word from one tile only."""
    assert len(np.unique(at)) == len(at), "two results in one place"
    pairs = np.unique((at >> 2) << 9 | who)
    assert len(np.unique(pairs >> 9)) == len(pairs), "a word with parts of two tiles"
    return len(at)


# ------------------------------------------------------------------------------------------------------------------------------ attention
def step4(n):
    """64-byte beats of a line: 1, 2 or a multiple of 4"""
    return n if n <= 2 else -(-n // 4) * 4


def att(z, R, live):
    """One tile_att record; live: numbers of requests that live, (die, half) -> set. Every (tile, row) at work: tile, row, chain, request, token tau, head j, part, T, key/value head g."""
    C, G, Hg, q, P = 1 << R["chains"], 1 << R["glg"], R["hg1"] + 1, R["q1"] + 1, R["p1"] + 1
    d, h, c, p = grid(z)
    mi, gn, N = rect(z, R, c, p)
    long = z.rows // C                                                  # rows of a chain
    Tc = 1 if R["chosen"] else long // Hg
    assert Tc >= 1, "more heads than rows of a chain"
    Tg, K = R["tg1"] + 1, N * C
    assert Tg == -(-q // Tc), ("chains per list", Tg, q, Tc)
    S = K // Tg
    assert S >= 1, "a list needs more chains than a rectangle has"
    tile, ch, r = (a.ravel() for a in np.meshgrid(np.arange(len(d)), range(C), range(long), indexing="ij"))
    k = mi[tile] * C + ch
    n = signed(R["nfirst"], 16) + gn[tile] * S + k // Tg
    L, part = n // P, n % P
    rho, g = L // G, L % G
    tau, j = k % Tg * Tc + r // Hg, g * Hg + r % Hg
    ok = (n >= 0) & (k // Tg < S) & (r // Hg < Tc) & (tau < q)
    alive = np.zeros((z.dies, z.halves, 1 << 17), bool)
    for (a, b), some in live.items(): alive[a, b, list(some)] = True
    ok &= alive[d[tile], h[tile], np.clip(rho, 0, (1 << 17) - 1)]
    x = np.flatnonzero(ok)
    T = token(z, d[tile[x]], h[tile[x]], rho[x] * q + tau[x])
    return dict(tile=tile[x], row=ch[x] * long + r[x], chain=ch[x], rho=rho[x], tau=tau[x], j=j[x], g=g[x], part=part[x], T=T, d=d[tile[x]], h=h[tile[x]], P=P, G=G)


def att_out(z, R, a):
    n = (1 if R.get("e4") else 2) * R["outs"] + (8 if a["P"] > 1 else 0)                                 # section 7 says 2 outs bytes; results in E4M3 have one byte each
    vb = step4(-(-n // 64))
    dd, hh, v = home(z, a["T"])
    assert (dd == a["d"]).all() and (hh == a["h"]).all(), "a request outside its half"
    at = R["dest"] + v * R["tstep"] + a["j"] * vb + a["part"] * R["lstep"]
    f = lambda y: np.broadcast_to(y[:, None], (len(at), vb)).ravel()
    out = whole(f(dd), f(hh), (at[:, None] + np.arange(vb)).ravel()), f(a["tile"])
    return tuple(map(np.concatenate, zip(out, (out[0] ^ 1 << 32, out[1])))) if R.get("both") else out          # "die T[6] (both = 1: both dies)" holds for every kind of record


def att_in(z, R, a):
    kb = step4(R["beats1"] + 1)
    _, _, v = home(z, a["T"])
    at = R["qbase"] + v * R["qstep"] + a["j"] * kb
    return whole(a["d"][:, None], a["h"][:, None], at[:, None] + np.arange(R["beats1"] + 1))


def scan(z, R, live):
    """One tile_scan record, one line per (tile, token): tile, request, token tau, part, T. merge = 1: n counts requests and groups of tokens, every tile reads all P lists (the text does not say it; agreed 26 December)."""
    d, h, c, p = grid(z)
    n, P, Tg, q = signed(R["nfirst"], 16) + c + z.cols * p, R["p1"] + 1, R["tg1"] + 1, R["q1"] + 1
    part, m = (np.zeros_like(n), n) if R["merge"] else (n % P, n // P)
    tg, rho, Tq = m % Tg, m // Tg, -(-q // Tg)
    tile, k = (a.ravel() for a in np.meshgrid(np.arange(len(d)), np.arange(Tq), indexing="ij"))
    tau = tg[tile] * Tq + k
    alive = np.zeros((z.dies, z.halves, 1 << 17), bool)
    for (a, b), some in live.items(): alive[a, b, list(some)] = True
    x = np.flatnonzero((n[tile] >= 0) & (tau < q) & alive[d[tile], h[tile], np.clip(rho[tile], 0, (1 << 17) - 1)])
    tile = tile[x]
    return dict(tile=tile, rho=rho[tile], tau=tau[x], part=part[tile], T=token(z, d[tile], h[tile], rho[tile] * q + tau[x]), d=d[tile], h=h[tile], P=P, Tq=Tq)


def check_attention(z, recs, heads, q, live):
    made, at, who = [], [], []
    for R in recs:
        a = att(z, R, live)
        k = np.flatnonzero(a["j"] < heads)
        a = {n: (x[k] if isinstance(x, np.ndarray) else x) for n, x in a.items()}
        made.append((a["T"] * heads + a["j"]) * a["P"] + a["part"])
        u, w = att_out(z, R, a)
        at.append(u), who.append(w)
    made, P = np.concatenate(made), recs[0]["p1"] + 1
    want = np.concatenate([token(z, d, h, np.add.outer(np.array(sorted(some), I) * q, np.arange(q)).ravel()) for (d, h), some in live.items() if some])
    want = np.add.outer(want * heads * P, np.arange(heads * P)).ravel()
    assert len(made) == len(want) and (np.sort(made) == np.sort(want)).all(), ("heads missing or made twice", len(made), len(np.unique(made)), len(want))
    return one_writer(np.concatenate(at), np.concatenate(who))


def entries(R, req, g, e):
    """Unit of 64 bytes at which entry e of the list of key/value head g of a request starts. req: base, cap of the request table."""
    size = R["kesize"]
    b = req["base"] + (R["koff"] + g * R["kstep"]) * req["cap"]
    if R["kconv"] == 0: return b * 64 + np.asarray(e, I) * size
    per = {1: 112, 2: 120}[R["kconv"]] // size
    return (b + np.asarray(e, I) // per) * 64, np.asarray(e, I) % per


def sums(z, sbase, sstep, kstep, T, stack, group, channel):
    """Where 32 sums BF16 of a group of a channel go."""
    d, h, v = home(z, T)
    return whole(d, h, sbase + v * sstep + stack * kstep + z.nch * group + channel)


# ------------------------------------------------------------------------------------------------------------------------------ shapes of the brief
def full(z, R, q): return {(d, h): set(range(R)) for d in range(z.dies) for h in range(z.halves)}


def tokens(z, R, q): return {int(t) for d in range(z.dies) for h in range(z.halves) for t in token(z, d, h, np.arange(R * q))}


def mats(z, O, inputs, gx, gy, sets, nb=2, own=0, tstep=None, lstep=None, **more):
    """Records that make one matrix, straight from the text."""
    N = gx * gy
    F = z.halves * N * (1 if own else z.dies)
    outs = -(-O // F)
    if outs * nb not in (64, 128): outs = -(-outs * nb // 256) * 256 // nb
    lstep = lstep or outs * nb // 64
    R = dict(gx=gx.bit_length() - 1, gy=gy.bit_length() - 1, slast=sets - 1, outs=outs, e4=int(nb == 1), own=own, both=0, beats1=-(-inputs // 64) - 1, xbase=0, xstep=-(-inputs // 64), xshare=0, wconv=0, base=0, dest=0, tstep=tstep or F * lstep, lstep=lstep, **more)
    R["bstep"] = -(-outs * (R["beats1"] + 1) // 64)
    return [dict(R, sfirst=s & 255) for s in range(0, sets, z.tiles // N)]


def atts(z, heads, kv, q, requests, C, gx, gy, P=1, outs=192, chosen=0, tstep=None):
    Hg = -(-heads // kv)
    long = z.rows // C
    Tc = 1 if chosen else long // Hg
    Tg = -(-q // Tc)
    N = gx * gy
    S = N * C // Tg
    vb = step4(-(-(2 * outs + 8 * (P > 1)) // 64))
    R = dict(gx=gx.bit_length() - 1, gy=gy.bit_length() - 1, chains=C.bit_length() - 1, glg=kv.bit_length() - 1, hg1=Hg - 1, q1=q - 1, p1=P - 1, tg1=Tg - 1, chosen=chosen, outs=outs, dest=0, lstep=heads * vb, tstep=tstep or heads * vb * P, qbase=0, qstep=0, beats1=3)
    return [dict(R, nfirst=n & 0xFFFF) for n in range(0, requests * kv * P, z.tiles // N * S)]


def main():
    r = np.random.default_rng(1)
    for name, z in (("chip", CHIP), ("small die", DEMO)):
        b = np.arange(1 << 16)
        assert len(np.unique(port(z, b) << 21 | place(z, b))) == len(b)
        b = r.integers(0, 1 << 25, 3000) >> z.plg << z.plg              # any place: its blocks lie on all ports
        assert (np.sort(port(z, b[:, None] + np.arange(1 << z.plg)), 1) == np.arange(1 << z.plg)).all()
        u = np.arange(z.sets << z.vt + z.low)
        T = np.concatenate([token(z, d, h, u) for d in range(z.dies) for h in range(z.halves)])
        assert (np.sort(T) == np.arange(z.sets << z.lg)).all()
        d, h, v = home(z, T)
        assert (d == np.repeat(np.arange(z.dies), len(T) // z.dies)).all() and len(np.unique(d << 20 | h << 16 | v)) == len(T) and v.max() < len(T) // z.halves
        if z is CHIP: assert (v == (T >> 3 << 2 | T & 3)).all() and (d == T >> 6 & 1).all() and (h == T >> 2 & 1).all() and v.max() < 1024          # section 7, word for word
        print(f"{name}: {len(T)} tokens, every one with a line of its own; blocks and ports one to one")
    t = tokens(CHIP, 32, 8)
    for what, a in (("W_Q of M4", (32768, 7168, 2, 2, 8)), ("the same, one set on 32 tiles", (32768, 7168, 8, 4, 8)), ("W_O of M4", (7168, 8192, 2, 1, 8)), ("own weights", (11264, 512, 2, 2, 4, 2, 1))):
        print(what, check_matrix(CHIP, mats(CHIP, *a), a[0], t), "units")
    print("W_KV of M4, four tokens in a word", check_matrix(CHIP, mats(CHIP, 256, 7168, 1, 1, 8, 1, tstep=1, lstep=1024), 256, t))
    for what, a in (("M4, a list for every token", (128, 1, 8, 32, 1, 8, 1, 1, 192, 1)), ("M4 in two parts", (128, 1, 8, 32, 1, 8, 1, 2)), ("V4.1-Flash", (64, 1, 6, 32, 1, 1, 4, 1, 512)), ("8 groups of heads", (48, 8, 8, 32, 2, 1, 1, 1, 128)), ("M3", (64, 4, 4, 32, 2, 2, 1, 1, 128, 1))):
        recs = atts(CHIP, *a)
        print(what, len(recs), "records", check_attention(CHIP, recs, a[0], a[2], full(CHIP, a[3], a[2])), "units")
    t = tokens(DEMO, 8, 4)
    for a in ((2048, 256, 2, 2, 4), (256, 256, 1, 1, 4), (256, 1536, 2, 1, 4), (8, 256, 1, 1, 4, 2)): print("small die", a, check_matrix(DEMO, mats(DEMO, *a), a[0], t))
    for a in ((8, 1, 4, 8, 1, 2, 2), (4, 1, 2, 16, 1, 1, 1), (8, 1, 4, 8, 1, 2, 2, 1, 192, 1), (4, 1, 4, 4, 1, 2, 1, 2)): print("small die", a, check_attention(DEMO, atts(DEMO, *a), a[0], a[2], full(DEMO, a[3], a[2])))


if __name__ == "__main__":
    main()
