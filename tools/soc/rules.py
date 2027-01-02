"""The rules of soc.md that table, reference and checker have in common, as arithmetic: address rule (6.1), places of tokens and shares of the tiles (7), fields
of records (8), programs of the vector tiles.

Sizes come from dies.toml, fields from studies/soc_arch/records.py; nothing here is typed by hand twice. Words used here:
  unit      64 bytes, the step of all addresses inside a half;  block  4 KiB = 64 units;  T  number of a token;  line v  place of a token in every region that
      has one line per token
  node      (die, x, y)"""
import importlib.util
import tomllib
from functools import lru_cache
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
_s = importlib.util.spec_from_file_location("records", ROOT / "studies/soc_arch/records.py")
R = importlib.util.module_from_spec(_s)
_s.loader.exec_module(R)
# the next free bits; register cfg_ahead of the engine
R.REC["eng_const"].append(("ahead", 13 * 32 + 26, 2, "proposed: a channel stores a part only if it is fewer parts than this ahead of the slowest one; 0 = off"))
REC = {k: {n: (b, w) for n, b, w, _ in f} for k, f in R.REC.items()}
ENT = {n: (b, w) for n, b, w, _ in R.ENTRY}
KIND = {**R.SEC}
SIGNED = {"sfirst", "nfirst", "rexp"}
OP = dict(tile_mat=0, tile_att=1, tile_scan=2, tile_state=3, vec_run=0, vec_norm=1, vec_move=2, eng_layer=0, eng_copy=1, eng_const=2)
CLASS = dict(tile_mat="tile", tile_att="tile", tile_scan="tile", tile_state="tile", vec_run="vec", vec_norm="vec", vec_move="vec", eng_layer="eng",
        eng_copy="eng", eng_const="eng")
BLOCK = 64                                                              # units of a block
ceil = lambda a, b: -(-a // b)
up = lambda a, b: ceil(a, b) * b
line_units = lambda n: n if n <= 2 else up(n, 4)                        # a line has 1, 2 or a multiple of 4 units and starts at a multiple of that
signed16 = lambda x: ((x & 0xFFFF) ^ 0x8000) - 0x8000
# of a flash channel, 32 on each of its 4 lanes; pages that follow each other lie in planes that follow each other
PLANES = 128


def flash_page(page, lane):
    """fields page, lane of eng_copy -> (block, page of the block, plane)"""
    return page >> 15, page >> 5 & 1023, (page & 31) << 2 | lane


# ------------------------------------------------------------------------------------------------------------ the die
class Die:
    """One die of dies.toml with the rules that depend on its sizes."""

    def __init__(s, name):
        s.name = name
        s.__dict__.update(tomllib.loads((HERE / "dies.toml").read_text())[name])
        s.lg = s.low + s.half + s.vt + s.die                            # log2 of the rows of a tile = of the tokens of a set
        s.rows, s.D, s.H, s.rows_y, s.ports = 1 << s.lg, 1 << s.die, 1 << s.half, len(s.tile_y[0]), 1 << s.port_lg
        s.tiles = s.cols * s.rows_y                                     # attention tiles of a half
        s.tokens = s.sets << s.lg
        s.vecs = 1 << s.vt                                              # vector tiles of a die

    # -- nodes and masks
    def tile_nodes(s, d):
        """(half, c, p, x, y) of the attention tiles of a die"""
        return [(h, c, p, c + 1, y) for h in range(s.H) for p, y in enumerate(s.tile_y[h]) for c in range(s.cols)]

    def mask(s, *kinds):
        """(xm, ym) that names all nodes of these kinds on a die: tile, vec, eng, ctl, port"""
        xs, ys = set(), set()
        for k in kinds:
            a = {"tile": ([c + 1 for c in range(s.cols)], sum(s.tile_y, [])), "vec": ([c + 1 for c in range(s.vecs)], [s.vec_y]),
                    "eng": ([0], [y for _, y in s.engine]), "ctl": ([s.ctl[0]], [s.ctl[1]]),
                 "port": ([c + 1 for c in range(s.cols)], sum(s.port_y, []))}[k]
            xs |= set(a[0]); ys |= set(a[1])
        return sum(1 << x for x in xs), sum(1 << y for y in ys)

    def kinds_of(s, xm, ym):
        """what a mask reaches: {kind: number of nodes}, and how many pairs of the mask are no node at all"""
        out, none = {}, 0
        nodes = {(x, y): k for k in ("tile", "vec", "eng", "ctl", "port") for x in range(10) if s.mask(k)[0] >> x & 1 for y in range(17)
                if s.mask(k)[1] >> y & 1}
        for x in range(10):
            for y in range(17):
                if xm >> x & 1 and ym >> y & 1:
                    k = nodes.get((x, y))
                    if k: out[k] = out.get(k, 0) + 1
                    else: none += 1
        return out, none

    def port_node(s, h, p): return p % s.cols + 1, s.port_y[h][p // s.cols]

    # -- memory, 6.1
    def port(s, b):
        """port of block b"""
        b = np.asarray(b, np.int64)
        p = np.zeros(b.shape, np.int64)
        if s.port_lg == 4:
            for i in range(6, -1, -1): p = ((p & 7) << 1 ^ np.where(p & 8, 3, 0)) ^ (b >> 4 * i & 15)
            return p
        for i in range(0, 25, s.port_lg): p ^= b >> i & s.ports - 1
        return p

    def place(s, b): return np.asarray(b, np.int64) >> s.port_lg

    def block(s, port, place):
        """the other way round"""
        b = np.asarray(place, np.int64) << s.port_lg
        return b | s.port(b) ^ np.asarray(port, np.int64)

    # -- tokens, 7. T = {set, die, vector tile, half, low}; line v = T without the half; slot u = rho q + tau = T without die and half: the place of a token
    # among those of its half
    def cut(s, T):
        """die, half, line of token T"""
        T = np.asarray(T, np.int64)
        return T >> s.low + s.half + s.vt & s.D - 1, T >> s.low & s.H - 1, T >> s.low + s.half << s.low | T & (1 << s.low) - 1

    def line(s, d, u):
        """line of slot u of die d"""
        u = np.asarray(u, np.int64)
        return (u >> s.low + s.vt << s.die | d) << s.low + s.vt | u & (1 << s.low + s.vt) - 1

    def slot(s, v):
        v = np.asarray(v, np.int64)
        return v >> s.low + s.vt + s.die << s.low + s.vt | v & (1 << s.low + s.vt) - 1

    def token(s, h, v):
        """token of line v in half h"""
        v = np.asarray(v, np.int64)
        return (v >> s.low << s.half | h) << s.low | v & (1 << s.low) - 1

    line_set = property(lambda s: 1 << s.die + s.vt + s.low)            # lines of a set
    slot_set = property(lambda s: 1 << s.vt + s.low)                    # slots of a set, in every half of every die
    lines = property(lambda s: s.sets * s.line_set)                     # lines of a half

    # -- shares, 7
    def rect(s, c, p, gx, gy): return c % gx + gx * (p % gy), c // gx + s.cols // gx * (p // gy)       # mi, gn

    def row_tokens(s, d, set_, own):
        """tokens of the rows of a tile"""
        r = np.arange(s.rows)
        if not own or not s.die: return set_ << s.lg | r
        low = s.lg - 1                                                  # own = 1: the die takes the place of the highest bit of the row
        return (set_ << s.lg + 1 | r >> low << s.lg | d << low | r & (1 << low) - 1) & s.tokens - 1

    def mat_share(s, f, d, h, c, p):
        """tile_mat: (mi, share, tokens of the rows) or None if the tile is idle"""
        gx, gy = 1 << f["gx"], 1 << f["gy"]
        mi, gn = s.rect(c, p, gx, gy)
        set_ = f["sfirst"] + gn
        if set_ < f.get("slow", 0) or set_ > f["slast"]: return None
        N = gx * gy
        return mi, (h if f["own"] else s.H * d + h) * N + mi, s.row_tokens(d, set_, f["own"])

    def att_share(s, f, d, c, p, live):
        """tile_att: one dict per chain: request, key/value head, part, and for its rows head, tau, line (-1: idle). live: function of the request number"""
        gx, gy, C, Hg, q = 1 << f["gx"], 1 << f["gy"], 1 << f["chains"], f["hg1"] + 1, f["q1"] + 1
        mi, gn = s.rect(c, p, gx, gy)
        rows = s.rows // C
        Tc, Tg, P, G = 1 if f["chosen"] else rows // Hg, f["tg1"] + 1, f["p1"] + 1, 1 << f["glg"]
        S, out = gx * gy * C // Tg, []
        for ch in range(C):
            k = mi * C + ch
            n = f["nfirst"] + gn * S + k // Tg
            if n < 0 or k // Tg >= S or (n // P >> f["glg"]) >= s.requests or not live(n // P >> f["glg"]): continue
            part, L = n % P, n // P
            rho, g = L >> f["glg"], L % G
            r = np.arange(rows)
            tau = k % Tg * Tc + r // Hg
            on = (tau < q) & (r // Hg < Tc)
            out.append(dict(chain=ch, rho=rho, g=g, part=part, head=np.where(on, g * Hg + r % Hg, -1), tau=np.where(on, tau, -1),
                    line=np.where(on, s.line(d, rho * q + tau), -1)))
        return out


@lru_cache(None)
def die(name): return Die(name)


def rects_at_work(z, f):
    """rectangles of a half that have a set to do"""
    n = z.tiles // ((1 << f["gx"]) * (1 << f["gy"]))
    return sum(f.get("slow", 0) <= f["sfirst"] + g <= f["slast"] for g in range(n))      # slow: proposed field, the first set of the wave (mkchip.py)


# ------------------------------------------------------------------------------------------------------------ records
def bits(name, v, w):
    """a field value as it stands in the record; signed ones in two's complement"""
    if v < 0:
        assert name in SIGNED and v >= -(1 << w - 1), (name, v, w)
        v &= (1 << w) - 1
    elif name in SIGNED: assert v < 1 << w - 1, (name, v, w)
    return v


def pack_record(kind, f):
    assert set(f) <= set(REC[kind]), (kind, set(f) - set(REC[kind]))
    return R.pack(kind, **{n: bits(n, int(v), REC[kind][n][1]) for n, v in f.items()})


def unpack_record(kind, x):
    out = {}
    for n, (b, w) in REC[kind].items():
        v = x >> b & (1 << w) - 1
        out[n] = v - (1 << w) if n in SIGNED and v >> w - 1 else v
    return out


def put_bits(fields, **v):
    """a word from one of the field lists of records.py: HEADER, ADDR, EXTRA, FIELD64 .."""
    f = {n: (b, w) for n, b, w, _ in fields}
    x = 0
    for n, a in v.items():
        assert 0 <= a < 1 << f[n][1], (n, a)
        x |= int(a) << f[n][0]
    return x


def pack_entry(e):
    """entry of a table, 1,024 bits: e = {kind, f, queue, xm, ym, patches [(field or (word, bit), factor)], last}"""
    x = pack_record(e["kind"], e["f"])
    put = lambda n, v: v << ENT[n][0]
    assert len(e["patches"]) <= 4, "more than four patches"
    x |= put("queue", e["queue"]) | put("last", int(e.get("last", 0))) | put("xm", e["xm"]) | put("ym", e["ym"])
    for i, (where, mul) in enumerate(e["patches"]):
        word, bit = where if isinstance(where, tuple) else divmod(REC[e["kind"]][where][0], 32)
        assert bit <= 16, (e["kind"], where, "a patch may not leave its word")
        x |= put(f"p{i}_word", word) | put(f"p{i}_bit", bit) | put(f"p{i}_mul", mul & 0xFFFF)
    return x


def unpack_entry(z, x):
    """the other way round; the kind follows from the queue, the targets and the op"""
    g = lambda n: x >> ENT[n][0] & (1 << ENT[n][1]) - 1
    cls = next((k for k in ("tile", "vec", "eng") if g("xm") & ~z.mask(k)[0] == 0 and g("ym") & ~z.mask(k)[1] == 0), None)
    assert cls, f"targets {g('xm'):x} {g('ym'):x} are no tiles, vector tiles or engines"
    op = x & 3
    kind = next(k for k, c in CLASS.items() if c == cls and OP[k] == op)
    patches = []
    for i in range(4):
        if g(f"p{i}_mul"):
            at = 32 * g(f"p{i}_word") + g(f"p{i}_bit")
            patches.append((next((n for n, (b, w) in REC[kind].items() if b == at and w == 16), (g(f"p{i}_word"), g(f"p{i}_bit"))), g(f"p{i}_mul")))
    return dict(kind=kind, f=unpack_record(kind, x & (1 << 512) - 1), queue=g("queue"), xm=g("xm"), ym=g("ym"), patches=patches, last=g("last"))


def at_step(e, n):
    """the fields of a record as the controller sends it in step n"""
    x = pack_record(e["kind"], e["f"])
    for where, mul in e["patches"]:
        b = 32 * where[0] + where[1] if isinstance(where, tuple) else REC[e["kind"]][where][0]
        x = x & ~(0xFFFF << b) | ((x >> b & 0xFFFF) + n * mul & 0xFFFF) << b
    return unpack_record(e["kind"], x)


# ------------------------------------------------------------------------------------------------------------ programs of the vector tiles
# A vec_run record: prog = entry point, args = eight words of 32 bits. a0 = {first set 0+8, sets 8+8, part 16+4, parts 20+4, flags 24+8}, a1 = parameter block
# (256 bytes in half 0), the others name places (units).
# A program works on the groups of 2^low tokens that live on its tile: sets in rising order, in each set the halves; group i belongs to the record with i mod
# parts = part. a "piece" is what one tile of a matrix record has made.
# r' = r + addends in their order (FP32, rounded to BF16 at the end), x = norm(r', gain) in E4M3, on demand in FP4 to the engines
PROG = dict(
    embed=("numbers", "table", "out"),                                  # r0[T] = table[number[T]]; zeros if the request of T is not live
    forward=("r", "r_out", "add", "x", "gain", "choices"),
    rope=("yq", "yk", "q", "gain_q", "gain_k", "koff"),                 # queries and the new entry of the list: norm and rotation
    # results of one matrix (or of the attention) in BF16 become operands in E4M3; gain 0: no norm
    relay=("y", "x", "gain"),
    choose=("logits", "bias", "choices"),                               # router: the k best experts of a token and their gates, to the engines and into memory
    sample=("logits", "numbers", "step"),                               # largest logit; event of type 2 to the controller, which carries the number of the step
)
# Programs at product size (mkchip.py). Only what they read and write is fixed so far: their block is a list of streams (pack_streams), all places stand there
# and not in the arguments.
# start: residual + results -> residual, norm -> operands;  streams, mixed: the same with several residual streams, before and after the small matrix that gives
# their weights;  norm: results of one matrix -> operands of the next
# rotate: queries, keys and values, index queries, new entries of the lists;  route: router scores -> choices;  gated: SiLU(gate) x up of the shared expert or
# of a dense network
PROG.update({n: () for n in ("start", "streams", "mixed", "norm", "rotate", "route", "gated")})
ENTRY_POINT = {n: 0x400 * (i + 1) for i, n in enumerate(PROG)}
RAM, FIRST = 0x20000, min(ENTRY_POINT.values())                         # bytes of the RAM of a cluster; byte where the image of the programs begins
PROG_AT = {v: k for k, v in ENTRY_POINT.items()}
# of forward: write r', send the activations. single (programs at product size): living tokens of the tile are dealt out to the parts one by one, not in groups
# of four; every line must have whole words
FLAG = dict(store=1, act=2, single=4)
# words of the parameter block, 32 bits each. pieces, outs, tstep, lstep: how a result lies that tiles have made: piece i of line v at y + v tstep + i lstep,
# outs numbers each
PAR = dict(
    embed=("D", "tstep", "rstep", "q"),
    # line v of addend i: add + v atstep + i astride; activations of T from word abase + T alen on; per_stack: experts of a stack
    forward=("D", "rstep", "xstep", "nadd", "atstep", "astride", "deps_e", "deps_m", "abase", "alen", "per_stack", "cstep", "k"),
    rope=("heads", "q", "qpieces", "qouts", "qtstep", "qlstep", "kpieces", "kouts", "ktstep", "klstep", "qstep", "kesize", "deps_e", "deps_m"),
    # piece i of the operands at x + v xstep + i xlstep. A line whose request (v div q) is not live is not read (the attention has written nothing there) and
    # becomes zeros
    relay=("q", "pieces", "outs", "tstep", "lstep", "xstep", "xlstep", "exp", "deps_e", "deps_m"),
    choose=("experts", "k", "pieces", "outs", "tstep", "lstep", "cstep", "q"),
    sample=("vocab", "q", "pieces", "outs", "tstep", "lstep"),
)


STREAM = [("base", 0, 31, "first unit; of a list: koff or foff"), ("tstep", 32, 16, "from line to line"), ("lstep", 96, 31, "from piece to piece"),
        ("size", 48, 16, "units of a piece"), ("pieces", 64, 16, ""), ("flags", 80, 8, "")]
# written, else read; to both dies; one piece per stack, only stacks with a choice of the token count; entry of a list of the request (base = koff) or of a ring
# (base = foff)
STREAM_FLAG = dict(write=1, both=2, part=4, list=8, ring=16)


def pack_streams(nums, steps, act, cho, streams):
    """parameter block of a program at product size. Per token: numbers through norm_rope_q8, steps with one 32-bit number, words of activations, choices; then
    up to 14 streams (base, tstep, lstep, size, pieces, flags)"""
    assert len(streams) <= 14 and all(0 <= v < 1 << 32 for v in (nums, steps, act, cho))
    x = int(nums) | int(steps) << 32 | int(act) << 64 | int(cho) << 80 | len(streams) << 96
    for i, r in enumerate(streams):
        for (n, b, w, _), v in zip(STREAM, r):
            assert 0 <= v < 1 << w, (n, v)
            x |= int(v) << b + 128 * (i + 1)
    return x.to_bytes(256, "little")


def unpack_streams(b):
    x = int.from_bytes(b, "little")
    g = lambda at, w: x >> at & (1 << w) - 1
    return dict(nums=g(0, 32), steps=g(32, 32), act=g(64, 16), cho=g(80, 16),
            streams=[{n: g(b + 128 * (i + 1), w) for n, b, w, _ in STREAM} for i in range(g(96, 8))])


def pack_args(prog, tok, par, places, flags=0):
    """tok = (first set, sets, part, parts)"""
    a = [tok[0] | tok[1] << 8 | tok[2] << 16 | tok[3] << 20 | flags << 24, par] + [places.get(n, 0) for n in PROG[prog]]
    assert len(a) <= 8 and all(0 <= v < 1 << 32 for v in a) and not set(places) - set(PROG[prog]), (prog, a)
    return sum(v << 32 * i for i, v in enumerate(a))


def unpack_args(f):
    """-> (program, (first set, sets, part, parts), flags, address of the block, {name: address})"""
    a = [f["args"] >> 32 * i & 0xFFFFFFFF for i in range(8)]
    prog = PROG_AT[f["prog"]]
    return prog, (a[0] & 255, a[0] >> 8 & 255, a[0] >> 16 & 15, a[0] >> 20 & 15), a[0] >> 24, a[1], dict(zip(PROG[prog], a[2:]))


def pack_par(prog, **v):
    assert set(v) == set(PAR[prog]), (prog, set(v) ^ set(PAR[prog]))
    return np.array([int(v[n]) & 0xFFFFFFFF for n in PAR[prog]] + [0] * (64 - len(PAR[prog])), "<u4").tobytes()


def unpack_par(prog, b):
    w = np.frombuffer(bytes(b[:4 * len(PAR[prog])]), "<i4")
    return dict(zip(PAR[prog], map(int, w)))


def tokens_per_packet(k): return 2 if k <= 4 else 1                     # choices: a CHO packet holds whole tokens only, first choice first


# token that names vector tile vt of die d in choice 0 of a CHO packet: only the bits of die and tile count
def sender(z, d, vt): return (d << z.vt | vt) << z.half + z.low


def groups_of(z, tok, d, vt):
    """lines of the groups of a record on vector tile vt of die d: [(half, first line)]"""
    first, n, part, parts = tok
    out = [(h, ((s << z.die | d) << z.vt | vt) << z.low) for s in range(first, first + n) for h in range(z.H)]
    return out[part::parts] if parts else []
