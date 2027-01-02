"""What one attention tile has to read, to compute and to store for a record: written from docs/design/soc.md, sections 5 to 8, not from the RTL.

plan(shape, me, record, table) -> Job: idle or not, every 256-byte word that has to be read, with its group, and what is stored where.
results(job, mem) -> {(die, half, port, word): 256 bytes}, exact: the sums and the attention come from tb/attn/ref.py, the rounding stands here with whole numbers.
Bit positions come from studies/soc_arch/records.py and from nowhere else. check_ref.py compares all of this with formulas that somebody else has written."""
import importlib.util
import math
import os
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True


def _load(name, path):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


R = _load("soc_records", ROOT / "studies/soc_arch/records.py")
A = _load("attn_ref", ROOT / "tb/attn/ref.py")
UNIT, WORD, BLOCK = 64, 256, 4096                                       # bytes: unit of the addresses in records, word of a port, block


# ------------------------------------------------------------------------------------------------------------------------ shape of a die
@dataclass(frozen=True)
class Shape:
    name: str
    die: int                                                            # bits of a token number T below its set, from above: die, vector tile, half, two low bits
    vt: int
    half: int
    cols: int                                                           # columns of tiles, and of ports in a row
    tile_y: tuple                                                       # per half: the rows of its tiles
    port_lg: int
    port_y: tuple                                                       # per half: row of ports 0 .. cols - 1, row of the others
    ctl: tuple                                                          # node of the controller
    reqs: int = 64                                                      # requests of a half (tools/soc/dies.toml)

    @property
    def lg(z): return z.die + z.vt + z.half + 2
    @property
    def rows(z): return 1 << z.lg
    @property
    def halves(z): return len(z.tile_y)
    @property
    def tiles(z): return z.cols * len(z.tile_y[0])                      # of a half


CHIP = dict(cols=8, tile_y=((1, 2, 3, 4), (8, 9, 10, 11)), port_lg=4, port_y=((5, 0), (7, 12)), ctl=(0, 6))
DEMO = dict(cols=2, tile_y=((1, 2),), port_lg=1, port_y=((0,),), ctl=(0, 3), reqs=8)
SHAPES = {"chip": Shape("chip", 1, 3, 1, **CHIP),                       # 128 rows, the product
          "chip32": Shape("chip32", 1, 1, 1, **CHIP),
          "chip16": Shape("chip16", 1, 0, 1, **CHIP),                   # 16 rows: the smallest one in which tokens live on both dies and in both halves
          "chip8": Shape("chip8", 0, 0, 1, **CHIP),
          "demo": Shape("demo", 0, 1, 0, **DEMO)}                       # 8 rows, soc.md section 18


@dataclass(frozen=True)
class Tile:
    die: int
    half: int
    c: int                                                              # column in the half, 0 ..
    p: int                                                              # row in the half, 0 ..

    def xy(t, z): return t.c + 1, z.tile_y[t.half][t.p]
    def number(t, z): return 32 * t.half + 8 * t.p + t.c                # 5.5: 32 h + 8 (row in the half) + x - 1, in every mesh


# ------------------------------------------------------------------------------------------------------------------------------ addresses
def _gf16(a, b):                                                        # product in GF(16), x^4 = x + 1
    r = 0
    for i in range(4):
        if b >> i & 1:
            r ^= a << i
    for i in (6, 5, 4):
        if r >> i & 1:
            r ^= 0b10011 << (i - 4)
    return r


def _powers():
    p, out = 1, []
    for _ in range(7):
        out.append(p)
        p = _gf16(p, 2)
    return out


X = _powers()


@lru_cache(1 << 16)
def port_place(z, b):
    """Block number of a half -> port, place in the port (6.1; section 18 for a small number of ports)."""
    k, p = z.port_lg, 0
    for i in range(math.ceil(25 / k)):
        n = b >> k * i & (1 << k) - 1
        p ^= _gf16(n, X[i]) if k == 4 else n
    return p, b >> k


def port_node(z, h, p): return p % z.cols + 1, z.port_y[h][p // z.cols]


def word_at(z, h, unit):
    """Address in units of 64 bytes inside a half -> (half, port, 256-byte word of the port)."""
    unit &= (1 << 31) - 1
    p, place = port_place(z, unit >> 6)
    return h, p, place * 16 + (unit >> 2 & 15)


# -------------------------------------------------------------------------------------------------------------------------------- tokens
def split(z, T):
    """Token number -> die, half, line."""
    low, r = T & 3, T >> 2
    half = r & (1 << z.half) - 1
    r >>= z.half
    vt = r & (1 << z.vt) - 1
    r >>= z.vt
    die = r & (1 << z.die) - 1
    s = r >> z.die
    return die, half, ((s << z.die | die) << z.vt | vt) << 2 | low      # v = {T[10:3], T[1:0]}: T without the bit of the half


def slot(z, die, half, u):
    """Slot u of a half of a die -> token number: T = {u[8:5], d, u[4:2], h, u[1:0]}."""
    low, r = u & 3, u >> 2
    vt, s = r & (1 << z.vt) - 1, r >> z.vt
    return (((s << z.die | die) << z.vt | vt) << z.half | half) << 2 | low


def line_units(n):
    """1, 2 or a multiple of 4."""
    return n if n <= 2 else -(-n // 4) * 4


# ------------------------------------------------------------------------------------------------------------------------------- rounding
def round_mant(a, bits):
    """a > 0 -> (m, e) with m of `bits` bits, m 2^e nearest to a, ties to even."""
    e = a.bit_length() - bits
    if e <= 0:
        return a << -e, e
    m, rest, half = a >> e, a & (1 << e) - 1, 1 << (e - 1)
    if rest > half or (rest == half and m & 1):
        m += 1
        if m >> bits:
            m, e = m >> 1, e + 1
    return m, e


def to_bf16(v, exp):
    """v 2^exp, v a whole number -> BF16, nearest, ties to even; zero is +0."""
    if v == 0:
        return 0
    m, e = round_mant(abs(v), 8)
    ex = e + exp + 7 + 127
    assert 0 < ex < 255, ("outside the normal numbers of BF16", v, exp)
    return (0x8000 if v < 0 else 0) | ex << 7 | (m - 128)


def to_e4m3(v, exp):
    """v 2^exp -> E4M3, nearest, ties to even, stops at 448; what becomes zero is +0."""
    a, s = abs(v), 0x80 if v < 0 else 0
    if a == 0:
        return 0
    m, e = round_mant(a, 4)
    if e + exp >= -9:                                                   # a normal number: m 2^(e + exp), m = 8 .. 15; the smallest has m 2^-9
        code = (e + exp + 9 + 1 << 3) + (m - 8)
        return s | min(code, 0x7E)
    sh = -(exp + 9)                                                     # subnormal: units of 2^-9
    if sh <= 0:
        m = a << -sh
    else:
        m, rest, half = a >> sh, a & (1 << sh) - 1, 1 << (sh - 1)
        m += rest > half or (rest == half and m & 1)
    assert m <= 8
    return s | m if m else 0


def bf16_value(c):
    """Normal BF16 -> (whole number, exponent)."""
    if c & 0x7FFF == 0:
        return 0, 0
    assert 0 < c >> 7 & 255 < 255
    return (128 + (c & 127)) * (-1 if c >> 15 else 1), (c >> 7 & 255) - 134


def signed(v, w): return v - (1 << w) if v >> (w - 1) & 1 else v


def pack_results(codes, e4):
    """Numbers of a line -> bytes, little end first."""
    return np.asarray(codes, np.uint8 if e4 else "<u2").tobytes()


# --------------------------------------------------------------------------------------------------------------------------------- records
FIELDS = {k: {n: (b, w) for n, b, w, _ in f} for k, f in R.REC.items()}
KIND_OF = {0: "tile_mat", 1: "tile_att", 2: "tile_scan", 3: "tile_state"}
SIGNED = {"sfirst": 8, "nfirst": 16, "rexp": 6}


def encode(kind, f):
    """Fields (signed ones as signed numbers) -> 512 bits."""
    f = dict(f, op={v: k for k, v in KIND_OF.items()}[kind])
    return R.pack(kind, **{n: v & (1 << FIELDS[kind][n][1]) - 1 if n in SIGNED else v for n, v in f.items()})


class Rec(dict):
    """A record as fields; a name that is not given is 0."""
    def __init__(s, kind, **f):
        super().__init__(f)
        s.kind = kind
        for n in f:
            assert n in FIELDS[kind], (kind, n)

    def __missing__(s, n):
        assert n in FIELDS[s.kind], (s.kind, n)
        return 0

    def bits(s): return encode(s.kind, s)


@dataclass
class Request:                                                          # an entry of the table of requests
    base: int = 0
    len: int = 0
    live: int = 0
    fbase: int = 0
    cap: int = 0
    acc: int = 0


DEAD = Request()


@dataclass
class Group:
    kind: str                                                           # "weights", "operands"
    members: int
    must: frozenset                                                     # nodes (x, y) that ask, so all of them have to be in the mask
    may: frozenset                                                      # nodes that may be in the mask as well: they are idle or drop the word
    gidx: int                                                           # the bits of gidx that the text fixes ...
    care: int                                                           # ... and which these are
    also: tuple = ()                                                    # another number that is taken as well: (bits, care)


@dataclass
class Job:
    kind: str
    idle: bool = True
    error: bool = False
    rec: Rec = None
    reads: dict = field(default_factory=dict)                           # (half, port, word) -> Read
    beats: int = 0                                                      # beats in the rows
    att: dict = None
    mat: dict = None


@dataclass
class Read:
    what: str                                                           # "operand", "weight", "list", "entry"
    group: Group = None
    must: bool = True                                                   # False: may be read, nobody needs it
    fill: tuple = None                                                  # content that the test has to put there: ("codes",) or ("items", [units])


def rectangle(z, me, rec):
    """-> N, place in the rectangle, number of the rectangle, rectangles of a half."""
    gx, gy = 1 << rec["gx"], 1 << rec["gy"]
    assert z.cols % gx == 0 and len(z.tile_y[0]) % gy == 0, "rectangles do not fit"
    return gx * gy, me.c % gx + gx * (me.p % gy), me.c // gx + z.cols // gx * (me.p // gy), z.tiles // (gx * gy)


def same_place(z, rec, half, mi):
    """Nodes with this place in their rectangle -> [(number of the rectangle, node)]."""
    out = []
    for p in range(len(z.tile_y[0])):
        for c in range(z.cols):
            t = Tile(0, half, c, p)
            _, m, gn, _ = rectangle(z, t, rec)
            if m == mi:
                out.append((gn, t.xy(z)))
    return out


def whole_rectangle(z, rec, gn):
    """Nodes of rectangle gn in all halves."""
    return frozenset(Tile(0, h, c, p).xy(z) for h in range(z.halves) for p in range(len(z.tile_y[0])) for c in range(z.cols)
                     if rectangle(z, Tile(0, h, c, p), rec)[2] == gn)


def token_of_row(z, me, rec, s, r):
    if not rec["own"]:
        return s << z.lg | r                                            # T = {s, r}
    if not z.die:
        return s << z.lg | r
    top = r >> (z.lg - 1)                                               # T = {s[2:0], r[6], d, r[5:0]}
    return ((s << 1 | top) << 1 | me.die) << (z.lg - 1) | r & (1 << z.lg - 1) - 1


OPR_NUMBER = os.environ.get("OPR_NUMBER", "new")                        # group number of operands: "new" = decision D26 of 26 December; "both" also takes the number before it, which had no tag (test `meet`)


def row_code(z, r):
    """Row code of operands of a matrix (7, and decision D16 of 26 December: from the row itself): {half, r[6:3], r[1:0]}"""
    return (r >> 2 & (1 << z.half) - 1) << z.lg - z.half | r >> 2 + z.half << 2 | r & 3


def matrix(z, me, rec):
    N, mi, gn, rects = rectangle(z, me, rec)
    s = rec["sfirst"] + gn
    j = Job("mat", rec=rec)
    if s < 0 or s > rec["slast"]:
        return j
    j.idle = False
    beats, outs = rec["beats1"] + 1, rec["outs"]
    dies = 0 if rec["own"] else me.die
    fs = ((dies << z.half) + me.half) * N + mi
    tag = rec["tag"] & 3
    # weights: own half, blocks base / 64 + mi bstep + 0, 1, 2 ..: output after output
    b0 = (rec["base"] >> 6) + mi * rec["bstep"]
    total = beats * outs                                                # units of 64 bytes
    works = [(g, n) for g, n in same_place(z, rec, me.half, mi)]
    must = frozenset(n for g, n in works if 0 <= rec["sfirst"] + g <= rec["slast"])
    may = frozenset(n for _, n in works)
    where = []
    need = -(-total // 4)                                               # words of 256 bytes; the rest of the last block may be read, nobody needs it
    for n in range(-(-total // 64)):                                    # n: number of the block in the record
        p, place = port_place(z, b0 + n & (1 << 25) - 1)
        g = Group("weights", len(must), must, may, 2 << 13 | mi << 7 | tag << 5 | n % 32, (1 << 15) - 1)
        good, rest = Read("weight", g, fill=("codes",)), Read("weight", g, must=False, fill=("poison",))
        for i in range(16):
            k = (me.half, p, place * 16 + i)
            assert k not in j.reads
            j.reads[k] = good if n * 16 + i < need else rest
            if n * 16 + i < need:
                where.append(k)
    # operands: own die, half of the token
    nodes = whole_rectangle(z, rec, gn)
    form = operand_form(rec)
    ops = []
    for r in range(z.rows):
        d, h, v = split(z, token_of_row(z, me, rec, s, r))
        a = rec["xbase"] + v * rec["xstep"] + fs * rec["xshare"]
        row = []
        if form == 2 or r % (4 >> form) == 0:                           # a word belongs to one row, or to two or four (named after the first of them); {11, bank, set of the token, piece, line}: the piece is free
            t = token_of_row(z, me, rec, s, r)
            line = row_code(z, r) & (1 << z.lg - z.half) - 1            # the half falls away: a port belongs to one
            old = 3 << 13 | rec["bank"] << 12 | t >> z.lg << 8 | line, 0x7F3F        # {11, bank, set, piece, line}: as it was before D26, two groups could meet with the same number
            new = 1 << 14 | (rec["tag"] & 3) << 10 | t >> z.lg << 6 | line, 0x4FFF     # {1, piece + 1, tag, set, line}
            number = {"old": (old,), "new": (new,), "both": (new, old)}[OPR_NUMBER]
            one = Read("operand", None if rec["xshare"] else Group("operands", len(nodes), nodes, nodes, *number[0], number[1:]), fill=("codes",))
        for i in range(beats):
            k = word_at(z, h, a + i)
            row.append((k, a + i & 3))
            if not rec["keep"]:
                j.reads.setdefault(k, one)
        ops.append(row)
    j.beats = total
    j.mat = dict(s=s, fs=fs, beats=beats, outs=outs, weights=where, operands=ops, form=form)
    return j


def attention(z, me, rec, table):
    N, mi, gn, rects = rectangle(z, me, rec)
    j = Job("att", rec=rec)
    C, q, G, P = 1 << rec["chains"], rec["q1"] + 1, 1 << rec["glg"], rec["p1"] + 1
    Hg, Tg = rec["hg1"] + 1, rec["tg1"] + 1
    Tc = 1 if rec["chosen"] else z.rows // C // Hg
    K = N * C
    S = K // Tg
    k = mi * C
    n = rec["nfirst"] + gn * S + k // Tg
    if n < 0 or k // Tg >= S:
        return j
    part, L = n % P, n // P
    rho, g = L >> rec["glg"], L % G
    if rho >= z.reqs or not table[rho].live:
        return j
    req = table[rho]
    rows = [(g * Hg + r % Hg, k % Tg * Tc + r // Hg) for r in range(z.rows // C) if r // Hg < Tc and k % Tg * Tc + r // Hg < q]
    if not rows:
        return j
    j.idle = False
    kb = line_units(rec["beats1"] + 1)
    size = rec["outs"] * (1 if rec["e4"] else 2)
    vb = line_units(-(-size // UNIT))
    T = [slot(z, me.die, me.half, rho * q + tau) for _, tau in rows]
    line = [split(z, t)[2] for t in T]
    ops = []
    for (h, tau), v in zip(rows, line):
        a = rec["qbase"] + v * rec["qstep"] + h * kb
        row = []
        for i in range(rec["beats1"] + 1):
            w = word_at(z, me.half, a + i)
            row.append((w, a + i & 3))
            if not rec["keep"]:
                j.reads.setdefault(w, Read("operand", None, fill=("query",)))
        ops.append(row)
    tau = rows[0][1]
    lists = rec["list"] + line[0] * rec["listep"] + 4 * g * rec["lgstep"]
    j.att = dict(rho=rho, tau=tau, rows=rows, operands=ops, line=line, vb=vb, list=[(word_at(z, me.half, lists + i // 8), (lists + i // 8 & 3) * 64 + i % 8 * 8) for i in range(rec["top"])],
                 first=(req.base + (rec["koff"] + g * rec["kstep"]) * req.cap) & (1 << 25) - 1, seen=req.len + tau + 1 if rec["causal"] else req.len + q)
    for w, _ in j.att["list"]:
        j.reads.setdefault(w, Read("list", None, fill=("items",)))
    return j


def unit_length(j, u):
    """Entries of unit u that count for this token: entry e counts if e <= len + tau (causal)."""
    return max(0, min(16, j.att["seen"] - 16 * u))


def add_entries(z, me, j, units):
    """The units of the list are known now: which words of entries they bring. A block that nobody may look into (length 0) need not be read; entries behind the token's own one need not be read either."""
    j.att["units"] = list(units)
    assert len(units) == j.rec["top"]
    for u in units:
        n = unit_length(j, u)
        for e in range(16):
            w = word_at(z, me.half, (j.att["first"] + u & (1 << 25) - 1) << 6 | 4 * e)
            r = j.reads.get(w)
            if r is None:
                j.reads[w] = Read("entry", None, must=e < n, fill=("entry",))
            else:
                assert r.what == "entry", "two meanings of one word"
                r.must |= e < n
    j.beats = 112 * sum(1 for u in units if unit_length(j, u) > 0)


TODAY = dict(shared=0, chains=0, beats1=3, kesize=4, voff=1, outs=192, srca=1, srcb=0, chosen=1, sink=0, bias=0, chunk=0, pool=0, kconv=0, kevery=0, unit=4, p1=0)     # 9: "the forms of today"


def operand_form(rec):
    """`lay` of the operand words of a matrix: 0 = four rows in a word, 1 = two, 2 = every row begins with a word. The first two only where the lines lie side by side (agreed 26 December)."""
    beats = rec["beats1"] + 1
    return beats - 1 if beats <= 2 and rec["xstep"] == beats else 2


def good_steps(rec):
    """Operands and results begin at words of 256 bytes, or lie side by side in them (agreed 26 December)."""
    line = rec["outs"] * (1 if rec["e4"] else 2) // UNIT
    return (operand_form(rec) < 2 or rec["xstep"] % 4 == 0) and (rec["tstep"] == line if line in (1, 2) else rec["tstep"] % 4 == 0) and not any(rec[n] % 4 for n in ("xbase", "xshare", "dest", "lstep"))


def is_error(z, rec):
    """Forms that the first version refuses (section 9; the details are agreed with the designer, 26 December)."""
    if rec.kind not in ("tile_mat", "tile_att") or 1 << rec["gx"] > z.cols or 1 << rec["gy"] > len(z.tile_y[0]):
        return True
    if rec.kind == "tile_mat":
        size = rec["outs"] * (1 if rec["e4"] else 2)
        return rec["wconv"] != 0 or size == 0 or not (size in (64, 128) or size % 256 == 0) or not good_steps(rec)
    return any(rec[n] != v for n, v in TODAY.items()) or not 0 < rec["top"] <= 128


def plan(z, me, rec, table):
    if is_error(z, rec):
        return Job("error", idle=True, error=True, rec=rec)
    return matrix(z, me, rec) if rec.kind == "tile_mat" else attention(z, me, rec, table)


# --------------------------------------------------------------------------------------------------------------------------------- results
def _operands(rows, mem, beats):
    x = np.zeros((len(rows), beats * 64), np.uint8)
    for r, row in enumerate(rows):
        for i, (k, quarter) in enumerate(row):
            x[r, i * 64:i * 64 + 64] = mem.word(k)[quarter * 64:quarter * 64 + 64]
    return x


def _store(z, out, die, half, unit, data, rows):
    """Bytes at an address in units of 64 bytes; `rows`: who wrote them, for the messages."""
    for i in range(0, len(data), UNIT):
        w = (die,) + word_at(z, half, unit + i // UNIT)
        quarter = unit + i // UNIT & 3
        buf, seen = out.setdefault(w, (bytearray(WORD), {}))
        assert quarter not in seen, ("two results in one place", w, quarter)
        buf[quarter * 64:quarter * 64 + 64] = data[i:i + UNIT].ljust(UNIT, b"\0")
        seen[quarter] = rows


def targets(z, me, j, r):
    """Where the numbers of row r go: [(die, half, unit)]"""
    rec = j.rec
    if j.kind == "mat":
        d, h, v = split(z, token_of_row(z, me, rec, j.mat["s"], r))
        unit = rec["dest"] + v * rec["tstep"] + j.mat["fs"] * rec["lstep"]
        d = d if z.die else me.die
    else:
        d, h, unit = me.die, me.half, rec["dest"] + j.att["line"][r] * rec["tstep"] + j.att["rows"][r][0] * j.att["vb"]
    return [(die, h, unit) for die in ((0, 1) if rec["both"] else (d,))]


def results(z, me, j, mem):
    """-> {(die, half, port, word): (256 bytes, {quarter: (row, first output)})}. Bytes that no output fills are 0."""
    out, rec = {}, j.rec
    if j.idle:
        return out
    e4, rexp = rec["e4"], rec["rexp"]
    size = 1 if e4 else 2
    if j.kind == "mat":
        m = j.mat
        x = _operands(m["operands"], mem, m["beats"])
        stream = np.concatenate([mem.word(k) for k in m["weights"]])[:m["beats"] * m["outs"] * 64].reshape(m["outs"], -1)
        y = (A.E4M3[stream].astype(np.float64) @ A.E4M3[x].T.astype(np.float64)).astype(np.int64)         # exact: below 2^53
        for r in range(z.rows):
            codes = [(to_e4m3 if e4 else to_bf16)(int(a), rexp - 18) for a in y[:, r]]
            assert len(codes) * size in (64, 128) or len(codes) * size % 256 == 0, "outs does not fit"
            for t in targets(z, me, j, r):
                _store(z, out, *t, pack_results(codes, e4), r)
        j.raw = y
        return out
    a = j.att
    q = _operands(a["operands"], mem, 4)
    seen = [(u, n) for u, n in ((u, unit_length(j, u)) for u in a["units"]) if n]                       # a unit without a visible entry changes nothing
    none = np.zeros(WORD, np.uint8)                                     # neither does an entry that the token may not see
    blocks = [np.stack([mem.word(word_at(z, me.half, (a["first"] + u & (1 << 25) - 1) << 6 | 4 * e)) if e < n else none for e in range(16)]) for u, n in seen]
    o = A.attend(q, blocks, [n for _, n in seen], rec["c"], rec["k"])[0] if seen else np.zeros((len(q), 192), np.int64)     # nothing to look at: +0
    j.raw = o
    for r in range(len(a["rows"])):
        codes = []
        for c in o[r]:
            val, ex = bf16_value(int(c))
            codes.append((to_e4m3 if e4 else to_bf16)(val, ex + rexp))
        data = pack_results(codes, e4).ljust(a["vb"] * UNIT, b"\0")
        for t in targets(z, me, j, r):
            _store(z, out, *t, data, r)
    return out


# ---------------------------------------------------------------------------------------------------------------------------------- memory
class Mem:
    """Content as a function of the place: a wrong address gives other numbers. The kind of numbers is given per word."""
    def __init__(m, seed):
        g = np.random.default_rng([seed, 77])
        n = 1 << 16
        m.seed, m.kind, m.fixed = seed, {}, {}
        m.buf = {"codes": A.CODES[g.integers(0, len(A.CODES), n)], "poison": np.full(n, 0x7F, np.uint8)}
        for name, size in (("small", 0.25), ("entry", 1.0), ("q0.05", 0.05), ("q0.3", 0.3), ("q1", 1.0), ("q4", 4.0)):
            m.buf[name] = A.to_e4m3(g.normal(0, size, n))
        # few numbers with few bits: their sums lie often just between two numbers of the short formats
        nice = np.array([0x38, 0x38, 0xB8, 0x40, 0x30, 0x28, 0x20, 0x18, 0x10, 0x08, 0x01, 0x81, 0x04, 0x48, 0x50, 0x58, 0x60, 0x3C, 0xBC, 0x70, 0xF0], np.uint8)
        t = nice[g.integers(0, len(nice), n)]
        t[g.random(n) < 0.95] = 0
        t[(g.random(n) < 0.3) & (t == 0)] = 0x80                        # -0 is a number like others
        m.buf["ties"] = t
        m.buf["ones"] = np.full(n, 0x38, np.uint8)
        m.buf["big"] = np.where(g.random(n) < 0.5, 0x7E, 0xFE).astype(np.uint8)
        m.buf["max"] = np.full(n, 0x7E, np.uint8)
        m.buf["zero"] = np.where(g.random(n) < 0.5, 0x00, 0x80).astype(np.uint8)

    def set(m, k, kind):
        assert m.kind.get(k, kind) == kind, ("one word, two kinds", k, m.kind[k], kind)
        m.kind[k] = kind

    def word(m, k):
        """k = (half, port, word of the port)"""
        if k in m.fixed:
            return np.frombuffer(m.fixed[k], np.uint8)
        h, p, w = k
        x = ((h * 16 + p) * 0x9E3779B1 + w * 0x85EBCA77 + m.seed * 0xC2B2AE3D) & 0xFFFFFFFF
        x ^= x >> 15
        x = x * 0x27D4EB2F & 0xFFFFFFFF
        off = (x ^ x >> 13) % ((1 << 16) - WORD)
        return m.buf[m.kind[k]][off:off + WORD]
