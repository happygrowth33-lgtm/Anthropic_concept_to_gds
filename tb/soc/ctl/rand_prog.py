"""Random programs for the processor, as assembler text for clang. Every class of instruction, traps of every kind, interrupts at any time; a program always ends.

Registers: x3 (gp) = middle of the data area, x4 (tp) = counter of the running loop, x2 = stack inside the data area, all others carry random numbers. x8, x9 are pointers now and then.
Memory: code at `code`, data area of 4 KiB at `data` (pointers stay inside), log of the traps behind it (`log`), devices only where the caller says so."""
import random

ALL = [r for r in range(1, 32) if r not in (2, 3, 4)]
LOW = [r for r in range(8, 16)]
OPS3 = "add sub sll slt sltu xor srl sra or and mul mulh mulhsu mulhu div divu rem remu".split()
BIT3 = "sh1add sh2add sh3add andn orn xnor min minu max maxu rol ror bclr bext binv bset".split()
FULL3 = "clmul clmulh clmulr pack packh xperm4 xperm8".split()
IMMS = "addi slti sltiu xori ori andi".split()
SHI = "slli srli srai".split()
BITI = "rori bclri bexti binvi bseti".split()
BIT1 = "clz ctz cpop sext.b sext.h zext.h rev8 orc.b".split()
FULL1 = "brev8 zip unzip".split()
CORNER = [0, 1, 2, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, 0xFFFF8000, 0x8000, 0xFF, 0x80, 0xAAAAAAAA, 0x55555555, 31, 32, 33]
# words that no RV32 core with these extensions may accept
BAD = [0x00000000, 0xFFFFFFFF, 0x0000007F, 0x00003003, 0x00006003, 0x00007003, 0x00003023, 0x00002063, 0x00003063, 0x00001067, 0x0000200F, 0x02001013, 0x02005013, 0xFE000033, 0x40001033, 0x40002033,
       0x00004073, 0x10200073, 0x30200073 | 0x80, 0x00200073, 0x00007007, 0x00002007, 0x00002027, 0x0000202F, 0x00000053, 0x0000003B, 0x0000001B, 0x7C101073 & 0 | 0xC0001073, 0x60301013, 0x60301013 | 4 << 20,
       0x08001033, 0x20001033, 0x20000033, 0x0000605B, 0x0000400B]
BAD16 = [0x0000, 0x8000 | 0x2000 * 0 | 0x0800 | 0x0400, 0x4000 | 2, 0x6001 | 0 << 7, 0x2000, 0x6000, 0xA000, 0xE000, 0x9C41, 0x9C1D | 0x0000, 0x8002, 0x1002, 0x6101]


class Prog:
    """n: number of random pieces. holes: addresses that the bus refuses. ack: (address, lines) of the register whose bits switch the interrupt lines of the bench off. user: some pieces run in user mode."""

    def __init__(self, seed, n, data, log, holes=(), ack=None, full=False, zcmp=True, done=None, bits=True, csr=True, traps=True, wfi=False):
        self.r, self.n, self.data, self.log, self.holes, self.ack = random.Random(seed), n, data, log, holes, ack
        self.full, self.zcmp, self.done, self.bits, self.csr, self.traps, self.wfi = full, zcmp, done, bits, csr, traps, wfi
        self.out, self.lab = [], 0

    def new(self):
        self.lab += 1
        return f"L{self.lab}"

    def p(self, *a):
        self.out.extend(a)

    def val(self):
        r = self.r
        return r.choice([lambda: r.choice(CORNER), lambda: r.getrandbits(32), lambda: r.getrandbits(8), lambda: (-r.getrandbits(8)) & 0xFFFFFFFF, lambda: 1 << r.randrange(32)])()

    def one(self, avoid=()):
        """One instruction without a jump."""
        r = self.r
        regs = [q for q in ALL if q not in avoid]
        rd = r.choice(regs + [0] * 1)
        low = [q for q in LOW if q not in avoid] or [8]
        a, b = r.choice(ALL + [0, 3]), r.choice(ALL + [0])
        k = r.random()
        if k < 0.10:                                             # short forms: the assembler takes them when it can
            q, s = r.choice(low), r.choice(LOW)
            c = r.choice(["add {0}, {0}, {1}", "sub {0}, {0}, {1}", "xor {0}, {0}, {1}", "or {0}, {0}, {1}", "and {0}, {0}, {1}", "mv {0}, {1}", "addi {0}, {0}, {2}", "li {0}, {2}", "andi {0}, {0}, {2}", "srli {0}, {0}, {3}",
                          "srai {0}, {0}, {3}", "slli {0}, {0}, {3}", "lui {0}, {4}", "addi {0}, sp, {5}", "mul {0}, {0}, {1}", "zext.b {0}, {0}", "sext.b {0}, {0}", "sext.h {0}, {0}", "zext.h {0}, {0}", "not {0}, {0}"])
            return c.format(f"x{q}", f"x{s}", r.randrange(-32, 32), r.randrange(1, 32), r.choice([r.randrange(1, 32), 0xFFFFF - r.randrange(31)]), 4 * r.randrange(1, 256))
        if k < 0.34:
            return f"{r.choice(OPS3)} x{rd}, x{a}, x{b}"
        if k < 0.50 and self.bits:
            return f"{r.choice(BIT3 + (FULL3 if self.full else []))} x{rd}, x{a}, x{b}"
        if k < 0.60:
            return f"{r.choice(IMMS)} x{rd}, x{a}, {r.randrange(-2048, 2048)}"
        if k < 0.70:
            return f"{r.choice(SHI + (BITI if self.bits else []))} x{rd}, x{a}, {r.randrange(32)}"
        if k < 0.78 and self.bits:
            return f"{r.choice(BIT1 + (FULL1 if self.full else []))} x{rd}, x{a}"
        if k < 0.82:
            return f"lui x{rd}, {r.getrandbits(20)}"
        if k < 0.85:
            return f"auipc x{rd}, {r.getrandbits(20)}"
        if k < 0.93 and rd:
            return f"li x{rd}, {self.val()}"
        n, op = r.choice([(1, "lb"), (1, "lbu"), (2, "lh"), (2, "lhu"), (4, "lw"), (1, "sb"), (2, "sh"), (4, "sw")])
        return f"{op} x{rd if op[0] == 'l' else b}, {r.randrange(-2040, 2036)}(x3)"

    def piece(self, depth=0):
        r, k = self.r, self.r.random()
        if k < 0.42:
            for _ in range(r.randrange(1, 5)): self.p(self.one())
        elif k < 0.56:                                           # memory over pointers of the short forms, also over the border of a word
            q = r.choice([8, 9])
            self.p(f"addi x{q}, x3, {r.randrange(-1024, 1024)}")
            for _ in range(r.randrange(1, 6)):
                v, op = r.choice([z for z in LOW if z != q]), r.choice(["lw", "sw", "lw", "sw", "lh", "lhu", "sh", "lb", "lbu", "sb"])
                step = {"w": 4, "h": 2, "b": 1}[op[1]]
                off = r.choice([step * r.randrange(4), r.randrange(0, 124), r.randrange(-900, 900)])
                self.p(f"{op} x{v}, {off}(x{q})")
        elif k < 0.68:                                           # branch forward, taken or not
            t = self.new()
            self.p(f"{r.choice(['beq', 'bne', 'blt', 'bge', 'bltu', 'bgeu'])} x{r.choice(ALL + [0])}, x{r.choice(ALL + [0])}, {t}") if r.random() < 0.7 else self.p(f"{r.choice(['beqz', 'bnez'])} x{r.choice(LOW)}, {t}")
            for _ in range(r.randrange(1, 5)): self.p(self.one())
            self.p(f"{t}:")
        elif k < 0.75 and depth == 0:                            # loop
            t = self.new()
            self.p(f"li x4, {r.randrange(1, 9)}", f"{t}:")
            for _ in range(r.randrange(1, 3)): self.piece(1)
            self.p("addi x4, x4, -1", f"bnez x4, {t}")
        elif k < 0.82:                                           # calls: near, over a register, back
            f, t = self.new(), self.new()
            way = r.randrange(4)
            if way == 0: self.p(f"jal ra, {f}")
            elif way == 1: self.p(f"la x5, {f}", "jalr ra, 0(x5)")
            elif way == 2: self.p(f"la x5, {f}+7", "jalr x6, -6(x5)", )
            else: self.p(f"la x7, {f}", "c.jalr x7")
            self.p(f"j {t}", f"{f}:")
            self.p(self.one(avoid=(1, 6)))
            self.p("ret" if way != 2 else "jr x6", f"{t}:")
        elif k < 0.88 and self.zcmp:                             # push and pop, double moves
            w = r.randrange(5)
            base = "sp"
            self.p(f"addi {base}, x3, {16 * r.randrange(-20, 20)}")
            regs = r.choice(["{ra}", "{ra, s0}"] + ["{ra, s0-s%d}" % i for i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 11)])
            n = 1 if regs == "{ra}" else 2 if regs == "{ra, s0}" else 13 if "s11" in regs else int(regs.split("-s")[1][:-1]) + 2
            adj = (4 * n + 15) // 16 * 16 + 16 * r.randrange(4)
            if w < 3:
                self.p(f"cm.push {regs}, -{adj}")
                for _ in range(r.randrange(3)): self.p(self.one())
                self.p(f"cm.pop {regs}, {adj}")
            elif w == 3:
                f, t = self.new(), self.new()
                self.p(f"jal ra, {f}", f"j {t}", f"{f}:", f"cm.push {regs}, -{adj}")
                for _ in range(r.randrange(3)): self.p(self.one())
                self.p(f"cm.{r.choice(['popret', 'popretz'])} {regs}, {adj}", f"{t}:")
            else:
                s = r.sample("s0 s1 s2 s3 s4 s5 s6 s7".split(), 2)
                self.p(f"cm.mvsa01 {s[0]}, {s[1]}" if r.random() < 0.5 else f"cm.mva01s {s[0]}, {s[1]}")
        elif k < 0.93 and self.csr:
            n = r.choice(["mscratch", "mepc", "mtval", "mcause", "mhartid", "mstatus", "mie", "mtvec", "0x744"])
            rd, rs = r.choice(ALL + [0]), r.choice(ALL)
            if n in ("mscratch",):
                self.p(r.choice([f"csrrw x{rd}, {n}, x{rs}", f"csrrs x{rd}, {n}, x{rs}", f"csrrc x{rd}, {n}, x{rs}", f"csrrwi x{rd}, {n}, {r.randrange(32)}", f"csrrsi x{rd}, {n}, {r.randrange(32)}", f"csrrci x{rd}, {n}, {r.randrange(32)}"]))
            elif n == "mie":
                self.p(f"li x{rs}, {r.getrandbits(32)}", f"csrw mie, x{rs}", f"csrr x{rd}, mie")
            elif n == "mstatus" and r.random() < 0.5:
                self.p(r.choice(["csrci mstatus, 8", "csrsi mstatus, 8"]))
                if r.random() < 0.7: self.p("nop", "csrsi mstatus, 8")
            else:
                self.p(f"csrr x{rd}, {n}")
        elif k < 0.98 and self.traps:
            w = r.randrange(6)
            if w == 0: self.p("ecall")
            elif w == 1: self.p(r.choice([".4byte 0x00100073", "c.ebreak"]))
            elif w == 2: self.p(f".4byte {r.choice(BAD)}" if r.random() < 0.7 else f".2byte {r.choice(BAD16)}")
            elif w == 3 and self.holes:
                h = r.choice(self.holes) + r.randrange(-2, 60)
                self.p(f"li x5, {h & 0xFFFFFFFF}", f"{r.choice(['lw', 'lh', 'lbu', 'sw', 'sh', 'sb'])} x{r.choice([6, 7, 10])}, 0(x5)")
            elif w == 4 and self.holes:                          # jump into a hole: the handler goes back to the address in x31
                t = self.new()
                self.p(f"la x31, {t}", f"li x5, {r.choice(self.holes)}", "jr x5", f"{t}:")
            else:
                self.p(f"csrr x{r.choice(ALL)}, {r.choice(['0x7ff', '0x123', '0xfff', '0x180', '0x001'])}")
        elif self.wfi and k < 0.985:
            self.p("wfi")
        else:
            self.p(f"fence" if r.random() < 0.5 else "fence.i")

    def text(self):
        r, d = self.r, self.data
        o = [".option norelax", ".globl _start", ".section .text", ".balign 256", "vec:", ".option push", ".option norvc", "j trap"] + [f"j irq" for i in range(1, 32)] + [".option pop", "_start:"]
        o += ["la x5, vec", "csrw mtvec, x5", "csrsi 0x744, 8", f"li x3, {d + 2048}", f"li x2, {d + 2048}", f"li x5, {self.log}", "la x6, logp", "sw x5, 0(x6)", "csrw mscratch, x0"]
        if self.ack: o += [f"li x5, {self.ack[1]}", "csrw mie, x5"]
        for q in ALL + [4]: o.append(f"li x{q}, {self.val()}")
        o += ["csrsi mstatus, 8"]
        self.out = []
        for _ in range(self.n): self.piece()
        # the end: all registers into the log, then the flag
        end = ["csrci mstatus, 8", "la x31, regs"] + [f"sw x{q}, {4 * q}(x31)" for q in range(31)]
        if self.done: end += [f"li x5, {self.done}", "li x6, 1", "sw x6, 0(x5)"]
        end += ["1: j 1b"]
        # trap: writes cause, value, pc and the cause's instruction length into the log, steps over the instruction (a fetch from a hole goes on at x31)
        trap = [".balign 4", "trap:", "sw x5, save, x4x" if False else "csrrw x5, mscratch, x5", "la x5, save", "sw x6, 0(x5)", "sw x7, 4(x5)", "sw x28, 8(x5)", "csrr x6, mcause", "la x5, logp", "lw x7, 0(x5)", "sw x6, 0(x7)",
                "csrr x28, mtval", "sw x28, 4(x7)", "csrr x28, mepc", "sw x28, 8(x7)", "csrr x28, mstatus", "sw x28, 12(x7)", f"li x28, {self.log + 4096 - 16}", "addi x7, x7, 16", "bltu x7, x28, 1f", f"li x7, {self.log}", "1:", "sw x7, 0(x5)",
                "li x7, 1", "beq x6, x7, 3f", "csrr x6, mepc", "lhu x7, 0(x6)", "andi x7, x7, 3", "addi x6, x6, 2", "li x28, 3", "bne x7, x28, 2f", "addi x6, x6, 2", "2: csrw mepc, x6", "j 4f", "3: csrw mepc, x31", "4:",
                "la x5, save", "lw x6, 0(x5)", "lw x7, 4(x5)", "lw x28, 8(x5)", "csrrw x5, mscratch, x5", "mret"]
        irq = [".balign 4", "irq:"]
        if self.ack:
            irq += ["csrrw x5, mscratch, x5", "la x5, save", "sw x6, 12(x5)", "sw x7, 16(x5)", "csrr x6, mcause", "li x7, 1", "sll x7, x7, x6", f"li x6, {self.ack[0]}", "sw x7, 0(x6)",
                    "la x6, irqs", "lw x7, 0(x6)", "addi x7, x7, 1", "sw x7, 0(x6)", "lw x6, 12(x5)", "lw x7, 16(x5)", "csrrw x5, mscratch, x5"]
        irq += ["mret"]
        data = [".section .data", ".balign 4", "save: .fill 8, 4, 0", "logp: .word 0", "irqs: .word 0", ".globl regs", "regs: .fill 32, 4, 0"]
        return "\n".join(o + self.out + end + trap + irq + data) + "\n"
