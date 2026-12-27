"""Packets of the second plane and records as this bench reads them in docs/design/soc.md, sections 5.2 to 5.5, 6.1 and 8. The bit positions come from studies/soc_arch/records.py (the only place where they stand);
what they mean, who answers and when a place is free again is written here once more, from the text. Nothing here comes from the RTL."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_s = importlib.util.spec_from_file_location("soc_records", ROOT / "studies/soc_arch/records.py")
R = importlib.util.module_from_spec(_s)
sys.dont_write_bytecode = True
_s.loader.exec_module(R)

HDR = {n: (b, w) for n, b, w, _ in R.HEADER}
ADDR = {k: {n: (b, w) for n, b, w, _ in f} for k, f in R.ADDR.items()}
EXTRA = {k: {n: (b, w) for n, b, w, _ in f} for k, f in R.EXTRA.items()}
REQF = {n: (b, w) for n, b, w, _ in R.FIELD64["REQ field, one per port column"]}
REC_FIELDS = {k: {n: (b, w) for n, b, w, _ in f} for k, f in R.REC.items()}
KIND = R.SEC
NAME = {v: k for k, v in KIND.items()}
BITS = 58 + 64 + 512

# nodes of a die: x 0 .. 9, y 0 .. 12
TILES = [(x, y) for y in (1, 2, 3, 4, 8, 9, 10, 11) for x in range(1, 9)]
VECS = [(x, 6) for x in range(1, 9)]
PORTS = {(x, y): (h, p) for h, rows in ((0, (5, 0)), (1, (7, 12))) for far, y in enumerate(rows) for x in range(1, 9) for p in [far << 3 | x - 1]}
ENGINES = [(0, 4), (0, 8)]
CTL, BRIDGE = (0, 6), (9, 6)
QUEUES = {**{n: {0: 4} for n in TILES}, **{n: {0: 16} for n in VECS}, **{n: {0: 4, 1: 4, 2: 1} for n in ENGINES}}          # places for records per queue (5.5)
NODES = TILES + VECS + list(PORTS) + ENGINES + [CTL, BRIDGE]


def get(v, f, n):
    b, w = f[n]
    return v >> b & (1 << w) - 1


def put(f, **k):
    x = 0
    for n, a in k.items():
        b, w = f[n]
        assert 0 <= a < 1 << w, (n, a)
        x |= a << b
    return x


class Pkt:
    __slots__ = ("xm", "ym", "far", "bad", "addr", "kind", "extra", "data")

    def __init__(self, kind, xm, ym, addr=0, extra=0, data=0, far=0, bad=0):
        self.kind, self.xm, self.ym, self.addr, self.extra, self.data, self.far, self.bad = KIND.get(kind, kind), xm, ym, addr, extra, data, far, bad

    @staticmethod
    def of(v):
        h = v >> 576
        return Pkt(get(h, HDR, "kind"), get(h, HDR, "xm"), get(h, HDR, "ym"), get(h, HDR, "addr"), v >> 512 & (1 << 64) - 1, v & (1 << 512) - 1, get(h, HDR, "far"), get(h, HDR, "bad"))

    def bits(self):
        return put({k: v for k, v in HDR.items() if k != "place"}, xm=self.xm, ym=self.ym, far=self.far, bad=self.bad, addr=self.addr, kind=self.kind) << 576 | self.extra << 512 | self.data

    def a(self, n):
        return get(self.addr, ADDR[NAME[self.kind]], n)

    def x(self, n):
        return get(self.extra, EXTRA[NAME[self.kind]], n)

    def targets(self):
        return [(x, y) for y in range(17) if self.ym >> y & 1 for x in range(10) if self.xm >> x & 1]

    def key(self):
        return (self.kind, self.xm, self.ym, self.far, self.bad, self.addr, self.extra, self.data)

    def __repr__(self):
        return f"{NAME.get(self.kind, self.kind)} xm {self.xm:03x} ym {self.ym:05x} far {self.far} addr {self.addr:07x} extra {self.extra:016x} data {self.data:0128x}"


def to(*nodes):
    """Masks that reach exactly these nodes (they have to form a rectangle)."""
    xm = ym = 0
    for x, y in nodes:
        xm, ym = xm | 1 << x, ym | 1 << y
    return xm, ym


def port_of(block):
    """Port of a block of 4 KiB: digits of 4 bits, port = sum of digit i times x to the power i in GF(16), x^4 = x + 1 (6.1). Written as a sum of products, not as the loop of the text."""
    p = 0
    for i in range(7):
        d = block >> 4 * i & 15
        for _ in range(i):
            d = d << 1 & 15 ^ (3 if d & 8 else 0)
        p ^= d
    return p


def place_of(a64):
    """Address in units of 64 bytes inside a half -> (port, word of 256 bytes in the port, quarter)."""
    b = a64 >> 6
    return port_of(b), (b >> 4) << 4 | a64 >> 2 & 15, a64 & 3


def port_node(half, port):
    far, x = port >> 3, (port & 7) + 1
    return x, (0 if half == 0 else 12) if far else (5 if half == 0 else 7)


class Hbm:
    """Memory of a package as the network sees it: words of 256 bytes, {die, half, port, word}. Unwritten bytes read as a pattern that depends on the place, so that a wrong address shows."""

    def __init__(self):
        self.w = {}

    @staticmethod
    def blank(die, half, port, word):
        s = (word * 0x9E3779B1 ^ port << 27 ^ half << 25 ^ die << 26) & 0xFFFFFFFF
        return bytearray(b for i in range(64) for b in ((s + i * 0x01010193) & 0xFFFFFFFF).to_bytes(4, "little"))

    def word(self, die, half, port, word):
        k = die, half, port, word
        if k not in self.w: self.w[k] = self.blank(*k)
        return self.w[k]

    def write(self, die, half, a64, data):
        """data from address a64 (units of 64 bytes) on, through the formula of 6.1"""
        assert len(data) % 64 == 0
        for i in range(0, len(data), 64):
            p, w, q = place_of(a64 + i // 64)
            self.word(die, half, p, w)[64 * q:64 * q + 64] = data[i:i + 64]

    def read(self, die, half, a64, n):
        out = bytearray()
        for i in range(0, n, 64):
            p, w, q = place_of(a64 + i // 64)
            out += self.word(die, half, p, w)[64 * q:64 * q + 64]
        return bytes(out[:n])


if __name__ == "__main__":
    seen = {}
    for b in range(1 << 16):                                                 # the formula is one to one
        assert seen.setdefault((port_of(b), b >> 4), b) == b
    for b in (0, 1, 15, 16, 0x1234567, 0xFFFFFFF, 0x2468ACE):                # the loop of the text gives the same port
        p = 0
        for i in range(6, -1, -1): p = (p << 1 & 15) ^ (3 if p & 8 else 0) ^ (b >> 4 * i & 15)
        assert p == port_of(b), b
    p = Pkt("REC", 0x1FE, 0xF1E, 0, 0, 123)
    assert Pkt.of(p.bits()).key() == p.key() and len(p.targets()) == 64 and set(p.targets()) == set(TILES)
    print("packets: formula of the ports one to one, header packs and unpacks,", len(NODES), "nodes")
