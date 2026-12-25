"""Reference model of the base-die BCH code, written from the definition of the code alone.

The code, fixed for the project:
  GF(2^10) with x^10 + x^3 + 1; g(x) = lcm of the minimal polynomials of a^1, a^3, .., a^11
  c[511:0] data, bit i = coefficient of x^(60+i); c[571:512] check bits, bit 512+j = x^j
  c[572] parity of c[571:0]; c[575:573] = 000 when programmed; erased cells read 1
A word is erased when at least two marker cells read 1 and at most 8 cells of c[571:0]
read 0. Otherwise it is decoded up to distance 6 over c[572:0]: the minimum distance is
at least 14 (12 consecutive roots, plus the parity cell), so the code word within that
distance is unique when there is one, and any correct decoder gives the same answer.
This one uses Berlekamp-Massey with division and tries all 1023 positions with
logarithm tables; the hardware does neither, and nothing here is shared with rtl/.

Words are Python ints, bit i = cell i. The *_bits helpers work on numpy arrays of
0/1 (one row per word) for fast batches.
"""
import numpy as np

M, Q, T, K = 10, 1023, 6, 512
PRIM = (1 << 10) | (1 << 3) | 1
ZMAX = 8

EXP = [0] * (2 * Q)
LOG = [-1] * (Q + 1)
_x = 1
for _e in range(Q):
    EXP[_e] = EXP[_e + Q] = _x
    LOG[_x] = _e
    _x <<= 1
    if _x >> M:
        _x ^= PRIM
assert sorted(LOG[1:]) == list(range(Q))
EXP_NP = np.array(EXP[:Q], dtype=np.int64)


def gmul(a, b):
    return 0 if a == 0 or b == 0 else EXP[LOG[a] + LOG[b]]


def gdiv(a, b):
    return 0 if a == 0 else EXP[(LOG[a] - LOG[b]) % Q]


def _minpoly(j):
    """Product of (x - a^e) over the conjugates e of j, as an int over GF(2)."""
    conj = sorted({j * (1 << l) % Q for l in range(M)})
    p = [1]
    for e in conj:
        p = [0] + p
        for i in range(len(p) - 1):
            p[i] ^= gmul(p[i + 1], EXP[e])
    assert set(p) <= {0, 1}
    return sum(c << i for i, c in enumerate(p))


def _clmul(a, b):
    r = 0
    for i in range(b.bit_length()):
        if b >> i & 1:
            r ^= a << i
    return r


def polymod(a, g):
    dg = g.bit_length() - 1
    for i in range(a.bit_length() - 1, dg - 1, -1):
        if a >> i & 1:
            a ^= g << (i - dg)
    return a


_MP = {_minpoly(j) for j in range(1, 2 * T, 2)}
GEN = 1
for _p in sorted(_MP):
    GEN = _clmul(GEN, _p)
R = GEN.bit_length() - 1                    # degree of g(x)
N = K + R                                   # cells under the BCH code
CW = N + 4
assert R == 60 and len(_MP) == T
MASK_N = (1 << N) - 1
MASK_K = (1 << K) - 1


def popcount(x):
    return bin(x).count("1")


def poly_to_cell(k):
    """Polynomial position x^k -> cell index."""
    return K + k if k < R else k - R


# ------------------------------------------------------------------ encoder
def encode(d):
    chk = polymod(d << R, GEN)
    par = (popcount(d) + popcount(chk)) & 1
    return d | chk << K | par << N


# generator matrix: row i = code word of data bit i (the code is linear)
G_BITS = np.array([[encode(1 << i) >> c & 1 for c in range(CW)] for i in range(K)], dtype=np.float32)


def to_bits(vals, width):
    """List of ints -> uint8 array (len, width), bit i in column i."""
    nbytes = (width + 7) // 8
    raw = b"".join(int(v).to_bytes(nbytes, "little") for v in vals)
    arr = np.unpackbits(np.frombuffer(raw, dtype=np.uint8).reshape(len(vals), nbytes), axis=1, bitorder="little")
    return arr[:, :width]


def from_bits(bits):
    """uint8 array (n, width) -> list of ints."""
    packed = np.packbits(bits.astype(np.uint8), axis=1, bitorder="little")
    return [int.from_bytes(row.tobytes(), "little") for row in packed]


def encode_bits(dbits):
    return (dbits.astype(np.float32) @ G_BITS).astype(np.int64) & 1


# ------------------------------------------------------------------ decoder
def syndromes(c):
    """S_1 .. S_2T of the received polynomial (index 0 unused): sums of a^(jk) over its terms."""
    r = (c & MASK_K) << R | (c >> K & ((1 << R) - 1))       # bit k = coefficient of x^k
    k = np.nonzero(to_bits([r], N)[0])[0]
    return [0] + [int(np.bitwise_xor.reduce(EXP_NP[j * k % Q])) if len(k) else 0 for j in range(1, 2 * T + 1)]


def berlekamp_massey(s):
    """Connection polynomial (list, index = degree) and its length, with division."""
    C, B = [1] + [0] * (2 * T), [1] + [0] * (2 * T)
    L, m, b = 0, 1, 1
    for n in range(2 * T):
        d = s[n + 1]
        for i in range(1, L + 1):
            d ^= gmul(C[i], s[n + 1 - i])
        if d == 0:
            m += 1
            continue
        coef = gdiv(d, b)
        old = C[:]
        for i in range(2 * T + 1 - m):
            C[i + m] ^= gmul(coef, B[i])
        if 2 * L <= n:
            L, B, b, m = n + 1 - L, old, d, 1
        else:
            m += 1
    return C, L


def roots(C):
    """Exponents k in 0..Q-1 with C(a^-k) = 0."""
    k = np.arange(Q)
    val = np.zeros(Q, dtype=np.int64)
    for i, ci in enumerate(C):
        if ci:
            val ^= EXP_NP[(LOG[ci] - i * k) % Q]
    return [int(x) for x in k[val == 0]]


def is_erased(c):
    marks = popcount(c >> N + 1 & 7)
    zeros = N - popcount(c & MASK_N)
    return marks >= 2 and zeros <= ZMAX


def decode(c):
    """-> (data, ncorr, uecc, erased) as the decoder must give them."""
    data = c & MASK_K
    if is_erased(c):
        return data, 0, 0, 1
    sp = popcount(c & (MASK_N | 1 << N)) & 1               # parity of c[572:0]
    s = syndromes(c)
    if not any(s):
        return data, sp, 0, 0                               # at most the parity cell is wrong
    C, L = berlekamp_massey(s)
    if L > T:
        return data, 0, 1, 0
    pos = roots(C)
    if len(pos) != L or any(k >= N for k in pos):
        return data, 0, 1, 0
    n = L + (sp ^ (L & 1))                                  # the parity cell may be wrong too
    if n > T:
        return data, 0, 1, 0
    for k in pos:
        data ^= (1 << poly_to_cell(k)) & MASK_K
    return data, n, 0, 0


# syndrome bits of S_1, S_3, .., S_11 for a batch: a word is clean when all are zero
H_BITS = np.array([[EXP[j * k % Q] >> b & 1 for j in range(1, 2 * T, 2) for b in range(M)]
                   for k in range(N)], dtype=np.float32)
POLY_OF_CELL = np.array([c - K if c >= K else c + R for c in range(N)])


def decode_bits(cbits):
    """Batch decode of a uint8 array (n, 576): returns data ints and arrays ncorr, uecc, erased."""
    n = cbits.shape[0]
    rpoly = np.zeros((n, N), dtype=np.float32)
    rpoly[:, POLY_OF_CELL] = cbits[:, :N]
    dirty = ((rpoly @ H_BITS).astype(np.int64) & 1).any(axis=1)
    sp = cbits[:, :N + 1].sum(axis=1) & 1
    marks = cbits[:, N + 1:N + 4].sum(axis=1)
    zeros = N - cbits[:, :N].sum(axis=1)
    erased = (marks >= 2) & (zeros <= ZMAX)
    data = from_bits(cbits[:, :K])
    ncorr = np.where(erased, 0, sp).astype(np.int64)
    uecc = np.zeros(n, dtype=np.int64)
    words = None
    for i in np.nonzero(dirty & ~erased)[0]:
        if words is None:
            words = from_bits(cbits)
        data[i], ncorr[i], uecc[i], _ = decode(words[i])
    return data, ncorr, uecc, erased.astype(np.int64)
