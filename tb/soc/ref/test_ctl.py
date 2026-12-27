"""The images of the step tables through the real program of the controller: sw/ctl as it stands in the RAM, on the virtual controller of tb/soc/ctl/virt.py. Every record of every step has to leave with the right words, targets, queue and order.

  python tb/soc/ref/test_ctl.py [demo_a demo_b minimax-m4 deepseek-v4.1-flash]      env CTL: tree with tb/soc/ctl and sw/ctl/out (default: this one), SEEDS (3), STEPS (3), WAVES (1,2), BUILD_ROOT: place for the compiled hart

What is expected is worked out here once more from the fields of the entries (soc.md section 8). Around the controller stand nodes that run the records: queues of the size of 5.5, counters, any durations: a table that blocks itself stops here. Their counters are random before the list `setup` clears them.
At the end of a record `sample` the vector tiles tell their tokens (events of type 2, any numbers, drafts right or wrong). Before the next step every node must have the new lengths, live bits and accepted tokens of its requests, and the memory the numbers of the next step; for the small die between_steps() of soc_ref.py must say the same.
The models of the controller know the nodes of the chip as constants; for the small die (section 18) they get the nodes of that die before they are loaded, so every size runs in a process of its own."""
import heapq
import os
import random
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CTL = Path(os.environ.get("CTL", ROOT))
SMALL = dict(tiles=[(x, y) for y in (1, 2) for x in (1, 2)], vecs=[(1, 3), (2, 3)], ports={(1, 0): (0, 0), (2, 0): (0, 1)}, engines=[(0, 1)], ctl=(0, 3))


def controller(small):
    """The modules of the virtual controller, for the chip or for the small die."""
    sys.path.insert(0, str(CTL / "tb/soc/ctl"))
    sys.dont_write_bytecode = True
    import packets as p
    if small:
        p.TILES, p.VECS, p.PORTS, p.ENGINES, p.CTL = (SMALL[k] for k in ("tiles", "vecs", "ports", "engines", "ctl"))
        p.QUEUES = {**{n: {0: 4} for n in p.TILES}, **{n: {0: 16} for n in p.VECS}, **{n: {0: 4, 1: 4, 2: 1} for n in p.ENGINES}}
        p.NODES = p.TILES + p.VECS + list(p.PORTS) + p.ENGINES + [p.CTL]
        p.port_of = lambda b: b.bit_count() & 1                         # two ports: XOR of all bits, place = block >> 1
        p.place_of = lambda a: (p.port_of(a >> 6), (a >> 7) << 4 | a >> 2 & 15, a & 3)
    import virt
    return p, virt


def record(R, e, n):
    """The 512 bits of an entry in step n: fields at their places, then the 16 bits that a patch names grow by n times its factor."""
    at = {name: (b, w) for name, b, w, _ in R.REC[e["kind"]]}
    x = 0
    for k, v in e["f"].items():
        b, w = at[k]
        assert -(1 << w - 1) <= v < 1 << w, (e["kind"], k, v)
        x |= (int(v) & (1 << w) - 1) << b                               # signed fields stand in two's complement
    assert len(e["patches"]) <= 4
    for where, mul in e["patches"]:
        b = at[where][0] if isinstance(where, str) else 32 * where[0] + where[1]
        assert b % 32 <= 16
        x = x & ~(0xFFFF << b) | ((x >> b) + n * mul & 0xFFFF) << b
    return x


class Nodes:
    """Nodes that run records. Nodes that all records, ADDs and packets of the setup treat alike are one node that counts several times (lump), else every node is one of its own."""

    def __init__(self, p, m, r, t, lump, times, dies=1):
        self.p, self.m, self.r, self.times, self.wrong, self.dies = p, m, r, times, [], dies
        inside = lambda xm, ym, n: xm >> n[0] & 1 and ym >> n[1] & 1
        masks = sorted({(e["xm"], e["ym"]) for e in t.entries} | {(e["f"]["add_xm"], e["f"]["add_ym"]) for e in t.entries} | {(k.xm, k.ym) for k in getattr(t, "setup", [])})
        like = {}
        for n in p.QUEUES: like.setdefault((tuple(bool(inside(*k, n)) for k in masks), n[0] == 0 or n[1]) if lump else n, []).append(n)
        self.of, self.regs, self.on_end = {}, {}, []
        for ns in like.values():
            g = dict(all=ns, n=len(ns), cnt=[0] + [r.getrandbits(16) if getattr(t, "setup", None) else 0 for _ in range(63)], q={k: deque() for k in p.QUEUES[ns[0]]}, busy=set(), last=0, cls=2 if ns[0][0] == 0 else 1 if ns[0] in p.VECS else 0)
            for n in ns: self.of[n] = g
        m.auto_place = False
        m.on_send.append(self.packet)
        self.ran = 0

    def rnd(self, a, b): return self.r.randrange(a, b + 1)

    def groups(self, xm, ym):
        out = {}
        for x in range(10):
            if not xm >> x & 1: continue
            for y in range(17):
                if ym >> y & 1 and (x, y) in self.of: out[id(self.of[x, y])] = self.of[x, y]
        return out.values()

    def packet(self, k):
        if k.kind == self.p.KIND["REG"] and k.addr >> 18 & 3 == 1:      # a register is written: counters 0 to 63, else kept as it comes
            w, v = k.addr & 0x3FFFF, k.data & 0xFFFFFFFF
            if w < 64:
                for g in self.groups(k.xm, k.ym): g["cnt"][w] = v & 0xFFFF
            else:
                for n in k.targets(): self.regs[n, 4 * w] = v
        if k.kind != self.p.KIND["REC"]: return
        for g in self.groups(k.xm, k.ym):
            g["last"] = max(g["last"], self.m.now + self.rnd(5, 60))
            self.m.later(g["last"] - self.m.now, lambda g=g: self.arrive(g, k.addr & 7, k.data))

    def arrive(self, g, q, v):
        if len(g["q"][q]) >= self.p.QUEUES[g["all"][0]][q]: self.wrong.append(("no place", g["all"][0], q))
        g["q"][q].append(v)
        self.go(g)

    def ready(self, g, v):
        ok = lambda c, w: not c or (g["cnt"][c] - w & 0xFFFF) < 0x8000
        return ok(v >> 32 & 63, v >> 38 & 0xFFFF) and (g["cls"] != 1 or ok(v >> 96 & 63, v >> 102 & 0xFFFF))

    def go(self, g):
        for k, q in g["q"].items():
            while q and self.ready(g, q[0]):
                v = q[0]
                unit = (k, v >> 2 & (3 if g["cls"] == 1 else 1 if g["cls"] == 0 else 0))
                if unit in g["busy"]: break
                q.popleft()
                g["busy"].add(unit)
                self.ran += g["n"]
                for x, y in g["all"]: self.m.later(self.rnd(5, 60), lambda x=x, y=y, k=k: self.back(x, y, k))
                self.m.later(self.rnd(*self.times), lambda g=g, unit=unit, v=v: self.end(g, unit, v))

    def back(self, x, y, k): self.m.places[x, y, k] += 1

    def end(self, g, unit, v):
        g["busy"].discard(unit)
        far = v >> 78 & 3                                               # 2: the ADD goes to both dies; the other die does the same, so what comes from there counts here too
        c, n, xm, ym = v >> 64 & 63, (v >> 70 & 255) * g["n"] * (self.dies if far == 2 else 1), v >> 480 & 0x3FF, v >> 490 & 0x1FFFF
        if g["cls"] == 1:
            for h in self.on_end:
                for at in g["all"]: h(at, v)
        if n: self.m.later(self.rnd(5, 60), lambda: self.add(c, n, xm, ym, g["all"][0]))
        self.go(g)

    def add(self, c, n, xm, ym, source=None):
        x, y = self.p.CTL
        if xm >> x & 1 and ym >> y & 1: self.m.cnt[c] = self.m.cnt[c] + n & 0xFFFF
        for g in self.groups(xm, ym):
            g["cnt"][c] = g["cnt"][c] + n & 0xFFFF
            self.go(g)


class Tokens:
    """What the vector tiles tell about their tokens, and what has to come out of it (soc.md 7 and 8). table[half, request] = [base, len, live, fbase, cap, acc]; T of slot u = {u high, die, u middle, half, u low}"""

    def __init__(self, p, m, nodes, r, t, die, table, both=None):
        import rules
        self.p, self.m, self.nodes, self.r, self.t, self.die, self.table, self.both, self.rules = p, m, nodes, r, t, die, table, both, rules
        self.args = next(b for n, b, w, _ in p.R.REC["vec_run"] if n == "args")
        self.prog = next((b, w) for n, b, w, _ in p.R.REC["vec_run"] if n == "prog")
        self.lines, self.room, self.told, self.steps, self.wrong, self.checked, self.accepted, self.number = {}, {}, {}, 0, [], 0, 0, None
        nodes.on_end.append(self.end)
        m.on_back.append(self.taken)

    def place(self, h, u):
        z = self.t.die
        return ((u >> z.low + z.vt << z.die | (self.die if z.die else 0)) << z.vt | u >> z.low & (1 << z.vt) - 1) << z.low + z.half | h << z.low | u & (1 << z.low) - 1

    def end(self, node, v):
        """a record of a vector tile ends: if it is `sample`, it tells the numbers of its tokens"""
        rules, z = self.rules, self.t.die
        if v & 3 or rules.PROG_AT.get(v >> self.prog[0] & (1 << self.prog[1]) - 1) != "sample": return
        a = [v >> self.args + 32 * i & 0xFFFFFFFF for i in range(8)]
        tok, step = (a[0] & 255, a[0] >> 8 & 255, a[0] >> 16 & 15, a[0] >> 20 & 15), a[2 + rules.PROG["sample"].index("step")]
        words = []
        for h, first in rules.groups_of(z, tok, self.die, node[0] - 1):
            for line in range(first, first + (1 << z.low)):
                T = (line >> z.low << z.half | h) << z.low | line & (1 << z.low) - 1
                slot = line >> z.low + z.vt + z.die << z.low + z.vt | line & (1 << z.low + z.vt) - 1
                rho, tau = divmod(slot, self.t.q)
                live = (h, rho) in self.table and self.table[h, rho][2]
                x, ok = (self.r.randrange(self.t.V), int(tau + 1 < self.t.q and self.r.random() < 0.7)) if live else (0, 0)
                self.told[T] = x, ok
                words.append(ok << 31 | T << 20 | x)
        while words:
            w, words = words[:13], words[13:]
            self.lines.setdefault(node, []).append([2 | node[0] << 4 | node[1] << 8 | self.die << 13, 0, (step & 0xFFFF) << 10] + w + [0xFFFFFFFF] * (13 - len(w)))
        self.push(node)

    def push(self, node):
        while self.lines.get(node) and self.room.get(node, 4):          # four places at the controller for every vector tile
            self.room[node] = self.room.get(node, 4) - 1
            self.m.later(self.nodes.rnd(5, 60), lambda w=self.lines[node].pop(0): self.m.event(w))

    def taken(self, x, y):
        self.room[x, y] = self.room.get((x, y), 4) + 1
        self.push((x, y))

    def follow(self):
        """all tokens of a step are known: lengths and numbers of the next one"""
        told, self.told, q = self.told, {}, self.t.q
        self.number = {T: x for T, (x, _) in told.items()}
        for (h, rho), e in self.table.items():
            if not e[2]: continue
            T = [self.place(h, rho * q + k) for k in range(q)]
            a = 1
            while a < q and told[T[a - 1]][1]: a += 1                   # the draft in place a was right if place a - 1 says so
            self.number[T[0]] = told[T[a - 1]][0]
            e[1], e[5] = e[1] + a, a
            e[2] = int(e[1] + q <= e[4] << 10)
            self.accepted += a
        if self.both: self.both(told, self)

    def look(self, where):
        """tables of all nodes and the numbers in memory at the start of a step"""
        p, z = self.p, self.t.die
        rows = {h: [n for n in p.TILES if (n[1] > max(y for _, y in p.TILES) // 2) == bool(h)] if z.H > 1 else p.TILES for h in range(z.H)}
        for (h, rho), (b, ln, live, f, cap, acc) in self.table.items():
            want = [b, ln | live << 31, f, cap | acc << 16]
            for n in rows[h] + p.VECS:
                got = [self.nodes.regs.get((n, 0x400 + 0x400 * h + 16 * rho + 4 * i)) for i in range(4)]
                self.checked += 1
                if got != want and len(self.wrong) < 5: self.wrong.append(f"{where}: request {h}.{rho} at node {n}: {[x if x is None else hex(x) for x in got]} instead of {[hex(x) for x in want]}")
        if self.number is not None:
            got = self.m.hbm.read(self.die, 0, self.t.region("numbers")["base"], 4 * z.tokens)
            for T, x in self.number.items():
                y = int.from_bytes(got[4 * T:4 * T + 4], "little")
                self.checked += 1
                if y != x and len(self.wrong) < 5: self.wrong.append(f"{where}: number of token {T}: {y:x} instead of {x:x}")


def play(mods, t, image, steps, seed, name, lump, times=(20, 400), mem=None, ref=None):
    """Starts the program, gives it the table, compares every packet. mem, ref: memory and functions of soc_ref.py, whose opinion about lengths and numbers is asked too. -> text for the report"""
    p, virt = mods
    r = random.Random(seed)
    m = virt.Machine(0, strap=1, wd=1 << 26, seed=seed)
    # PLAY looks up link status before the first record. Use the same ready
    # link models as the controller test rig. Keep the firmware check active.
    from nodes import Links
    m.slots[1], m.slots[2] = Links(0), Links(1)
    fw = CTL / "sw/ctl/out"
    m.load(virt.hexwords(fw / "rom.hex"), (fw / "ctl.bin").read_bytes())
    z = getattr(t, "die", None)
    nodes = Nodes(p, m, r, t, lump, times, z.D if z else 1)
    BOX = 0x1001FC00
    word = lambda i: m.word(BOX + 4 * i)                                # 0 magic, 8 state, 9 done, 10 result, 13 good, 15 records, 16 waits, 20 tokens, 31 faults (sw/ctl/box.h)
    m.run(lambda: word(0) == 0x31584F42 and word(8) == 1 and b"ready" in m.said, 5000000)
    at, segment, tok, setup = 0x80100000, 0, None, list(getattr(t, "setup", []))
    if z:
        at, segment = t.image_at, t.segment
        for name_, data in (("image", image), ("requests", None), ("numbers", None)):
            reg = t.region(name_)
            if mem: b = mem.get(0, 0, reg["base"], reg["units"]).tobytes()
            else: b = data or bytes(64 * reg["units"])
            if name_ == "image":
                assert b[:len(image)] == image and len(image) <= 64 * reg["units"], "the image in memory is another one"
                b = image + bytes(-len(image) % 64)
            m.hbm.write(0, 0, reg["base"], b)
        if mem: table = {(h, rho): [e.base, e.len, e.live, e.fbase, e.cap, e.acc] for h in range(z.H) for rho, e in enumerate(mem.table[0, h]) if e is not None}
        else:
            table = {(h, rho): [q["base"], r.choice([0, 1, q["cap"] * 1024 - t.q * r.randrange(1, 6), r.randrange(q["cap"] * 1024 - 100 * t.q)]), 1, q["fbase"], q["cap"], 0] for h in range(z.H) for rho, q in enumerate(t.reqs)}
            b = bytearray(16 * z.requests * z.H)
            for (h, rho), (base, ln, live, f, cap, acc) in table.items():
                k = 16 * (z.requests * h + rho)
                b[k:k + 16] = b"".join(x.to_bytes(4, "little") for x in (base, ln | live << 31, f, cap | acc << 16))
            m.hbm.write(0, 0, t.region("requests")["base"], bytes(b) + bytes(-len(b) % 64))

        def both(told, k):
            """soc_ref.between_steps must say the same as the text"""
            ref.between_steps(t, mem, told)
            for (h, rho), e in k.table.items():
                x = mem.table[0, h][rho]
                if [x.base, x.len, x.live, x.fbase, x.cap, x.acc] != e: k.wrong.append(f"soc_ref.py: request {h}.{rho} {x} instead of {e}")
            got = mem.get(0, 0, t.region("numbers")["base"], t.region("numbers")["units"]).view("<u4")
            for T, x in k.number.items():
                if got[T] != x: k.wrong.append(f"soc_ref.py: number of token {T} {got[T]} instead of {x}")

        tok = Tokens(p, m, nodes, r, t, 0, table, both if mem else None)
    else: m.hbm.write(0, 0, 0x100000 // 64, image + bytes(-len(image) % 64))
    n, seen, first = len(t.entries), [0], sum(k.kind == "REC" for k in setup)

    def starts(k):                                                      # before the first record of a step leaves, everything must be in its place
        if k.kind != p.KIND["REC"] or not tok: return
        i = seen[0] - first
        seen[0] += 1
        if i >= 0 and i % n == 0:
            if i: tok.follow()
            tok.look(f"step {i // n}")

    m.on_send.insert(0, starts)
    for i, a in enumerate((at, segment, steps, 0)): m.mem.write(BOX + 16 + 4 * i, a.to_bytes(4, "little"))
    m.mem.write(BOX + 12, (1).to_bytes(4, "little"))                    # PLAY
    m.reg[0x02040000] = 1
    done = word(9)
    try: m.run(lambda: word(9) == done + 1, 400000000)
    except AssertionError as e: raise AssertionError(f"{name}: {e}; {word(15)} records sent, faults {word(31)}") from None
    end = m.now + 2000
    m.run(lambda: m.now >= end, 20000)
    assert word(10) == 0 and word(31) == 0, f"{name}: the program ends with {word(10)}, {word(31)} faults, first {[hex(m.word(BOX + 0x80 + 4 * k)) for k in range(4)]}"
    if tok:
        tok.follow()
        tok.look("after the last step")
        assert not tok.wrong, f"{name}: {tok.wrong}"
        assert word(20) == tok.accepted, f"{name}: {word(20)} tokens confirmed, expected {tok.accepted}"
    sent = [k for _, k in m.sent]
    for i, q in enumerate(setup):
        k = sent[i]
        assert (k.kind, k.xm, k.ym, k.far, k.addr, k.extra, k.data) == (p.KIND[q.kind], q.xm, q.ym, q.far, q.addr, q.extra, q.data), f"{name}: packet {i} of the setup is {k}"
    recs = [k for k in sent if k.kind == p.KIND["REC"]][first:]
    R = p.R
    for s in range(steps):
        for i, e in enumerate(t.entries):
            k = recs[s * len(t.entries) + i] if s * len(t.entries) + i < len(recs) else None
            want = (e["xm"], e["ym"], e["queue"], 0, record(R, e, s))
            got = k and (k.xm, k.ym, k.addr, k.far, k.data)
            if got != want:
                raise AssertionError(f"{name}, step {s}, record {i} ({e['kind']}): " + ("missing" if k is None else f"masks {got[0]:x} {got[1]:x} queue {got[2]} instead of {want[0]:x} {want[1]:x} {want[2]}; words that differ: "
                                     + ", ".join(f"w{j} {got[4] >> 32 * j & 0xFFFFFFFF:08x} for {want[4] >> 32 * j & 0xFFFFFFFF:08x}" for j in range(16) if (got[4] ^ want[4]) >> 32 * j & 0xFFFFFFFF)))
    assert len(recs) == steps * len(t.entries), f"{name}: {len(recs)} records, expected {steps * len(t.entries)}"
    assert not nodes.wrong and m.err == 0, (nodes.wrong[:3], m.err)
    left = {tuple(g["all"][0]): {k: len(q) for k, q in g["q"].items() if q} for g in nodes.of.values() if g["busy"] or any(g["q"].values())}
    assert not left, f"{name}: records that never ran: {left}"
    assert word(13) == steps and word(15) == len(recs)
    return (f"{name} seed {seed}: {len(recs)} records in {steps} steps, all right, in their order; {word(16)} times the program waited for a place, {len(setup)} packets of the setup right, {nodes.ran} records run by {len(nodes.of)} nodes"
            + (f"; {tok.accepted} tokens accepted, {tok.checked} entries of request tables and numbers of tokens right" if tok else ""))


def main(names):
    seeds, steps, waves = range(1, 1 + int(os.environ.get("SEEDS", 3))), int(os.environ.get("STEPS", 3)), [int(w) for w in os.environ.get("WAVES", "1,2").split(",")]
    small = names[0].startswith("demo")
    mods = controller(small)
    sys.path.insert(0, os.environ.get("TOOLS", str(ROOT / "tools/soc")))
    import mktable
    import soc_ref
    for name in names:
        for w in waves:
            for reuse in ((False, True) if small else (True,)):
                t0 = time.time()
                t = mktable.make(name, "demo" if small else "chip", waves=w, reuse=reuse)
                img = t.image()
                for seed in seeds:
                    mem = soc_ref.load(t, soc_ref.random_data(name, seed)) if small else None
                    print(play(mods, t, img, steps, seed, f"{name}, {w} wave{'s' * (w > 1)}{', places used again' if reuse else ''}", not small, mem=mem, ref=soc_ref), f"{time.time() - t0:.1f} s", flush=True)


def trial():
    """The bench on a table made by hand for the small die, good and with a circle: it has to see both."""
    mods = controller(True)
    ENT = {n: (b, w) for n, b, w, _ in mods[0].R.ENTRY}
    tiles, vecs = (6, 6), (6, 8)

    class T:
        def __init__(t, es): t.entries = es
        def image(t):
            out = [0x314C4254, len(t.entries), 2 << 16 | 2] + [0] * 29
            b = b"".join(x.to_bytes(4, "little") for x in out)
            for i, e in enumerate(t.entries):
                x = record(mods[0].R, e, 0) | (e["queue"] | (i == len(t.entries) - 1) << 8) << 512 | (e["xm"] | e["ym"] << 10) << 544
                for j, (f, mul) in enumerate(e["patches"]):
                    pos = {n: b for n, b, *_ in mods[0].R.REC[e["kind"]]}[f]
                    x |= (pos // 32 | pos % 32 << 4 | mul << 16) << 32 * (18 + j)
                b += x.to_bytes(128, "little")
            return b

    def rec(kind, m, c, v, g, ac, am, **f): return dict(kind=kind, f=dict(wait_cnt=c, wait_val=v, add_cnt=ac, add_val=1, add_xm=am[0], add_ym=am[1], **f), queue=0, xm=m[0], ym=m[1], patches=[("wait_val", g)])
    es = [rec("vec_run", vecs, 1, 0, 8, 1, tiles, unit=0, args=1 << 255)] + [rec("tile_mat", tiles, 1, 2, 2, 1, vecs, bank=i & 1, tag=i, base=i << 6) for i in range(2)] + [rec("vec_run", vecs, 1, 8, 8, 2, (7, 14), unit=1)]
    assert ENT["last"] == (8 + 512, 1) or ENT["last"][0] == 8, ENT["last"]
    for seed in range(1, 6): print(play(mods, T(es), T(es).image(), 3, seed, "table by hand", False))
    bad = [dict(e, f=dict(e["f"])) for e in es]
    img = bytearray(T(bad).image())
    img[128 + 2 * 128 + 24] ^= 1                                        # one bit of a record in memory
    try: play(mods, T(es), bytes(img), 3, 1, "one bit wrong", False)
    except AssertionError as e: print("seen:", str(e)[:150])
    else: raise SystemExit("a wrong bit was not seen")
    many = [es[0]] + [rec("tile_mat", tiles, 1, 2 + 0, 2, 1, vecs, tag=i) for i in range(2)]
    circle = [rec("tile_mat", tiles, 3, 1, 1, 3, vecs, tag=i) for i in range(5)] + [rec("vec_run", vecs, 1, 0, 0, 3, tiles)] + many + [es[3]]       # five records wait at a tile for one that is not sent yet
    try: play(mods, T(circle), T(circle).image(), 1, 1, "circle", False)
    except AssertionError as e: print("seen:", str(e)[:200])
    else: raise SystemExit("a circle was not seen")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["trial"]: trial()
    elif a and len({n.startswith("demo") for n in a}) == 1: main(a)
    else:
        a = a or ["demo_a", "demo_b", "minimax-m4", "deepseek-v4.1-flash"]
        for part in ([n for n in a if n.startswith("demo")], [n for n in a if not n.startswith("demo")]):
            if part: subprocess.run([sys.executable, __file__] + part, check=True)
