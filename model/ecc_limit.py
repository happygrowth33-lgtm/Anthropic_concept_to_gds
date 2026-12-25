#!/usr/bin/env python3
"""Which raw bit error rate does the error correction of the HBF base die bear, and what would a stronger code cost?

    python3 model/ecc_limit.py [output.json]    (default: results/ecc_limit.json; under a minute, only the standard library)

Calculated with exact binomial sums for one word (512 data, 60 check and 1 parity cell, six wrong cells corrected) and compared with
error rates that others measured on real chips. An independent program with the same formulas gave the same limit.
Marks:  [M] measured on real chips by others   [R] our own RTL, synthesis or simulation   [S] HBF specification 0.7.0
        [A] own assumption                      [C] calculated here
No measured data on flash made for HBF exist.
"""
import json, math, os, sys
from fractions import Fraction

UBER = 1e-16                                    # [S] table 33


# ---------------------------------------------------------------- binomial, two ways
def one(n, i, p):
    """P(exactly i of n cells are wrong)"""
    if p <= 0: return 1.0 if i == 0 else 0.0
    if p >= 1 or i > n: return 0.0
    return math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * math.log(p) + (n - i) * math.log1p(-p))


def tail(n, k, p):
    """P(at least k of n cells are wrong), summed from the largest term outwards"""
    if k <= 0 or p >= 1: return 1.0
    if p <= 0: return 0.0
    m = max(k, int(n * p)); r = p / (1 - p)
    top = one(n, m, p); s, t, i = 0.0, top, m
    while i <= n and t > s * 1e-17:
        s += t; t *= (n - i) / (i + 1) * r; i += 1
    t, i = top, m
    while i > k:
        t *= i / (n - i + 1) / r; i -= 1; s += t
        if t < s * 1e-17: break
    return min(s, 1.0)


def tail_exact(n, k, p):
    p = Fraction(p); q = 1 - p
    return 1 - sum(math.comb(n, i) * p ** i * q ** (n - i) for i in range(k))


def largest(f, target, lo=1e-7, hi=0.05):
    for _ in range(28):
        m = math.sqrt(lo * hi)
        lo, hi = (lo, m) if f(m) > target else (m, hi)
    return lo


# ---------------------------------------------------------------- a word: BCH plus one parity cell
class Word:
    """data bits, correction of t cells, field GF(2^m), one parity cell; the three marker cells are outside."""
    def __init__(s, data, t, m):
        s.data, s.t, s.m = data, t, m
        s.n = data + m * t + 1
        assert s.n <= 2 ** m, "code word too long for the field"
        s.dmin = 2 * t + 2                      # even weights only, thanks to the parity cell
        s.cache = {}

    def lookalike(s, w):
        """Share of the words with w wrong cells that lie within t cells of another code word (weights spread as in a random even code)."""
        if w not in s.cache:
            tot = 0
            for j in range(w % 2, s.t + 1, 2):
                for o in range(0, min(w, j) + 1):
                    if w + j - 2 * o >= s.dmin: tot += math.comb(w, o) * math.comb(s.n - w, j - o)
            s.cache[w] = tot / 2 ** (s.m * s.t)
        return s.cache[w]

    def lost(s, p): return tail(s.n, s.t + 1, p)                        # cannot be corrected, noticed or not
    def silent(s, p): return sum(one(s.n, w, p) * s.lookalike(w) for w in range(s.t + 2, s.t + 30))
    def uber(s, p): return s.lost(p) / s.data                           # a lost word counts as one error (JEDEC way of counting)


TODAY = Word(512, 6, 10)                        # [R] rtl/hbf_ecc/bch_code_pkg.sv


# ---------------------------------------------------------------- outer check words over a page
def outer(word, words, extra):
    """Expected lost data words per page / data bits per page. f noticed and e unnoticed lost words are put back if f + 2e <= extra."""
    N = words + extra
    def f(p):
        sil = word.silent(p); fl = max(word.lost(p) - sil, 0.0); ok = 1 - fl - sil
        exp = 0.0
        for e in range(0, 5):
            for g in range(0, min(N - e, extra + 14) + 1):
                if g + 2 * e <= extra: continue
                pr = math.comb(N, e) * math.comb(N - e, g) * sil ** e * fl ** g * ok ** (N - e - g)
                exp += pr * (e + g) * words / N
        return exp / (words * word.data)
    return f


# ---------------------------------------------------------------- pages differ
def spread(f, shape, cut=None, lo=1e-8, hi=0.5, n=60):
    """Average of f over pages whose raw rates follow a gamma distribution (shape; average 1), cut off at `cut` times the average."""
    st = math.log(hi / lo) / (n - 1)
    tab = [math.log(max(f(lo * math.exp(st * i)), 1e-300)) for i in range(n)]
    def g(x):
        u = min(max(math.log(max(x, lo) / lo) / st, 0.0), n - 1.0001); i = int(u)
        return math.exp(tab[i] + (tab[i + 1] - tab[i]) * (u - i))
    top = cut or 30.0
    xs = [top * (i + 0.5) / 400 for i in range(400)]
    ws = [x ** (shape - 1) * math.exp(-shape * x) for x in xs]
    tot = sum(ws); mean = sum(w * x for w, x in zip(ws, xs)) / tot
    return lambda avg: sum(w * g(avg * x / mean) for w, x in zip(ws, xs)) / tot


GAMMA, CUT = 1.8, 4.6                           # [M] arXiv 1808.04016 figure 6.8: fit gamma(1.8), average 1.4e-4, last bar at 6.5e-4 (2 bits per cell)


def limits(f):
    return {"pages alike": largest(f, UBER), "pages differ, spread cut at the largest page seen": largest(spread(f, GAMMA, CUT), UBER),
            "pages differ, fitted curve continued without end": largest(spread(f, GAMMA), UBER)}


def main(path):
    out = {}
    # 1. the code of today, exact fractions against floats
    chk = []
    for p in ("1/100000", "1/10000", "1/1000", "1/100"):
        x = float(tail_exact(573, 7, Fraction(p))); y = tail(573, 7, float(Fraction(p)))
        chk.append([p, x, y, x / 512]); assert abs(x / y - 1) < 1e-9
    out["today: raw rate, word lost (exact fractions), the same (floats), UBER"] = chk
    out["today: words with 8, 9, 10, 12 wrong cells that pass as right"] = [TODAY.lookalike(w) for w in (8, 9, 10, 12)]
    page = lambda p: -math.expm1(64 * math.log1p(-min(TODAY.lost(p), 1 - 1e-12)))
    # The base die senses a page again at another read voltage. Of the wrong cells of the first sense, a share stays wrong (no new ones): a cell is
    # wrong both times with probability share x p, and a word is lost if 7 such cells remain. Words that passed as right are never repeated.
    rep = lambda share: (lambda p: TODAY.silent(p) / 512 + TODAY.uber(share * p))
    out["today: limits"] = {**limits(TODAY.uber), "only the words that nobody notices": largest(lambda p: TODAY.silent(p) / 512, UBER),
                            **{f"a repeat leaves {100 * x:g} % of the wrong cells": largest(rep(x), UBER) for x in (0.065, 0.14, 0.25, 0.5)}}
    avg = spread(page, GAMMA, CUT)
    out["raw rate at which so many pages are sensed again: 1 %, 5.3 % (5 % of the speed at tR 3 us)"] = {"pages alike": [largest(page, x) for x in (0.01, 0.0526)], "average, pages differ": [largest(avg, x) for x in (0.01, 0.0526)]}

    # 2. other codes. spare: bytes per 4 KiB with 3 marker cells per word as today, unless said otherwise
    def spare(word, words, extra=0, marks=3): return (word.n + marks) * (words + extra) / 8 - 4096
    cand = [("t = 6 on 64 bytes, today", TODAY, 64, 0, 3), ("t = 6 on 64 bytes + P and Q", TODAY, 64, 2, 3), ("t = 6 on 64 bytes + P", TODAY, 64, 1, 3),
            ("t = 5 on 64 bytes + P and Q", Word(512, 5, 10), 64, 2, 3), ("t = 5 on 64 bytes + P and Q, no marker cells", Word(512, 5, 10), 64, 2, 0), ("t = 5 on 64 bytes + P", Word(512, 5, 10), 64, 1, 3),
            ("t = 4 on 64 bytes + P and Q", Word(512, 4, 10), 64, 2, 3),
            ("t = 11 on 128 bytes", Word(1024, 11, 11), 32, 0, 3), ("t = 10 on 128 bytes + P", Word(1024, 10, 11), 32, 1, 3), ("t = 9 on 128 bytes + P and Q", Word(1024, 9, 11), 32, 2, 3),
            ("t = 21 on 256 bytes", Word(2048, 21, 12), 16, 0, 3), ("t = 39 on 512 bytes", Word(4096, 39, 13), 8, 0, 3), ("t = 72 on 1 KiB", Word(8192, 72, 14), 4, 0, 3),
            ("t = 256 on 4 KiB, no parity or marker cell used", Word(32768, 255, 16), 1, 0, 0)]
    codes = []
    for name, w, k, x, mk in cand:
        f = outer(w, k, x) if x else w.uber
        l = limits(f)
        # cells of the decoders per stack: grows with t x m at the same rate [A]; today 0.746 mm2 after synthesis [R]; P and Q are a count of gates, 0.071 mm2 [A]
        mm2 = 0.7463 * w.t * w.m / 60 + 0.0355 * x
        codes.append({"code": name, "spare_bytes_per_4KiB": round(spare(w, k, x, mk), 1), "limits": l, "silent_share_at_t+2": w.lookalike(w.t + 2), "mm2_per_stack": round(mm2, 2)})
    out["codes"] = codes
    # A second sense that leaves 25 % of the wrong cells: with longer words nearly nothing passes as right by mistake, so nothing stops the gain
    out["limit with a second sense that leaves 25 % of the wrong cells"] = {name: largest(lambda p, w=w: (w.silent(p) + w.lost(0.25 * p)) / w.data, UBER) for name, w, k, x, mk in cand if x == 0 and w.data <= 2048}
    pq = outer(TODAY, 64, 2)
    for name, f in (("today", TODAY.uber), ("P and Q", pq)):
        whole, cut, a = spread(f, GAMMA), spread(f, GAMMA, CUT), largest(spread(f, GAMMA), UBER)
        out[f"{name}: at the limit for the average {a:.2e}, share of the lost bits from pages worse than the worst page seen"] = max(0.0, 1 - cut(a) / whole(a))
    out["P and Q: UBER at raw 1e-4, 5e-4, 7.4e-4, 1e-3"] = [pq(p) for p in (1e-4, 5e-4, 7.4e-4, 1e-3)]

    # 3. how often does a page fail? reads of the package, and pages that are written anew [R] README.md, docs/hbf_base_die.md
    reads = 4 * 2.87e12 / 4096                  # pages per second and package
    p16, month = largest(TODAY.uber, UBER), 30 * 86400
    def fails_once(p, flicker, n):              # P(a word fails in at least one of n reads); a share `flicker` of the wrong cells is drawn anew at every read
        return sum(one(573, k, p * (1 - flicker)) * -math.expm1(n * math.log1p(-min(tail(573, 7 - k, p * flicker), 1 - 1e-16))) for k in range(0, 30))
    res = {"seconds between reads that fail at the first sense, raw rate 7.5e-5": 1 / (reads * 64 * TODAY.lost(p16))}
    for name, per in (("1,024 pages per block, 500,000 reads", 500_000 / 1024), ("256 pages per block, 1 million reads", 1_000_000 / 256)):
        # [M] arXiv 1808.04016 figure 6.22: about 20 % of the wrong cells change from read to read at a raw rate of 1e-4, 10 % at 5e-4 (2 bits per cell)
        res[name] = {"reads of a page before it is written again": per, **{f"minutes between pages that fail for the first time, {100 * f:g} % flicker": per / (reads * 64 * fails_once(p16, f, per)) / 60 for f in (0.0, 0.1, 0.2, 1.0)}}
    word = 1 / (reads * 64 * month)             # one lost word in 30 days
    res["raw limit for one lost page in 30 days"] = {"without a second sense": largest(TODAY.lost, word), **{f"a second sense leaves {100 * x:g} %": largest(lambda p: TODAY.silent(p) + TODAY.lost(x * p), word) for x in (0.065, 0.12, 0.25, 0.5)}}
    out["lost pages"] = res

    # 3b. rewriting takes time of the planes: 179 GB/s per channel, 128 planes [R]; 75 us per page, 3 ms per erase [A]
    share = lambda pages, rd, prog: 179e9 / 4096 / 128 / (rd / pages) * (prog + 3e-3 / pages)
    # the wide gap: 1.9 times the program time; the chips of arXiv 2209.05566 took 200 us in the usual mode, so 380 us [M]
    out["share of the time of a plane for rewriting at the full read rate, program time 75, 142.5 and 380 us"] = {"1,024 pages, 500,000 reads": [share(1024, 5e5, t) for t in (75e-6, 142.5e-6, 380e-6)], "256 pages, 1 million reads": [share(256, 1e6, t) for t in (75e-6, 142.5e-6, 380e-6)]}

    # 4. measured rates, brought to 24 h at 85 C
    kb = 8.617333e-5
    af = lambda ea, hot, cold: math.exp(ea / kb * (1 / (cold + 273.15) - 1 / (hot + 273.15)))
    out["24 h at 85 C in months at 30 C"] = {"1.04 eV": 24 * af(1.04, 85, 30) / 730.5, "1.1 eV": 24 * af(1.1, 85, 30) / 730.5, "test baked 13 h at 85 C for 12 months": 24 / 13 * 12}
    out["50 min at 120 C in hours at 85 C"] = [50 / 60 * af(e, 120, 85) for e in (1.04, 1.1)]
    fig8 = {0: (.119, .371, .496, .615, .741, .866), 3: (.496, .866, 1.111, 1.237, 1.481, 1.607), 10: (1.355, 1.725, 1.977, 2.347, 2.591, 2.961)}   # [M] arXiv 2209.05566 figure 8(a), random data, own reading
    ext = lambda r: r[4] + (r[5] - r[4]) * math.log(24 / 13 * 12 / 6) / math.log(2)
    out["usual 1-bit mode after 24 h at 85 C, 1e-3, by thousands of cycles"] = {k: ext(r) for k, r in fig8.items()}
    out["usual 1-bit mode, one step of the drawing"] = 0.124
    k3, k10 = ext(fig8[3]), ext(fig8[10]); grow = math.log(k10 / k3) / math.log(10 / 3)
    out["usual 1-bit mode, if 100,000 rewrites wear like 80,000 cycles (the erase does 80 % of the stress), 1e-3, continued far beyond the data"] = k10 * 8 ** grow
    # wide gap: 2-bit chips, erased against lowest written state [M] arXiv 2605.05119 fig 6(c), table 2. A quarter of the cells is in each state; with 1 bit half: twice the rate [C]
    rd = 2.35                                   # [M] arXiv 1808.04016 fig 6.24(a): errors between these two states 1.0e-4 -> 2.35e-4 after 500,000 reads, 10,000 cycles
    out["gap as in 2-bit chips, 10,000 cycles"] = {"as published": 5.1e-6, "for 1-bit data": 1.02e-5, "and 500,000 reads, growth as in fig 6.24(a)": 1.02e-5 * rd, "and 500,000 reads, absolute increase of fig 6.24(a), twice": 1.02e-5 + 2 * 1.35e-4}
    # the same two states in older chips (30 to 40 layers): arXiv 1808.04016 fig 6.24(a), 10,000 cycles, 2 days old, before and after 500,000 reads
    out["the same two states in older 2-bit chips, 10,000 cycles: as published, for 1-bit data"] = {"no more reads": [1.0e-4, 2.0e-4], "500,000 reads": [2.35e-4, 4.7e-4]}
    up = math.log(5.1 / 0.63) / math.log(10 / 3)                                      # [M] same figure: 0.63e-6 at 3,000 and 5.1e-6 at 10,000 cycles
    today_avg, pq_avg = (out["today: limits"], codes[1]["limits"])
    out["gap as in 2-bit chips: rewrites at which the average limit is reached, if the growth goes on"] = {"power of the growth": up,
        **{f"{c}, {r}": [1e4 * (l[k] / (1.02e-5 * f)) ** (1 / up) for k in ("pages differ, fitted curve continued without end", "pages differ, spread cut at the largest page seen")]
           for c, l in (("today", today_avg), ("P and Q", pq_avg)) for r, f in (("few reads", 1.0), ("500,000 reads", rd))}}
    # what a data sheet of flash built for 1 bit promises: 100,000 cycles, 10 years, 1 wrong bit per 528 bytes corrected (Hynix HY27UF082G2B, 2008, planar)
    out["raw rate that such a data sheet needs, for one lost bit in 1e12 and in 1e15"] = [largest(lambda p: tail(4224, 2, p) / 4096, u, 1e-12, 1e-3) for u in (1e-12, 1e-15)]
    out["codes that others chose for 1-bit flash, raw limit"] = {"10 cells in 1 KiB (FlashX, arXiv 2611.25580)": largest(lambda p: tail(8192 + 140, 11, p) / 8192, UBER), "64 cells in 1 KiB (KVNAND, arXiv 2512.03608 table I)": largest(lambda p: tail(9088, 65, p) / 8192, UBER)}
    # heat: 8 pJ/bit and 197 W per stack at full speed [R] docs/npu_hbf_design.md; decoders 1.49 W today [R]; power grows with t x m [A]
    out["more heat per byte read, share of 197 W"] = {"P and Q: 33 beats for 32 (upper end) + its logic": 1 / 32 + 0.153 / 197, "t = 11 on 128 bytes": 1.49 * (121 / 60 - 1) / 197, "t = 21 on 256 bytes": 1.49 * (252 / 60 - 1) / 197}
    out["no wrong bit in 4.83e11: upper limit with 95 % confidence"] = 3 / 4.83e11
    json.dump(out, open(path, "w"), indent=1)
    return out


if __name__ == "__main__":
    o = main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "../results/ecc_limit.json"))
    for k, v in o.items():
        print(k)
        for line in ([f"{a}: {b}" for a, b in v.items()] if isinstance(v, dict) else v if isinstance(v, list) else [v]): print("   ", line)
