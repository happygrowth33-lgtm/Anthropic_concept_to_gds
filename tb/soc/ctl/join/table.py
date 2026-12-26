"""A step table with random records for the join bench, the image of the memory and the records that have to come out, all of it calculated here from docs/design/soc.md
(section 8: entry, patches; section 6: ports) and docs/design/ctl.md (chapter 5: head of the table)."""
import random

TABLE = 0x80100000                      # in the window of die 0, half 0
END, QUIET = 5, 6                       # counters of the controller: end of the step, the flash has nothing left to read
MINE = 0x40 << 10                       # row of the controller in the mask of an ADD


def port(b):
    """Port of a unit of 1 KiB: a sum in GF(16) over its address in groups of four bits."""
    p = 0
    for i in range(6, -1, -1): p = p << 1 & 15 ^ (3 if p & 8 else 0) ^ (b >> 4 * i & 15)
    return p


def make(out, seed, records, steps, window=200000, lead=3000, quiet=None):
    """-> files <out>.mem (unit of 64 bytes, content) and <out>.exp (queue, columns, rows, data of every record of all steps)."""
    r, mem, recs = random.Random(seed), {}, []
    quiet = records * 3 // 4 if quiet is None else quiet                 # the record after which the flash is quiet

    def put(addr, words):
        for i, w in enumerate(words): mem.setdefault(addr + 4 * i >> 6, [0] * 16)[addr + 4 * i >> 2 & 15] = w & 0xFFFFFFFF

    adds = {}
    for i in range(records):
        w = [r.getrandbits(32) for _ in range(16)]
        k = r.random()
        if k < 0.6: q, xm, ym = 0, 0x1FE, 0x0F1E                         # all tiles
        elif k < 0.8: q, xm, ym = 0, 1 << r.randint(1, 8), 0x40          # one vector tile
        elif k < 0.9: q, xm, ym = 0, 1, 0x110                            # both engines
        else: q, xm, ym = r.choice([1, 2]), 1, r.choice([0x10, 0x100])
        w[2] = w[15] = 0                                                 # adds to nothing
        if i in (quiet, records - 1):
            c = END if i == records - 1 else QUIET
            w[2], w[15], adds[c] = c | 1 << 6, 1 | MINE, xm.bit_count() * ym.bit_count()
        patches = [(r.choice([0, 1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]), r.randint(0, 16), r.randint(1, 65535)) for _ in range(r.choice([0, 1, 1, 2, 2, 3, 4]))]
        recs.append((w, q, xm, ym, patches))
    head = [0x314C4254, records, adds[END] << 16 | END, adds[QUIET] << 16 | QUIET, window, lead, 0, 0, 0, 0, 16, 0x4000]
    put(TABLE, head + [0] * (32 - len(head)))
    for i, (w, q, xm, ym, patches) in enumerate(recs):
        e = w + [q | (i == records - 1) << 8, xm | ym << 10] + [a | b << 4 | m << 16 for a, b, m in patches]
        put(TABLE + 128 * (1 + i), e + [0] * (32 - len(e)))
    with open(f"{out}.mem", "w") as f:
        for u, ws in sorted(mem.items()): f.write(f"{u & 0x1FFFFFF:08x} {''.join(f'{x:08x}' for x in reversed(ws))}\n")
    with open(f"{out}.exp", "w") as f:
        for n in range(steps):
            for w, q, xm, ym, patches in recs:
                v = list(w)
                for a, b, m in patches: v[a] = v[a] & ~(0xFFFF << b) | v[a] + (m * n << b) & 0xFFFF << b
                f.write(f"{q:x} {xm:03x} {ym:05x} {''.join(f'{x:08x}' for x in reversed(v))}\n")
    return records * steps
