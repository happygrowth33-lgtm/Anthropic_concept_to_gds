"""Random work for the DMA: commands of all kinds, windows, faults, a stream of weights beside them. Commands that touch the same place wait for each other."""
import numpy as np

import ref_dma as ref

SHAPE = dict(grps=(20, 16), units=(8, 5), pad=(32, 48), pages=(23, 12))         # parts of the "small" model of tb/engine


class Plan:
    """Commands one after another, with the order that the software has to keep."""

    def __init__(self, r, mem, ring):
        self.r, self.mem, self.ring = r, mem, ring
        self.cmds, self.uses, self.hbm, self.t, self.rows = [], [], {}, 100, set()
        self.free = 1 << 20                             # lists stand from here on, nobody writes there

    def reset(self, wait):
        """In the middle of whatever is under way."""
        self.t += wait
        self.cmds.append(ref.Command(0, 0, 0, 0, tag=256, at=self.t))
        self.uses.append((0, set(), set()))
        self.t += 200

    def add(self, write, page=0, word=0, count=0, win=0, items=None, limit=None, gap=None):
        """items: a list; it is put into HBM."""
        r = self.r
        if items is not None:
            count = len(items) if limit is None else limit
            word, words = self.free, ref.list_words(self.free, items, count)
            self.free += len(words) + int(r.integers(0, 3))
            self.hbm |= words
        c = ref.Command(write, page, word, count, win=win, items=items)
        pages = c.pages()
        flash, hbm = {self.mem.block(p) for p, _ in pages}, {w for _, ws in pages for w, _ in ws}
        lists = set() if items is None else set(words)
        clash = [n for n, (w, f, h) in enumerate(self.uses) if ((write or w) and f & flash) or ((not write or not w) and h & hbm)]
        c.after = -1 if not clash else clash[0] if len(clash) == 1 and r.integers(4) else -2
        busy = {x.tag for x in self.cmds[-40:]}
        c.tag = int(r.choice([t for t in range(256) if t not in busy]))
        self.t += int(r.choice([0, 0, 0, 5, 40, 400, 3000]) if gap is None else gap)
        c.at = self.t
        self.cmds.append(c)
        self.uses.append((write, flash, hbm | lists if not write else hbm))
        return c


def random_plan(r, mem, ring, n, rows=6, span=600, windows=(), faults=True, writes=True, big=False, hi=1 << 25, plan=None, kinds=""):
    """n commands. rows: block rows (a block of every plane) that are used; span: words of HBM from `ring` on; hi: end of the words that copies may touch.
    plan: commands that come before these; no block row is used a second time. kinds: mostly "reads", "lists" or "odd" ones."""
    p = plan or Plan(r, mem, ring)
    planes, deep = 1 << mem.pl, 1 << mem.bl
    row = planes * deep
    free = np.setdiff1d(np.arange(min(mem.cap // row, 4096)), sorted(p.rows))
    base = [int(x) * row for x in r.choice(free, rows, replace=False)]
    p.rows |= {b // row for b in base}
    keep = base[0]                                      # nobody writes into the first one
    at = {b: 0 for b in base[1:]}                       # how far a row is written again
    nxt = {}                                            # single blocks, written through lists: next page
    ends = base.pop()                                   # the last row is for lists of single blocks
    at.pop(ends)
    place = lambda c: ring + int(r.integers(0, max(1, span - 16 * c)))
    sizes = [0, 1, 1, 2, 3, 4, 4, 5, 8, 13, 16, 31, 32, 33] + ([64, 127, 200] if big else [])
    mix = {"reads": ["read", "read", "read list"], "lists": ["read list", "write list", "read list", "write"], "odd": ["odd", "odd", "odd", "write list", "read", "write"]}.get(
        kinds, ["read", "read", "read list", "write", "write", "write list", "odd"] if writes else ["read", "read list"])
    for _ in range(n):
        kind = r.choice(mix)
        win = int(r.integers(2)) if len(windows) else 0
        c = int(r.choice(sizes))
        if kind == "read":
            b = int(r.choice(base + [ends]))
            page = b + int(r.integers(0, row - c)) if c < row else b
            p.add(0, page, place(c), c, win=int(r.integers(4) == 0 and win))
        elif kind == "read list":
            m = int(r.choice([0, 1, 2, 5, 31, 32, 33, 40, 70]))                     # a word of HBM holds 32 items
            spots = list(ring + 16 * r.permutation(max(1, span // 16, 5 * m)))
            its = []
            for _ in range(m):
                if not spots:
                    break
                pg = int(r.choice(base + [ends])) + int(r.integers(row - 40))
                more, grp = 0, int(r.integers(6) == 0)
                if r.integers(4) == 0:
                    more = int(r.integers(1, 8 if grp else 20))
                if grp:
                    pg &= ~3
                    more = min(more, 8)
                need = (more + 1) * (4 if grp else 1)
                spot = next((s for s in spots if all(s + 16 * j in spots for j in range(need))), None)       # no two items into one place
                if spot is None:
                    more, grp, need, spot = 0, 0, 1, spots[0]
                for j in range(need):
                    spots.remove(spot + 16 * j)
                its.append((pg, int(spot), more, grp))
            if len(its) > 3 and r.integers(2):
                its[1] = (its[0][0], its[1][1], its[1][2], 0)       # the same page to two places
                its[3] = (its[2][0] + 1, its[3][1], its[3][2], 0)   # neighbours
            limit = None if r.integers(3) == 0 else int(r.choice([0, 1, len(its), len(its) + 1, len(its) + 5, 65_535]))      # half of the lists end with their mark
            p.add(0, items=its, limit=limit)
        elif kind == "write":
            b = int(r.choice(list(at)))
            c = min(c, row - at[b])
            p.add(1, b + at[b], place(c), c, win=win)
            at[b] = (at[b] + c) % row
        elif kind == "write list":
            m = int(r.choice([1, 2, 5, 20, 40]))
            its = []
            for _ in range(m):
                q = int(r.integers(min(planes, 12)))
                i = nxt.get(q, 0)
                its.append((ends + i * planes + q, place(1), 0, 0))
                nxt[q] = (i + 1) % deep
            p.add(1, items=its, win=win, limit=None if r.integers(2) else 65_535)
        elif faults:
            what = r.choice(["skip", "twice", "behind", "outside"])
            if what == "behind" and mem.cap < 1 << 24:
                p.add(int(r.integers(2)), mem.cap - 2, place(4), 4)
            elif what == "outside":                     # words that belong to somebody else: refused
                w, k = int(r.integers(2)), int(r.integers(4))
                if k == 0:
                    p.add(w, base[0] if not w else ends, int(r.choice([0, ring - 1, ring - 16])), 1)
                elif k == 1:
                    p.add(w, base[0] if not w else ends, hi - 16, 2)
                elif k == 2:
                    p.add(0, items=[(base[0] + 5, place(1), 0, 0), (base[0] + 9, hi - 8, 0, 0), (base[0] + 77, ring - 16, 0, 0), (base[0] + 6, place(1) // 16 * 16, 0, 0)][:2 + int(r.integers(2))])
                else:
                    p.add(w, base[0] if not w else ends, hi - 16 if not w else hi - 15, 1)
            elif what == "skip" and deep > 3:
                q = int(r.integers(min(planes, 12)))
                i = nxt.get(q, 0)
                if 0 < i < deep - 1:
                    p.add(1, ends + (i + 1) * planes + q, place(1), 1)
            elif what == "twice":
                q = int(r.integers(min(planes, 12)))
                i = nxt.get(q, 0)
                if i > 1:
                    p.add(1, ends + (i - 1) * planes + q, place(1), 1)
    return p, keep


def stream(r, first, parts, late=0.5):
    """Parts of an expert, one behind another as they lie in the flash. late: share of those whose tokens come after them."""
    out, page = [], first // 4
    for i in range(parts):
        k = i & 1
        out.append((k, page, int(r.random() >= late)))
        page += SHAPE["pages"][k]
    return out
