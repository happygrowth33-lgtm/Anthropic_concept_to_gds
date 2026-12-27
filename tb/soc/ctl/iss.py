"""Model of a RISC-V hart, written from the instruction set manuals (unprivileged, privileged 1.11, bit manipulation 1.0, Zc 1.0, Smrnmi 1.0), not from the core.
RV32IMC + Zba Zbb Zbs Zbc Zbkb Zbkx + Zcb Zcmp + Zicsr + Zifencei, machine and user mode, vectored traps, no protection unit.

  h = Hart(mem, pc);  r = h.step()       executes one instruction, r tells what it did (class Did)
  h.pending(mip)                         cause of the interrupt that has to be taken now, or None;  h.take(cause) takes it
mem needs load(addr, size), store(addr, size, value) and fetch16(addr); each may raise Fault.
What the manuals leave open and this core decides (its documentation): mtvec is always vectored and aligned to 256 bytes, misaligned loads and stores are done by the circuit,
mtval is the address of the failing part of a load or store, the instruction word of an illegal one and 0 for everything else, fast interrupts 16 to 30 come first, the lowest number wins."""

M32 = 0xFFFFFFFF


class Fault(Exception):
    """An access that the bus refuses."""


class Trap(Exception):
    def __init__(self, cause, tval=0):
        self.cause, self.tval = cause, tval


class Did:
    __slots__ = ("pc", "insn", "size", "rd", "val", "mem", "mask", "wdata", "trap", "next", "writes", "stores", "volatile", "loads")

    def __init__(self, pc):
        self.pc, self.insn, self.size, self.rd, self.val, self.mem, self.mask, self.wdata, self.trap, self.volatile = pc, 0, 0, 0, 0, None, 0, 0, None, False
        self.writes, self.stores, self.loads = [], [], []


def s32(x):
    return x - (1 << 32) if x & 0x80000000 else x


def sx(x, bits):
    x &= (1 << bits) - 1
    return (x - (1 << bits)) & M32 if x >> (bits - 1) else x


class Mem:
    """Memory of bytes in regions [(base, size)], everything else is a fault. `volatile` regions are read from the circuit; `fixed` is a region that refuses writes.
    regs: a model of registers with has(addr), read(addr, size) and write(addr, size, value), which may raise Fault."""

    def __init__(self, regions, volatile=(), regs=None):
        self.r = [(b, n, bytearray(n)) for b, n in regions]
        self.vol, self.regs, self.fixed, self.shift = volatile, regs, (0, 0), 0

    def find(self, a, n):
        for b, size, d in self.r:
            if b <= a and a + n <= b + size:
                return d, a - b
        raise Fault()

    def load(self, a, n):
        if self.regs and self.regs.has(a):
            self.regs.shift = self.shift
            return self.regs.read(a, n)
        d, i = self.find(a, n)
        return int.from_bytes(d[i:i + n], "little")

    def store(self, a, n, v):
        if self.regs and self.regs.has(a): return self.regs.write(a, n, v)
        if self.fixed[0] <= a < self.fixed[0] + self.fixed[1]: raise Fault()
        d, i = self.find(a, n)
        d[i:i + n] = (v & ((1 << 8 * n) - 1)).to_bytes(n, "little")

    def fetch16(self, a):
        return self.load(a, 2)

    def is_volatile(self, a):
        return any(b <= a < b + n for b, n in self.vol)

    def write(self, a, data):
        d, i = self.find(a, len(data))
        d[i:i + len(data)] = data


def clmul(a, b):
    x = 0
    for i in range(32):
        if b >> i & 1:
            x ^= a << i
    return x


def alu(f3, f7, a, b):
    """OP: result, or None for an instruction that does not exist."""
    sh = b & 31
    if f7 == 0x00:
        return [lambda: a + b, lambda: a << sh, lambda: int(s32(a) < s32(b)), lambda: int(a < b), lambda: a ^ b, lambda: a >> sh, lambda: a | b, lambda: a & b][f3]() & M32
    if f7 == 0x20:
        return {0: lambda: a - b, 5: lambda: s32(a) >> sh, 4: lambda: a ^ ~b, 6: lambda: a | ~b, 7: lambda: a & ~b}[f3]() & M32 if f3 in (0, 4, 5, 6, 7) else None
    if f7 == 0x01:
        sa, sb = s32(a), s32(b)
        if f3 == 0: return a * b & M32
        if f3 == 1: return sa * sb >> 32 & M32
        if f3 == 2: return sa * b >> 32 & M32
        if f3 == 3: return a * b >> 32
        if f3 == 4: return M32 if b == 0 else (abs(sa) // abs(sb) * (1 if (sa < 0) == (sb < 0) else -1)) & M32
        if f3 == 5: return M32 if b == 0 else a // b
        if f3 == 6: return a if b == 0 else ((abs(sa) % abs(sb)) * (-1 if sa < 0 else 1)) & M32
        return a if b == 0 else a % b
    if f7 == 0x10 and f3 in (2, 4, 6):                                      # sh1add, sh2add, sh3add
        return ((a << f3 // 2) + b) & M32
    if f7 == 0x05:
        if f3 == 4: return a if s32(a) < s32(b) else b
        if f3 == 5: return min(a, b)
        if f3 == 6: return a if s32(a) > s32(b) else b
        if f3 == 7: return max(a, b)
    if f7 == 0x30 and f3 == 1: return (a << sh | a >> (32 - sh)) & M32 if sh else a
    if f7 == 0x30 and f3 == 5: return (a >> sh | a << (32 - sh)) & M32 if sh else a
    if f7 == 0x24 and f3 == 1: return a & ~(1 << sh) & M32
    if f7 == 0x24 and f3 == 5: return a >> sh & 1
    if f7 == 0x34 and f3 == 1: return a ^ 1 << sh
    if f7 == 0x14 and f3 == 1: return a | 1 << sh
    return None


def alu_full(f3, f7, a, b):
    """What only the full set of bit instructions has: Zbc, Zbkb, Zbkx."""
    if f7 == 0x05 and f3 == 1: return clmul(a, b) & M32
    if f7 == 0x05 and f3 == 3: return clmul(a, b) >> 32
    if f7 == 0x05 and f3 == 2: return clmul(a, b) >> 31 & M32
    if f7 == 0x04 and f3 == 4: return (a & 0xFFFF | b << 16) & M32          # pack
    if f7 == 0x04 and f3 == 7: return a & 0xFF | (b & 0xFF) << 8            # packh
    if f7 == 0x14 and f3 == 2:                                              # xperm4
        return sum((a >> 4 * (b >> 4 * i & 15) & 15 if (b >> 4 * i & 15) < 8 else 0) << 4 * i for i in range(8))
    if f7 == 0x14 and f3 == 4:                                              # xperm8
        return sum((a >> 8 * (b >> 8 * i & 255) & 255 if (b >> 8 * i & 255) < 4 else 0) << 8 * i for i in range(4))
    return None


def unary(f3, imm12, a, full):
    """OP-IMM with a shift amount or a function in the immediate."""
    f7, sh = imm12 >> 5, imm12 & 31
    if f3 == 1:
        if f7 == 0: return a << sh & M32
        if f7 == 0x24: return a & ~(1 << sh) & M32
        if f7 == 0x34: return a ^ 1 << sh
        if f7 == 0x14: return a | 1 << sh
        if imm12 == 0x600: return 32 - a.bit_length()
        if imm12 == 0x601: return 32 if a == 0 else (a & -a).bit_length() - 1
        if imm12 == 0x602: return a.bit_count()
        if imm12 == 0x604: return sx(a, 8)
        if imm12 == 0x605: return sx(a, 16)
        if imm12 == 0x08F and full: return sum((a >> i & 1) << 2 * i | (a >> 16 + i & 1) << 2 * i + 1 for i in range(16))     # zip
        return None
    if f7 == 0: return a >> sh
    if f7 == 0x20: return s32(a) >> sh & M32
    if f7 == 0x30: return (a >> sh | a << (32 - sh)) & M32 if sh else a
    if f7 == 0x24: return a >> sh & 1
    if imm12 == 0x698: return int.from_bytes(a.to_bytes(4, "little"), "big")
    if imm12 == 0x287: return sum((255 if a >> 8 * i & 255 else 0) << 8 * i for i in range(4))
    if imm12 == 0x687 and full: return sum((a >> (8 * i + 7 - j) & 1) << (8 * i + j) for i in range(4) for j in range(8))     # brev8
    if imm12 == 0x08F and full: return sum((a >> 2 * i & 1) << i | (a >> 2 * i + 1 & 1) << 16 + i for i in range(16))         # unzip
    return None


COUNTERS = {0xB00, 0xB02, 0xB80, 0xB82, 0xC00, 0xC02, 0xC80, 0xC82}


class Hart:
    def __init__(self, mem, pc, boot=None, hartid=0, full=False, zcb=True, zcmp=True, irq_mask=0x7FFF0888, const=None):
        self.mem, self.pc, self.x = mem, pc, [0] * 32
        self.mode, self.full, self.zcb, self.zcmp = 3, full, zcb, zcmp
        self.mie_mask = irq_mask
        self.csr = {0x300: 0x80, 0x304: 0, 0x305: ((boot or 0) & ~0xFF) | 1, 0x340: 0, 0x341: 0, 0x342: 0, 0x343: 0, 0x744: 0, 0x740: 0, 0x741: 0, 0x742: 0, 0x306: 0, 0x320: 0, 0xF14: hartid}
        self.const = const or {}                 # read-only registers whose value is taken from the documentation of the core
        self.seen = {}                           # how often every instruction was executed
        self.ask = None                          # called for values that only the circuit knows: ask("csr", n) or ask("load", addr)
        self.sleeping = False
        self.dcache = {}

    # -- traps -----------------------------------------------------------------------------------------------------------------------------------
    def pending(self, mip):
        """The interrupt that has to be taken before the next instruction, if any."""
        if not self.csr[0x744] >> 3 & 1 or not (self.mode < 3 or self.csr[0x300] >> 3 & 1):
            return None
        p = mip & self.csr[0x304]
        for i in list(range(16, 31)) + [11, 3, 7]:
            if p >> i & 1:
                return i
        return None

    def enter(self, cause, tval, pc, vector):
        st = self.csr[0x300]
        self.csr[0x300] = st & ~0x1888 | (st >> 3 & 1) << 7 | self.mode << 11
        self.csr[0x341], self.csr[0x342], self.csr[0x343] = pc, cause, tval
        self.mode = 3
        self.pc = (self.csr[0x305] & ~0xFF) + vector

    def take(self, i):
        self.enter(0x80000000 | i, 0, self.pc, 4 * i)

    # -- registers of the machine -----------------------------------------------------------------------------------------------------------------
    def csr_read(self, n):
        if n >> 8 & 3 > self.mode and not (n in (0xC00, 0xC02, 0xC80, 0xC82) and self.csr[0x306] >> (n & 31) & 1):
            raise Trap(2)
        if n in COUNTERS or n == 0x344 or n in self.const and self.const[n] is None:
            v = self.ask("csr", n)
            return v
        if n in self.const:
            return self.const[n]
        if n in self.csr:
            return self.csr[n]
        raise Trap(2)

    def csr_write(self, n, v):
        if n >> 10 == 3:
            raise Trap(2)
        if n == 0x300:
            mpp = v >> 11 & 3
            v = v & 0x00220088 | (mpp if mpp in (0, 3) else 3) << 11
        elif n == 0x304: v &= self.mie_mask
        elif n == 0x305: v = v & ~0xFF | 1
        elif n == 0x341: v &= ~1
        elif n == 0x342: v &= 0x8000001F
        elif n == 0x744: v = self.csr[n] & 8 | v & 0x1808 & 8 | self.csr[n] & 0x1800
        elif n in (0x306, 0x344, 0x320) or n in COUNTERS or n in self.const: return
        self.csr[n] = v

    # -- memory ---------------------------------------------------------------------------------------------------------------------------------------
    def load(self, a, n, d):
        a &= M32
        d.mem, d.mask = a, (1 << n) - 1
        if self.mem.is_volatile(a):
            d.volatile = True
            return self.ask("load", a) & ((1 << 8 * n) - 1)
        v, bad = 0, None
        for part, size, sh in parts(a, n):
            self.mem.shift = sh                                                    # which bits of the register this part gives: for values that are taken from the circuit
            try:
                v |= self.mem.load(part, size) << sh
            except Fault:
                if bad is None: bad = part if part == a else part & ~3
        if bad is not None:
            d.mask = 0
            raise Trap(5, bad)
        d.loads.append((a, n, v))
        return v

    def store(self, a, n, v, d):
        a &= M32
        v &= (1 << 8 * n) - 1
        d.mem, d.mask, d.wdata = a, (1 << n) - 1, v
        bad = None
        for part, size, sh in parts(a, n):                                         # this core sends the second part also when the first one ends with an error (ibex_load_store_unit, WAIT_RVALID_MIS); the architecture leaves it open
            try:
                self.mem.store(part, size, v >> sh)
            except Fault:
                if bad is None: bad = part if part == a else part & ~3
        if bad is not None:
            d.mask = 0
            raise Trap(7, bad)
        d.stores.append((a, n, v))

    # -- one instruction ----------------------------------------------------------------------------------------------------------------------------------
    def step(self):
        d = Did(self.pc)
        pc = self.pc
        try:
            try:
                lo = self.mem.fetch16(pc)
            except Fault:
                raise Trap(1, pc)
            if lo & 3 == 3:
                try:
                    insn = lo | self.mem.fetch16(pc + 2) << 16
                except Fault:
                    raise Trap(1, pc + 2)
                d.insn, d.size = insn, 4
                self.next = pc + 4 & M32
                self.run32(insn, d)
            else:
                d.insn, d.size = lo, 2
                self.next = pc + 2 & M32
                self.run16(lo, d)
            self.pc = self.next
        except Trap as t:
            d.trap = t.cause
            tval = d.insn if t.cause == 2 else t.tval
            d.rd, d.val, d.writes = 0, 0, []
            self.enter(t.cause, tval, pc, 0)
        d.next = self.pc
        return d

    def count(self, name):
        self.seen[name] = self.seen.get(name, 0) + 1

    def wr(self, rd, v, d):
        v &= M32
        if rd:
            self.x[rd] = v
            d.rd, d.val = rd, v
            d.writes.append((rd, v))

    def run32(self, i, d):
        op, rd, f3, rs1, rs2, f7 = i & 0x7F, i >> 7 & 31, i >> 12 & 7, i >> 15 & 31, i >> 20 & 31, i >> 25
        x, a = self.x, self.x[rs1]
        if op == 0x33:
            v = alu(f3, f7, a, x[rs2])
            if v is None and self.full:
                v = alu_full(f3, f7, a, x[rs2])
            if v is None and f7 == 4 and f3 == 4 and rs2 == 0:                          # zext.h is a pack with x0
                v = a & 0xFFFF
            if v is None: raise Trap(2)
            self.count(f"op {f7:02x} {f3}")
            return self.wr(rd, v, d)
        if op == 0x13:
            imm = sx(i >> 20, 12)
            if f3 in (1, 5):
                v = unary(f3, i >> 20, a, self.full)
                if v is None: raise Trap(2)
                self.count(f"imm {f3} {i >> 25:02x}" + (f" {rs2}" if i >> 25 == 0x30 and f3 == 1 else ""))
            else:
                v = [a + imm, 0, int(s32(a) < s32(imm)), int(a < imm), a ^ imm, 0, a | imm, a & imm][f3]
                self.count(f"imm {f3}")
            return self.wr(rd, v, d)
        if op == 0x03:
            if f3 not in (0, 1, 2, 4, 5): raise Trap(2)
            n = 1 << (f3 & 3)
            self.count(f"load {f3}")
            v = self.load(a + sx(i >> 20, 12), n, d)
            return self.wr(rd, sx(v, 8 * n) if f3 < 2 else v, d)
        if op == 0x23:
            if f3 > 2: raise Trap(2)
            self.count(f"store {f3}")
            return self.store(a + sx(i >> 25 << 5 | rd, 12), 1 << f3, x[rs2], d)
        if op == 0x63:
            b = x[rs2]
            if f3 in (2, 3): raise Trap(2)
            t = [a == b, a != b, 0, 0, s32(a) < s32(b), s32(a) >= s32(b), a < b, a >= b][f3]
            self.count(f"branch {f3} {'taken' if t else 'not'}")
            if t:
                self.next = d.pc + sx(i >> 31 << 12 | (i >> 7 & 1) << 11 | (i >> 25 & 63) << 5 | (i >> 8 & 15) << 1, 13) & M32
            return
        if op == 0x37:
            self.count("lui")
            return self.wr(rd, i & 0xFFFFF000, d)
        if op == 0x17:
            self.count("auipc")
            return self.wr(rd, d.pc + (i & 0xFFFFF000), d)
        if op == 0x6F:
            self.count("jal")
            n = self.next
            self.next = d.pc + sx(i >> 31 << 20 | (i >> 12 & 255) << 12 | (i >> 20 & 1) << 11 | (i >> 21 & 1023) << 1, 21) & M32
            return self.wr(rd, n, d)
        if op == 0x67:
            if f3: raise Trap(2)
            self.count("jalr")
            n = self.next
            self.next = a + sx(i >> 20, 12) & M32 & ~1
            return self.wr(rd, n, d)
        if op == 0x0F:
            if f3 > 1: raise Trap(2)
            self.count("fence" if f3 == 0 else "fence.i")
            return
        if op == 0x73:
            return self.system(i, rd, f3, rs1, d)
        raise Trap(2)

    def system(self, i, rd, f3, rs1, d):
        if f3 == 0:
            if rd or rs1: raise Trap(2)
            n = i >> 20
            if n == 0:
                self.count("ecall")
                raise Trap(11 if self.mode == 3 else 8)
            if n == 1:
                self.count("ebreak")
                raise Trap(3)
            if n == 0x302 and self.mode == 3:
                st = self.csr[0x300]
                self.count("mret")
                self.mode = st >> 11 & 3
                self.csr[0x300] = st & ~0x1888 | (st >> 7 & 1) << 3 | 0x80 | 0
                if self.mode != 3: self.csr[0x300] &= ~0x20000
                self.next = self.csr[0x341]
                return
            if n == 0x105 and (self.mode == 3 or not self.csr[0x300] >> 21 & 1):
                self.count("wfi")
                return
            raise Trap(2)
        if f3 == 4: raise Trap(2)
        n, v = i >> 20, self.x[rs1] if f3 < 4 else rs1
        self.count(f"csr {f3}")
        write = f3 & 3 == 1 or rs1 != 0
        if write and n >> 10 == 3: raise Trap(2)
        old = self.csr_read(n)
        if write:
            self.csr_write(n, v if f3 & 3 == 1 else old | v if f3 & 3 == 2 else old & ~v & M32)
        self.wr(rd, old, d)

    # -- compressed --------------------------------------------------------------------------------------------------------------------------------------------
    def run16(self, i, d):
        q, f3, x = i & 3, i >> 13, self.x
        rd, rs2, rdq, rs1q = i >> 7 & 31, i >> 2 & 31, 8 + (i >> 2 & 7), 8 + (i >> 7 & 7)
        name = f"c{q} {f3}"
        if q == 0:
            if f3 == 0:
                imm = (i >> 11 & 3) << 4 | (i >> 7 & 15) << 6 | (i >> 6 & 1) << 2 | (i >> 5 & 1) << 3
                if imm == 0: raise Trap(2)
                self.count(name)
                return self.wr(rdq, x[2] + imm, d)
            off = (i >> 10 & 7) << 3 | (i >> 6 & 1) << 2 | (i >> 5 & 1) << 6
            if f3 == 2:
                self.count(name)
                return self.wr(rdq, self.load(x[rs1q] + off, 4, d), d)
            if f3 == 6:
                self.count(name)
                return self.store(x[rs1q] + off, 4, x[rdq], d)
            if f3 == 4 and self.zcb and not i >> 12 & 1:
                k, b6, b5 = i >> 10 & 3, i >> 6 & 1, i >> 5 & 1
                self.count(f"zcb {k}{b6 if k & 1 else ''}")
                if k == 0: return self.wr(rdq, self.load(x[rs1q] + (b5 << 1 | b6), 1, d), d)
                if k == 1:
                    v = self.load(x[rs1q] + (b5 << 1), 2, d)
                    return self.wr(rdq, sx(v, 16) if b6 else v, d)
                if k == 2: return self.store(x[rs1q] + (b5 << 1 | b6), 1, x[rdq], d)
                if not b6: return self.store(x[rs1q] + (b5 << 1), 2, x[rdq], d)
            raise Trap(2)
        if q == 1:
            imm = sx((i >> 12 & 1) << 5 | rs2, 6)
            if f3 == 0:
                self.count(name)
                return self.wr(rd, x[rd] + imm, d)
            if f3 in (1, 5):
                t = sx((i >> 12 & 1) << 11 | (i >> 11 & 1) << 4 | (i >> 9 & 3) << 8 | (i >> 8 & 1) << 10 | (i >> 7 & 1) << 6 | (i >> 6 & 1) << 7 | (i >> 3 & 7) << 1 | (i >> 2 & 1) << 5, 12)
                self.count(name)
                n = self.next
                self.next = d.pc + t & M32
                return self.wr(1, n, d) if f3 == 1 else None
            if f3 == 2:
                self.count(name)
                return self.wr(rd, imm, d)
            if f3 == 3:
                if imm == 0: raise Trap(2)
                if rd == 2:
                    self.count(name + " sp")
                    return self.wr(2, x[2] + sx((i >> 12 & 1) << 9 | (i >> 6 & 1) << 4 | (i >> 5 & 1) << 6 | (i >> 3 & 3) << 7 | (i >> 2 & 1) << 5, 10), d)
                self.count(name)
                return self.wr(rd, imm << 12, d)
            if f3 == 4:
                k, a, b = i >> 10 & 3, x[rs1q], x[rdq]
                if k < 2:
                    if i >> 12 & 1: raise Trap(2)
                    self.count(f"{name} {k}")
                    return self.wr(rs1q, a >> rs2 if k == 0 else s32(a) >> rs2, d)
                if k == 2:
                    self.count(f"{name} {k}")
                    return self.wr(rs1q, a & imm, d)
                j = i >> 5 & 3
                if not i >> 12 & 1:
                    self.count(f"{name} 3 {j}")
                    return self.wr(rs1q, [a - b, a ^ b, a | b, a & b][j], d)
                if self.zcb and j == 2:
                    self.count("zcb mul")
                    return self.wr(rs1q, a * b, d)
                if self.zcb and j == 3:
                    u = i >> 2 & 7
                    r = {0: a & 255, 1: sx(a, 8), 2: a & 0xFFFF, 3: sx(a, 16), 5: ~a}.get(u)
                    if r is None: raise Trap(2)
                    self.count(f"zcb u{u}")
                    return self.wr(rs1q, r, d)
                raise Trap(2)
            off = sx((i >> 12 & 1) << 8 | (i >> 10 & 3) << 3 | (i >> 5 & 3) << 6 | (i >> 3 & 3) << 1 | (i >> 2 & 1) << 5, 9)
            t = (x[rs1q] == 0) == (f3 == 6)
            self.count(f"{name} {'taken' if t else 'not'}")
            if t: self.next = d.pc + off & M32
            return
        if f3 == 0:
            if i >> 12 & 1: raise Trap(2)
            self.count(name)
            return self.wr(rd, x[rd] << rs2, d)
        if f3 == 2:
            if rd == 0: raise Trap(2)
            self.count(name)
            return self.wr(rd, self.load(x[2] + ((i >> 12 & 1) << 5 | (i >> 4 & 7) << 2 | (i >> 2 & 3) << 6), 4, d), d)
        if f3 == 6:
            self.count(name)
            return self.store(x[2] + ((i >> 9 & 15) << 2 | (i >> 7 & 3) << 6), 4, x[rs2], d)
        if f3 == 4:
            if not i >> 12 & 1:
                if rs2 == 0:
                    if rd == 0: raise Trap(2)
                    self.count(name + " jr")
                    self.next = x[rd] & ~1
                    return
                self.count(name + " mv")
                return self.wr(rd, x[rs2], d)
            if rs2 == 0:
                if rd == 0:
                    self.count("c.ebreak")
                    raise Trap(3)
                self.count(name + " jalr")
                n = self.next
                self.next = x[rd] & ~1
                return self.wr(1, n, d)
            self.count(name + " add")
            return self.wr(rd, x[rd] + x[rs2], d)
        if f3 == 5 and self.zcmp:
            return self.zcmp_run(i, d)
        raise Trap(2)

    def zcmp_run(self, i, d):
        """Push, pop, double move: several registers in one instruction. The effects stand in d.writes, d.stores and d.loads."""
        x, k = self.x, i >> 8 & 31
        if k >> 2 == 3 and i >> 5 & 1:                                                    # 011 r1 x1 r2: moves
            s = lambda r: 8 + r if r < 2 else 16 + r
            r1, r2 = s(i >> 7 & 7), s(i >> 2 & 7)
            if i >> 6 & 1:
                self.count("cm.mva01s")
                a, b = x[r1], x[r2]
                self.wr(10, a, d)
                return self.wr(11, b, d)
            if r1 == r2: raise Trap(2)
            self.count("cm.mvsa01")
            a, b = x[10], x[11]
            self.wr(r1, a, d)
            return self.wr(r2, b, d)
        if k not in (0x18, 0x1A, 0x1C, 0x1E) or i >> 4 & 15 < 4: raise Trap(2)
        rl = i >> 4 & 15
        regs = [1] + [8, 9, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27][:12 if rl == 15 else rl - 4]
        adj = (16 if rl < 8 else 32 if rl < 12 else 48 if rl < 15 else 64) + 16 * (i >> 2 & 3)
        self.count(["cm.push", "cm.pop", "cm.popretz", "cm.popret"][(k >> 1) & 3] + f" {rl}")
        if k == 0x18:
            a = x[2] - 4
            for r in reversed(regs):
                self.store(a, 4, x[r], d)
                a -= 4
            return self.wr(2, x[2] - adj, d)
        a, got = x[2] + adj - 4, []
        for r in reversed(regs):
            got.append((r, self.load(a, 4, d)))
            a -= 4
        sp = x[2] + adj
        for r, v in got:
            self.wr(r, v, d)
        if k == 0x1C: self.wr(10, 0, d)
        self.wr(2, sp, d)
        if k >= 0x1C: self.next = x[1] & ~1


def parts(a, n):
    """A load or store over the border of a word is done in two parts: (address, bytes, shift)."""
    k = 4 - (a & 3)
    return [(a, n, 0)] if n <= k else [(a, k, 0), (a + k & M32, n - k, 8 * k)]
