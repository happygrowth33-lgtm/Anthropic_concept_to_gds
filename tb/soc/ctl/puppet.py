"""A small program on the processor that does what Python writes into a list in the RAM: loads, stores, registers of the machine, sleep, calls. Every access reports its value,
its fault and its cycles; every interrupt is written down with its time and its line is switched off in `mie`, so that a level is seen once.

  p = Puppet(b);  await p.start()
  v, cause, cycles = await p.do("lw", addr)            one access;  await p.run([(op, addr, value), ...]) a list, as fast as the program can
  p.irqs()                                             [(cause, cycle counter)] since the last call"""
import os

from cocotb.triggers import ValueChange, with_timeout, SimTimeoutError

from tools import link

RAM = 0x10000000
CMD, IRQ, BOX, N = RAM + 0x10000, RAM + 0x14000, RAM + 0x1FFF8, 1024
OPS = ["", "lw", "lh", "lhu", "lb", "lbu", "sw", "sh", "sb", "mie", "ie", "wfi", "call", "ecall", "mip", "nmi", "copy"]

ASM = f"""
.option norelax
.option norvc
.globl _start
.section .text
.balign 256
vec:
    j trap
.rept 30
    j irq
.endr
    j nmi
.org 0x80
_start:
    la t0, vec
    csrw mtvec, t0
    csrsi 0x744, 8
    li s0, {CMD}
    li s1, {BOX}
    li s2, {CMD + 16 * N}
    li s3, {IRQ}
    li s4, {IRQ + 8 * 1024}
    li s5, 0x7FFF0888
    li sp, {RAM + 0x1F000}
    sw zero, 0(s1)
main:
    lw a0, 0(s0)
    beqz a0, main
    lw a1, 4(s0)
    lw a2, 8(s0)
    la t1, table
    slli a0, a0, 2
    add t1, t1, a0
    lw t1, 0(t1)
    li a5, 0
    csrr a6, mcycle
    jr t1
o_lw:   lw a2, 0(a1)
    j done
o_lh:   lh a2, 0(a1)
    j done
o_lhu:  lhu a2, 0(a1)
    j done
o_lb:   lb a2, 0(a1)
    j done
o_lbu:  lbu a2, 0(a1)
    j done
o_sw:   sw a2, 0(a1)
    j done
o_sh:   sh a2, 0(a1)
    j done
o_sb:   sb a2, 0(a1)
    j done
o_mie:  csrw mie, a2
    j done
o_ie:   csrw mstatus, a2
    j done
o_wfi:  wfi
    j done
o_call: jalr ra, 0(a1)
    j done
o_ecall: ecall
    j done
o_mip:  csrr a2, mip
    j done
o_nmi:  csrw 0x744, a2
    j done
o_copy: lw t0, 0(a1)
    lw t1, 4(a1)
    sw t0, 0(a2)
    sw t1, 4(a2)
    j done
done:
    csrr a7, mcycle
    sub a7, a7, a6
    sw a7, 4(s0)
    sw a2, 8(s0)
    sw a5, 12(s0)
    sw zero, 0(s0)
    sw s0, 0(s1)
    addi s0, s0, 16
    bltu s0, s2, main
    li s0, {CMD}
    j main
trap:
    csrr a5, mcause
    ori a5, a5, 0x100
    csrr t0, mepc
    addi t0, t0, 4
    csrw mepc, t0
    mret
irq:
    csrr t3, mcycle
    csrr t4, mcause
    sw t4, 0(s3)
    sw t3, 4(s3)
    addi s3, s3, 8
    bltu s3, s4, 1f
    li s3, {IRQ}
1:  andi t4, t4, 31
    li t3, 1
    sll t3, t3, t4
    csrc mie, t3
    mret
nmi:
    csrr t3, mcycle
    li t4, 0x8000001F
    sw t4, 0(s3)
    sw t3, 4(s3)
    addi s3, s3, 8
    li t3, 0x03000018
    li t4, 1
nmi_ack: sw t4, 0(t3)
    .4byte 0x70200073
.section .data
.balign 4
table: .word main, {", ".join("o_" + n for n in OPS[1:])}
"""


# a ROM of the bench: watchdog off, then straight into the RAM
JUMP = f".globl _start\n.section .text\n.org 0x80\n_start: li t0, 0x03000010\nsw zero, 0(t0)\nli t0, {RAM + 0x80}\njr t0\n"


class Puppet:
    def __init__(self, b):
        self.b, self.at, self.ir = b, 0, 0

    async def start(self, rom=None, **k):
        w = os.environ.get("WORK", ".")
        s = os.path.join(w, "puppet.S")
        with open(s, "w") as f: f.write(ASM)
        image, self.sym = link(w, "puppet", [s], RAM)
        j = os.path.join(w, "jump.S")
        with open(j, "w") as f: f.write(JUMP)
        self.at = self.ir = 0
        await self.b.start(rom or link(w, "jump", [j], 0x02000000)[0], image, **k)
        self.b.poke(BOX, 0xFFFFFFFF)
        await self.b.flag(BOX, 5000, 0)
        if int(self.b.d.p_pkt.value) and k.get("quiet", True): await self.do("sw", 0x200000E8, 3)            # ROOMQ: none

    async def again(self):
        """After a reset of the processor: the list starts from its beginning."""
        self.at = self.ir = 0
        for i in range(N): self.b.poke(CMD + 16 * i, 0)
        self.b.poke(BOX, 0xFFFFFFFF)

    async def run(self, cmds, limit=2000000):
        """limit: ns until the last command must have ended."""
        out = []
        for lo in range(0, len(cmds), N // 2):
            part = cmds[lo:lo + N // 2]
            first = self.at
            for op, a, v in part:
                c = CMD + 16 * self.at
                self.b.poke(c + 4, a)
                self.b.poke(c + 8, v)
                self.b.poke(c, OPS.index(op))
                self.at = (self.at + 1) % N
            last = CMD + 16 * ((self.at - 1) % N)
            while True:
                try: await with_timeout(ValueChange(self.b.d.mb_n), limit, "ns")
                except SimTimeoutError: raise AssertionError(f"command {part[0]} .. {part[-1]} never ended, processor at {int(self.b.d.pc_now.value):08x}")
                if self.b.word(last) == 0: break
            for i in range(len(part)):
                c = CMD + 16 * ((first + i) % N)
                cyc, val, cause = self.b.words(c + 4, 3)
                out.append((val, cause & 0xFF if cause & 0x100 else 0, cyc))
        return out

    async def do(self, op, a=0, v=0, limit=2000000):
        return (await self.run([(op, a, v)], limit))[0]

    async def rd(self, a, op="lw"):
        v, e, _ = await self.do(op, a)
        assert e == 0, f"load from {a:08x}: fault {e}"
        return v

    async def wr(self, a, v, op="sw"):
        _, e, _ = await self.do(op, a, v)
        assert e == 0, f"store to {a:08x}: fault {e}"

    def irqs(self):
        out = []
        while self.b.word(IRQ + 8 * self.ir) & 0x80000000 and self.b.word(IRQ + 8 * self.ir) != 0xFFFFFFFF:
            out.append((self.b.word(IRQ + 8 * self.ir) & 31, self.b.word(IRQ + 8 * self.ir + 4)))
            self.b.poke(IRQ + 8 * self.ir, 0)
            self.ir = (self.ir + 1) % 1024
        return out
