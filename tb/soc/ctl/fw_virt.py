"""Tests of the firmware on the virtual controller (virt.py): the whole program as it stands in the RAM, nodes, DMA, flash and links as models. Seconds instead of the hours of a simulation; the times are those of the models.

  python tb/soc/ctl/fw_virt.py [name ...]      env FW = folder with rom.hex and ctl.bin (sw/ctl/build.py --out), SEEDS = 1-3

Prints one line per test and seed; the exit code says whether all are good."""
import hashlib
import json
import os
import random
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rig
from nodes import Dma, Links, Nodes, Requests, Senders
from packets import CTL, ENGINES, KIND, REC_FIELDS, Pkt
from rig import AT, BOX, CARE, E, FAULT, LIST, LOST, TABLE, WINDOW, packets_of, put_table, same
from tables import ALL_ENG, ALL_TILES, ALL_VECS, END, QUIET, copies, expect, m4, v41, wild
from virt import Machine, Store, hexwords

RAM, SCRATCH, GO = 0x10000000, 0x03000008, 0x600DB007                        # of the ROM: a loader has written the program, start it

FW = Path(os.environ.get("FW", rig.__file__)).resolve()
if not FW.is_dir(): FW = Path(__file__).resolve().parents[3] / "sw/ctl/out"
MS = 500000                                                                # cycles of a millisecond


class Port:
    def __init__(self, m): self.m, self.r = m, m.r
    @property
    def now(self): return self.m.now
    @property
    def hbm(self): return self.m.hbm
    def later(self, t, f): self.m.later(t, f)
    def place(self, x, y, q):
        self.m.places[x, y, q] += 1
    def add(self, c, v): self.m.cnt[c] = self.m.cnt[c] + v & 0xFFFF
    def event(self, words): self.m.event(words)
    def window_word(self, a):
        return int.from_bytes(self.hbm.read(self.m.die, 0, (a & 0x7FFFFFFF) // 64, 64)[a & 63:(a & 63) + 4], "little")


class Rig:
    """Machine with the program in its RAM and all models around it."""

    def __init__(self, seed, die=0, run=True, wd=1 << 26, lump=True, strap=1, **k):
        self.r = random.Random(seed)
        self.m = m = Machine(die, strap=strap, wd=wd, seed=seed)
        self.die = die
        self.P = Port(m)
        m.auto_place = False
        self.nodes = Nodes(self.P, self.r, die, run, lump=lump, **k)
        self.senders = Senders(self.P, die)
        m.on_send.append(self.nodes.packet)
        m.on_back.append(self.senders.back)
        self.dma = m.slots[0] = Dma(self.P, self.r, die=die, busy=lambda: self.nodes.reading > 0)
        self.links = [Links(s, P=self.P) for s in range(2)]
        m.slots[1], m.slots[2] = self.links
        for l in self.links: l.dma, l.reading = self.dma, lambda: self.nodes.reading > 0
        m.on_pins.append(lambda s, v: None if v & 2 else self.links[s].cold())
        m.on_send.append(self.no_link)
        self.dma.missed = lambda c, lane, page: self.links[c >> 4].page_lost(c & 15, lane, page)
        self.image = (FW / "ctl.bin").read_bytes()
        m.load(hexwords(FW / "rom.hex"), self.image if strap == 1 else None)     # the ways of starting: 0 a loader brings the program, 1 it stands in the RAM, 2 in HBM, 3 in a store at the register bus
        if strap == 2: m.hbm.write(die, 0, 0, self.image + bytes(-len(self.image) % 64))
        if strap == 3: m.slots[15] = Store(self.image)
        self.strap = strap

    def no_link(self, p):
        """A record or a list that orders pages leaves only while all links work."""
        if p.kind != KIND["REC"]: return
        bad = [16 * s + c for s, l in enumerate(self.links) for c in range(16) if l.read(c << 16 | 0x8004) >> 16 & 7 != 1]
        if bad and not self.nodes.reading and self.first_record(): self.nodes.wrong.append(f"a step begins although the links of channels {bad} do not work")

    def first_record(self):
        """The record that leaves now is the first one of its step."""
        n = self.box("records")
        first, self.seen_records = n != self.seen_records, n
        return first
    seen_records = -1

    def box(self, n): return self.m.word(AT[n])

    def faults(self):
        n = self.box("n_faults")
        return [tuple(self.m.word(FAULT + 16 * (i & 15) + 4 * k) for k in range(4)) for i in range(max(0, n - 16), n)]

    def lost_pages(self):
        n = self.box("lost")
        return [self.m.word(LOST + 4 * (i & 15)) for i in range(max(0, n - 16), n)]

    def command(self, cmd, *args, auto=False):
        for i, a in enumerate(args): self.m.mem.write(AT[f"arg{i}"], a.to_bytes(4, "little"))
        self.m.mem.write(AT["autorun"], (rig.AUTO if auto else 0).to_bytes(4, "little"))
        self.m.mem.write(AT["cmd"], cmd.to_bytes(4, "little"))
        if not auto: self.m.reg[0x02040000] = 1                             # the host rings

    def start_with(self, cmd, *args):
        """The program finds a command in its box when it begins (`autorun`), whatever the way of starting."""
        self.command(cmd, *args, auto=True)
        if self.strap == 0:
            self.until(lambda: b"waiting" in self.m.said, 40 * MS, "the ROM waits for a loader")
            self.m.mem.write(RAM, self.image)
            self.m.reg[SCRATCH] = GO

    def until(self, f, limit, what=""):
        try: self.m.run(f, limit)
        except AssertionError as e: raise AssertionError(f"{what} {e}; box: state {self.box('state')} done {self.box('done')} step {self.box('step')} good {self.box('good')} records {self.box('records')} faults {self.faults()}") from None

    def ready(self): self.until(lambda: self.box("magic") == rig.MAGIC and self.box("state") == rig.IDLE and b"ready" in self.m.said, 5 * MS, "the program starts")

    def play(self, table, steps, care=0, at=TABLE, requests=None, limit=None, wait=True, care_at=CARE):
        a, w = put_table(self.m.hbm, self.die, table, at, care_at, requests)
        done = self.box("done")
        self.command(rig.PLAY, a, w, steps, care)
        if wait:
            self.until(lambda: self.box("done") == done + 1, limit or steps * 20 * MS, "play")
            r = self.box("result")
            if r == 0 and self.nodes.run: assert self.nodes.idle(), "the play is over, says the program, but nodes are still at work"
            return r

    def rest(self, t=20000):
        """Lets everything that is on its way arrive."""
        end = self.m.now + t
        self.until(lambda: self.m.now >= end, 10 * t)

    def records(self): return [p for _, p in self.m.sent if p.kind == KIND["REC"]]

    def good(self, faults=0):
        """What has to be true at the end of every test."""
        assert not self.nodes.wrong, self.nodes.wrong[:3]
        assert not self.dma.wrong, self.dma.wrong[:3]
        assert not any(f.damage for f in self.dma.flash), [f.damage[:2] for f in self.dma.flash if f.damage][:2]
        assert not self.dma.refused
        assert not self.dma.lost, f"LOST = {self.dma.lost:x} was not cleared: every later error of these channels counts for a whole chunk"
        assert not any(l.wrong for l in self.links), [l.wrong[:2] for l in self.links]
        assert self.m.err == 0 and not self.m.hang
        if faults is not None: assert self.box("n_faults") == faults, self.faults()


# ------------------------------------------------------------------------------------------------------------------------------------------ tests
def tables(seed):
    """Tables of two models and one with everything at random, one after another with the same program: exactly the expected packets, step after step."""
    out = []
    for name, t, steps in (("M4", m4(2, seed), 3), ("V4.1-Flash", v41(1, seed), 3), ("copies", copies(3, seed), 4)):
        for die in (0, 1):
            g = Rig(seed, die, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000)), lump=False)
            g.ready()
            assert g.play(t, steps) == 0, g.faults()
            same([p for _, p in g.m.sent], packets_of(t, range(steps)), name)
            assert all(p.kind == KIND["REC"] for _, p in g.m.sent)
            g.rest()
            assert g.nodes.idle()
            g.good()
            n = steps * len(t.entries)
            assert (g.box("good"), g.box("repeated"), g.box("records"), g.box("step")) == (steps, 0, n, steps)
            out.append(f"{name}.{die} {n} records, {g.box('waits')} waited for places, {g.nodes.came_late} came late")
    return "; ".join(out)


def random_table(seed):
    """Every bit of the records at random, patches anywhere, also negative steps; the nodes only take them."""
    for die in (0, 1):
        t = wild(80, seed)
        g = Rig(seed, die, run=False)
        n = [0]

        def count(p):
            if p.kind == KIND["REC"]:
                n[0] += 1
                if n[0] % len(t.entries) == 0:                              # all are out: the step ends some time later
                    for k in range(129): g.m.later(g.r.randrange(100, 3000), lambda k=k: g.P.add(END, 255 if k < 128 else 0x8001 - 128 * 255))
        g.m.on_send.append(count)
        g.ready()
        assert g.play(t, 7) == 0, g.faults()
        same([p for _, p in g.m.sent], packets_of(t, range(7)), "wild")
        g.good()
    return f"{7 * len(t.entries)} records"


def slow_nodes(seed):
    """Nodes that are much slower than the controller: every place is used, records wait for places, none is lost and nothing is sent without a place."""
    t = m4(2, seed)
    g = Rig(seed, times=dict(tile=(20000, 60000), vec=(5000, 40000), eng_layer=(50000, 90000)))
    g.ready()
    assert g.play(t, 3) == 0
    same([p for _, p in g.m.sent], packets_of(t, range(3)), "slow")
    assert g.box("waits") > 10
    g.good()
    return f"{g.box('waits')} waits, step {g.box('step_cycles')} cycles"


def twice(seed):
    """The same table is played a second time, then another one: the numbers of the steps begin again at 0, so the counters of all nodes must be where the table expects them. The first packets of the table (setup) bring them there."""
    t, u = m4(2, seed), v41(1, seed)
    zero = rig.zero_all()
    for x in (t, u): x.setup = zero
    g = Rig(seed, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000)))
    g.ready()
    for k, x in enumerate((t, t, u, t)):
        n = len(g.m.sent)
        assert g.play(x, 3) == 0, (k, g.faults())
        same([p for _, p in g.m.sent[n:]], packets_of(x, range(3)), f"play {k}")
        assert [p.key()[:5] + (p.data,) for _, p in g.m.sent[n:n + len(zero)]] == [p.key()[:5] + (p.data,) for p in zero]
        g.rest()
    g.good()
    return "4 plays"


def engine_split(seed):
    """What the expert engines need for the lots of tokens (spaces of the activation RAMs, lead) differs from model to model. It stands in the list `setup` as records eng_const for queue 2, which has one place: every engine
    gets them bit by bit as the table has them, before the first record of the first step, and the next play brings those of the next model."""
    g = Rig(seed, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000), eng_const=(200, 900)))
    g.ready()
    got = {}
    for name, t in (("M4", m4(1, seed)), ("V4.1-Flash", v41(1, seed)), ("M4, one of each", m4(1, seed + 1))):
        const, n = rig.engine_split(name, seed), len(g.m.sent)
        t.setup = rig.zero_all() + const
        assert g.play(t, 2) == 0, (name, g.faults())
        same([p for _, p in g.m.sent[n:]], const + packets_of(t, range(2)), name)
        here = [p for _, p in g.m.sent[n:] if p.kind == KIND["REC"]][:len(const)]
        for p in here:
            f = {k: p.data >> b & (1 << w) - 1 for k, (b, w) in REC_FIELDS["eng_const"].items()}
            assert {k: f[k] for k in rig.split_fields(name)} == rig.split_fields(name), (name, f)
        assert sorted(p.targets()[0] for p in here) == sorted([*ENGINES, *ENGINES])
        got[name] = f"live {rig.SPLIT[name][0]}, behind {rig.SPLIT[name][1]}, lead {rig.SPLIT[name][2]}"
        g.rest()
    g.good()
    return "; ".join(f"{k}: {v}" for k, v in got.items())


def close_ends(seed):
    """The flash falls quiet and the step ends in the same moment."""
    from tables import Rec, build
    worst = 0
    for gap in (0, 1, 2, 5, 10, 20, 40, 80):
        g = Rig(seed * 100 + gap, times=dict(eng_layer=(500, 2000)), lump=False)
        t = m4(1, seed, care=True, window=200000, lead=1000)
        t.quiet = (QUIET, 8)
        g.ready()
        end = [0]
        # both counters are fed by the test, `gap` cycles apart
        t.entries = t.entries[:-1]
        t.entries[-1] |= 1 << 520
        t.entries = [e for e in t.entries]
        t2 = wild(6, seed)
        t2.end, t2.quiet, t2.head = (END, 8), (QUIET, 8), dict(window=200000, lead=1000, share=8)
        g.nodes.run = False
        n = [0]

        def count(p):
            if p.kind == KIND["REC"]:
                n[0] += 1
                if n[0] % 6 == 0:
                    at = g.r.randrange(200, 1500)
                    g.m.later(at, lambda: g.P.add(QUIET, 8))
                    g.m.later(at + gap, lambda: g.P.add(END, 8))
        g.m.on_send.append(count)
        t0 = g.m.now
        assert g.play(t2, 20, care=1, limit=3000 * MS) == 0, g.faults()
        assert not g.box("n_faults"), f"gap {gap}: {g.faults()}, longest step {g.box('step_worst')} cycles"
        worst = max(worst, g.box("step_worst"))
        g.good()
    return f"longest step {worst} cycles"


def lost_page(seed):
    """A page that cannot be read makes the step bad: it is played again with the next number, the page stands in the box with its channel; from the engine adapters of both stacks and from the counters of the links, on both dies."""
    t = v41(1, seed, care=True, window=400000, lead=1000)
    n = 0
    for die in (0, 1):
        for way in ("event", "link"):
            for stack in (0, 1):
                g = Rig(seed, die, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000)))
                c, page, lane, hit = g.r.randrange(16), g.r.getrandbits(21), g.r.randrange(4), [0]

                def start(node, v):
                    hit[0] += 1
                    if hit[0] == 20:                                        # in the third step (8 layers of experts in each)
                        if way == "event": g.senders.send(0, 8 if stack else 4, 1, [page | lane << 22 | c << 24 | 4 << 28, 0 | 2 << 10], delay=200)
                        else: g.links[stack].page_lost(c, lane, page)
                g.nodes.on_start.append(start)
                g.ready()
                old = g.r.randrange(32), g.r.randrange(4), g.r.getrandbits(21)       # counted before the play (by a LOAD for example): it is told, but it is not the fault of the first step
                g.links[old[0] >> 4].page_lost(old[0] & 15, *old[1:])
                assert g.play(t, 4, care=1) == 0, g.faults()
                assert (g.box("good"), g.box("repeated"), g.box("lost"), g.box("step")) == (4, 1, 2, 5), (die, way, stack, g.faults())
                same([p for _, p in g.m.sent], packets_of(t, range(5)), "lost page")
                assert g.lost_pages() == [old[0] << 27 | old[1] << 22 | old[2], (16 * stack + c) << 27 | lane << 22 | page], f"die {die}, stack {stack}, {way}: pages {[hex(x) for x in g.lost_pages()]} in the box, channel {16 * stack + c} was hit"
                assert not g.links[0].lost + g.links[1].lost
                g.good(None)
                n += 1
    return f"{n} cases"


def skip(seed):
    """A table with state blocks (flip): a step that is played again must read the same side, so the list `skip` moves all counters on by one step without work."""
    t = v41(1, seed)
    # what every counter gets in a step comes as ADDs of the controller
    for (cls, c), n in sorted(t.grow.items()):
        m = {"tile": ALL_TILES, "vec": ALL_VECS, "eng": ALL_ENG}[cls]
        while n:
            t.skip.append(rig.add_packet(c, min(n, 255), m))
            n -= min(n, 255)
    # the counters of the controller itself are not in the list, the program moves them (play.c)
    g = Rig(seed, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000)))
    hit = [0]

    def start(node, v):
        hit[0] += 1
        if hit[0] == 12: g.senders.send(0, 4, 1, [5 | 4 << 28], delay=100)
    g.nodes.on_start.append(start)
    g.ready()
    assert g.play(t, 4) == 0, g.faults()
    same([p for _, p in g.m.sent], packets_of(t, (0, 1, 3, 4, 5)), "skip")
    assert (g.box("good"), g.box("repeated"), g.box("step")) == (4, 1, 6)
    g.good(None)
    return f"{len(t.skip)} packets bring the counters forward"


def always_bad(seed):
    """A step that is bad every time ends the play with a reason, it does not go round for ever."""
    t = m4(1, seed)
    g = Rig(seed, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000)))
    g.nodes.on_start.append(lambda node, v: node.y == 4 and g.senders.send(0, 4, 1, [7 | 4 << 28], delay=50))
    g.ready()
    assert g.play(t, 5) == E["bad_step"]
    assert g.box("good") == 0 and g.box("state") == rig.FAILED
    n = g.box("repeated")
    g.nodes.on_start.clear()
    g.rest()
    return f"{n} tries"


def tokens(seed):
    """Lengths, accepted drafts, tokens of the next step: request tables of all nodes and the numbers in memory are right at the first record of every step."""
    out = []
    for die in (0, 1):
        for q, n in ((1, 12), (4, 8), (3, 21), (16, 4)):
            g = Rig(seed, die, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000)))
            req = Requests(g.P, g.nodes, g.senders, g.r, die, n, q, right=0.75, numbers=WINDOW | rig.NUMBERS)
            t = m4(1, seed, tokens=req.head())
            g.ready()
            assert g.play(t, 8, requests=req) == 0, g.faults()
            assert not req.wrong, (len(req.wrong), req.wrong[:3])
            same([p for _, p in g.m.sent], packets_of(t, range(8)), "tokens")
            assert g.box("tokens") == req.accepted, (g.box("tokens"), req.accepted)
            assert req.checked == 64
            g.good()
            out.append(f"{req.accepted}")
    return "tokens accepted " + " ".join(out)


def bad_step_tokens(seed):
    """A bad step reports tokens like a good one, some of them after the counter says that the step is over. They belong to the bad step and must not be taken for those of its repetition."""
    for k in range(6):
        g = Rig(seed * 10 + k, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000)))
        req = Requests(g.P, g.nodes, g.senders, g.r, 0, 8, 4, right=0.75, numbers=WINDOW | rig.NUMBERS)
        t = m4(1, seed, tokens=req.head())
        hit = [0]

        def start(node, v):
            hit[0] += 1
            if hit[0] == 4:                                                 # second step
                req.bad = True
                g.senders.send(0, node.y, 1, [7 | 4 << 28, 1 << 10], delay=50)
        g.nodes.on_start.append(start)
        send = g.senders.send
        late = lambda x, y, typ, words, tag=0, delay=0: send(x, y, typ, words, tag, delay + (0 if typ != 2 else g.r.randrange(500, 4000) if req.bad else g.r.randrange(4000)))
        g.senders.send = late
        over = req.step_over

        def step_over():
            over()
            req.bad = False
        req.step_over = step_over
        g.ready()
        assert g.play(t, 5, requests=req) == 0, g.faults()
        assert g.box("repeated") == 1
        assert not req.wrong, f"case {k}: {len(req.wrong)} wrong places, first {req.wrong[0]}"
        assert g.box("tokens") == req.accepted
        g.good(None)
    return "6 cases"


def no_tokens(seed):
    """The tokens of a step never come: the play ends with the reason E_TOKENS."""
    g = Rig(seed, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000)))
    req = Requests(g.P, g.nodes, g.senders, g.r, 0, 8, 4, numbers=WINDOW | rig.NUMBERS)
    t = m4(1, seed, tokens=req.head())
    g.senders.send = lambda *a, **k: None
    g.ready()
    x = g.play(t, 5, requests=req, limit=2000 * MS)
    assert x == E["tokens"], f"result {x}, faults {g.faults()}"
    return "ends"


def dead_node(seed):
    """A tile that never gives a place back, and a step whose end never comes: the play ends with a reason, the program answers the next command."""
    t = m4(1, seed)
    g = Rig(seed, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000)), lump=False)
    g.nodes.dead.add((3, 2))
    g.ready()
    t0 = g.m.now
    x = g.play(t, 5, limit=3000 * MS)
    assert x == E["places"], (x, g.faults())
    first = g.m.now - t0
    g = Rig(seed, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000)))
    g.nodes.hold.add((0, 4))                                                # an engine adapter takes its record and does nothing
    g.ready()
    t0 = g.m.now
    x = g.play(t, 5, limit=3000 * MS)
    assert x == E["step"], (x, g.faults())
    second = g.m.now - t0
    g.command(9)
    done = g.box("done")
    g.until(lambda: g.box("done") == done + 1, 10 * MS)
    assert g.box("result") == E["cmd"] and g.box("state") == rig.FAILED
    return f"after {first / MS:.0f} and {second / MS:.0f} ms"


def tile_error(seed):
    """A node adds to the error counter: the step is played again."""
    t = m4(1, seed, errors=59)
    g = Rig(seed, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000)))
    hit = [0]

    def start(node, v):
        hit[0] += 1
        if hit[0] == 3: g.P.add(59, 1)
    g.nodes.on_start.append(start)
    g.ready()
    assert g.play(t, 4) == 0
    assert (g.box("good"), g.box("repeated")) == (4, 1) and [f[0] for f in g.faults()] == [E["tile"], E["bad_step"]], g.faults()
    same([p for _, p in g.m.sent], packets_of(t, range(5)), "tile error")
    g.good(None)
    return "repeated"


def bad_tables(seed):
    """Head without its mark, no entries, `last` missing or too early."""
    g = Rig(seed, run=False)
    g.ready()
    t = wild(5, seed)
    img = bytearray(t.image())
    cases = []
    for what, change in (("mark", lambda b: b.__setitem__(0, b[0] ^ 1)), ("empty", lambda b: b.__setitem__(slice(4, 8), bytes(4))), ("no last", lambda b: b.__setitem__(128 * 5 + 65, b[128 * 5 + 65] & 0xFE)), ("early last", lambda b: b.__setitem__(128 * 3 + 65, b[128 * 3 + 65] | 1))):
        b = bytearray(img)
        change(b)
        g.m.hbm.write(0, 0, TABLE // 64, bytes(b) + bytes(-len(b) % 64))
        done, n = g.box("done"), len(g.m.sent)
        g.command(rig.PLAY, WINDOW | TABLE, 0, 1, 0)
        g.until(lambda: g.box("done") == done + 1, 3000 * MS)
        assert g.box("result") != 0, what
        cases.append((what, g.box("result"), len(g.m.sent) - n))
        assert len(g.m.sent) - n <= 5
    return str(cases)


def stop(seed):
    """The host or the console stops an endless play at the end of a step."""
    t = m4(1, seed)
    for way in ("box", "console"):
        g = Rig(seed, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000)))
        g.ready()
        g.play(t, 0, wait=False)
        g.until(lambda: g.box("good") >= 3, 100 * MS)
        if way == "box": g.m.mem.write(AT["stop"], (1).to_bytes(4, "little"))
        else: g.m.typed += list(b"x\r")
        g.until(lambda: g.box("done") == 1, 100 * MS)
        n = g.box("good")
        assert g.box("result") == 0 and 3 <= n <= 6
        same([p for _, p in g.m.sent], packets_of(t, range(n)), "stop")
        g.rest()                                                            # what is typed while a line still waits is thrown away (console.c)
        g.m.typed += list(b"s\r")
        g.until(lambda: b" behind " in g.m.said and g.m.said.endswith(b"\n"), 100 * MS)
        g.good()
    return bytes(g.m.said[-140:]).decode().strip().splitlines()[-1]


TESTS = [tables, random_table, slow_nodes, twice, engine_split, close_ends, lost_page, skip, always_bad, tokens, bad_step_tokens, no_tokens, dead_node, tile_error, bad_tables, stop]


def main():
    import fw_care                                                          # flash care and loading: adds its tests
    all_ = {t.__name__: t for t in TESTS + fw_care.TESTS}
    names = sys.argv[1:] or list(all_)
    a, _, b = os.environ.get("SEEDS", "1").partition("-")
    seeds = range(int(a), int(b or a) + 1)
    sha = hashlib.sha256((FW / "ctl.bin").read_bytes()).hexdigest()
    print(f"program {sha[:16]}, {len((FW / 'ctl.bin').read_bytes())} bytes")
    bad, res = 0, []
    for n in names:
        for s in seeds:
            t0 = time.time()
            try: text, ok = all_[n](s), True
            except Exception as e:
                text, ok = f"{type(e).__name__}: {str(e)[:1500]}", False
                if not isinstance(e, AssertionError): text += "\n" + traceback.format_exc()[-1500:]
            bad += not ok
            res.append(dict(test=n, seed=s, good=ok, text=text))
            print(f"{'pass' if ok else 'FAIL'} {n} {s} ({time.time() - t0:.0f} s): {text}", flush=True)
    if os.environ.get("RESULT"): Path(os.environ["RESULT"]).write_text(json.dumps(dict(program=sha, tests=res), indent=1))
    print(f"{len(res) - bad} of {len(res)} good")
    sys.exit(bad != 0)


if __name__ == "__main__":
    main()
