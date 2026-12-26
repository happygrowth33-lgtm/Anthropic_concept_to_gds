"""Order of the records of a step table, from the counters alone (soc.md section 8), and what follows for the memory: a second opinion beside tools/soc/check_table.py, written without looking at it.

A record starts when signed16(counter - value) >= 0 at its node, and adds when all its results are stored. What is certain? A record A is surely over before B starts if the sum that B waits for cannot be reached without A,
counting everything that might have arrived by then. "Might" shrinks when more is certain (what starts after B cannot have added before), so this is repeated until nothing changes.
Then every pair of records that touch the same 64 bytes, at least one of them writing, needs a certain order; also over the end of a step into the next one.

  o = Order(entries, steps, end, ctl) entries: list of dicts {kind, f, queue, xm, ym, patches: [(field, factor)]};  end: (counter of the controller, what it grows by in a step);  ctl: its node
        marks = ({record: marks that each of its nodes sends to the engine}, {record of the engine: marks it needs}): the expert engine begins a layer when so many senders have said "that was my last choice" (11.1);
        the sender may still be storing something then, but everything that was over before it began is over before the layer begins
  o.odd                               counters that grow by another number than the patches say, ADDs to nobody
  o.stuck                             records that wait for more than ever comes
  o.circle(places)                    records that never start because the queues are full of others;  places: function (node, queue) -> places
  o.before(a, b)                      a, b = (step, number of the record)
  o.late()                            records that may be at work when their step is over
  o.races(touches)                    touches: list of (step, record, node, write, half, first unit, units)
"""
import numpy as np

CTL = "controller"


def signed16(v): return (v & 0xFFFF ^ 0x8000) - 0x8000


def spots(xm, ym): return [(x, y) for y in range(17) if ym >> y & 1 for x in range(10) if xm >> x & 1]


class Order:
    def __init__(self, entries, steps, end, ctl, marks=({}, {})):
        """ctl: (x, y) of the controller"""
        self.n, self.steps, self.entries, self.marks = len(entries), steps, entries, marks
        self.R = self.n + 1                                             # records of a step and its end
        N = self.N = self.R * steps
        nodes = [spots(e["xm"], e["ym"]) for e in entries]
        who = sorted({n for s in nodes for n in s} | {ctl})
        at = {n: i for i, n in enumerate(who)}
        # what every record adds: per counter and node
        self.adds = {}                                                  # (node, counter) -> {number of the record: (sum of its nodes, value of one node)}
        self.to_nobody = []
        for i, e in enumerate(entries):
            f = e["f"]
            if not f.get("add_val"): continue
            for n in spots(f["add_xm"], f["add_ym"]):
                if n not in at: self.to_nobody.append((i, n)); continue
                self.adds.setdefault((at[n], f["add_cnt"]), {})[i] = (f["add_val"] * len(nodes[i]), f["add_val"])
        self.wait = []                                                  # per record: [(node, counter, value, growth per step)]
        self.odd = []
        for i, e in enumerate(entries):
            f, p = e["f"], {}
            for k, m in e["patches"]: p[k] = p.get(k, 0) + m
            c = [(f.get("wait_cnt", 0), f.get("wait_val", 0), p.get("wait_val", 0))] + ([(f.get("wait2_cnt", 0), f.get("wait2_val", 0), p.get("wait2_val", 0))] if "wait2_cnt" in f else [])
            w = []
            for cnt, val, mul in c:
                if cnt == 0:
                    if val or mul: self.odd.append((i, "waits for a value of counter 0"))
                    continue
                for n in nodes[i]:
                    grow = sum(a for a, _ in self.adds.get((at[n], cnt), {}).values())
                    if grow & 0xFFFF != mul & 0xFFFF: self.odd.append((i, f"counter {cnt} at {n} grows by {grow} in a step, the patch says {mul}"))
                    w.append((at[n], cnt, val, grow))
            self.wait.append(w)
        self.wait.append([(at[ctl], end[0], end[1], end[1])])
        gives, needs = marks
        sender = np.array(sorted(gives), int)
        many = np.array([gives[i] * len(nodes[i]) for i in sender], int)
        upto, total = {}, 0                                             # marks count on from layer to layer
        for i in sorted(needs):
            total += needs[i]
            upto[i] = total
        if needs and total != many.sum(): self.odd.append((min(needs), f"the engine waits for {total} marks in a step, {many.sum()} come"))
        got = sum(a for a, _ in self.adds.get((at[ctl], end[0]), {}).values())
        if got != end[1]: self.odd.append((self.n, f"the counter of the end grows by {got}, the head says {end[1]}"))
        # certain order: H[a, b] = a is over before b starts
        H = np.zeros((N, N), bool)
        for s in range(steps - 1): H[self.R * s + self.n, self.R * (s + 1):] = True
        queue = {}
        for i, e in enumerate(entries):
            for n in nodes[i]: queue.setdefault((at[n], e["queue"]), []).append(i)
        self.follows = np.zeros((self.n, self.n), bool)                 # start order: j starts at every one of its nodes after i has started there, i on no fewer nodes
        for i in range(self.n):
            for j in range(i + 1, self.n):
                if entries[i]["queue"] == entries[j]["queue"] and set(nodes[j]) <= set(nodes[i]): self.follows[i, j] = True
        self.stuck, self.rounds = [], 0
        while True:
            self.rounds += 1
            new = H.copy()
            self.stuck = []
            for s in range(steps):
                for i in range(self.R):
                    b, sure = self.R * s + i, {}                        # node of b -> records that are over when it starts there
                    for node, cnt, val, grow in self.wait[i]:
                        a = self.adds.get((node, cnt), {})
                        ids = np.array([self.R * t + k for t in range(steps) for k in a], int)
                        amount = np.array([a[k][0] for _ in range(steps) for k in a], int)
                        one = np.array([a[k][1] for _ in range(steps) for k in a], int)
                        might = ~H[b, ids] & (ids != b)
                        most = amount[might].sum()
                        need = val + s * grow
                        if most < need: self.stuck.append((s, i, cnt, int(most), need)); continue
                        sure.setdefault(node, set()).update(ids[might & (most - one < need)].tolist())
                    if sure:                                            # certain is what every one of its nodes waits for
                        have = set.intersection(*sure.values()) if len(sure) == max(1, len(nodes[i]) if i < self.n else 1) else set()
                        new[sorted(have), b] = True
            for i, k in upto.items():                                   # marks of choices, like a counter; the sender has started, more is not certain
                for s in range(steps):
                    b = self.R * s + i
                    ids = np.concatenate([self.R * t + sender for t in range(steps)])
                    amount = np.tile(many, steps)
                    might = ~H[b, ids]
                    most = amount[might].sum()
                    if most < k + s * total: self.stuck.append((s, i, "marks", int(most), k + s * total)); continue
                    for a in ids[might & (most - np.tile(many // [len(nodes[j]) for j in sender], steps) < k + s * total)]: new[:, b] |= H[:, a]
            # what waits behind an earlier record of the same queue starts later than that one
            for s in range(steps):
                r = slice(self.R * s, self.R * s + self.n)
                sub = new[:, r]
                new[:, r] = sub | (sub.astype(np.uint8) @ self.follows.astype(np.uint8) > 0)
            while True:                                                 # over before b starts and b over before c starts
                more = new | (new.astype(np.float32) @ new.astype(np.float32) > 0)
                if (more == new).all(): break
                new = more
            if (new == H).all(): break
            H = new
        self.H = H
        if np.diag(H).any(): self.odd.append((-1, "a record waits for itself"))

    def late(self):
        """records that may still be at work when the controller thinks that the step is over"""
        return [(s, i) for s in range(self.steps) for i in np.flatnonzero(~self.H[self.R * s:self.R * s + self.n, self.R * s + self.n]).tolist()]

    def before(self, a, b): return bool(self.H[self.R * a[0] + a[1], self.R * b[0] + b[1]])

    def circle(self, places):
        """The table is sent in its order, a record leaves when every one of its nodes has a place, a place is free again when its record has started. Nothing here depends on time, so one play tells it for all."""
        n, start, sent = len(self.entries), {}, 0
        nodes = [spots(e["xm"], e["ym"]) for e in self.entries]
        cnt, line, head, step = {}, {}, {}, 0
        gives, needs = self.marks
        marks = used = 0
        for step in range(self.steps):
            sent, moved = 0, True
            while moved:
                moved = False
                while sent < n and all(len(line.get((m, self.entries[sent]["queue"]), [])) - head.get((m, self.entries[sent]["queue"]), 0) < places(m, self.entries[sent]["queue"]) for m in nodes[sent]):
                    for m in nodes[sent]: line.setdefault((m, self.entries[sent]["queue"]), []).append((step, sent))
                    sent, moved = sent + 1, True
                for (m, q), l in line.items():
                    while head.get((m, q), 0) < len(l):
                        s, i = l[head.get((m, q), 0)]
                        f, p = self.entries[i]["f"], {}
                        for k, mul in self.entries[i]["patches"]: p[k] = p.get(k, 0) + mul
                        w = [(f.get(a + "_cnt", 0), f.get(a + "_val", 0) + s * p.get(a + "_val", 0)) for a in ("wait", "wait2")]
                        if any(c and signed16(cnt.get((m, c), 0) - v) < 0 for c, v in w) or marks - used < needs.get(i, 0): break
                        marks, used = marks + gives.get(i, 0), used + needs.get(i, 0)
                        head[m, q] = head.get((m, q), 0) + 1
                        moved = True
                        for k in spots(f.get("add_xm", 0), f.get("add_ym", 0)): cnt[k, f.get("add_cnt", 0)] = cnt.get((k, f.get("add_cnt", 0)), 0) + f.get("add_val", 0)
            left = [(m, q, l[head.get((m, q), 0)]) for (m, q), l in line.items() if head.get((m, q), 0) < len(l)]
            if sent < n or left: return dict(step=step, sent=sent, waiting=left[:4])
        return None

    def races(self, touches, most=20):
        """-> [(what, (step, record, node), (step, record, node), half, first unit, units)] pairs that touch the same place without a certain order."""
        names = sorted({t[2] for t in touches})
        nid = {n: i for i, n in enumerate(names)}
        rec, node, wr, first, count = (np.array(a, np.int64) for a in zip(*[(self.R * s + r, nid[n], w, h << 40 | u, k) for s, r, n, w, h, u, k in touches]))
        # spans that begin or end somewhere cut the memory into pieces that are touched as a whole
        edge = np.unique(np.concatenate([first, first + count]))
        lo, hi = np.searchsorted(edge, first), np.searchsorted(edge, first + count)
        size = hi - lo
        piece = np.repeat(lo - np.concatenate([[0], np.cumsum(size)[:-1]]), size) + np.arange(size.sum())
        who = np.repeat(np.arange(len(rec)), size)
        key = np.unique(np.stack([piece, rec[who] * len(names) + node[who], wr[who]], 1), axis=0)
        order = np.argsort(key[:, 0], kind="stable")
        key = key[order]
        cut = np.flatnonzero(np.diff(key[:, 0])) + 1
        seen, out = {}, []
        for a, b in zip(np.concatenate([[0], cut]), np.concatenate([cut, [len(key)]])):
            group = key[a:b, 1:]
            sig = group.tobytes()
            if sig in seen: continue
            seen[sig] = True
            ids, w = group[:, 0], group[:, 1]
            for i in np.flatnonzero(w):
                other = np.flatnonzero(ids != ids[i])
                r0, r1 = ids[i] // len(names), ids[other] // len(names)
                bad = other[~(self.H[r0, r1] | self.H[r1, r0])]
                for j in bad:
                    if w[j] and ids[j] < ids[i]: continue
                    name = lambda x: (int(x // len(names)) // self.R, int(x // len(names)) % self.R, names[int(x) % len(names)])
                    u = int(edge[key[a, 0]])
                    out.append(("two write" if w[j] else "one writes, one reads", name(ids[i]), name(ids[j]), u >> 40, u & (1 << 40) - 1, int(edge[key[a, 0] + 1]) - u))
                    if len(out) >= most: return out
        return out


def main():
    """A chain of three groups with counters used again, two steps: complete, then with faults."""
    tiles, vecs, ctl = (6, 6), (6, 8), (1, 8)
    def rec(kind, m, c, v, g, ac, av, am, **f): return dict(kind=kind, f=dict(wait_cnt=c, wait_val=v, add_cnt=ac, add_val=av, add_xm=am[0], add_ym=am[1], **f), queue=0, xm=m[0], ym=m[1], patches=[("wait_val", g)])
    def table():
        return [rec("vec_run", vecs, 1, 0, 8, 1, 1, tiles), rec("tile_mat", tiles, 1, 2, 2, 1, 1, vecs), rec("tile_mat", tiles, 1, 2, 2, 1, 1, vecs), rec("vec_run", vecs, 1, 8, 8, 2, 1, (7, 14))]
    # the first record waits for its own counter of the step before, the last one adds to everybody: controller (0, 3) and vector tiles
    t = table()
    o = Order(t, 3, (2, 2), (0, 3))
    assert not o.odd and not o.stuck, (o.odd, o.stuck)
    assert o.before((0, 0), (0, 1)) and o.before((0, 1), (0, 3)) and o.before((0, 3), (1, 0)) and not o.before((0, 1), (0, 2)) and o.before((0, 0), (2, 3))
    go = lambda s: [(s, 0, (1, 3), 1, 0, 0, 64), (s, 1, (1, 1), 0, 0, 0, 64), (s, 1, (1, 1), 1, 0, 64, 32), (s, 2, (1, 2), 0, 0, 32, 32), (s, 2, (1, 2), 1, 0, 96, 32), (s, 3, (1, 3), 0, 0, 64, 64), (s, 3, (1, 3), 1, 0, 0, 16)]
    all_ = [x for s in range(3) for x in go(s)]
    assert not o.races(all_), o.races(all_)
    bad = [x if x[1] != 2 or not x[3] else x[:5] + (95, 32) for x in all_]
    assert any(r[0] == "two write" for r in o.races(bad))
    u = table()
    u[3]["f"]["wait_val"] = 7                                           # one ADD may be missing
    o = Order(u, 3, (2, 2), (0, 3))
    assert o.races(all_) and not o.stuck
    u = table()
    u[1]["f"]["wait_val"] = 3
    assert Order(u, 3, (2, 2), (0, 3)).stuck
    u = table()
    u[1]["patches"] = [("wait_val", 1)]
    assert Order(u, 3, (2, 2), (0, 3)).odd
    assert Order(table(), 3, (2, 2), (0, 3)).circle(lambda m, q: 1) is None
    u = table()                                                         # three records stand in front of the one that they wait for
    u = [u[1], u[2], rec("tile_mat", tiles, 1, 2, 2, 0, 0, vecs), u[0], u[3]]
    o = Order(u, 3, (2, 2), (0, 3))
    assert o.circle(lambda m, q: 3) is None and o.circle(lambda m, q: 2) == dict(step=0, sent=2, waiting=o.circle(lambda m, q: 2)["waiting"])
    u = table()                                                         # one of the two vector tiles does not get the ADDs of the second product, but more of the first: only one of them is sure of both
    u[1]["f"].update(add_ym=8, add_xm=6, add_val=1)
    u[2]["f"].update(add_ym=8, add_xm=2, add_val=1)
    o = Order(u, 1, (2, 2), (0, 3))
    assert o.odd and not o.before((0, 2), (0, 3))
    print("order: a chain with counters used again is understood, five faults in it are seen")


if __name__ == "__main__":
    main()
