"""The models of nodes.py around the simulated circuit: the port P that they want, the DMA of the channels behind the real registers (dma_regs), the flash links behind the real chain (csr_chain), and `SimRig`, which does for a cocotb test
of the whole tile what fw_virt.Rig does for the virtual controller. tb_ctl.sv with the macro TILE holds the fast half."""
import cocotb
from cocotb.triggers import Timer, ValueChange

import rig
from bench import Bench
from nodes import Dma, Links, Nodes, Senders
from packets import ADDR, KIND, Pkt, put
from rig import AT, CARE, FAULT, LOST, TABLE, put_table

SOFT_IRQ = 0x02000000 + 0x40000


class SimPort:
    def __init__(self, b):
        self.b, self.d, self.r = b, b.d, b.r
        self.rl = int(self.d.rl_n.value)                                    # tests follow each other in the same circuit

    @property
    def now(self): return self.b.cyc()

    @property
    def hbm(self):
        """The memory as a neighbour sees it: a store whose answer has gone back stands in it, also when nobody has asked the ports since; one without an answer does not."""
        self.b.stored()
        return self.b.hbm

    def later(self, t, f):
        async def go(t=max(1, int(t))):
            await Timer(2 * t, "ns")
            f()
        cocotb.start_soon(go())

    def place(self, x, y, q): self.places([x], [y], q)

    def places(self, xs, ys, q):
        self.d.rl_d[self.rl % 1024].value = q << 27 | sum(1 << y for y in ys) << 10 | sum(1 << x for x in xs)
        self.rl += 1
        self.d.rl_n.value = self.rl

    def add(self, c, v): self.b.add(c, v & 0xFFFF, wait=0)
    def event(self, words): self.b.send(Pkt("REC", addr=0, data=sum(w << 32 * i for i, w in enumerate(words)), **self.b.me(0)), 0)

    def window_word(self, a):
        return int.from_bytes(self.hbm.read(self.b.die, 0, (a & 0x7FFFFFFF) // 64, 64)[a & 63:(a & 63) + 4], "little")


class Settings:
    """What the registers tell the channels, read from the circuit in the moment in which somebody looks."""
    NAME = {0x10: "share", 0x50: "cfg_t_prog", 0x54: "cfg_t_erase", 0x58: "cfg_t_read", 0x5C: "cfg_open", 0x60: "cfg_lo", 0x64: "cfg_hi", 0x68: "cfg_erases"}

    def __init__(self, d): self.d = d
    def __getitem__(self, a): return int(getattr(self.d, self.NAME[a]).value)


class SimDma(Dma):
    """The 32 channels of the DMA: commands from the circuit, answers and errors back into it."""

    def __init__(self, P, r, b, **k):
        super().__init__(P, r, **k)
        self.d, self.reg, self.b = b.d, Settings(b.d), b
        self.cp, self.ev = int(self.d.cp_n.value), int(self.d.ev_n.value)
        self.log = []                                                       # (cycle, channel, command)

    def close_in(self, w): return int(self.d.win_close_in.value) >> 16 * w & 0xFFFF if int(self.d.win_open.value) >> w & 1 else 0
    def left(self, w): return 64 * self.close_in(w) + 64 * (int(self.d.win_open.value) >> w & 1)
    @property
    def close(self): return [self.t + self.left(w) for w in range(2)]
    @close.setter
    def close(self, v): pass

    def error(self, c, page, lane, code): self.give(1 << 33 | c << 28 | code << 24 | lane << 22 | page)
    def answer(self, c, tag, err): self.give(c << 28 | tag << 4 | err)

    def give(self, e):
        self.d.ev_d[self.ev % 8192].value = e
        self.ev += 1
        self.d.ev_n.value = self.ev

    async def commands_in(self):
        while True:
            await ValueChange(self.d.cp_n)
            n = int(self.d.cp_n.value)
            while self.cp < n:
                x, t = int(self.d.cp_log[self.cp % 1024].value), int(self.d.cp_t[self.cp % 1024].value)
                self.cp += 1
                self.commands += 1
                c = x >> 76
                self.log.append((t, c, x & (1 << 76) - 1))
                if len(self.wait[c]) + len(self.work[c]) >= 8: self.wrong.append(f"more commands for channel {c} than its DMA has places")
                self.wait[c].append(dict(tag=x >> 68 & 255, win=x >> 67 & 1, list=x >> 66 & 1, write=x >> 65 & 1, page=x >> 43 & 0x3FFFFF, lane=x >> 41 & 3, word=x >> 16 & 0x1FFFFFF, count=x & 0xFFFF))
                self.pump(c)

    async def windows(self):
        was = 0
        while True:
            await ValueChange(self.d.win_open)
            v = int(self.d.win_open.value)
            for w in range(2):
                if v >> w & 1 and not was >> w & 1:
                    if self.busy(): self.wrong.append(f"window opened at {self.P.now} while the experts read the flash")
                    self.wins.append((self.P.now, w, self.left(w)))
                    for c in range(16 * w, 16 * w + 16): self.pump(c)
                elif was >> w & 1 and not v >> w & 1: self.wins.append((self.P.now, w, 0))
            was = v

    async def shares(self):
        while True:
            await ValueChange(self.d.share)
            for c in range(self.nc): self.pump(c)


class SimLinks:
    """Both chains: every command on them is answered by the model of its stack."""

    def __init__(self, P, b):
        self.b, self.d = b, b.d
        self.stack = [Links(s, P=P) for s in range(2)]
        self.n = [int(self.d.ln_n[w].value) for w in range(2)]
        self.count = 0
        for s, l in enumerate(self.stack):
            real = l.page_lost
            l.page_lost = lambda *a, real=real, **k: (real(*a, **k), self.lines())

    def lines(self): self.d.link_irq.value = sum(int(l.irq()) << s for s, l in enumerate(self.stack))

    async def run(self):
        while True:
            await ValueChange(self.d.ln_all)
            for w in range(2):
                n = int(self.d.ln_n[w].value)
                if n == self.n[w]: continue
                self.n[w] = n
                self.count += 1
                x = int(self.d.ln_c[w].value)
                a = x >> 49 << 16 | x >> 32 & 0xFFFF
                if x >> 48 & 1:
                    self.stack[w].write(a, x & 0xFFFFFFFF)
                    self.lines()
                else: self.d.ln_a[w].value = self.stack[w].read(a)


class SimRig:
    def __init__(self, dut, die=0, run=True, lump=True, seed=None, **k):
        self.b = b = Bench(dut, seed)
        self.d, self.r, self.die = dut, b.r, die
        self.P = SimPort(b)
        self.nodes = Nodes(self.P, self.r, die, run, lump=lump, **k)
        self.senders = Senders(self.P, die)
        self.dma = SimDma(self.P, self.r, b, die=die, busy=lambda: self.nodes.reading > 0)
        self.chain = SimLinks(self.P, b)
        self.links = self.chain.stack
        self.dma.missed = lambda c, lane, page: self.links[c >> 4].page_lost(c & 15, lane, page)
        for l in self.links: l.dma, l.reading, l.changed = self.dma, lambda: self.nodes.reading > 0, self.chain.lines
        self.sent = []
        b.hooks.append(self.packet)
        self.tasks = [cocotb.start_soon(t) for t in (self.dma.commands_in(), self.dma.windows(), self.dma.shares(), self.chain.run())]

    def packet(self, p):
        self.sent.append((self.b.out[-1][0], p))
        if p.kind == KIND["ACK"]:
            for x, y in p.targets(): self.senders.back(x, y)
        else: self.nodes.packet(p)
        return False

    async def start(self, rom, ram, strap=1, **k):
        self.d.ack_auto.value = 0
        await self.b.start(rom, ram, strap=strap, die=self.die, **k)
        await self.b.j.reset()
        await self.b.j.on()

    def end(self):
        """This rig hears nothing any more: before a second one in the same test."""
        for t in self.tasks + self.b.tasks: t.cancel()
        self.b.tasks = []

    def box(self, n): return self.b.word(AT[n])

    def faults(self):
        n = self.box("n_faults")
        return [tuple(self.b.word(FAULT + 16 * (i & 15) + 4 * k) for k in range(4)) for i in range(max(0, n - 16), n)]

    def lost_pages(self):
        n = self.box("lost")
        return [self.b.word(LOST + 4 * (i & 15)) for i in range(max(0, n - 16), n)]

    async def until(self, f, limit, what="", step=20):
        try: await self.b.until(f, limit, step, what)
        except AssertionError as e: raise AssertionError(f"{e}; box: state {self.box('state')} done {self.box('done')} step {self.box('step')} good {self.box('good')} records {self.box('records')} blocks {self.box('blocks')} faults {self.faults()}") from None

    async def ready(self): await self.until(lambda: self.box("magic") == rig.MAGIC and self.box("state") == rig.IDLE and self.b.d.sleeping.value == 1, 3000000, "the program starts")

    async def command(self, cmd, *args):
        """What the host does: the box is written (here through the back door of the memory), then the debugger rings with the soft interrupt."""
        for i, a in enumerate(args): self.b.poke(AT[f"arg{i}"], a)
        self.b.poke(AT["cmd"], cmd)
        await self.b.cycles(2)
        e = await self.b.j.mem_write(SOFT_IRQ, [1])
        assert e == 0, f"the debugger cannot ring: error {e}"

    async def play(self, table, steps, care=0, at=TABLE, requests=None, limit=2000000, wait=True, care_at=CARE):
        a, w = put_table(self.b.hbm, self.die, table, at, care_at, requests)
        done = self.box("done")
        await self.command(rig.PLAY, a, w, steps, care)
        if wait:
            await self.until(lambda: self.box("done") == done + 1, limit, "play")
            r = self.box("result")
            if r == 0 and self.nodes.run: assert self.nodes.idle(), "the play is over, says the program, but nodes are still at work"
            return r

    def good(self, faults=0):
        assert not self.nodes.wrong, self.nodes.wrong[:3]
        assert not self.dma.wrong, self.dma.wrong[:3]
        assert not any(f.damage for f in self.dma.flash), [f.damage[:2] for f in self.dma.flash if f.damage][:2]
        assert not any(l.wrong for l in self.links), [l.wrong[:2] for l in self.links]
        if faults is not None: assert self.box("n_faults") == faults, self.faults()
        assert self.d.hang.value == 0
        self.b.check()
