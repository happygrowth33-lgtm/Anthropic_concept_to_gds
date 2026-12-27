"""The slow half of the bench of the controller: what nodes, memories and a debugger probe do. tb_ctl.sv holds what must happen in a certain cycle.

  b = Bench(dut);  await b.start(rom, ram)     images into the memories, reset
  b.out                                        packets that left the block, as (cycle, Pkt); records are answered by tb_ctl.sv
  b.hbm                                        memory behind the ports, read by REQ, written by HWQ
  b.node                                       registers of all nodes {(die, x, y, offset): value}, with the bytes that were written
  b.j                                          JTAG probe with the commands of the debug specification 0.13
Everything is random from b.r, which starts from the seed of the test."""
import os
import random

import cocotb
from cocotb.triggers import ClockCycles, Event, RisingEdge, Timer, ValueChange

from packets import CTL, PORTS, Hbm, Pkt, port_node, put, EXTRA, ADDR, get, REQF

WORK = os.environ.get("WORK", ".")


def hexfile(path, data, depth):
    data = data + bytes(-len(data) % 4)
    w = [int.from_bytes(data[i:i + 4], "little") for i in range(0, len(data), 4)]
    assert len(w) <= depth, f"image of {len(w)} words, room for {depth}"
    with open(path, "w") as f:
        f.write("\n".join(f"{x:08x}" for x in w + [0] * (depth - len(w))) + "\n")


class Bench:
    def __init__(self, dut, seed=None):
        self.d, self.r = dut, random.Random(seed if seed is not None else cocotb.RANDOM_SEED)
        self.out, self.hbm, self.node, self.slot = [], Hbm(), {}, 0
        self.taken, self.put = int(dut.out_n.value), [int(dut.in_put[i].value) for i in range(256)]     # tests run one after the other in the same circuit
        self.given, self.lat, self.hold_read, self.hold_write, self.writes, self.reads, self.hooks = int(dut.in_all.value), (30, 120), False, False, [], [], []
        self.mute = set()                                        # nodes whose registers do not answer
        self.wrong = []
        self.die = 0
        self.j = Jtag(self)
        self.tasks, self.open = [], []
        dut.si_p.value, dut.ack_lo.value, dut.ack_hi.value, dut.ack_auto.value = 256, 20, 60, 1         # what the test before has changed
        for y in range(17): dut.ack_stop[y].value = 0
        if hasattr(dut, "rb_clear"): dut.rb_clear.value = 1 - int(dut.rb_clear.value)
        self.tile = hasattr(dut, "s_clk")
        self.pk = int(dut.pk_n.value) if self.tile else 0        # the memories of the tile are written through pk_a, pk_d

    # -- time and reset ---------------------------------------------------------------------------------------------------------------------------
    def cyc(self):
        return int(self.d.cyc.value)

    async def cycles(self, n):
        await ClockCycles(self.d.clk, n)

    async def start(self, rom=None, ram=None, strap=0, die=0, run=True):
        self.die = die
        if rom is not None or ram is not None:
            hexfile(os.path.join(WORK, "rom.hex"), rom or b"", 1024)
            hexfile(os.path.join(WORK, "ram.hex"), ram or b"", 32768)
            self.d.load.value = 0
            await Timer(1, "ps")
            self.d.load.value = 1
            await Timer(1, "ps")
            self.d.load.value = 0
        self.d.strap.value = strap
        self.d.die.value = die
        if not self.tasks: self.tasks.append(cocotb.start_soon(self.mesh()))
        await self.reset()

    async def reset(self, n=5, wait=True):
        self.d.rst_n.value = 1
        if hasattr(self.d, "mesh_idle"):
            # link_clk stops during reset. Let the two stages in each node
            # and the two in its receiver release before the falling edge.
            # Otherwise a clockless receiver that powers up with reset low
            # may never see an edge that clears its ring pointers.
            await self.cycles(6)
        await Timer(1, "ns")
        self.d.rst_n.value = 0
        await Timer(self.r.randrange(4, 30), "ns")
        if n: await self.cycles(n)
        for t in self.tasks[1:]: t.cancel()
        del self.tasks[1:]
        self.hold_read = self.hold_write = False
        self.later, self.open = [], []
        self.d.rst_n.value = 1
        if wait: await self.cycles(1)

    # -- memory by the back door --------------------------------------------------------------------------------------------------------------------
    def word(self, a):
        assert 0x10000000 <= a < 0x10020000, hex(a)
        return int(self.d.ram[(a & 0x1FFFF) >> 2].value)

    def words(self, a, n):
        return [self.word(a + 4 * i) for i in range(n)]

    def poke(self, a, v):
        self.d.ram[(a & 0x1FFFF) >> 2].value = v & 0xFFFFFFFF
        if self.tile:
            self.d.pk_a[self.pk % 64].value, self.d.pk_d[self.pk % 64].value = a & 0x1FFFF, v & 0xFFFFFFFF
            self.pk += 1
            self.d.pk_n.value = self.pk

    async def until(self, cond, limit, step=20, what=""):
        for _ in range(0, limit, step):
            if cond(): return
            await self.cycles(step)
        raise AssertionError(f"{what or 'condition'} not reached in {limit} cycles, processor at {int(self.d.pc_now.value):08x}, hang {self.d.hang.value}, sleeping {self.d.sleeping.value}")

    async def flag(self, a, limit=200000, value=1, step=20):
        await self.until(lambda: self.word(a) == value, limit, step, f"word {a:08x} = {value}")

    # -- network ------------------------------------------------------------------------------------------------------------------------------------------
    def send(self, p, wait=None, source=None):
        """A packet for the controller, after a random time or after `wait` cycles."""
        i = next((k for k in ((self.slot + z) % 256 for z in range(256)) if int(self.d.in_got[k].value) == self.put[k]), None)
        assert i is not None, "no slot left for packets"
        self.slot = (i + 1) % 256
        self.put[i] ^= 1
        if hasattr(self.d, "in_src"):
            # Peer sockets of the small mesh. ACK and sample packets name
            # their senders. HRD and ADD need the origin from the model.
            if p.kind == 2: source = p.a("x"), p.a("y")
            if p.kind == 3: source = (p.data >> 4) & 15, (p.data >> 8) & 31
            assert source in PORTS or source in ((0, 1), (1, 1), (2, 1), (1, 2), (2, 2), (1, 3), (2, 3)), (source, p)
            x, y = source
            self.d.in_src[i].value = 8 if x == 0 else 2 * y + x - 1
        self.d.in_d[i].value = p.bits() if isinstance(p, Pkt) else p
        self.d.in_t[i].value = self.cyc() + (wait if wait is not None else self.r.randrange(*self.lat))
        self.d.in_put[i].value = self.put[i]
        self.given += 1
        self.d.in_all.value = self.given

    async def mesh(self):
        while True:
            await ValueChange(self.d.out_n)
            n = int(self.d.out_n.value)
            while self.taken < n:
                i = self.taken % 4096
                p, t = Pkt.of(int(self.d.out_d[i].value)), int(self.d.out_t[i].value)
                self.taken += 1
                self.out.append((t, p))
                self.answer(p)

    def me(self, far=0):
        return dict(xm=1, ym=1 << CTL[1], far=far)

    def answer(self, p):
        for h in self.hooks:
            if h(p): return
        if p.kind == 0: self.read_request(p)
        elif p.kind == 5: self.store(p)
        elif p.kind == 4: self.register(p)

    def bad(self, text):
        self.wrong.append(text)
        self.d._log.error(text)

    def half_port(self, p):
        """Which port the masks of a REQ or HWQ name."""
        t = p.targets()
        if not t or any(node not in PORTS for node in t): return None
        return [PORTS[node] for node in t]

    def store(self, p):
        self.stored()
        t = self.half_port(p)
        if not t or len(t) != 1: return self.bad(f"write to HBM for {p.targets()}: {p}")
        (half, port), die = t[0], self.die ^ p.far
        w = p.a("word")
        if p.x("coll") != 4 + self.die or p.x("single") != 1 or p.x("x") != 0 or p.x("y") != CTL[1] or p.x("far") != p.far or p.x("cplace") > 1: self.bad(f"sender of a write is wrong: {p}")
        if w >= 1 << 25: self.bad("word outside the port")
        self.writes.append((die, half, port, w, p.x("quarter"), p.data))
        q = p.x("quarter")
        if p.x("cplace") in [c for _, _, c in self.open]: self.bad(f"word {p.x('cplace')} of the collectors is still in use")
        x, y = port_node(half, port)
        wait = self.r.randrange(*self.lat)
        self.open.append((self.cyc() + wait, ((die, half, port, w), q, p.data), p.x("cplace")))      # stored when the answer goes back, not before: who reads too early gets the old bytes
        self.send(Pkt("ACK", addr=put(ADDR["ACK"], place=p.x("cplace"), what=0, y=y, x=x, queue=0), **self.me(p.far)), wait)

    def stored(self, all=False):
        """Writes whose time has come are in the memory now."""
        now = self.cyc()
        for o in [o for o in self.open if all or o[0] <= now]:
            k, q, data = o[1]
            self.hbm.word(*k)[64 * q:64 * q + 64] = data.to_bytes(64, "little")
            self.open.remove(o)

    def read_request(self, p):
        if self.r.random() < 0.5: self.read_words(p)                 # the port reads at once, or just before it answers: both happen
        else: self.tasks.append(cocotb.start_soon(self.read_late(p)))

    async def read_late(self, p):
        await self.cycles(self.r.randrange(*self.lat))
        self.read_words(p, True)

    def read_words(self, p, late=False):
        self.stored()
        rows = {y for _, y in p.targets()}
        if len(rows) != 1 or not self.half_port(p): return self.bad(f"read request for {p.targets()}")
        y = rows.pop()
        if p.x("rkind") != 3 or p.x("rxm") != 1 or p.x("rym") != 1 << CTL[1] or p.x("conv") or p.x("members") or p.x("rfar") != p.far: self.bad(f"asker of a read is wrong: {p}")
        for i in range(8):
            f = p.data >> 64 * i & (1 << 64) - 1
            if not get(f, REQF, "valid"):
                if p.xm >> i + 1 & 1: self.bad(f"read request for column {i + 1} without a field")
                continue
            if not p.xm >> i + 1 & 1: return self.bad(f"field for column {i + 1}, which is not asked")
            half, port = PORTS[i + 1, y]
            w, n, place = get(f, REQF, "word"), get(f, REQF, "words") + 1, get(f, REQF, "place")
            if (w & 15) + n > 16: self.bad("read over the end of a block")
            ps = []
            for k in range(n):
                data = self.hbm.word(self.die ^ p.far, half, port, w + k)
                self.reads.append((self.die ^ p.far, half, port, w + k))
                for q in range(4): ps.append(Pkt("HRD", addr=place + 4 * k + q, data=int.from_bytes(data[64 * q:64 * q + 64], "little"), extra=self.r.getrandbits(64), **self.me(p.far)))
            self.r.shuffle(ps)
            if self.hold_read: self.later += ps
            else:
                for z in ps: self.send(z, self.r.randrange(20) if late else None, source=(i + 1, y))

    def register(self, p):
        op, off, tag = p.a("op"), p.a("offset"), p.a("tag")
        for x, y in p.targets():
            k = (self.die ^ p.far, x, y, off)
            if op == 1:
                old, s = self.node.get(k, 0), p.x("strobe")
                m = sum(255 << 8 * i for i in range(4) if s >> i & 1)
                self.node[k] = old & ~m | p.data & m
            elif op == 0:
                if p.x("x") != 0 or p.x("y") != CTL[1] or p.x("far") != p.far: self.bad(f"asker of a register is wrong: {p}")
                if (x, y) in self.mute: continue
                self.send(Pkt("REG", addr=put(ADDR["REG"], offset=off, op=2, tag=tag), data=self.node.get(k, 0x5EED0000 ^ off * 0x10001 ^ x << 24 ^ y << 16) & 0xFFFFFFFF, **self.me(p.far)))
            else: self.bad(f"answer of a register without a question: {p}")

    def event(self, src, words, queue=0, wait=None, far=0):
        """An event of a node: record for this controller."""
        self.send(Pkt("REC", addr=queue, data=sum(w << 32 * i for i, w in enumerate(words)), **self.me(far)), wait)

    def add(self, counter, value, wait=None, source=None):
        self.send(Pkt("ADD", addr=put(ADDR["ADD"], counter=counter, value=value), **self.me()), wait, source)

    def errors(self):
        """What tb_ctl.sv counted: must all be 0."""
        d = self.d
        return dict(place=int(d.e_place.value), hold=int(d.e_hold.value), ack=int(d.e_ack.value), reg=int(d.e_reg.value), uart=int(d.e_uart.value), bench=len(self.wrong))

    def check(self):
        e = self.errors()
        assert not any(e.values()), f"rules broken: {e} {self.wrong[:3]}"

    # -- serial line -----------------------------------------------------------------------------------------------------------------------------------------
    async def uart_send(self, data, bad=False):
        for c in data:
            self.d.u_byte.value = c
            self.d.u_bad.value = int(bad)
            await Timer(1, "ps")
            self.d.u_go.value = 1 - int(self.d.u_go.value)
            await ValueChange(self.d.u_done)

    def uart_got(self, since=0):
        return bytes(int(self.d.u_q[i % 4096].value) for i in range(since, int(self.d.u_n.value)))


class Jtag:
    """Probe of a debugger: test access port, debug module interface, debug module 0.13."""
    DATA0, DMCONTROL, DMSTATUS, HARTINFO, ABSTRACTCS, COMMAND, PROGBUF0, SBCS, SBADDR, SBDATA = 0x04, 0x10, 0x11, 0x12, 0x16, 0x17, 0x20, 0x38, 0x39, 0x3C

    def __init__(self, b):
        self.b, self.d, self.idle, self.now = b, b.d, 12, None
        self.shifts = 0

    async def do(self, op, n=0, v=0):
        d = self.d
        d.j_op.value, d.j_n.value, d.j_in.value = op, n, v
        await Timer(1, "ps")
        d.j_go.value = 1 - int(d.j_go.value)
        await ValueChange(d.j_done)
        self.shifts += 1
        return int(d.j_out.value)

    async def reset(self, trst=True):
        if trst:
            self.d.trst_n.value = 1
            await Timer(5, "ns")
            self.d.trst_n.value = 0
            await Timer(20, "ns")
            self.d.trst_n.value = 1
            await Timer(5, "ns")
        await self.do(0)
        self.now = None

    async def ir(self, code):
        if self.now != code:
            await self.do(1, 5, code)
            self.now = code

    async def idcode(self):
        await self.ir(1)
        return await self.do(2, 32)

    async def dtmcs(self, v=0):
        await self.ir(0x10)
        return await self.do(2, 32, v)

    async def dmi(self, op, addr, v=0):
        await self.ir(0x11)
        for attempt in range(20):
            await self.do(2, 41, addr << 34 | v << 2 | op)
            await self.do(3, self.idle)
            r = await self.do(2, 41, 0)
            if r & 3 == 0: return r >> 2 & 0xFFFFFFFF
            assert r & 3 == 3, f"error of the debug bus: {r & 3}"
            await self.dtmcs(1 << 16)                            # busy: clear and take more time
            await self.ir(0x11)
            self.idle += 5
        raise AssertionError("debug bus is always busy")

    async def rd(self, a):
        return await self.dmi(1, a)

    async def wr(self, a, v):
        await self.dmi(2, a, v)

    async def on(self):
        await self.wr(self.DMCONTROL, 0)
        await self.wr(self.DMCONTROL, 1)
        assert await self.rd(self.DMCONTROL) & 1

    async def halt(self, tries=100):
        await self.wr(self.DMCONTROL, 0x80000001)
        for _ in range(tries):
            if await self.rd(self.DMSTATUS) >> 9 & 1: break
        else: raise AssertionError("the processor does not stop for the debugger")
        await self.wr(self.DMCONTROL, 1)

    async def resume(self, tries=100):
        await self.wr(self.DMCONTROL, 0x40000001)
        for _ in range(tries):
            if await self.rd(self.DMSTATUS) >> 17 & 1: break
        else: raise AssertionError("the processor does not go on")
        await self.wr(self.DMCONTROL, 1)

    async def command(self, v):
        await self.wr(self.COMMAND, v)
        for _ in range(100):
            s = await self.rd(self.ABSTRACTCS)
            if not s >> 12 & 1: break
        else: raise AssertionError("a command never ends")
        e = s >> 8 & 7
        if e: await self.wr(self.ABSTRACTCS, 7 << 8)
        return e

    async def reg(self, n, v=None):
        """Register by its number: 0x1000 + x, or a CSR."""
        if v is None:
            e = await self.command(2 << 20 | 1 << 17 | n)
            assert e == 0, f"register {n:x}: error {e}"
            return await self.rd(self.DATA0)
        await self.wr(self.DATA0, v)
        e = await self.command(2 << 20 | 1 << 17 | 1 << 16 | n)
        assert e == 0, f"register {n:x}: error {e}"

    async def mem_write(self, a, words, size=2):
        await self.wr(self.SBCS, size << 17 | 1 << 16 | 7 << 12 | 1 << 22)
        await self.wr(self.SBADDR, a)
        await self.ir(0x11)
        for w in words:
            await self.wr(self.SBDATA, w)
        s = await self.rd(self.SBCS)
        if s >> 12 & 7 or s >> 22 & 1: await self.wr(self.SBCS, 7 << 12 | 1 << 22)
        return s >> 12 & 7

    async def mem_read(self, a, n=1, size=2):
        out = []
        await self.wr(self.SBCS, 1 << 20 | size << 17 | 1 << 16 | 1 << 15 | 7 << 12 | 1 << 22)
        await self.wr(self.SBADDR, a)
        for i in range(n):
            if i == n - 1: await self.wr(self.SBCS, 1 << 20 | size << 17 | 1 << 16)
            out.append(await self.rd(self.SBDATA))
        s = await self.rd(self.SBCS)
        e = s >> 12 & 7
        if e: await self.wr(self.SBCS, 7 << 12 | 1 << 22)
        return out, e
