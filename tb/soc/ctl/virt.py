"""The controller without its circuit: the program sw/ctl runs on the model of the hart (iss.py), the registers around it are models written from docs/design/ctl.md.
For the firmware this shows in seconds what a simulation of the circuit shows in many minutes; what it says about time is only an estimate (one cycle per instruction).

  m = Machine(die=0, strap=1);  m.load(rom=..., ram=...);  m.run(lambda: m.word(flag) == 1, 200000)
  m.sent       packets that left by SEND, as (time, Pkt);  m.said  bytes on the serial line;  m.hbm  memory behind the window;  m.events  packets that wait

  python tb/soc/ctl/virt.py rom        the boot ROM: all ways to start, damaged programs, NMI in the ROM"""
import heapq
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frame_map import BUS, CNT, HBM, NODE, PKT, RAM, ROM, SYS, TIMER, UART
from fast import FastHart
from iss import Fault, Hart, Mem
from packet_map import ERR, PLACES, ROOMQ, RX, STATE, SYNC, WATCH, XM, YM, PacketMap, legal, targets
from packets import ADDR, CTL, KIND, NODES, QUEUES, Pkt, put

ROOT = Path(__file__).resolve().parents[3]
M32 = 0xFFFFFFFF


class Machine(PacketMap):
    """Registers with a life of their own. cost: cycles that an access takes beside the instruction."""

    def __init__(self, die=0, strap=0, wd=1 << 26, seed=1, nstk=2, pkt=True, fast=True):
        super().__init__(die, strap=strap, wd=wd, nstk=nstk)
        if not pkt: self.pkt, self.const[SYS + 4] = False, self.const[SYS + 4] & ~1
        self.r = random.Random(seed)
        self.fast, self.hart, self.t = fast, None, 0
        self.said, self.typed, self.uart_at = bytearray(), [], 0
        self.time0, self.wd0, self.bark, self.hang, self.hung_at = 0, 0, False, False, None
        self.why = 0
        self.pins = [0] * nstk                                                    # READY, CATTRIP, temperature
        self.seen_pins = [0] * nstk
        self.events, self.log, self.places, self.back = [], [], {(x, y, q): n for (x, y), d in QUEUES.items() for q, n in d.items()}, []
        self.places[(0, 6, 0)] = 8
        self.ack = (20, 200)                                                      # time until a place comes back
        self.stuck = set()                                                        # nodes that give nothing back
        self.given_back = []                                                      # places given back to senders of events
        self.watch, self.err, self.waited = 0, 0, 0
        self.slots = {}                                                           # slot of the register bus -> object with read(addr), write(addr, value), irq()
        self.silent = set()                                                       # slots that never answer
        self.slow = 0                                                             # more cycles for every access to pins and register bus: a time limit of 0.3 s passes with few looks
        self.mem = Mem([(RAM, 0x20000), (ROM, 0x1000)], regs=self)
        self.at, self.at_n = [], 0                                                # heap of (time, number, function): what happens later
        self.dumb = {}                                                            # node (x, y) -> how many reads of its registers get no answer
        self.on_pins = []                                                         # called with stack and value when PIN_OUT is written
        self.on_send, self.on_back, self.auto_place = [], [], True                # called with every packet; with (x, y) when the program has taken an event; places come back by themselves
        self.reset()

    # -- hart --------------------------------------------------------------------------------------------------------------------------------------------------
    @property
    def now(self): return self.hart.s.now if self.fast and self.hart else self.t

    @now.setter
    def now(self, v):
        if self.fast and self.hart: self.hart.s.now = v
        else: self.t = v

    def reset(self):
        if self.fast:
            t, (ram, rom) = self.now, (m for _, _, m in self.mem.r)
            self.hart = FastHart(ram, rom, ROM + 0x80, self.load_reg, self.store_reg, self.die, ROM)
            self.hart.s.now = t
            return
        self.hart = Hart(self.mem, ROM + 0x80, boot=ROM, hartid=self.die, const={0xF11: 0, 0xF12: 22, 0xF13: 0, 0x301: None})
        self.hart.ask = lambda kind, a: self.lines() if a == 0x344 else 0x40101104 if a == 0x301 else self.now & M32 if a in (0xB00, 0xC00) else self.now >> 32

    def load_reg(self, a, n):
        if not self.has(a): return None
        try: v = self.read(a, n)
        except Fault: v = None
        self.wake()
        return v

    def store_reg(self, a, n, v):
        if not self.has(a): return False
        try: self.write(a, n, v)
        except Fault: return False
        finally: self.wake()
        return True

    def wake(self):
        """An access may change the lines and what comes next."""
        s = self.hart.s
        s.lines, s.nmi = self.lines(False), self.bark
        if self.at and self.at[0][0] < s.stop_at: s.stop_at = self.at[0][0]

    def run_fast(self, until, limit):
        end, n0 = self.now + limit, self.hart.s.n_insn
        while not until():
            h = self.hart
            s = h.s
            if self.now >= end: raise AssertionError(f"not reached in {limit} cycles, processor at {h.pc:08x}, said {bytes(self.said[-200:])!r}")
            self.pass_time(0)
            s.stop_at = min(self.next_time(end), self.now + 1000)
            self.wake()
            traps = s.n_trap
            r = h.run()
            if s.n_trap != traps: self.log.append((self.now, "trap", s.last_trap, s.last_pc))
            if r == 1:
                if until(): break
                while self.hart is h and not self.lines(False) & s.mie and not self.bark and self.now < end: self.pass_time(max(1, self.next_time(end) - self.now))
        return self.hart.s.n_insn - n0

    def load(self, rom=None, ram=None):
        self.mem.fixed = (0, 0)
        if rom: self.mem.write(ROM, rom)
        if ram: self.mem.write(RAM, ram)
        self.mem.fixed = (ROM, 0x1000)

    def word(self, a):
        return self.mem.load(a, 4)

    def later(self, t, f):
        self.at_n += 1
        heapq.heappush(self.at, (self.now + t, self.at_n, f))

    def pass_time(self, n):
        self.now += n
        while self.at and self.at[0][0] <= self.now: heapq.heappop(self.at)[2]()
        limit = self.reg[SYS + 0x10]
        while limit and self.now - self.wd0 > limit:
            self.wd0 += limit + 1
            if self.bark:
                self.hang = True
                self.hung_at = self.hung_at or self.now
            self.bark = True

    def lines(self, all=True):
        """Interrupt lines; F0 costs time and is only looked up when somebody wants to know it."""
        t, m = self.now - self.time0 & (1 << 64) - 1, self.reg
        v = m[TIMER] << 3 | int(t >= (m[TIMER + 0x4004] << 32 | m[TIMER + 0x4000])) << 7
        v |= int(bool(m[UART + 0xC] & 1 and self.typed or m[UART + 0xC] & 2)) << 11
        fast = 0
        for s in range(self.nstk):
            h, p, seen = m[SYS + 0x48 + 16 * s], self.pins[s], self.seen_pins[s]
            fast |= int(bool(h >> 3 & 1 and seen >> 1 & 1)) << 4 | int(bool(h >> 2 & 1 and seen & 1 or h & 3 and p >> 2 & 3 >= h & 3)) << 5
        if self.pkt:
            q = self.plain[ROOMQ]
            fast |= int(q != 3 and (all or self.hart.csr[0x304] >> 16 & 1) and self.xm is not None and self.room(q)) | int(bool(self.events)) << 7 | int(self.err != 0) << 9
            if self.watch >> 31: fast |= int((self.counter(self.watch & 63) - (self.watch >> 6 & 0xFFFF)) & 0x8000 == 0) << 8
        for s, o in self.slots.items():
            if o.irq(): fast |= 1 << o.line
        return v | fast << 16

    def counter(self, k):
        return self.cnt[k] if k else 0

    def run(self, until, limit, idle=None):
        """Until the condition holds; limit: cycles. Sleep is skipped."""
        if self.fast: return self.run_fast(until, limit)
        h, end, n = self.hart, self.now + limit, 0
        while not until():
            if self.now >= end: raise AssertionError(f"not reached in {limit} cycles, processor at {h.pc:08x}, said {bytes(self.said[-200:])!r}")
            if self.bark and h.csr[0x744] >> 3 & 1:                                   # the call that cannot be masked
                h.csr[0x741], h.csr[0x742], h.csr[0x744] = h.pc, 0x8000001F, h.csr[0x744] & ~0x1808 | h.mode << 11
                h.mode, h.pc = 3, (h.csr[0x305] & ~0xFF) + 4 * 31
            irq = h.pending(self.lines(False)) if h.csr[0x300] & 8 or h.mode != 3 else None
            if irq is not None: h.take(irq)
            t0 = self.now
            if h.mem.fetch16(h.pc) == 0x0073 and h.mem.fetch16(h.pc + 2) == 0x7020:        # mnret
                h.pc, h.mode, h.csr[0x744] = h.csr[0x741], h.csr[0x744] >> 11 & 3, h.csr[0x744] | 8
                self.pass_time(1)
                continue
            d = h.step()
            n += 1
            if d.insn == 0x10500073 and d.trap is None:
                while not self.lines(False) & h.csr[0x304] and not self.bark and self.now < end: self.pass_time(max(1, self.next_time(end) - self.now))
            self.pass_time(1)
            if d.trap == 1 or d.trap == 2: self.log.append((self.now, "trap", d.trap, d.pc))
        return n

    def next_time(self, end):
        """The next moment at which anything can change while the core sleeps."""
        t = [end, self.time0 + (self.reg[TIMER + 0x4004] << 32 | self.reg[TIMER + 0x4000])]
        if t[1] <= self.now: t.pop()
        if self.at: t.append(self.at[0][0])
        if self.reg[SYS + 0x10]: t.append(self.wd0 + self.reg[SYS + 0x10] + 1)
        if self.reg[UART + 0xC] & 2: t.append(self.now + 100)
        for o in self.slots.values():
            if hasattr(o, "next_time"): t.append(o.next_time(end))
        return min(t)

    # -- registers -------------------------------------------------------------------------------------------------------------------------------------------------
    def live_value(self):
        raise NotImplementedError

    def room(self, q):
        if self.xm is None or self.ym is None: return False
        xm, ym, far = self.xm & 0x3FF, self.ym, self.xm >> 31
        return legal(3, q, xm, ym, far) and all(self.places[(x, y, q)] > 0 for x, y in targets(xm, ym))

    def read(self, a, n):
        w, sh, m = a & ~3, 8 * (a & 3), (1 << 8 * n) - 1
        v = self.now_value(w, a & 3)
        if v is None: return super().read(a, n)
        self.pass_time(2)
        return v >> sh & m

    def now_value(self, w, low):
        t = self.now - self.time0
        if w == TIMER + 0xBFF8: return t & M32
        if w == TIMER + 0xBFFC: return t >> 32 & M32
        if w == SYS + 0x0C: return self.why << 8
        if w == SYS + 0x14: return self.now - self.wd0 if self.reg[SYS + 0x10] else 0
        if w == SYS + 0x18: return self.hang << 1 | self.bark
        if w == SYS + 0x1C: return self.lines() >> 16 | (self.lines() >> 11 & 1) << 16 | (self.lines() >> 7 & 1) << 17 | (self.lines() >> 3 & 1) << 18
        for s in range(self.nstk):
            if w == SYS + 0x44 + 16 * s:
                self.pass_time(self.slow)
                return self.pins[s] | self.seen_pins[s] << 16
        if w == UART: return (self.typed.pop(0) | 1 << 31 if low == 0 else self.typed[0]) if self.typed else 0
        if w == UART + 4: return int(bool(self.typed)) | int(self.uart_at - self.now < 15 * 100) << 1 | int(self.uart_at <= self.now) << 2
        if BUS <= w < BUS + (1 << 24):
            s = w >> 20 & 15
            if s in self.silent:
                self.pass_time(4096)
                raise Fault()
            if s in self.slots:
                self.pass_time(12 + self.slow)
                return self.slots[s].read(w & 0xFFFFF)
            return 0
        if not self.pkt: return None
        if w >> 30 == 1 and self.dumb.get((w >> 25 & 15, w >> 20 & 31)):
            self.dumb[w >> 25 & 15, w >> 20 & 31] -= 1
            self.pass_time(1 << 16)
            self.err |= 1 << 5
            raise Fault()
        if w == STATE: return sum(self.room(q) << q for q in range(3)) | 1 << 4
        if RX <= w < RX + 0x4C: return self.events[0][(w - RX) >> 2] if self.events else 0
        if w == PKT + 0xCC: return len(self.events)
        if w == ERR: return self.err
        if w == WATCH: return self.watch
        if PLACES <= w < PLACES + 0x800:
            x, y = w >> 2 & 15, w >> 6 & 31
            if (x, y) not in NODES: raise Fault()
            return sum(n << 8 * q for (i, j, q), n in self.places.items() if (i, j) == (x, y))
        if CNT <= w < CNT + 0x100: return self.counter(w - CNT >> 2)
        if w in (PKT + 0x50, SYNC, PKT + 0xDC): return 0
        if self.pkt and (w == XM and self.xm is None or w == YM and self.ym is None or PKT <= w < PKT + 0x48 and self.tx[w - PKT >> 2] is None): return 0xDEADBEEF
        return None

    def write(self, a, n, v):
        w = a & ~3
        self.pass_time(1)
        if w == TIMER + 0xBFF8 and n == 4: self.time0 = self.now - ((self.now - self.time0) >> 32 << 32 | v)
        if w == SYS + 0x10 and n == 4: self.wd0 = self.now
        if w == SYS + 0x14 and n == 4 and v == 0x600D: self.wd0 = self.now
        if w == SYS + 0x18 and n == 4:
            if v & 1: self.bark = False
            if v & 2: self.hang = False
        if w == SYS + 0x0C and n == 4 and v == 1: self.later(1, self.restart)
        for s in range(self.nstk):
            if w == SYS + 0x40 + 16 * s and n == 4:
                for h in self.on_pins: h(s, v)
        for s in range(self.nstk):
            if w == SYS + 0x44 + 16 * s and n == 4:
                self.seen_pins[s] &= ~(v >> 16 & 3)
                self.seen_pins[s] |= self.pins[s] >> 1 & 1
        if w == UART and a & 3 == 0:
            self.said.append(v & 0xFF)
            self.uart_at = max(self.uart_at, self.now) + 100
        if BUS <= a < BUS + (1 << 24):
            s = a >> 20 & 15
            if s in self.silent:
                self.pass_time(4096)
                raise Fault()
            self.pass_time(12 + self.slow)
            if s in self.slots:
                if n != 4: raise AssertionError(f"part of a word written to {a:08x}")
                self.slots[s].write(w & 0xFFFFF, v)
            return
        if self.pkt and n == 4:
            if w == PKT + 0xCC and self.events:
                e = self.events.pop(0)
                self.given_back.append((self.now, e[0] >> 4 & 15, e[0] >> 8 & 31, e[0] >> 13 & 1))
                for h in self.on_back: h(e[0] >> 4 & 15, e[0] >> 8 & 31)
                return
            if w == ERR: self.err &= ~v
            if w == WATCH: self.watch = v & 0x803FFFFF
            if PLACES <= w < PLACES + 0x800 and (w >> 2 & 15, w >> 6 & 31) in NODES:
                for (i, j, q) in list(self.places):
                    if (i, j) == (w >> 2 & 15, w >> 6 & 31): self.places[(i, j, q)] = v >> 8 * q & 31
                return
        return super().write(a, n, v)

    def restart(self):
        self.why |= 1
        if self.fast: self.hart.s.stop = 1
        self.reset()

    def send(self, v):
        kind, addr, far = v >> 28, v & 0x1FFFFFF, self.xm >> 31
        xm, ym = self.xm & 0x3FF, self.ym
        if legal(kind, addr, xm, ym, far) and kind == KIND["REC"]:
            t0 = self.now
            while not self.room(addr):
                self.pass_time(10)
                if self.now - t0 > 1 << 20:
                    self.err |= 1 << 4
                    raise Fault()
            self.waited += self.now - t0
            for x, y in targets(xm, ym):
                k = (x, y, addr)
                self.places[k] -= 1
                if self.auto_place and (x, y) not in self.stuck: self.later(self.r.randrange(*self.ack), lambda k=k: self.places.__setitem__(k, self.places[k] + 1))
        super().send(v)
        p = Pkt(kind, xm, ym, addr, self.tx[16] | self.tx[17] << 32, sum(t << 32 * i for i, t in enumerate(self.tx[:16])), far)
        self.sent[-1] = (self.now, p)
        for h in self.on_send: h(p)

    def event(self, words, addr=0):
        """An event has come in."""
        assert len(self.events) < 64, "the bench has sent more events than there are places"
        self.events.append(list(words) + [0] * (16 - len(words)) + [0, 0, 3 << 28 | addr])

    def set_pins(self, s, ready=1, cattrip=0, temp=0):
        was = self.pins[s]
        self.pins[s] = ready | cattrip << 1 | temp << 2
        if was & 1 and not ready: self.seen_pins[s] |= 2
        if cattrip: self.seen_pins[s] |= 1


def hexwords(path):
    return b"".join(int(l, 16).to_bytes(4, "little") for l in Path(path).read_text().split())


class Store:
    """Memory in a slot of the register bus."""
    line = 14

    def __init__(self, data): self.d = data
    def read(self, a): return int.from_bytes(self.d[a:a + 4].ljust(4, b"\0"), "little")
    def write(self, a, v): pass
    def irq(self): return False


def rom_tests(seed=1):
    os.environ.setdefault("WORK", "/tmp")
    from boot_image import FLAG, GO, SCRATCH, program
    r = random.Random(seed)
    rom = hexwords(Path(os.environ.get("FW", ROOT / "sw/ctl/out")) / "rom.hex")
    n = 0
    for die in (0, 1):
        for way in (0, 1, 2, 3):
            m, img = Machine(die, strap=way, wd=200000), program(r, 200)
            m.load(rom, img if way == 1 else None)
            if way == 2: m.hbm.write(die, 0, 0, img + bytes(-len(img) % 64))
            if way == 3: m.slots[15] = Store(img)
            if way == 0:
                m.run(lambda: b"waiting" in m.said and m.now > 700000, 2000000)
                assert not m.hang and not m.bark, "waiting for a loader is no fault"
                m.mem.write(RAM, img)
                m.reg[SCRATCH] = GO
            m.run(lambda: m.word(FLAG) == 0x600D, 400000)
            assert m.word(FLAG + 4) == die and m.said.endswith(b"#") and not m.hang and bytes(m.mem.r[0][2][:len(img)]) == img, m.said
            print(f"way {way}, die {die}: started after {m.now} instructions, says {bytes(m.said).decode()!r}")
            n += 1
    good = program(r, 60)
    cases = []
    for _ in range(25):
        x, k = bytearray(good), r.randrange(len(good))
        x[k] ^= 1 << r.randrange(8)
        cases.append((1, bytes(x), f"bit in byte {k:x}"))
    for z in (0, 4, 0x9C, 0x20000, 0x1FC04, len(good) - 4, len(good) + 4, len(good) + 1, 0xFFFFFFFC):
        x = bytearray(good)
        x[0x84:0x88] = z.to_bytes(4, "little")
        cases.append((1, bytes(x), f"length {z:x}"))
    x = bytearray(good)
    x[-8:-4], x[-4:] = x[-4:], x[-8:-4]
    cases += [(1, bytes(x), "two words changed places"), (1, b"", "no program"), (3, None, "silent register bus"), (2, b"", "nothing in HBM")] + [(w, good, "impossible way") for w in range(4, 16)]
    for way, x, what in cases:
        m = Machine(0, strap=way, wd=15000)
        m.load(rom, x or None)
        if x is None: m.silent.add(15)
        m.run(lambda: m.hang or m.word(FLAG) == 0x600D, 1000000)
        assert m.word(FLAG) != 0x600D, f"{what}: started all the same"
        assert m.hang and b"ctl: ok" not in m.said, (what, m.said)
        t = m.hung_at
        m.run(lambda: m.now > t + 20000, 100000)
        m.mem.write(RAM, good)                                                      # a loader helps
        m.reg[SCRATCH] = GO
        m.run(lambda: m.word(FLAG) == 0x600D, 400000)
        assert not m.hang, what
        n += 1
    print(f"{n} of {n} cases right, last words {bytes(m.said).decode(errors='replace')!r}")


if __name__ == "__main__":
    {"rom": rom_tests}[sys.argv[1]](int(os.environ.get("SEED", 1)))
