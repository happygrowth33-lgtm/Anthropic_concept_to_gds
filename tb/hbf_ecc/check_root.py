#!/usr/bin/env python3
"""Quick proof of bch_root.sv without a simulator build: python tb/hbf_ecc/check_root.py [bch_root.sv]

The text of bch_root.sv (only the forms gen_root.py writes: XOR of signals, ^(signal & mask), concatenations,
== 10'd0) is evaluated for many patterns of Lambda at once, one bit of a Python integer per pattern. The patterns
are no Lambda at all, each of the 70 bits of Lambda alone, and random ones. Every value x inside a slice is an
XOR of bits of Lambda, so equality at the first 71 patterns is a proof for every Lambda (the random ones only
show that the evaluation itself works). The wanted value is c(Lambda(a^-k)), c_j(y) = Tr(a^-15j y), computed
here with the table ALPHA of bch_code_pkg.sv, not with anything of gen_root.py. tb_root.sv does the same in the
simulator.
"""
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "rtl/hbf_ecc/bch_root.sv"
M, Q, N, K, R, T = 10, 1023, 572, 512, 60, 6

pkg = (ROOT / "rtl/hbf_ecc/bch_code_pkg.sv").read_text()
body = re.search(r"localparam gf_t ALPHA \[Q\] = '\{(.*?)\};", pkg, re.S)[1]
ALPHA = [int(v, 16) for v in re.findall(r"10'h([0-9a-f]+)", body)]
assert len(ALPHA) == Q and len(set(ALPHA)) == Q
LOG = {v: e for e, v in enumerate(ALPHA)}


def mul(a, b):
    return 0 if a == 0 or b == 0 else ALPHA[(LOG[a] + LOG[b]) % Q]


def tr(y):
    t, s = y, y
    for _ in range(M - 1):
        s = mul(s, s)
        t ^= s
    assert t in (0, 1)
    return t


def coord(y):
    return [tr(mul(ALPHA[(Q - 15 * j) % Q], y)) for j in range(M)]


rng = random.Random(7)
NR = 64
pats = [[0] * (T + 1)]
for p in range(70):
    lam = [0] * (T + 1)
    lam[p // M] = 1 << (p % M)
    pats.append(lam)
pats += [[rng.getrandbits(M) for _ in range(T + 1)] for _ in range(NR)]
NP = len(pats)
ALL = (1 << NP) - 1


def at(lam, k):
    e = (Q - k) % Q
    y = 0
    for i in range(T + 1):
        y ^= mul(lam[i], ALPHA[i * e % Q])
    return y


want = [[0] * M for _ in range(N)]          # want[k][j]: bit p = coordinate j at pattern p
root_want = [0] * N
for p, lam in enumerate(pats):
    for k in range(N):
        y = at(lam, k)
        c = coord(y)
        for j in range(M):
            want[k][j] |= c[j] << p
        root_want[k] |= (y == 0) << p
lam_bits = [[sum((pats[p][i] >> b & 1) << p for p in range(NP)) for b in range(M)] for i in range(T + 1)]

text = SRC.read_text()
mods = dict(re.findall(r"^module (bch_root_s\d+) \((.*?)^endmodule", text, re.S | re.M))
top = re.search(r"^module bch_root \((.*?)^endmodule", text, re.S | re.M)[1]


def run_slice(body):
    sig = {}

    def bits(ref):
        """value of one bit reference: name[i][j], name[i] (1-bit vector), lam[i][j]"""
        m = re.fullmatch(r"(\w+)\[(\d+)\](?:\[(\d+)\])?", ref.strip())
        if m is None:
            raise ValueError(ref)
        name, i, j = m[1], int(m[2]), m[3]
        if name == "lam":
            return lam_bits[i][int(j)]
        return sig[(name, i, int(j))] if j is not None else sig[(name, i)]

    def vec(expr):
        """list of 10 bit values (index 0 = bit 0) of a 10-bit expression"""
        expr = expr.strip()
        if expr.startswith("(") and expr.endswith(")") and depth0(expr[1:-1]):
            return vec(expr[1:-1])
        parts = split_xor(expr)
        if len(parts) > 1:
            out = [0] * M
            for p in parts:
                out = [a ^ b for a, b in zip(out, vec(p))]
            return out
        if expr.startswith("{"):
            items = [x.strip() for x in expr[1:-1].split(",")]
            return [bits(x) for x in reversed(items)]
        m = re.fullmatch(r"(\w+)\[(\d+)\]", expr)
        if m and m[1] in ("u", "x"):
            return [sig[(m[1], int(m[2]), j)] for j in range(M)]
        if expr == "l0":
            return [sig[("l0", j)] for j in range(M)]
        raise ValueError(expr)

    def bit(expr):
        expr = expr.strip()
        parts = split_xor(expr)
        if len(parts) > 1:
            v = 0
            for p in parts:
                v ^= bit(p)
            return v
        m = re.fullmatch(r"\^\(([\w\[\]]+) & (\d+)'h([0-9a-f]+)\)", expr)
        if m:
            src, mask = m[1], int(m[3], 16)
            if src == "l124":
                srcbits = lam_bits[1] + lam_bits[2] + lam_bits[4]
            else:
                srcbits = lam_bits[int(re.fullmatch(r"lam\[(\d)\]", src)[1])] if src.startswith("lam[") else None
            v = 0
            for b in range(int(m[2])):
                if mask >> b & 1:
                    v ^= srcbits[b]
            return v
        m = re.fullmatch(r"lam\[(\d)\]\[(\d+)\]", expr)
        if m:
            return lam_bits[int(m[1])][int(m[2])]
        return bits(expr)

    for line in body.splitlines():
        line = line.split("//")[0].strip()
        m = re.match(r"assign (\S+) = (.*);$", line)
        if not m:
            continue
        lhs, rhs = m[1], m[2]
        if lhs == "l124" or lhs == "root[i]":
            continue
        mm = re.fullmatch(r"(\w+)\[(\d+)\]\[(\d+)\]", lhs)
        if mm:
            sig[(mm[1], int(mm[2]), int(mm[3]))] = bit(rhs)
            continue
        mm = re.fullmatch(r"(u|x)\[(\d+)\]", lhs)
        if mm:
            for j, v in enumerate(vec(rhs)):
                sig[(mm[1], int(mm[2]), j)] = v
            continue
        mm = re.fullmatch(r"(\w+)\[(\d+)\]", lhs)
        if mm:
            name = mm[1]
            if name == "l0":
                sig[("l0", int(mm[2]))] = bit(rhs)
            else:
                sig[(name, int(mm[2]))] = bit(rhs)
            continue
        raise ValueError(line)
    n = 1 + max(i for (name, i, *_) in sig if name == "x")
    xs = [[sig[("x", i, j)] for j in range(M)] for i in range(n)]
    return xs


def depth0(s):
    d = 0
    for c in s:
        d += c in "({"
        d -= c in ")}"
        if d < 0:
            return False
    return d == 0


def split_xor(s):
    out, d, cur = [], 0, ""
    i = 0
    while i < len(s):
        c = s[i]
        d += c in "({"
        d -= c in ")}"
        if c == "^" and d == 0 and cur.strip() and not cur.strip().endswith("^"):
            out.append(cur)
            cur = ""
        else:
            cur += c
        i += 1
    out.append(cur)
    return [x for x in out if x.strip()]


slices = {}
for name, body in sorted(mods.items()):
    slices[name] = run_slice(body)
pos_of = {}
for m in re.finditer(r"assign root\[(\d+):(\d+)\] = r(\d+)\[(\d+):(\d+)\];", top):
    k1, k0, s, i1, i0 = map(int, m.groups())
    for d in range(k1 - k0 + 1):
        pos_of[k0 + d] = (f"bch_root_s{s}", i0 + d)
assert sorted(pos_of) == list(range(N)), "every position once"
bad_lin = bad_rand = bad_root = 0
nroots = 0
for k in range(N):
    s, i = pos_of[k]
    x = slices[s][i]
    lin = (1 << 71) - 1
    for j in range(M):
        d = x[j] ^ want[k][j]
        bad_lin += bin(d & lin).count("1")
        bad_rand += bin(d >> 71).count("1")
    r = ALL
    for j in range(M):
        r &= ~x[j] & ALL
    bad_root += bin(r ^ root_want[k]).count("1")
    nroots += bin(root_want[k]).count("1")
print(f"check_root {SRC.name}: {len(slices)} slices, {N} positions; 71 patterns: {bad_lin} wrong values; "
      f"{NR} random Lambda: {bad_rand} wrong values, {bad_root} wrong root bits ({nroots} roots wanted)")
print("check_root: PASS" if bad_lin == bad_rand == bad_root == 0 else "check_root: FAIL")
sys.exit(bad_lin + bad_rand + bad_root != 0)
