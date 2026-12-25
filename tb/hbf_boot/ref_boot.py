"""What hbf_boot has to do, written from the description in hbf_boot_pkg.sv and the brief, not from the RTL.

Tables are dictionaries of plain integers: tables[plane] = (map, phy), map[block] and phy[block] are the entries.
"""
import ref                                      # tb/hbf/ref.py: the error-correcting code, from its definition

FREE, USED, BAD, TABLE = range(4)
MAGIC, VERSION = 0x48424654, 1


class Sizes:
    def __init__(self, pl_lg, blk_lg, lb_w, spares, tp_lg=3):
        self.pl_lg, self.blk_lg, self.lb_w, self.spares, self.tp_lg = pl_lg, blk_lg, lb_w, spares, tp_lg
        self.np, self.h, self.t, self.nt = 1 << pl_lg, 1 << lb_w, (1 << lb_w) + spares, 1 << tp_lg
        self.entries = (self.h + self.t + 1) * self.np
        self.d = -(-(1 + -(-self.entries // 12)) // 64)      # pages before the one with nothing but marks

    def page(self, blk, page, plane):
        return (blk << self.blk_lg | page) << self.pl_lg | plane

    def mark(self, num, stopped, crc):
        sizes = VERSION << 24 | self.pl_lg << 20 | self.blk_lg << 16 | self.lb_w << 12 | self.spares << 4 | int(stopped)
        m = MAGIC << 96 | sizes << 64 | num << 32 | crc
        n = m ^ (1 << 128) - 1
        return m << 384 | n << 256 | m << 128 | n


# ---------------------------------------------------------------- map entry <-> fields
MAP = (("old", 7), ("phys", 7), ("next", 11), ("keep", 1), ("busy", 1), ("over", 1), ("retired", 1), ("failed", 1), ("blank", 1))
PHY = (("reads", 20), ("pec", 16), ("lost", 2), ("state", 2))


def unpack(x, fields):
    out = {}
    for name, w in fields:
        out[name] = x & (1 << w) - 1
        x >>= w
    return out


def pack(d, fields):
    x, at = 0, 0
    for name, w in fields:
        assert 0 <= d.get(name, 0) < 1 << w
        x |= d.get(name, 0) << at
        at += w
    return x


# ---------------------------------------------------------------- the copy in the NAND
def crc32(entries):
    """Polynomial 04C11DB7, all ones to begin with, 40 bits per entry, top bit first."""
    c = 0xFFFFFFFF
    for e in entries:
        c ^= (e >> 8) & 0xFFFFFFFF              # the first 32 of the 40 bits ...
        for i in range(40):
            if i == 32:
                c ^= (e & 0xFF) << 24           # ... and the other 8
            c = (c << 1 ^ (0x04C11DB7 if c >> 31 else 0)) & 0xFFFFFFFF
    return c


def _rows():
    s, rows = 0xACE12B9D, []
    for _ in range(512):
        for _ in range(17):
            s = (s << 1 | (s >> 31 ^ s >> 21 ^ s >> 1 ^ s) & 1) & 0xFFFFFFFF
        rows.append(s & 0x1FFFF)
    return rows


ROWS = _rows()


def pattern(page, word):
    at = 1 << 16 | page << 6 | word
    return sum(((r & at).bit_count() & 1) << i for i, r in enumerate(ROWS))


def words_of(sz, entries, num, stopped):
    """The words of all pages, before pattern and code."""
    out = [sz.mark(num, stopped, 0)]
    for i in range(0, len(entries), 12):
        out.append(sum(e << 40 * k for k, e in enumerate(entries[i:i + 12])))
    out += [0] * (64 * sz.d - len(out))
    return out + [sz.mark(num, stopped, crc32(entries))] * 64


def cells_of(sz, entries, num, stopped):
    return [ref.encode(w ^ pattern(i // 64, i % 64)) for i, w in enumerate(words_of(sz, entries, num, stopped))]


def entries_of(sz, tables):
    """All entries in the order of the copy."""
    return [tables[p][0][b] for b in range(sz.h) for p in range(sz.np)] + [tables[p][1][b] for b in range(sz.t + 1) for p in range(sz.np)]


# ---------------------------------------------------------------- tables
def new_tables(sz, marks):
    """First start: marks[plane] = set of blocks that are bad from the factory."""
    out = {}
    for p in range(sz.np):
        good = [b for b in range(sz.t) if b not in marks[p]]
        m = [pack(dict(blank=1, phys=good[h]) if h < len(good) else dict(blank=1, retired=1), MAP) for h in range(sz.h)]
        state = [BAD if b in marks[p] else TABLE if b == sz.t else USED if b in good[:sz.h] else FREE for b in range(sz.t + 1)]
        out[p] = (m, [pack(dict(state=s), PHY) for s in state])
    return out


def blanked(sz, tables):
    """The tables of a start that gives up the contents: wear, bad and retired blocks stay, all else is blank, and every
    block of the host has a good physical one of its own, as long as there are any."""
    out = {}
    for p in range(sz.np):
        maps = [unpack(x, MAP) for x in tables[p][0]]
        phys = [unpack(x, PHY) for x in tables[p][1]]
        good = {b for b in range(sz.t) if phys[b]["state"] != BAD}
        used, homeless = set(), []
        for h, m in enumerate(maps):
            if m["retired"]:
                continue
            if m["phys"] in good - used:
                used.add(m["phys"])
            else:
                homeless.append(h)
        for h in range(sz.h):
            if h in homeless:
                free = sorted(good - used)
                used |= set(free[:1])
                maps[h] = dict(blank=1, phys=free[0]) if free else dict(blank=1, retired=1)
            else:
                maps[h] = dict(blank=1, retired=maps[h]["retired"], phys=maps[h]["phys"])
        for b in range(sz.t + 1):
            bad = phys[b]["state"] == BAD
            phys[b]["state"] = BAD if bad else TABLE if b == sz.t else USED if b in used else FREE
        out[p] = ([pack(m, MAP) for m in maps], [pack(y, PHY) for y in phys])
    return out


def without_table_blocks(sz, tables):
    """The entries of the table blocks change with every save."""
    return {p: (m, y[:sz.t]) for p, (m, y) in tables.items()}
