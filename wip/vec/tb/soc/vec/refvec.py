"""Reference of the vector tile, written from docs/design/soc.md (5, 6.1, 6.3, 8 and 10): what every record has to send, what lies in the RAMs and in the memory after it. Bit positions come from studies/soc_arch/records.py,
norm, rotation and the choice of experts from tb/vec/ref.py. Nothing here comes from rtl/soc/vec_*.

A Scene collects what the controller sends (records, register accesses, ADDs), what other nodes do and what lies in the memory, writes it for the bench (env.h) and carries out every record in the order of the script. Records that may overlap in time
have to be independent: the scenes see to that. After the run check() compares every packet that has crossed the socket with the list of the reference and looks at the order of things."""
import importlib.util
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.dont_write_bytecode = True


def module(name, path):
    s = importlib.util.spec_from_file_location(name, ROOT / path)
    m = importlib.util.module_from_spec(s)
    sys.modules[name] = m
    s.loader.exec_module(m)
    return m


R = module("soc_records", "studies/soc_arch/records.py")
VR = module("vec_ref", "tb/vec/ref.py")
HDR = {n: (b, w) for n, b, w, _ in R.HEADER}
ADDR = {k: {n: (b, w) for n, b, w, _ in f} for k, f in R.ADDR.items()}
EXTRA = {k: {n: (b, w) for n, b, w, _ in f} for k, f in R.EXTRA.items()}
REQF = {n: (b, w) for n, b, w, _ in R.FIELD64["REQ field, one per port column"]}
CHOF = {n: (b, w) for n, b, w, _ in R.FIELD64["CHO choice"]}
if not any(n == "exp" for n, *_ in R.REC["vec_norm"]): R.REC["vec_norm"].append(("exp", 212, 6, "numbers count times 2**exp"))      # new field, mail of the pair, 26 December
REC = {k: {n: (b, w) for n, b, w, _ in f} for k, f in R.REC.items() if k.startswith("vec")}
EVF = {n: (b, w) for n, b, w, _ in R.EVENT}
SEC, OP = R.SEC, dict(vec_run=0, vec_norm=1, vec_move=2)
RAM_N, WORD = 1 << 17, 256
S_PKT, S_SLEEP, S_ADDS, S_EMPTY, S_READ, S_RESET, S_CNT, S_QUIET, S_MEM, S_OTHER, S_END, S_WORD = range(1, 13)
s16 = lambda v: ((v & 0xFFFF) ^ 0x8000) - 0x8000


def take(x, f, n):
    b, w = f[n]
    return x >> b & (1 << w) - 1


def put(f, **k):
    x = 0
    for n, a in k.items():
        b, w = f[n]
        assert 0 <= int(a) < 1 << w, (n, a, w)
        x |= int(a) << b
    return x


class Shape:
    """who sits where: the chip (soc.md 4) or the small die (tools/soc/dies.toml, demo)"""

    def __init__(s, demo=False, x=1, die=0, clusters=None):
        s.demo, s.x, s.y, s.die = demo, x, 3 if demo else 6, die
        s.clusters = clusters or (1 if demo else 3)
        s.dies, s.halves, s.ports, s.cols = (1, 1, 2, 2) if demo else (2, 2, 16, 8)
        s.ctl, s.eng = ((0, 3), [1]) if demo else ((0, 6), [4, 8])
        s.rows = [[0]] if demo else [[5, 0], [7, 12]]                   # rows of the ports per half: ports 0 .. cols-1, then the rest

    def port(s, b):
        """6.1: port = sum of digit i times x^i in GF(16), x^4 = x + 1; small die: XOR of all bits"""
        if s.demo: return bin(b).count("1") & 1
        p = 0
        for i in range(7):
            d = b >> 4 * i & 15
            for _ in range(i): d = (d << 1 & 15) ^ (3 if d & 8 else 0)
            p ^= d
        return p

    def place(s, b): return b >> (1 if s.demo else 4)

    def at(s, a4):
        """address in words of 256 bytes inside a half -> port, word of the port"""
        b = a4 >> 4
        return s.port(b), s.place(b) << 4 | a4 & 15

    def node(s, half, port): return port % s.cols + 1, s.rows[half][port // s.cols]

    def port_at(s, x, y):
        for h, rows in enumerate(s.rows):
            if y in rows and 1 <= x <= s.cols: return h, rows.index(y) * s.cols + x - 1
        return None

    def options(s): return dict(demo=int(s.demo), x=s.x, die=s.die, clusters=s.clusters)


def key(die, half, port, word): return die << 40 | half << 39 | port << 32 | word


def blank(k):
    """what a word reads that nobody has written: the pattern of env.h"""
    s = (k & 0xFFFFFFFF) * 0x9E3779B1 & 0xFFFFFFFF ^ (k >> 32) << 23 & 0xFFFFFFFF
    return ((s + np.arange(64, dtype=np.uint64) * 0x01010193) & 0x3F3F3F3F).astype("<u4").view(np.uint8)


class Effect:
    """what one record sends: requests as single words, writes, activations, choices, events, ADDs"""

    def __init__(s, no, kind, f):
        s.no, s.kind, s.f = no, kind, f
        s.ask, s.hwr, s.act, s.cho, s.event, s.add, s.waits = [], [], [], [], [], [], []
        s.read, s.may = set(), set()                                    # words that a program reads or may read: (half, port, word)
        s.bad = False


class Scene:
    def __init__(s, z, seed=1, act_layout=None):
        s.z, s.r = z, np.random.default_rng(seed)
        s.script, s.blocks, s.other = [], {}, []
        s.mem = {}                                                      # key -> 256 bytes, as it is after the records so far
        s.ram = [np.zeros(RAM_N, np.uint8) for _ in range(z.clusters)]
        s.known = [np.zeros(RAM_N, bool) for _ in range(z.clusters)]    # bytes with a known content
        s.cnt = [0] * 64
        s.freq, s.tab = np.zeros((4, 32), object), np.zeros(1024, np.uint32)
        s.eff, s.reads, s.regs = [], [], {}
        s.errors = 0                                                    # records that have to be refused
        s.error_adds = []                                               # ADDs for new errors: (far, xm, ym, counter, value)
        s.act_layout = act_layout
        s.programs = {}                                                 # entry point -> function(scene, effect, unit, args)
        s.last_name = None

    # -- memory: address in units of 64 bytes inside a half
    def word(s, die, half, a4):
        p, w = s.z.at(a4)
        k = key(die, half, p, w)
        if k not in s.mem: s.mem[k] = blank(k)
        return s.mem[k]

    def set(s, die, half, a, data):
        """memory at the start: data from unit a on"""
        data = np.ascontiguousarray(data).view(np.uint8).ravel()
        assert len(data) % 64 == 0
        for i in range(0, len(data), 64):
            u = a + i // 64
            k = key(die, half, *s.z.at(u >> 2))
            w = s.word(die, half, u >> 2)
            if not w.flags.writeable or w.base is not None: w = s.mem[k] = w.copy()
            w[64 * (u & 3):64 * (u & 3) + 64] = data[i:i + 64]
            s.blocks.setdefault(k & ~15, set()).add(k)

    def get(s, die, half, a, n):
        """n units from unit a on"""
        return np.concatenate([s.word(die, half, u >> 2)[64 * (u & 3):64 * (u & 3) + 64] for u in range(a, a + n)])

    # -- packets to the tile
    def packet(s, kind, addr=0, data=0, extra=0, xm=None, ym=None):
        z = s.z
        h = put(HDR, xm=1 << z.x if xm is None else xm, ym=1 << z.y if ym is None else ym, addr=addr, kind=SEC[kind])
        v = (h << 64 | extra) << 512 | data
        return v.to_bytes(80, "little")

    def step(s, op, a=0, b=0, c=0, pkt=b""): s.script.append(struct.pack("<4I", op, a & 0xFFFFFFFF, b & 0xFFFFFFFF, c & 0xFFFFFFFF) + pkt)
    def sleep(s, lo, hi=None): s.step(S_SLEEP, lo, hi if hi is not None else lo)
    def quiet(s): s.step(S_QUIET)
    def wait_adds(s, n): s.step(S_ADDS, n)
    def wait_count(s, c, v): s.step(S_CNT, c, v & 0xFFFF)               # until counter c of the controller has reached v

    def write(s, offset, v, strobe=15):
        s.step(S_PKT, 0, pkt=s.packet("REG", put(ADDR["REG"], offset=offset >> 2, op=1), v & 0xFFFFFFFF, put(EXTRA["REG"], x=s.z.ctl[0], y=s.z.ctl[1], strobe=strobe)))
        if offset < 0x100 and offset: s.cnt[offset >> 2] = v & 0xFFFF
        if 0x200 <= offset < 0x400: s.regs[offset] = v & 0xFFFFFFFF
        if 0x400 <= offset < 0x1000: s.tab[(offset - 0x400) >> 2] = v & 0xFFFFFFFF
        if 0x40000 <= offset < 0x40000 + s.z.clusters * RAM_N:
            u, a = divmod(offset - 0x40000, RAM_N)
            for i in range(4):
                if strobe >> i & 1: s.ram[u][a + i] = v >> 8 * i & 255; s.known[u][a + i] = True

    def read(s, offset, expect=None, name=None):
        """read of a register; the answer has to be `expect` (None: anything, it is only noted)"""
        tag = len(s.reads) % 31
        s.reads.append((offset, tag, None if expect is None else expect & 0xFFFFFFFF, name or f"{offset:x}"))
        s.step(S_PKT, 0, pkt=s.packet("REG", put(ADDR["REG"], offset=offset >> 2, op=0, tag=tag), 0, put(EXTRA["REG"], x=s.z.ctl[0], y=s.z.ctl[1], strobe=15)))

    def send_add(s, counter, value, gap=0):
        s.step(S_PKT, gap, pkt=s.packet("ADD", put(ADDR["ADD"], value=value, counter=counter)))

    def frequencies(s, set_, freq):
        for i, v in enumerate(freq):
            s.write(0x200 + 256 * set_ + 8 * i, int(v) & 0xFFFFFFFF)
            s.write(0x204 + 256 * set_ + 8 * i, int(v) >> 32)
        s.freq[set_] = [int(v) for v in freq]

    def request_table(s, half, rho, base=0, len_=0, live=1, fbase=0, cap=1, acc=0):
        v = base | len_ << 32 | live << 63 | fbase << 64 | cap << 96 | acc << 112
        for i in range(4): s.write(0x400 + 0x400 * half + 16 * rho + 4 * i, v >> 32 * i & 0xFFFFFFFF)

    # -- records
    def record(s, kind, gap=0, refuse=None, **f):
        """sends the record and carries it out. refuse: the tile must do nothing (True), or the reference decides (None)"""
        v = R.pack(kind, op=f.pop("op", OP[kind]), **{n: int(x) for n, x in f.items()})
        f = {n: take(v, REC[kind], n) for n in REC[kind]}
        e = Effect(len(s.eff), kind, f)
        s.step(S_PKT, gap, pkt=s.packet("REC", 0, v))
        s.eff.append(e)
        try:
            if refuse: raise ValueError("refused")
            if f["op"] != OP[kind] or f["unit"] >= s.z.clusters: raise ValueError("no such unit")
            getattr(s, kind)(e, f["unit"], f)
        except ValueError:
            if refuse is False: raise
            e.ask, e.hwr, e.act, e.cho, e.event, e.bad = [], [], [], [], [], True
            s.errors += 1
        if f["add_val"]:
            for far in (0, 1):
                if f["add_far"] in (far, 2): e.add.append((far, f["add_xm"], f["add_ym"], f["add_cnt"], f["add_val"]))
        for (_, xm, ym, c, v) in [a for a in e.add if a[0] == 0]:       # the network brings it back when the tile itself is in the mask
            if xm >> s.z.x & 1 and ym >> s.z.y & 1 and c: s.cnt[c] = s.cnt[c] + v & 0xFFFF
        return e

    def vec_move(s, e, u, f):
        z, L, W = s.z, f["lines1"] + 1, f["words1"] + 1
        ram, known = s.ram[u], s.known[u]
        if f["dir"] in (0, 1):
            wide = 2 * W if f["conv"] else W
            if any(f[n] % 4 for n in ("addr", "stride", "ram", "rstep")): raise ValueError("no whole words")
            if f["half"] >= z.halves or f["where"] > (2 if f["dir"] else 0) or f["where"] and z.dies == 1 or f["conv"] == 3 or f["dir"] and f["conv"]: raise ValueError("field")
            if any((f["ram"] + l * f["rstep"]) // 4 + wide > 512 for l in range(L)): raise ValueError("RAM")
            got = []
            for l in range(L):
                a, q = f["addr"] + l * f["stride"] >> 2, f["ram"] + l * f["rstep"] >> 2
                if f["conv"] and ((a & 15) < (2 if f["conv"] == 1 else 1) or (a & 15) + W > 16): raise ValueError("conv")
                for i in range(W):
                    p, w = z.at(a + i)
                    if f["dir"] == 0:
                        e.ask.append((f["half"], p, w, f["conv"], u << 9 | q + i * wide // W))
                        data = s.converted(z.die, f["half"], a + i, f["conv"]) if f["conv"] else s.word(z.die, f["half"], a + i)
                        got.append((256 * (q + i * wide // W), data))
                    else:
                        d = ram[256 * (q + i):256 * (q + i) + 256].copy()
                        assert known[256 * (q + i):256 * (q + i) + 256].all() or s.loose, "the scene stores a word that nobody has written"
                        for far in (0, 1):
                            if f["where"] in (far, 2):
                                e.hwr.append((far, f["half"], p, w, d.tobytes()))
            for q, d in got: ram[q:q + len(d)] = d; known[q:q + len(d)] = True
            for far, h, p, w, d in e.hwr: s.mem[key(z.die ^ far, h, p, w)] = np.frombuffer(d, np.uint8)
            return
        if f["where"] > 2 or f["where"] and z.dies == 1 or f["conv"]: raise ValueError("field")
        for l in range(L):
            for i in range(W):
                if f["dir"] == 2:
                    q, a = 64 * (f["ram"] + l * f["rstep"]) + 128 * i, f["addr"] + l * f["stride"] + i
                    if f["ram"] % 2 or f["rstep"] % 2 or q + 128 > RAM_N or a >> 17: raise ValueError("RAM")
                    b = ram[q:q + 72].tobytes()                         # RAM: 64 bytes of codes, then 8 scales; packet: 8 times {8 bytes of codes, scale}
                    for far in (0, 1):
                        if f["where"] in (far, 2): e.act.append((far, a, b"".join(b[8 * j:8 * j + 8] + b[64 + j:65 + j] for j in range(8))))
                else:
                    q = 64 * (f["ram"] + l * f["rstep"] + i)
                    if q + 64 > RAM_N: raise ValueError("RAM")
                    for far in (0, 1):
                        if f["where"] in (far, 2): e.cho.append((far, f["addr"] & 1, ram[q:q + 64].tobytes()))

    loose = False
    E4 = np.array([(c & 7) if c < 8 else (8 + (c & 7)) << ((c >> 3) - 1) for c in range(127)], np.int64)       # E4M3 in units of 2^-9

    def converted(s, die, half, a4, conv):
        """6.3: a word of 512 codes -> 512 bytes of E4M3, code x scale to the nearest, ties to even, at most 448"""
        c = s.word(die, half, a4)
        q = np.stack([c & 15, c >> 4], 1).ravel().astype(np.int64)
        mag = np.array([0, 1, 2, 3, 4, 6, 8, 12])[q & 7] / 2.0
        k = (a4 & 15) - (2 if conv == 1 else 1)
        if conv == 1:
            t = np.concatenate([s.word(die, half, a4 & ~15), s.word(die, half, a4 & ~15 | 1)])[32 * k:32 * k + 32].repeat(16)
            v, neg = s.E4[np.minimum(t & 127, 126)] / 512.0, t >> 7
        else:
            t = s.word(die, half, a4 & ~15)[16 * k:16 * k + 16].repeat(32).astype(np.float64)
            v, neg = np.exp2(t - 127), np.zeros(512, np.int64)
        x = v * mag * 512                                               # in units of 2^-9
        i = np.searchsorted(s.E4, np.minimum(x, 229376.0))              # E4[i-1] < x <= E4[i]
        lo, hi = s.E4[np.maximum(i - 1, 0)], s.E4[i]
        down = (x - lo < hi - x) | ((x - lo == hi - x) & ((i - 1) % 2 == 0))
        i = np.where((i > 0) & down & (x < hi), i - 1, i)
        return np.where(i == 0, 0, i | ((q >> 3) ^ neg) << 7).astype(np.uint8)

    def vec_norm(s, e, u, f):
        c = f["cmd"]
        g = lambda b, w: c >> b & (1 << w) - 1
        s.norm(u, beats=g(62, 10) + 1, vecs=g(54, 8) + 1, bf16=g(53, 1), plain=g(52, 1), rope=g(51, 1), pos=g(31, 20), e4m3=g(30, 1), fp4=g(29, 1), gain=g(17, 12), same=g(16, 1), deps=(g(8, 8), g(0, 8)),
               src=f["src"] * 64, dst8=f["dst8"] * 64, dst4=f["dst4"] * 64, fset=f["fset"], ghalf=f["ghalf"], exp=(f["exp"] ^ 32) - 32)

    def norm(s, u, beats, vecs, bf16, plain, rope, pos, e4m3, fp4, gain, same, deps, src, dst8, dst4, fset, ghalf, exp=0):
        """one command of norm_rope_q8 on the RAM. BF16 numbers without gaps from src, times 2**exp; E4M3 without gaps to dst8; activations as vec_move takes them to dst4: 128 of them in 128 bytes (64 of codes, 8 scales, the rest stays)"""
        n, ram = 8 * beats, s.ram[u]
        if not bf16 or not (e4m3 or fp4) or fp4 and beats & 1 or rope and beats < 8 or fset > 1 or src + 2 * n * vecs > RAM_N or e4m3 and dst8 + n * vecs > RAM_N or fp4 and dst4 + -(-n * vecs // 128) * 128 > RAM_N: raise ValueError("norm")
        x = VR.from_bf16(ram[src:src + 2 * n * vecs].copy().view("<u2").reshape(vecs, n))
        x = np.where(x & 0x7F800, x + (exp << 11), 0)
        at = (gain * 16 + (0 if same else 1) * np.arange(vecs)[:, None] * 2 * n + 2 * np.arange(n)[None]) % 65536 + 65536 * ghalf
        w = ram[at].astype(np.int64) | ram[at + 1].astype(np.int64) << 8
        cs = VR.angles(pos, s.freq[fset], 36) if rope else (None, None)
        y8, sc, y4 = VR.norm_rope(x, w, deps, plain=bool(plain), cos=cs[0], sin=cs[1])
        if e4m3: ram[dst8:dst8 + n * vecs] = y8.astype(np.uint8).ravel(); s.known[u][dst8:dst8 + n * vecs] = True
        if fp4:
            y4, sc = y4.reshape(-1, 16), np.asarray(sc).ravel()
            for i in range(len(sc)):
                at = dst4 + 128 * (i // 8)
                b = np.concatenate([(y4[i, 0::2] | y4[i, 1::2] << 4).astype(np.uint8), [sc[i]]]).astype(np.uint8)
                for a, v in ((at + 8 * (i % 8), b[:8]), (at + 64 + i % 8, b[8:])): ram[a:a + len(v)] = v; s.known[u][a:a + len(v)] = True

    def vec_run(s, e, u, f):
        if f["prog"] not in s.programs: raise ValueError("no program")
        s.programs[f["prog"]](s, e, u, f)

    # -- the end: everything that the RAMs hold goes to the memory
    def dump(s, cnt=0, val=0, base=0x7F000000, **k):
        """one store of the whole RAM per cluster"""
        s.loose = True
        for u in range(s.z.clusters): s.record("vec_move", unit=u, dir=1, addr=base + u * 4096, words1=511, wait_cnt=cnt, wait_val=val & 0xFFFF, **k)
        s.loose = False

    def write_file(s, d):
        """scene.bin of env.h"""
        z = s.z
        with open(d / "scene.bin", "wb") as g:
            for b in sorted(s.blocks):
                die, half, port, word = b >> 40, b >> 39 & 1, b >> 32 & 127, b & 0xFFFFFFFF
                g.write(struct.pack("<5I", S_MEM, die, half, port, word >> 4))
                for i in range(16): g.write(s.start[b | i].tobytes() if b | i in s.start else blank(b | i).tobytes())
            for o in s.other: g.write(o)
            for x in s.script: g.write(x)
            g.write(struct.pack("<I", S_END))

    def begin(s):
        """call after the memory is filled, before the first record: what the bench loads"""
        s.start = {k: v.copy() for k, v in s.mem.items()}

    def node(s, die, x, y, cond=(0, 0, 0, 0, 0, 0), t=(50, 500), writes=(), add=(0, 0), xm=0, ym=0, far=0, marks=0, queue=0):
        """another node: when its two conditions (counter, value) hold, and with cond[4] = 1 so many senders of choices have said their last one as cond[5] says, it writes [(die, half, address in units of 256 bytes, 256 bytes)] t cycles later
        and then adds. marks: it is itself such a sender. Records of a node and queue start in their order"""
        b = struct.pack("<19I", S_OTHER, die, x, y | queue << 8, *cond, *t, *add, xm, ym, far, marks, len(writes))
        for dd, h, a4, w in writes:
            p, wd = s.z.at(a4)
            b += struct.pack("<4I", dd, h, p, wd) + bytes(w)
        s.other.append(b)


# ------------------------------------------------------------------------------------------------ reading what has crossed the socket
def load(path, words): return np.fromfile(path, dtype=[("t", "<u8"), ("w", "<u4", (words,))])


class Seen:
    """the packets of the tile, split by kind"""

    def __init__(s, z, d):
        s.z, s.d = z, d
        mi, si, so, mo = load(d / "mi.bin", 67), load(d / "si.bin", 20), load(d / "so.bin", 20), load(d / "mo.bin", 4)
        s.req, s.act, s.cho, s.add, s.ack, s.event, s.reg, s.hwr, s.odd = [], [], [], [], [], [], [], [], []
        for t, w in si:
            v = int.from_bytes(w.tobytes(), "little")
            h, x, dat = v >> 576, v >> 512 & (1 << 64) - 1, v & (1 << 512) - 1
            k, a, far, xm, ym = take(h, HDR, "kind"), take(h, HDR, "addr"), take(h, HDR, "far"), take(h, HDR, "xm"), take(h, HDR, "ym")
            t = int(t)
            if k == SEC["REQ"]:
                y = ym.bit_length() - 1
                for i in range(8):
                    q = dat >> 64 * i & (1 << 64) - 1
                    if q >> 63 and z.port_at(i + 1, y): s.req.append((t, *z.port_at(i + 1, y), take(q, REQF, "word"), take(q, REQF, "words") + 1, take(x, EXTRA["REQ"], "conv"), take(q, REQF, "place")))
            elif k == SEC["ADD"]: s.add.append((t, (far, xm, ym, take(a, ADDR["ADD"], "counter"), take(a, ADDR["ADD"], "value"))))
            elif k == SEC["ACK"]: s.ack.append(t)
            elif k == SEC["REC"]: s.event.append((t, dat.to_bytes(64, "little")))
            elif k == SEC["REG"]: s.reg.append((t, a, dat & 0xFFFFFFFF, dat >> 32))
            elif k == SEC["ACT"]: s.act.append((t, (far, a, (x << 512 | dat).to_bytes(72, "little"))))
            elif k == SEC["CHO"]: s.cho.append((t, (far, a, dat.to_bytes(64, "little"), x)))
            else: s.odd.append((t, k))
        for t, w in mi:
            h = int.from_bytes(w[64:].tobytes(), "little")
            xm, ym = take(h, HDR, "xm"), take(h, HDR, "ym")
            at = z.port_at(xm.bit_length() - 1, ym.bit_length() - 1)
            s.hwr.append((int(t), take(h, HDR, "far"), *(at or (9, 99)), take(h, HDR, "addr"), w[:64].tobytes(), take(h, HDR, "place")))
        s.back = []                                                     # packets to the tile: ACKs and ADDs, register writes
        for t, w in so:
            v = int.from_bytes(w.tobytes(), "little")
            h = v >> 576
            s.back.append((int(t), take(h, HDR, "kind"), take(h, HDR, "addr"), v & (1 << 512) - 1))
        s.mo = [(int(t), int(w[0]) | int(w[1]) << 32 | int(w[2]) << 64, int(w[3])) for t, w in mo]


def differences(what, want, got, show):
    """two multisets"""
    a, b = Counter(want), Counter(got)
    if a == b: return []
    m, x = a - b, b - a
    text = lambda k: show(k)
    return [f"{what}: {sum(m.values())} missing, {sum(x.values())} too many (of {sum(a.values())})" + (f"; missing: {text(next(iter(m)))}" if m else "") + (f"; too many: {text(next(iter(x)))}" if x else "")]


def check(s, d, order=True):
    """list of what is wrong"""
    z, g, out = s.z, Seen(s.z, d), []
    if g.odd: out.append(f"kinds that a vector tile does not send: {g.odd[:3]}")
    asked = [(h, p, w + i, c, (a & 2047) + i * (2 if c else 1)) for _, h, p, w, n, c, a in g.req for i in range(n)]          # above bit 10 stands the number of the field
    need = {(*q, 0) for e in s.eff for q in e.read}                     # what the programs have to read; how often and where to is their business
    may = need | {(*q, 0) for e in s.eff for q in e.may}
    want, extra = Counter(q for e in s.eff for q in e.ask), []
    if may:
        left = Counter(asked) - want
        extra = [q for q in left.elements() if q[:4] not in may]
        missing = need - {q[:4] for q in asked}
        if missing: out.append(f"programs: {len(missing)} of {len(need)} words that they need have not been read, one: half %d port %d word %x" % min(missing)[:3])
        if extra: out.append(f"programs: {len(extra)} words read that nobody needs, one: half %d port %d word %x conv %d to %x" % extra[0])
        asked = list((Counter(asked) - left).elements())
    out += differences("requests", list(want.elements()), asked, lambda k: "half %d port %d word %x conv %d to %x" % k)
    want, got = [q for e in s.eff for q in e.hwr], [(f, h, p, w, b) for _, f, h, p, w, b, _ in g.hwr]
    x = differences("writes, addresses", [q[:4] for q in want], [q[:4] for q in got], lambda k: "far %d half %d port %d word %x" % k)
    out += x
    if not x:
        a, b = defaultdict(list), defaultdict(list)
        for q in want: a[q[:4]].append(q[4])
        for q in got: b[q[:4]].append(q[4])
        wrong = [k for k in a if sorted(a[k]) != sorted(b[k])]
        if wrong:
            k = wrong[0]
            i = np.flatnonzero(np.frombuffer(sorted(a[k])[0], np.uint8) != np.frombuffer(sorted(b[k])[0], np.uint8))
            i = i if len(i) else [0]
            who = next(e for e in s.eff for q in e.hwr if q[:4] == k)
            j = next(i for i, q in enumerate(who.hwr) if q[:4] == k)
            out.append(f"writes, data: {len(wrong)} of {len(a)} words differ; first: far {k[0]} half {k[1]} port {k[2]} word {k[3]:x} (record {who.no}, its write {j}), {len(i)} bytes from byte {i[0]} on: {sorted(a[k])[0][i[0]:i[0] + 8].hex()} expected, {sorted(b[k])[0][i[0]:i[0] + 8].hex()} seen")
    out += differences("activations", [q for e in s.eff for q in e.act], [q for _, q in g.act], lambda k: "far %d word %x data %s" % (k[0], k[1], k[2].hex()[:40]))
    if any(x for _, (_, _, _, x) in g.cho): out.append("choices: the extra bits of a packet are not 0")
    out += differences("choices", [q for e in s.eff for q in e.cho], [q[:3] for _, q in g.cho], lambda k: "far %d set %d data %s" % (k[0], k[1], k[2].hex()[:48]))
    out += differences("ADDs", [q for e in s.eff for q in e.add] + s.error_adds, [q for _, q in g.add], lambda k: "far %d xm %x ym %x counter %d value %d" % k)
    out += differences("events", [q for e in s.eff for q in e.event], [q for _, q in g.event], lambda k: k.hex())
    if len(g.ack) != len(s.eff): out.append(f"{len(s.eff)} records, {len(g.ack)} ACKs for them")
    if len(g.reg) != len(s.reads): out.append(f"{len(s.reads)} registers read, {len(g.reg)} answers")
    s.values = {}
    for (off, tag, val, name), (t, a, v, more) in zip(s.reads, g.reg):
        s.values[name] = v
        if take(a, ADDR["REG"], "offset") != off >> 2 or take(a, ADDR["REG"], "tag") != tag: out.append(f"register {name}: the answer names offset {take(a, ADDR['REG'], 'offset') << 2:x}, tag {take(a, ADDR['REG'], 'tag')}")
        if more: out.append(f"register {name}: bits above 32 are not 0")
        if val is not None and v != val: out.append(f"register {name}: {v:08x}, expected {val:08x}")
    s.seen = g
    return out + (in_order(s, g) if order else [])


def in_order(s, g):
    """1. nothing of a record leaves before both its counters are there. 2. its ADD comes after the last ACK of its writes and choices and after the last word that it has asked for. Packets are given to records by their addresses; those that two
    records share are left out."""
    z, out = s.z, []
    owner = {}
    for e in s.eff:
        for q in e.hwr: owner.setdefault(("w", *q[:4]), []).append(e.no)
        for q in e.ask: owner.setdefault(("r", *q[:4]), []).append(e.no)
        for q in e.read | e.may: owner.setdefault(("r", *q, 0), []).append(e.no)
        for q in e.cho: owner.setdefault(("c", q[0], q[2]), []).append(e.no)
        for q in e.act: owner.setdefault(("a", q[0], q[1]), []).append(e.no)
        for q in e.event: owner.setdefault(("e", q), []).append(e.no)
        for q in e.add: owner.setdefault(("+", *q), []).append(e.no)
    one = lambda *k: owner[k][0] if len(owner.get(k, ())) == 1 else None
    first, last, added = {}, defaultdict(int), {}
    def sent(n, t):
        if n is not None: first[n] = min(first.get(n, t), t)
    # what the tile knew when: counters over time
    cnt, hist = [0] * 64, defaultdict(list)
    for t, k, a, dat in g.back:
        if k == SEC["ADD"]:
            c = a >> 8 & 63
            if c: cnt[c] = cnt[c] + (a & 255) & 0xFFFF; hist[c].append((t, cnt[c]))
        elif k == SEC["REG"] and take(a, ADDR["REG"], "op") == 1 and 0 < take(a, ADDR["REG"], "offset") < 64:
            c = take(a, ADDR["REG"], "offset"); cnt[c] = dat & 0xFFFF; hist[c].append((t, cnt[c]))
    # ACKs belong to the last word that has used the place
    ev = sorted([(t, 1, "w", tuple(q)) for t, *q in g.hwr] + [(t, 0, "a", (a, dat)) for t, k, a, dat in g.back if k == SEC["ACK"]] + [(t, 1, "c", q) for t, q in g.cho], key=lambda e: (e[0], e[1]))
    use = {}
    for t, _, k, q in ev:
        if k == "w":
            n = one("w", *q[:4]); sent(n, t)
            use[(q[0], None if q[0] else q[1:3], q[5] & 63)] = n
        elif k == "c": sent(one("c", q[0], q[2]), t)
        else:
            a = q[0]
            what, x, y = take(a, ADDR["ACK"], "what"), take(a, ADDR["ACK"], "x"), take(a, ADDR["ACK"], "y")
            if what < 2:
                n = use.get((what, None if what else z.port_at(x, y), a & 63))
                if n is not None: last[n] = max(last[n], t)
    fields = [(t, one("r", h, p, w, c), n * (2 if c else 1)) for t, h, p, w, n, c, a in g.req]
    for t, n, _ in fields: sent(n, t)
    got = defaultdict(int)
    for t, _, no in g.mo: got[no] = max(got[no], t)
    for i, (t, n, _) in enumerate(fields):
        if n is not None and i in got: last[n] = max(last[n], got[i])
    for t, q in g.act: sent(one("a", q[0], q[1]), t)
    for t, q in g.event: sent(one("e", q), t)
    for t, q in g.add:
        n = one("+", *q)
        if n is not None: added.setdefault(n, t); sent(n, t)
    s.first, s.last, s.added = first, dict(last), added
    early = [n for n in added if added[n] <= last.get(n, -1)]
    if early: out.append(f"{len(early)} ADDs before the last ACK or answer of their record; first: record {early[0]}, ADD at {added[early[0]]}, last ACK at {last[early[0]]}")
    before = []
    for e in s.eff:
        if e.no not in first: continue
        for c, v in ((e.f["wait_cnt"], e.f["wait_val"]), (e.f["wait2_cnt"], e.f["wait2_val"])):
            when = None                                                 # counter 0 is always 0
            if s16(-v) >= 0 and (c == 0 or not hist[c] or hist[c][0][0] > first[e.no]): when = 0
            for t, x in hist[c] if c else ():
                if t >= first[e.no]: break
                if s16(x - v) >= 0: when = t
                else: when = None
            if when is None: before.append((e.no, c, v, first[e.no]))
    if before: out.append(f"{len(before)} records work before their counter is there; first: record %d, counter %d, value %d, at %d" % before[0])
    s.fields = len(fields)
    return out
