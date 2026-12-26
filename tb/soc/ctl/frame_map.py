"""The address map of the controller as a model: which access is allowed, what it reads. Written from docs/design/ctl.md. Values that only time decides are taken from the circuit
and looked at for plausibility. Used by check_isa.py through iss.Mem(regs=...)."""
import random

from iss import Fault

DM, ROM, TIMER, SYS, UART, RAM, PKT, CNT, NODE, BUS, HBM = 0x0, 0x02000000, 0x02040000, 0x03000000, 0x03001000, 0x10000000, 0x20000000, 0x23000000, 0x40000000, 0x30000000, 0x80000000


class Map:
    """Registers beside RAM and ROM. nstk: stacks whose pins hang here; pkt: with packet interface. packet: model of its registers or None (then this map refuses to say anything)."""

    def __init__(self, nstk=2, pkt=True, strap=0, uart_div=16, wd=0):
        self.nstk, self.pkt, self.strap, self.info = nstk, pkt, strap, {}
        self.reg = {SYS + 0x08: 0, SYS + 0x10: wd, UART + 0x8: uart_div, UART + 0xC: 0, TIMER: 0, TIMER + 0x4000: 0xFFFFFFFF, TIMER + 0x4004: 0xFFFFFFFF}
        for s in range(nstk): self.reg[SYS + 0x40 + 16 * s] = self.reg[SYS + 0x48 + 16 * s] = 0
        self.mask = {TIMER: 1, UART + 0x8: 0xFFFF, UART + 0xC: 3}
        for s in range(nstk): self.mask[SYS + 0x40 + 16 * s], self.mask[SYS + 0x48 + 16 * s] = 0x7F7, 0xF
        self.const = {SYS: 0x43544C01, SYS + 4: strap << 16 | 17 << 8 | nstk << 4 | int(pkt)}
        self.free = {TIMER + 0xBFF8, TIMER + 0xBFFC, SYS + 0x0C, SYS + 0x14, SYS + 0x18, SYS + 0x1C, UART, UART + 4} | {SYS + 0x44 + 16 * s for s in range(nstk)}     # read: anything
        self.bus = {}
        self.seen = {}
        self.shift = 0

    def note(self, what):
        self.seen[what] = self.seen.get(what, 0) + 1

    def has(self, a):
        return not (RAM <= a < RAM + 0x20000 or ROM <= a < ROM + 0x1000)

    def live_value(self):
        """What the circuit has read, moved to the part that is asked for (a load over the border of two words has two)."""
        return (self.info["rdv"] & 0xFFFFFFFF) >> self.shift

    def there(self, w):
        return w in self.reg or w in self.const or w in self.free

    def read(self, a, n):
        w, sh = a & ~3, 8 * (a & 3)
        m = (1 << 8 * n) - 1
        if 0x100 <= a < 0x1000:                                                  # memory of the debug module: may be read
            self.note("debug read")
            return self.live_value() & m
        if BUS <= a < BUS + (1 << 24):
            self.note("bus read")
            return self.bus.get(w, 0) >> sh & m
        if not self.there(w):
            self.note("hole read")
            raise Fault()
        self.note("register read")
        if w in self.const: return self.const[w] >> sh & m
        if w in self.reg: return self.reg[w] >> sh & m
        return self.live_value() & m

    def write(self, a, n, v):
        w, sh = a & ~3, 8 * (a & 3)
        if BUS <= a < BUS + (1 << 24):
            self.note("bus write")
            m = ((1 << 8 * n) - 1) << sh
            self.bus[w] = self.bus.get(w, 0) & ~m | v << sh & m
            return
        if w == UART and (a & 3) == 0:                                            # any size that has byte 0
            self.note("serial write")
            return
        if not self.there(w) or n != 4:
            self.note("part write" if self.there(w) else "hole write")
            raise Fault()
        self.note("register write")
        if w in self.reg: self.reg[w] = v & self.mask.get(w, 0xFFFFFFFF)


def program(seed, n, regs, done):
    """Loads and stores of every size to random places of the whole map: inside, at the borders, across them. Writes nothing into the memory of the debug module, does not restart and does not
    touch the watchdog (their own tests)."""
    r = random.Random(seed)
    places = sorted(set(regs.reg) | set(regs.const) | regs.free)
    quiet = {SYS + 0x0C, SYS + 0x10, SYS + 0x14, SYS + 0x18, TIMER, UART, UART + 8, UART + 0xC}
    edge = [0x0, 0xFC, 0x100, 0xFFC, 0x1000, ROM - 4, ROM, ROM + 0xFFC, ROM + 0x1000, TIMER - 4, TIMER + 0x3FFC, TIMER + 0x4008, TIMER + 0xBFF4, TIMER + 0xC000, TIMER + 0x10000, SYS - 4, SYS + 0x20, SYS + 0x3C, SYS + 0x4C, SYS + 0x5C, SYS + 0x60,
            SYS + 0x7C, SYS + 0x80, SYS + 0xFFC, SYS + 0x2000, UART + 0x10, UART + 0xFFC, UART + 0x1000, RAM - 4, RAM + 0x20000, RAM + 0x3FFFFFC, 0x1FFFFFFC, 0x20001000, 0x22FFFFFC, 0x24000000, BUS - 4, BUS, BUS + 0xFFFFFC, BUS + 0x1000000, 0x3FFFFFFC, 0x0FFFFFFC, 0x04000000]
    if not regs.pkt: edge += [PKT, PKT + 0x50, CNT, NODE, NODE + 0x3FFFFFFC, HBM, 0xFFFFFFFC]
    o = [".option norelax", ".globl _start", ".section .text", ".balign 256", "vec: .option push", ".option norvc"] + ["j trap"] + ["1: j 1b"] * 31 + [".option pop", "_start:", "la x5, vec", "csrw mtvec, x5", "csrsi 0x744, 8", f"li x3, {RAM + 0x18000}", "li x20, 0"]
    for _ in range(n):
        k = r.random()
        if k < 0.25: a = RAM + 0x18000 + r.randrange(0x4000 - 4)
        elif k < 0.32: a = r.choice([RAM + 0x7FFC, RAM + 0x8000, RAM + 0xFFFC, RAM + 0x10000, RAM + 0x17FFC]) + r.choice([0, 0, 1, 2, 3])            # borders of the banks, also single bytes: each bank has its own strobes
        elif k < 0.38: a = ROM + r.randrange(0x1000)
        elif k < 0.45: a = r.randrange(0x100, 0x1000)
        elif k < 0.70: a = r.choice(places) + r.choice([0, 0, 0, 0, 1, 2, 3])
        elif k < 0.85: a = BUS + (r.randrange(1 << 22) << 2 if r.random() < 0.2 else r.randrange(64) << 2) + r.choice([0, 0, 0, 1, 2, 3])
        else: a = r.choice(edge) + r.choice([0, 0, 0, 1, 2, 3])
        op = r.choice(["lw", "lw", "lh", "lhu", "lb", "lbu", "sw", "sw", "sh", "sb"])
        size = {"w": 4, "h": 2, "b": 1}[op[1]]
        words = {a & ~3, a + size - 1 & ~3}
        if op[0] == "s" and (any(0x0 <= w < 0x1000 for w in words) or words & quiet or any(RAM <= w < RAM + 0x18000 and w not in (RAM + 0x7FFC, RAM + 0x8000, RAM + 0xFFFC, RAM + 0x10000, RAM + 0x17FFC) for w in words)): op = {"sw": "lw", "sh": "lhu", "sb": "lbu"}[op]
        d, b, s = r.sample([6, 7, 8, 9, 10, 11, 12, 13, 14, 15], 3)
        off = r.randrange(-2048, 2048)
        o += [f"li x{b}, {a - off & 0xFFFFFFFF}", f"li x{s}, {r.choice([r.getrandbits(32), r.getrandbits(8), 0xFFFFFFFF, 0])}"]
        o += [f"{op} x{d if op[0] == 'l' else s}, {off}(x{b})"]
        for _ in range(r.randrange(3)): o += [f"add x{r.choice([6, 7, 8, 9])}, x{r.choice([10, 11, 12])}, x{r.choice([13, 14, 15])}"]          # results are used at once, or something else runs beside the access
        if r.random() < 0.3: o += [f"{r.choice(['sw', 'lw'])} x{r.choice([6, 7, 8, 9, 10])}, {4 * r.randrange(500)}(x3)"]
    o += [f"li x5, {done}", "li x6, 1", "sw x6, 0(x5)", "1: j 1b", ".balign 4", "trap: csrr x31, mcause", "csrr x30, mtval", "csrr x29, mepc", "addi x20, x20, 1", "lhu x28, 0(x29)", "andi x28, x28, 3", "addi x29, x29, 2", "li x27, 3", "bne x28, x27, 1f",
          "addi x29, x29, 2", "1: csrw mepc, x29", "mret"]
    return "\n".join(o) + "\n"
