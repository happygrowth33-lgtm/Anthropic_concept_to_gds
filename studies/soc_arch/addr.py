"""Address rules of the brief: block number -> port and place is one to one, the last 8 MiB of a half are the scratch RAM, lines of tokens spread over the ports, row codes."""
import random
from collections import Counter
def m2(a): return (a << 1 & 15) ^ (3 if a & 8 else 0)                   # times x in GF(16), x^4 = x + 1
def port(b):
    p, k = 0, 0
    ns = [b >> 4 * i & 15 for i in range(7)]
    for n in reversed(ns): p = m2(p) ^ n                                # Horner: n0 + x n1 + x^2 n2 ...
    return p
rnd = random.Random(2)
for _ in range(2000):
    place = rnd.randrange(1 << 21)
    assert sorted(port(place << 4 | i) for i in range(16)) == list(range(16))
scr = range(2 ** 25 - 2048, 2 ** 25)
c = Counter((port(b), b >> 4) for b in scr)
assert len(c) == 2048 and {p >> 7 for _, p in c} == {2 ** 14 - 1} and Counter(port(b) for b in scr) == {p: 128 for p in range(16)}
print("one to one; scratch RAM = blocks", hex(scr[0]), "to", hex(scr[-1]), "= unit addresses from", hex(scr[0] << 6), "; 128 places on every port")
worst = max((max(Counter(port(s * i + o) for i in range(64)).values()), s) for s in range(1, 513) for o in (0, 5))
print("64 lines with a distance of 1 to 512 blocks: at most", worst, "on one port, even would be 4")
for own in (0, 1):                                                      # row r of a tile and the line of its token
    for d in (0, 1):
        for s in range(16 if not own else 8):
            seen = set()
            for r in range(128):
                T = (s & 7) << 8 | (r >> 6) << 7 | d << 6 | r & 63 if own else s << 7 | r
                v, h = (T >> 3) << 2 | T & 3, T >> 2 & 1
                line6 = (r >> 3 & 15) << 2 | r & 3                      # v[5:2] and v[1:0], or r6 in place of d
                assert r == (line6 >> 2) << 3 | h << 2 | line6 & 3
                if not own: assert v == s << 6 | line6
                seen.add((h, v))
            assert len(seen) == 128
print("row code {half, line6}: r = {line6[5:2], half, line6[1:0]}")
I, O, N = 7168, 32768, 16
print("M4 W_Q: beats", I // 64, "shares", 4 * N, "outputs", O // 4 // N, "bstep", O // 4 // N * I // 4096, "blocks, xstep", I // 64, "tstep", O * 2 // 64, "lstep", O // 4 // N * 2 // 64, "cycles", O // 4 // N * I // 64)
