"""What stands around a controller whose firmware runs: nodes that run the records of a table, vector tiles that report chosen tokens, the DMA of the flash channels with the flash behind it, the counters of the flash links.
Written from docs/design/soc.md (sections 5.5, 7, 8, 13), docs/design/ctl.md and the rules that the owner of the DMA has written down (docs/design/dma.md). The same models serve the virtual controller (virt.py) and the simulation (test_firmware.py):
both give a port P with
  P.now                    cycles of the controller            P.later(t, f)        f() in t cycles
  P.place(x, y, q)         a node gives a place back           P.add(counter, n)    ADD for the controller
  P.event(words)           an event for the controller         P.hbm                memory (packets.Hbm)"""
import random
from collections import Counter, deque
from functools import lru_cache

from packets import ADDR, KIND, NODES, QUEUES, R, TILES, get
from tables import END, QUIET, REC

s16 = lambda v: (v & 0xFFFF ^ 0x8000) - 0x8000
KINDS = {0: ("tile_mat", "tile_att", "tile_scan", "tile_state"), 1: ("vec_run", "vec_norm", "vec_move"), 2: ("eng_layer", "eng_copy", "eng_const")}


@lru_cache(1024)
def reached(xm, ym): return tuple((x, y) for y in range(17) if ym >> y & 1 for x in range(10) if xm >> x & 1)


class Node:
    def __init__(self, x, y):
        self.x, self.y, self.cnt = x, y, [0] * 64
        self.cls = 2 if x == 0 else 1 if y == 6 else 0
        self.q = {k: deque() for k in QUEUES[x, y]}
        self.busy, self.last, self.regs = set(), 0, {}


class Nodes:
    """All nodes of a die that take records. run: they do what the records say (counters, times, ADDs); else they only take them, after any time.
    lump: one attention tile stands for all 64, its ADD counts 64 times: for the long tests, where every record goes to all of them anyway."""

    def __init__(self, P, r, die=0, run=True, flight=(10, 80), pace=1.0, times=None, lump=False):
        self.P, self.r, self.die, self.run, self.flight, self.pace = P, r, die, run, flight, pace
        self.lump = lump and run
        self.node = {n: Node(*n) for n in QUEUES if not self.lump or n not in TILES or n == TILES[0]}
        self.times = {"tile": (300, 2500), "vec": (100, 1500), "eng_layer": (1500, 6000), "eng_copy": (500, 3000), "eng_const": (20, 200), "end": (100, 600), **(times or {})}
        self.taken, self.reading, self.read_log, self.steps, self.first_read = 0, 0, [], 0, None
        self.on_start, self.on_first, self.on_end = [], [], []             # called with (node, record) when a record starts; with the node at the first record of a step; when the last record of a step has ended at a node
        self.hold = set()                                                  # nodes that start nothing
        self.wrong, self.waited, self.came_late = [], 0, 0
        self.table = None
        self.dead = set()

    def rnd(self, t): return self.r.randrange(t[0], t[1] + 1)

    def idle(self):
        """Nothing that a record has asked for is still to be done."""
        return not any(n.busy or any(n.q.values()) for n in self.node.values())

    # -- packets of the controller
    def packet(self, p):
        if p.far: return
        if p.kind in (KIND["REC"], KIND["ADD"], KIND["REG"]):
            for n in p.targets():
                if n == (0, 6):
                    if p.kind == KIND["ADD"]: self.P.later(self.rnd(self.flight), lambda c=p.a("counter"), v=p.a("value"): self.P.add(c, v))
                    continue
                if n not in self.node: continue
                node = self.node[n]
                node.last = max(node.last, self.P.now + self.rnd(self.flight))     # packets of one sender to one node stay in their order
                self.P.later(node.last - self.P.now, lambda node=node: self.arrive(node, p))

    def arrive(self, node, p):
        if p.kind == KIND["ADD"]:
            node.cnt[p.a("counter")] = node.cnt[p.a("counter")] + p.a("value") & 0xFFFF
            return self.go(node)
        if p.kind == KIND["REG"]:
            if p.a("op") != 1: return
            off = p.a("offset") << 2
            node.regs[off] = p.data & 0xFFFFFFFF
            if off < 0x100: node.cnt[off >> 2] = p.data & 0xFFFF
            return self.go(node)
        k = p.addr & 7
        if k not in node.q or len(node.q[k]) >= QUEUES[node.x, node.y][k]: return self.wrong.append(f"record for ({node.x}, {node.y}) queue {k} without a place at {self.P.now}")
        node.q[k].append(p.data)
        self.taken += 1
        if not self.run:
            return self.P.later(self.rnd(self.times["vec"]), lambda: (node.q[k].popleft(), self.P.place(node.x, node.y, k)))
        if self.ready(node, p.data): self.came_late += 1
        self.go(node)

    # -- records
    def ready(self, node, v):
        if s16(node.cnt[v >> 32 & 63] - (v >> 38 & 0xFFFF)) < 0 and v >> 32 & 63: return False
        if node.cls == 1 and v >> 96 & 63 and s16(node.cnt[v >> 96 & 63] - (v >> 102 & 0xFFFF)) < 0: return False
        return True

    def go(self, node):
        if not self.run or self.hold and (node.x, node.y) in self.hold: return
        for k, q in node.q.items():
            if not q: continue
            while q and self.ready(node, q[0]):
                v = q[0]
                op = v & 3
                unit = (k, 0) if node.cls == 2 else (k, v >> 2 & 3) if node.cls == 1 else (k, v >> 2 & 1)
                if unit in node.busy: break
                q.popleft()
                node.busy.add(unit)
                if node.cls == 0 and self.lump:
                    if hasattr(self.P, "places") and not self.dead: self.P.later(self.rnd(self.flight), lambda k=k: self.P.places(range(1, 9), (1, 2, 3, 4, 8, 9, 10, 11), k))
                    else: self.P.later(self.rnd(self.flight), lambda k=k: [self.P.place(x, y, k) for x, y in TILES if (x, y) not in self.dead])
                elif (node.x, node.y) not in self.dead: self.P.later(self.rnd(self.flight), lambda k=k: self.P.place(node.x, node.y, k))
                self.start(node, k, op, unit, v)

    def start(self, node, k, op, unit, v):
        kind = KINDS[node.cls][op]
        first = node.cls == 1 and v >> 32 & 63 == END and unit[1] == 0
        if first:
            for f in self.on_first: f(node, v)
        last = v >> 64 & 63 == END
        t = self.rnd(self.times["end" if last else kind if node.cls == 2 else "vec" if node.cls else "tile"])
        if kind == "eng_layer":
            self.reading += 1
            for f in self.on_start: f(node, v)
        self.P.later(max(1, int(t * self.pace)), lambda: self.end(node, kind, unit, v, last))

    def end(self, node, kind, unit, v, last):
        node.busy.discard(unit)
        if kind == "eng_layer":
            self.reading -= 1
            self.read_log.append(self.P.now)
        if last:
            for f in self.on_end: f(node, v)
        c, n, xm, ym = v >> 64 & 63, v >> 70 & 255, v >> 480 & 0x3FF, v >> 490 & 0x1FFFF
        if self.lump and node.cls == 0: n *= 64
        self.P.later(self.rnd(self.flight), lambda: self.add(c, n, xm, ym))
        self.go(node)

    def add(self, c, n, xm, ym):
        for k in reached(xm, ym):
            node = self.node.get(k)
            if k == (0, 6): self.P.add(c, n)
            elif node:
                node.cnt[c] = node.cnt[c] + n & 0xFFFF
                self.go(node)
            elif k not in QUEUES: self.wrong.append(f"ADD to {k}")

    def idle(self): return not any(n.busy or any(n.q.values()) for n in self.node.values())


class Senders:
    """Events for the controller: every node has 4 places, gets one back when the program has taken an event."""

    def __init__(self, P, die=0):
        self.P, self.die, self.free, self.wait = P, die, Counter({n: 4 for n in QUEUES if n != (0, 6)}), []
        self.sent = 0

    def send(self, x, y, typ, words, tag=0, delay=0):
        self.wait.append((self.P.now + delay, x, y, [typ | x << 4 | y << 8 | self.die << 13 | tag << 24] + list(words)))
        self.P.later(max(1, delay), self.pump)

    def back(self, x, y):
        self.free[x, y] += 1
        assert self.free[x, y] <= 4, f"node ({x}, {y}) gets back more places than it had"
        self.pump()

    def pump(self):
        for w in list(self.wait):
            t, x, y, words = w
            if t <= self.P.now and self.free[x, y] and not any(v[1:3] == (x, y) and v is not w and v[0] <= t and self.wait.index(v) < self.wait.index(w) for v in self.wait):
                self.free[x, y] -= 1
                self.wait.remove(w)
                self.sent += 1
                self.P.event(words)


class Requests:
    """Requests of a die and what a step does to them (soc.md section 7): q tokens each, place u = rho q + tau of its half, T = {u[8:5], die, u[4:2], half, u[1:0]}. The vector tile in column T[5:3] + 1 reports token T.
    expect[h, rho] = [base, len, live, fbase, cap, acc] is what the request tables of the nodes have to hold in the running step."""

    def __init__(self, P, nodes, senders, r, die=0, n=8, q=4, right=0.6, numbers=0):
        self.P, self.nodes, self.senders, self.r, self.die, self.n, self.q, self.right, self.numbers = P, nodes, senders, r, die, n, q, right, numbers
        self.table = {}
        for h in range(2):
            for rho in range(64):
                live = rho < n and r.random() < 0.9
                cap = r.randrange(1, 2047) if live else 0
                ln = r.choice([0, 1, cap * 1024 - q * r.randrange(1, 12), r.randrange(cap * 1024)]) if live else 0
                self.table[h, rho] = [r.getrandbits(25), max(ln, 0), int(live), r.getrandbits(25), cap, 0]
        self.words = 2 * n * q
        self.tokens = {}
        self.accepted, self.checked, self.wrong, self.bad = 0, 0, [], False
        self.number = None                                                  # numbers that have to stand in memory, None before the first step
        self.gave = 0
        nodes.on_first.append(self.first)
        nodes.on_end.append(self.last)

    def head(self): return self.q << 16 | self.words

    def T(self, h, u): return (u >> 5) << 7 | self.die << 6 | (u >> 2 & 7) << 3 | h << 2 | u & 3

    def start_image(self):
        out = b""
        for h in range(2):
            for rho in range(64):
                b, ln, live, f, cap, acc = self.table[h, rho]
                out += b"".join(x.to_bytes(4, "little") for x in (b, ln | live << 31, f, cap | acc << 16))
        return out

    def first(self, node, v):
        """The first record of a step runs at a vector tile: its two tables and the numbers of the tokens have to be there."""
        for h in range(2):
            for rho in range(64):
                b, ln, live, f, cap, acc = self.table[h, rho]
                got = [node.regs.get(0x400 + 0x400 * h + 16 * rho + 4 * i) for i in range(4)]
                if live or got[1] is None or got[1] >> 31:
                    if got != [b, ln | live << 31, f, cap | acc << 16]: self.wrong.append(f"request {h}.{rho} at column {node.x}: {got} instead of {[b, ln | live << 31, f, cap | acc << 16]}")
        self.checked += 1
        if self.number is not None and self.numbers is not None:
            for T, x in self.number.items():
                got = self.P.window_word(self.numbers + 4 * T)
                if got != x: self.wrong.append(f"number of token {T:x}: {got:x} instead of {x:x}")

    def last(self, node, v):
        """The last record of a step ends at a vector tile: it reports its tokens."""
        mine = []
        for h in range(2):
            for u in range(self.n * self.q):
                T = self.T(h, u)
                if (T >> 3 & 7) == node.x - 1: mine.append((T, self.r.getrandbits(20), self.r.random() < self.right))
        self.r.shuffle(mine)
        while mine:
            part, mine = mine[:13], mine[13:]
            words = [T << 20 | x | ok << 31 for T, x, ok in part]
            while len(words) < 13:
                if self.r.random() < 0.5: words.append(0xFFFFFFFF)
                else: words.insert(self.r.randrange(len(words) + 1), 0xFFFFFFFF)
            for T, x, ok in part: self.tokens[T] = (x, ok)
            self.senders.send(node.x, 6, 2, [0, self.r.getrandbits(10) | (self.gave // 8 & 0xFFFF) << 10] + words, delay=self.r.randrange(1, 200))       # layer, number of the step
        self.gave += 1
        if self.gave % 8 == 0: self.step_over()

    def step_over(self):
        """All tokens of the step are known: this is what has to come out."""
        tok, self.tokens = self.tokens, {}
        if self.bad: return                                                 # the step is played again with the same tables
        self.number = {T: x for T, (x, _) in tok.items()}
        for (h, rho), e in self.table.items():
            if not e[2]: continue
            a = 1
            while a < self.q and tok[self.T(h, rho * self.q + a - 1)][1]: a += 1
            self.number[self.T(h, rho * self.q)] = tok[self.T(h, rho * self.q + a - 1)][0]
            e[1] += a
            e[2] = int(e[1] + self.q <= e[4] * 1024)
            e[5] = a
            self.accepted += a


# --------------------------------------------------------------------------------------------------------------------------- flash and its DMA
class Flash:
    """One channel: 128 planes of 64 blocks of 1,024 pages. A page holds a number that says where it belongs. Rewriting with KEEP: page 0 takes a spare block, pages come in their order, the old block answers until the new one is full."""

    def __init__(self, c, r):
        self.c, self.r, self.pages = c, r, 1024                             # pages of a block; fewer with the short program (test_care.py)
        self.next, self.redone, self.bad = {}, Counter(), Counter()         # (plane, block) -> next page of the new block; complete rewrites; spare blocks that failed
        self.p_fail, self.lost, self.no_spare = 0.0, set(), set()
        self.untold = {}                                                    # (plane, block, page) -> so many reads that miss it without saying so (docs/design/dma.md 3: more lost pages in a row than a channel can tell)
        self.fail_at = {}                                                   # (plane, block, page) -> how often its program still fails
        self.damage = []

    def content(self, plane, block, page): return (1, self.c, plane, block, page)

    def program(self, plane, block, page, data):
        k = plane, block
        if page == 0:
            if k in self.no_spare: return 8
            self.next[k] = 0
        if self.next.get(k) != page:
            self.next.pop(k, None)
            return 6
        n = self.fail_at.get((plane, block, page), 0)
        if n or self.r.random() < self.p_fail:
            if n: self.fail_at[plane, block, page] = n - 1
            self.next.pop(k)
            self.bad[k] += 1
            return 7
        if data != self.content(plane, block, page): self.damage.append((plane, block, page, data))
        self.next[k] = page + 1
        if page == self.pages - 1:
            self.next.pop(k)
            self.redone[k] += 1
        return 0


class Dma:
    """dma_regs as the program sees it (slot 0 of the register bus) and the DMA of every channel behind it. Times in cycles of the strips = half cycles of the controller."""
    line = 6

    def __init__(self, P, r, nc=32, die=0, t_page=20, busy=lambda: False):
        self.P, self.r, self.nc, self.die, self.busy = P, r, nc, die, busy
        self.flash = [Flash(c, r) for c in range(nc)]
        self.reg = {0x08: 0, 0x10: 0, 0x14: 0, 0x18: 0, 0x1C: 0, 0x50: 1266, 0x54: 46875, 0x58: 0, 0x5C: 64, 0x60: 0, 0x64: 0, 0x68: 16}
        self.erases = [0] * nc                                              # pages 0 under way
        self.shut, self.refused, self.lost = 0, 0, 0
        self.answers, self.err_q, self.err_place = deque(), deque(), {}
        self.owed = [0] * nc                                                # commands without an answer, as the registers count them
        self.wait, self.work = [[] for _ in range(nc)], [{} for _ in range(nc)]
        self.close = [0, 0]                                                 # end of the window, in cycles of the strips
        self.mem = [{} for _ in range(nc)]                                  # first word of a page in HBM -> what stands there
        self.t_page = t_page                                                # cycles of the strips for a page that is read, at share 255
        self.programs, self.late, self.wrong, self.commands, self.wins, self.runs = 0, 0, [], 0, [], 0
        self.active = 0                                                     # programs under way
        self.bad_items = []                                                 # items of a list that a DMA refuses: (time, channel, write, number, of how many, word of the list, item)
        self.ahead, self.most = [0] * nc, 0                                 # reads that have ended less writes that have ended, without errors: chunks that wait in a buffer; the most at a time
        self.spans = []                                                     # (start, end, erase) of programs, for the checks
        self.keep_spans = False
        self.missed = lambda c, lane, page: None                            # the link counts every page that does not come, also those that the DMA has asked for (npu_link_events)
        self.dead, self.cut_code = set(), 14                                # channels without a link; what their pages are told with (4: the DMA before it knew of lost links)
        self.reads_end = True                                               # a copy from the flash that is under way ends, too; not with lanes that wait for ever for a page that they have lost (docs/design/dma.md)

    def cut(self, c):
        """The link of a channel goes away: every command ends with an error for each page on its way, or for one if there is none. Of the programs on their way some have been done."""
        self.dead.add(c)
        for k, m in list(self.work[c].items()):
            if m.get("cut"): continue
            m["cut"] = True
            if not m["write"] and not self.reads_end: continue
            fly = list(m.get("fly", {}).items()) if m["write"] else [q[:2] for q in list(m.get("todo", []))[:self.r.randrange(1, 65)] if q[0] != "bad"]
            for p, word in fly:
                if m["write"] and self.r.random() < 0.5: self.flash[c].program(p & 127, p >> 17 & 63, p >> 7 & 1023, self.mem[c].get(word, "nothing"))
                self.error(c, p >> 2, p & 3, self.cut_code)
            if not fly: self.error(c, m["page"], m["lane"], self.cut_code)
            self.P.later(self.r.randrange(10, 3000), lambda k=k: self.finish(c, k, 1))
        self.pump(c)

    # -- registers
    @property
    def t(self): return 2 * self.P.now
    def left(self, w): return max(0, self.close[w] - self.t)
    def next_time(self, end): return min([end] + [(c + 1) // 2 for c in self.close if c > self.t])
    def close_in(self, w): return min(65535, self.left(w) // 64)
    def irq(self):
        s = self.state()
        return bool(s & self.reg[8])
    def state(self):
        for w in range(2):
            if self.close[w] and self.left(w) == 0: self.shut |= 1 << w; self.close[w] = 0
        return int(bool(self.answers)) | int(bool(self.err_q)) << 1 | int(self.lost != 0) << 2 | self.shut << 3
    def can(self): return sum(1 << c for c in range(self.nc) if self.owed[c] < 4)

    def read(self, a):
        if a == 0: return 0x444D4101
        if a == 4: return 4 << 8 | self.nc
        if a == 0x0C: return self.state()
        if a == 0x20: return self.can()
        if a == 0x24: return self.refused
        if a == 0x28: return sum(1 << c for c in range(self.nc) if self.owed[c])
        if a == 0x2C: return self.answers.popleft() if self.answers else 0
        if a == 0x30: return self.err_q[0][0] if self.err_q else 0
        if a == 0x34:
            v = self.err_q.popleft()[1] if self.err_q else 0
            self.move()
            return v
        if a == 0x38: return self.lost
        if a in (0x40, 0x44): return self.left((a - 0x40) // 4)
        return self.reg.get(a, 0)

    def write(self, a, v):
        if a == 0x0C: self.shut &= ~(v >> 3 & 3)
        elif a == 0x20: self.go(v)
        elif a == 0x24: self.refused &= ~v
        elif a == 0x38: self.lost &= ~v
        elif a in (0x40, 0x44): self.window((a - 0x40) // 4, v)
        elif a in self.reg:
            self.reg[a] = v & {0x08: 31, 0x10: 255, 0x14: 0x7FFFFFF, 0x18: 0x1FFFFFF, 0x1C: 0xFFFFFF, 0x5C: 255, 0x60: 0x1FFFFFF, 0x64: 0x1FFFFFF}.get(a, 0xFFFF)
            if a == 0x10:
                for c in range(self.nc): self.pump(c)

    def window(self, w, n):
        if n and self.busy(): self.wrong.append(f"window opened at {self.P.now} while the experts read the flash")
        was = self.left(w)
        if was and not n: self.shut |= 1 << w
        self.close[w] = self.t + n if n else 0
        self.wins.append((self.P.now, w, n))
        for c in range(16 * w, min(self.nc, 16 * w + 16)): self.pump(c)

    def go(self, m):
        page, word, tag = self.reg[0x14], self.reg[0x18], self.reg[0x1C]
        for c in range(self.nc):
            if not m >> c & 1: continue
            if self.owed[c] >= 4: self.refused |= 1 << c; continue
            self.owed[c] += 1
            self.commands += 1
            self.wait[c].append(dict(page=page & 0x3FFFFF, lane=page >> 22 & 3, write=page >> 24 & 1, list=page >> 25 & 1, win=page >> 26 & 1, word=word, count=tag & 0xFFFF, tag=tag >> 16 & 255))
            self.pump(c)

    def error(self, c, page, lane, code):
        """One place per channel in front of the queue of 16."""
        if c in self.err_place: self.lost |= 1 << c
        else: self.err_place[c] = (1 << 31 | lane << 22 | page, c << 16 | code)
        self.move()

    def move(self):
        while self.err_place and len(self.err_q) < 16:
            c = min(self.err_place)
            self.err_q.append(self.err_place.pop(c))

    def answer(self, c, tag, err):
        if c in self.err_place: return self.P.later(4, lambda: self.answer(c, tag, err))        # waits until its error has gone into the queue
        self.owed[c] -= 1
        self.answers.append(1 << 31 | c << 16 | tag << 8 | err)

    # -- the DMA of a channel
    def ok(self, w): return self.reg[0x60] <= w < self.reg[0x64]

    def pages(self, c, m):
        """Pages of a command in their order: (linear number, word) or an error for an item that is refused."""
        if not m["list"]:
            first = m["page"] << 2 | m["lane"]
            if not (self.ok(m["word"]) and self.ok(m["word"] + 16 * m["count"] - 1)): return None
            return [(first + k, m["word"] + 16 * k) for k in range(m["count"])]
        out = []
        s, port = c >> 4, 15 - (c & 15)
        for i in range(m["count"]):
            w = m["word"] + i // 32
            if not self.ok(w): return None if i == 0 else out + [("bad", 0, 0)]
            item = int.from_bytes(self.P.hbm.word(self.die, s, port, w)[8 * (i % 32):8 * (i % 32) + 8], "little")
            if item == (1 << 64) - 1: break
            page, lane, n, groups, word = item & 0x3FFFFF, item >> 22 & 3, item >> 24 & 127, item >> 31 & 1, item >> 32 & 0x1FFFFFF
            first = page << 2 | lane
            if groups or not (self.ok(word) and self.ok(word + 16 * n + 15)):
                out.append(("bad", page, lane))
                self.bad_items.append((self.P.now, c, m["write"], i, m["count"], w, f"{item:016x}"))
                continue
            out += [(first + k, word + 16 * k) for k in range(n + 1)]
        return out

    def pump(self, c):
        w = self.work[c]
        if c in self.dead:                                                  # nothing starts without a link
            for m in self.wait[c]:
                self.error(c, m["page"], m["lane"], self.cut_code)
                self.answer(c, m["tag"], 1)
            self.wait[c].clear()
            return
        for m in list(self.wait[c]):
            k = m["write"], m["win"]
            if k in w: continue
            if not m["win"] and not self.reg[0x10]: continue
            if m["win"] and not self.left(c >> 4): continue
            self.wait[c].remove(m)
            w[k] = m
            ps = self.pages(c, m)
            if ps is None:
                self.P.later(20, lambda m=m, k=k: self.finish(c, k, 2))
                continue
            m.update(todo=deque(ps), open=0, err=0, planes=set())
            if not m["write"]:
                share = 255 if m["win"] else self.reg[0x10]
                self.P.later(max(10, len(ps) * self.t_page * 256 // (share + 1) // 2), lambda m=m, k=k, ps=ps: self.have_read(c, k, m, ps))
            elif not ps: self.P.later(20, lambda k=k: self.finish(c, k, 0))
        for k, m in list(w.items()):
            if k[0] and "todo" in m: self.programs_go(c, k, m)

    def have_read(self, c, k, m, ps):
        f = self.flash[c]
        if m.get("cut"): return
        for p, word, *lane in ps:
            if p == "bad": self.error(c, word, lane[0], 15); m["err"] = 1; continue
            plane, page, block = p & 127, p >> 7 & 1023, p >> 17 & 63
            if (plane, block, page) in f.lost or f.untold.get((plane, block, page), 0): self.missed(c, plane & 3, block << 15 | page << 5 | plane >> 2)
            if (plane, block, page) in f.lost:
                self.mem[c][word] = ("rubbish",)
                self.error(c, p >> 2, p & 3, 4)
                m["err"] = 1
            elif f.untold.get((plane, block, page), 0):
                f.untold[plane, block, page] -= 1
                self.mem[c][word] = ("rubbish",)
                m["err"] = 1
            else: self.mem[c][word] = f.content(plane, block, page)
        self.finish(c, k, m["err"])

    def programs_go(self, c, k, m):
        s, f = c >> 4, self.flash[c]
        tp, te = self.reg[0x50], self.reg[0x54]
        while m["todo"] and m["open"] < self.reg[0x5C] and not m.get("cut"):
            p, word = m["todo"][0][:2]
            if p == "bad":
                self.error(c, word, m["todo"].popleft()[2], 15)
                m["err"] = 1
                continue
            plane, page, block = p & 127, p >> 7 & 1023, p >> 17 & 63
            need = tp + (te if page == 0 else 0)
            if plane in m["planes"]: break
            if m["win"] and not self.close_in(s) > need: break
            if not m["win"] and not self.reg[0x10]: break
            if page == 0 and self.reg[0x68] and self.erases[c] >= self.reg[0x68]: break
            self.erases[c] += page == 0
            m["todo"].popleft()
            m["open"] += 1
            m["planes"].add(plane)
            m.setdefault("fly", {})[p] = word
            t = self.r.randrange(tp * 32, tp * 62 + 2) + (self.r.randrange(te * 32, te * 60 + 2) if page == 0 else 0)
            if f.next.get((plane, block)) != page and page: t = 300            # refused at once: out of order
            self.active += 1
            t0 = self.t
            end = self.close[s]
            self.P.later(max(1, t // 2), lambda p=p, word=word: self.programmed(c, k, m, p, word, t0, end))

    def programmed(self, c, k, m, p, word, t0, end):
        plane, page, block = p & 127, p >> 7 & 1023, p >> 17 & 63
        self.active -= 1
        self.erases[c] -= page == 0
        if m.get("cut"): return
        m["fly"].pop(p, None)
        self.programs += 1
        if m["win"] and self.t > end + 2: self.wrong.append(f"program of channel {c} ends {self.t - end} cycles after its window")
        if self.busy(): self.late += 1                                      # the experts read already
        code = self.flash[c].program(plane, block, page, self.mem[c].get(word, "nothing"))
        m["open"] -= 1
        m["planes"].discard(plane)
        if code:
            self.error(c, p >> 2, p & 3, code)
            m["err"] = 1
        if m["todo"]: self.programs_go(c, k, m)
        elif not m["open"]: self.finish(c, k, m["err"])
        if page == 0:
            for k, m in list(self.work[c].items()):                         # another command may have waited for this erase
                if k[0] and m.get("todo"): self.programs_go(c, k, m)

    def finish(self, c, k, err):
        m = self.work[c].pop(k)
        self.runs += 1
        if not err: self.ahead[c] += -1 if k[0] else 1
        self.most = max(self.most, self.ahead[c])
        self.answer(c, m["tag"], err)
        self.pump(c)


class Links:
    """Counters of the 16 flash links of a stack (npu_link_events) and their registers (npu_link_csr) in slot 1 or 2 of the register bus. Behind npu_link_csr stand the registers of the base die, reached over the sideband:
    mmio[channel, kind, address], kind 1 registers of the channel, 0 the always-on part; access: what was written, in its order."""

    def __init__(self, stack, state=1 << 16, P=None, wait=(500, 3000)):
        self.line, self.stack, self.P, self.wait = 2 + stack, stack, P, wait
        self.mmio, self.access, self.status, self.under_way, self.sideband = {}, [], {}, set(), True
        self.wrong = []
        self.lost, self.wish = Counter(), Counter()
        self.last_lost, self.last_wish, self.reg, self.state = {}, {}, {}, state
        self.alone = {}                                                       # channel -> its own state, if it differs from the others
        # A link that is lost in use. What brings it back is the order that was tested with both dies joined (docs/notes/notes_hbf_die.md): the own end into its reset, BUCR over the sideband, wait until the end over
        # there has gone through its reset and waits for a partner, let the own end go. In every other order the link falls again.
        self.base, self.held, self.refuse, self.broken = {}, set(), Counter(), set()    # end in the base die; own ends in reset; BUCR refused so often; links that never work again
        self.dma, self.reading, self.losses, self.back = None, lambda: False, 0, 0
        self.changed = lambda: None                                         # called when the interrupt line may have changed

    def lose(self, c):
        """Both ends stand in an error that only their reset ends."""
        self.alone[c], self.base[c] = 1 << 17, "lost"
        self.losses += 1
        self.changed()
        if self.dma: self.dma.cut(16 * self.stack + c)

    def cold(self):
        """The whole base die goes through its reset."""
        self.base, self.alone = {}, {}

    def reset_base(self, c, key):
        if key != 0x48424601: return self.wrong.append(f"channel {c}: BUCR = {key:08x}")
        self.base[c] = "resets"

        def out():
            if self.base.get(c) != "resets": return
            if c in self.held: self.base[c] = "waits"
            else: self.base[c], self.alone[c] = "lost", 1 << 17             # the own end has met the reset of the other one
            self.changed()
        self.P.later(self.P.r.randrange(300, 2000), out)

    def own_end(self, c, runs):
        if not runs and c not in self.held:
            self.held.add(c)
            if self.dma and (self.dma.wait[16 * self.stack + c] or self.dma.work[16 * self.stack + c]): self.wrong.append(f"channel {c}: the own end of the link is reset while a copy is under way")
            if self.reading(): self.wrong.append(f"channel {c}: the own end of the link is reset while a step reads the flash")
            if self.alone.get(c, self.state) == 1 << 16: self.base[c] = "lost"  # it worked: the other end has lost its partner
        elif runs and c in self.held:
            self.held.discard(c)
            if c not in self.base: return                                   # after a cold start `state` says how it goes
            good, self.alone[c] = self.base[c] == "waits" and c not in self.broken, 0

            def up():
                if c in self.held or c not in self.base: return
                self.alone[c], self.base[c] = (1 << 16, "works") if good else (1 << 17, "lost")
                self.back += good
                if good and self.dma: self.dma.dead.discard(16 * self.stack + c)
                self.changed()
            self.P.later(self.P.r.randrange(200, 3000), up)

    def page_lost(self, c, lane, page, status=4):
        self.lost[c, lane] += 1
        self.last_lost[c, lane] = status << 28 | page

    def wants(self, c, lane, page):
        self.wish[c, lane] += 1
        self.last_wish[c, lane] = page

    def read(self, a):
        c, o = a >> 16, a & 0xFFFF
        if 0x4000 <= o < 0x4040:
            k = o >> 4 & 3
            return {0: min(self.wish[c, k], 65535) << 16 | min(self.lost[c, k], 65535), 4: self.last_lost.get((c, k), 0), 8: self.last_wish.get((c, k), 0)}.get(o & 15, 0)
        if o == 0x8004: return (0 if c in self.held else self.alone.get(c, self.state)) | (c in self.under_way) << 5 | self.status.get(c, 0) << 8
        return self.reg.get(a, 0)

    def start(self, c, v):
        """An access to a register of the base die: takes some microseconds."""
        if c in self.under_way: return self.wrong.append(f"channel {c}: access {v:x} started while another is under way, it is lost")
        k = c if v >> 30 & 1 else 0, v >> 30 & 1, v & 0xFFFFF

        def end():
            self.under_way.discard(c)
            self.status[c] = 0 if self.sideband else 7
            if not self.sideband: return
            if v >> 31 and k[1:] == (1, 0x014) and self.refuse[c]:
                self.refuse[c] -= 1
                self.status[c] = 4
            elif v >> 31:
                self.mmio[k] = self.reg.get(c << 16 | 0x8008, 0)
                self.access.append((*k, self.mmio[k]))
                if k[1:] == (1, 0x014): self.reset_base(c, self.mmio[k])
            elif k[1:] == (0, 0x300): self.reg[c << 16 | 0x8008] = {"waits": 0x7000, "works": 0x7001, "lost": 0x700A}.get(self.base.get(c, "works")) or self.P.r.choice([0x7000, 0x700A, 0x3000])     # before its reset it may wait already
            elif k[1:] == (1, 0x010): self.reg[c << 16 | 0x8008] = 1
            else: self.reg[c << 16 | 0x8008] = self.mmio.get(k, 0)
        self.under_way.add(c)
        self.P.later(self.P.r.randrange(*self.wait), end)

    def write(self, a, v):
        c, o = a >> 16, a & 0xFFFF
        if o == 0x8010: self.start(c, v)
        elif o == 0x8000: self.own_end(c, v & 3 == 3)
        elif o == 0x8008 and c in self.under_way: self.wrong.append(f"channel {c}: data written while an access is under way")
        elif 0x4000 <= o < 0x4040 and o & 15 == 0: self.wish[c, o >> 4 & 3] = self.lost[c, o >> 4 & 3] = 0
        else: self.reg[a] = v

    def irq(self): return any(self.lost.values()) or any((0 if c in self.held else self.alone.get(c, self.state)) >> 17 & 3 for c in range(16))
