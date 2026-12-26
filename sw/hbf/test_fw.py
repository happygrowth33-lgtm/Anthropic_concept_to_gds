#!/usr/bin/env python3
"""Tests of the ROM and of the image of the base die on a model of the core: the instruction-set model of the controller (tb/soc/ctl/iss.py) and a small model of the
registers of hbf_mcu_mid, written from its header. No simulator is needed; a run takes about a minute.

  python sw/hbf/test_fw.py [--iss folder with iss.py] [--bank 12] [test ...]
Cycles are an estimate (1.4 per instruction, 4 per register, 180 / 85 per read / write of a channel); measured ones come from the circuit.
"""
import argparse
import random
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("--iss", type=Path, default=HERE.parents[1] / "tb/soc/ctl")
ap.add_argument("--bank", type=int, default=12)
ap.add_argument("--keep", type=Path)
ap.add_argument("tests", nargs="*")
A = ap.parse_args()
sys.path.insert(0, str(A.iss))
from iss import Fault, Hart, Mem            # noqa: E402

BANK, TICKS, NCH = 1 << A.bank, 2000, 16
M32 = 0xFFFFFFFF


class Die:
    """Registers of hbf_mcu_mid, start and stop of the core, two images, 16 channels."""

    def __init__(self, rom, seed=1, strap=1, t=0):
        self.rom, self.rnd = rom, random.Random(seed)
        self.t, self.strap, self.ctl, self.steps = t, strap, strap & 1, 0
        self.images, self.good, self.active, self.next = [bytes(self.rnd.randbytes(BANK)) for _ in range(2)], [0, 0], 0, 0
        self.host, self.tel, self.told, self.bell = [0] * 16, [0] * 16, False, False
        self.why = self.tries = self.bites = self.says = self.sure = 0
        self.run, self.on, self.fatal, self.irq, self.rose, self.moved = 0xFFFF, 0xFFFF, 0, 0, 0, 0
        self.bad, self.bad_at, self.n_bad, self.silent, self.tj, self.top, self.who = 0, 0, 0, 0, 80, 0, 0
        self.lift = self.trip = self.limit = self.enable = self.mask = 0
        self.scratch = [0xC0DE0000 + c for c in range(NCH)]
        self.dead = set()                       # channels that do not answer
        self.hole = {}                          # {(channel, address)}: wrong value
        self.wd_limit, self.fed, self.bitten = 200_000 if A.bank <= 12 else 1 << 20, 0, False      # the die: 1 << 22; the test of 32 KiB alone takes 0.4 million cycles
        self.cmp, self.starts, self.said, self.writes = (1 << 64) - 1, 0, [], []
        self.data = bytearray(self.rnd.randbytes(BANK))
        self.stuck = None                       # (byte offset, bit, value): a cell of the data memory that stays what it is
        self.blind = 0                          # address bits that the data memory does not look at
        self.holds = None                       # (byte offset, bit): a cell that does not go back to 0
        self.pair = None                        # (word that is written, word that is disturbed, bit): 0 to 1 in the first makes a 1 in the second
        self.shift = 0
        self.start(0)

    # ------------------------------------------------ start and stop
    def start(self, why):
        if self.active != self.next: self.tries = self.sure = 0
        self.active, self.why = self.next, why
        if why == 0: self.tries = self.bites = 0
        self.tries, self.starts = min(self.tries + 1, 15), self.starts + 1
        self.enable = self.mask = self.says = 0
        self.fed, self.bitten, self.cmp = self.t, False, (1 << 64) - 1
        self.mem = Mem([(0x02000000, 4096)], regs=self)
        self.mem.r[0][2][:] = self.rom
        self.hart = Hart(self.mem, 0x02000080)
        self.jump = False

    def load(self, image):                      # what hbf_mcu_fw does
        k = 1 - self.active
        self.images[k], self.good[k], self.next = image.ljust(BANK, b"\xAA"), 1, k

    # ------------------------------------------------ bus
    def has(self, a):
        return not 0x02000000 <= a < 0x02001000

    def read(self, a, n):
        if 0x10000000 <= a < 0x10000000 + BANK: return int.from_bytes(self.images[self.active][a - 0x10000000:][:n], "little")
        if 0x10000000 + BANK <= a < 0x10000000 + 2 * BANK:
            i = (a - 0x10000000 - BANK) & ~self.blind
            v = bytearray(self.data[i:i + n])
            if self.stuck and i <= self.stuck[0] < i + n:
                k, one = self.stuck[0] - i, 1 << self.stuck[1]
                v[k] = v[k] | one if self.stuck[2] else v[k] & ~one
            return int.from_bytes(v, "little")
        base = a & ~3
        w = self.word(base)
        return w >> 8 * (a & 3) & ((1 << 8 * n) - 1)

    def word(self, a):
        if a == 0x03000004: return (A.bank + 1) << 8 | self.strap
        if a == 0x03000010: return self.wd_limit
        if a == 0x0204BFF8: return self.t & M32
        if a == 0x0204BFFC: return self.t >> 32
        if not 0x30000000 <= a < 0x30800000: raise Fault()
        self.t += 3
        r = a & 0xFFFFFF
        if r >= 0x400000: return self.chan(r >> 18 & 15, r & 0x3FFFF, None)
        if 0x100 <= r < 0x180:
            k = (r - 0x100) >> 2
            return self.fwr() if k == 9 else self.tel[k - 16] if k >= 16 else M32 & (self.host[4] | self.bell << 31) if k == 4 else self.host[k]
        return {0x000: 0x3142434D, 0x004: self.trip << 5 | 1 << 4 | self.strap, 0x008: self.cause(), 0x00C: self.enable, 0x010: self.run, 0x014: self.fatal, 0x01C: 0xFFFF, 0x020: self.on,
                0x030: self.irq, 0x034: self.rose, 0x038: self.mask, 0x03C: self.moved, 0x040: 0, 0x044: self.n_bad << 16 | self.bad, 0x048: self.bad_at,
                0x050: self.who << 16 | self.top << 8 | self.tj, 0x054: self.lift, 0x058: self.trip, 0x05C: self.limit, 0x060: self.silent, 0x064: self.sts(), 0x068: self.says,
                0x070: self.fwr(), 0x074: self.ctl}.get(r, 0)

    def write(self, a, n, v):
        if 0x10000000 + BANK <= a < 0x10000000 + 2 * BANK:
            i = (a - 0x10000000 - BANK) & ~self.blind
            old, v = int.from_bytes(self.data[i:i + n], "little"), v & ((1 << 8 * n) - 1)
            if self.holds and i <= self.holds[0] < i + n: v |= old & 1 << 8 * (self.holds[0] - i) + self.holds[1]
            self.data[i:i + n] = v.to_bytes(n, "little")
            if self.pair and i == self.pair[0] and v & ~old & 1 << self.pair[2]: self.data[self.pair[1] + self.pair[2] // 8] |= 1 << self.pair[2] % 8
            return
        if n != 4: raise Fault()
        if a == 0x03000014:
            if v == 0x600D: self.fed, self.bitten = self.t, False
            return
        if a == 0x02044000: self.cmp = self.cmp >> 32 << 32 | v; return
        if a == 0x02044004: self.cmp = self.cmp & M32 | v << 32; return
        if not 0x30000000 <= a < 0x30800000: raise Fault()
        self.t += 3
        r = a & 0xFFFFFF
        if r >= 0x400000: self.chan(r >> 18 & 15, r & 0x3FFFF, v); return
        if 0x100 <= r < 0x180:
            k = (r - 0x100) >> 2
            if k >= 16: self.tel[k - 16] = v
            if k == 5: self.host[5] = v
            if k == 4: self.host[4], self.bell = v & 0xFFFF, False
            return
        if r == 0x00C: self.enable = v & 63
        if r == 0x034: self.rose &= ~v
        if r == 0x038: self.mask = v & 0xFFFF
        if r == 0x03C: self.moved &= ~v
        if r == 0x044: self.bad &= ~v
        if r == 0x054 and v >> 16 == 0x4845: self.lift = v & 255
        if r == 0x058 and v >> 16 == 0x4845: self.trip = v & 1
        if r == 0x05C: self.limit = v & 255
        if r == 0x068: self.says, self.told = v & 255, True; self.said.append(v & 255)
        if r == 0x06C and v == 0x600D: self.sure, self.tries = 1, 0
        if r == 0x06C and v == 0x0BAD:
            self.good[self.active] = 0
            self.next = 1 - self.active if self.good[1 - self.active] else self.active
            self.tries = self.sure = 0
        if r == 0x06C and v == 0x5E7A: self.jump = 3

    def cause(self):
        heat = bool(self.limit and max(self.tj, self.top) >= self.limit) or self.silent != 0
        return int(self.bell) | bool(self.rose & self.mask) << 1 | bool(self.moved) << 2 | heat << 3 | bool(self.bad) << 5

    def fwr(self):
        return self.next << 7 | self.active << 6 | self.good[1] << 5 | self.good[0] << 4

    def sts(self):
        return self.says << 16 | self.bites << 12 | self.tries << 8 | self.sure << 6 | self.trip << 5 | bool(self.silent) << 4 | self.why << 2 | 1

    def chan(self, c, a, v):
        self.t += 175 if v is None else 80
        ok = {0x300: 0x42460001, 0x304: 0x000A0706, 0x350: 3, 0x354: (100 + c) << 8 | self.tj, 0x364: c, 0x368: 4, 0x370: (self.irq >> c & 1) << 3, 0x380: 2, 0x384: 1, 0x38C: 0, 0x3F8: self.scratch[c]}
        late = c in self.dead or not self.on >> c & 1 or (v is not None and not self.ctl & 8)
        if late or a not in ok:
            self.bad, self.bad_at, self.n_bad = self.bad | (1 if late else 2), 0x400000 + (c << 18) + a, self.n_bad + 1
            return 0
        if v is not None:
            self.writes.append((c, a, v))
            if a == 0x3F8: self.scratch[c] = v
        return self.hole.get((c, a), ok[a])

    # ------------------------------------------------ time
    def go(self, cycles, until=None):
        end = self.t + cycles
        while self.t < end and not (until and until()):
            d = self.hart.step()
            self.steps += 1
            self.t += 1 if self.t & 1 else 2                    # 1.5
            if d.trap is not None: self.traps = getattr(self, "traps", 0) + 1
            if self.jump: self.start(self.jump)
            if self.t - self.fed > self.wd_limit:
                if self.bitten:
                    self.bites += 1
                    self.start(2)
                else:                                           # first bite: an interrupt that cannot be masked
                    self.bitten, self.fed = True, self.t
                    self.hart.csr[0x741] = self.hart.pc
                    self.hart.pc = (self.hart.csr[0x305] & ~255) + 31 * 4
            if d.insn == 0x6F and not self.bitten: self.t = max(self.t, min(end, self.fed + self.wd_limit))         # stands still: only the watchdog can end that
            if d.insn == 0x10500073:                            # wfi: time passes until a line that is enabled comes
                while self.t < end and not self.wake(): self.t += 5
        return until() if until else True

    def wake(self):
        mie = self.hart.csr[0x304]
        return bool(mie >> 16 & self.cause() & self.enable) or bool(mie >> 7 & 1 and self.t >= self.cmp)

    def ask(self, cmd, arg=0, limit=3_000_000):
        self.host[3], self.host[2], self.bell = arg & M32, cmd & M32, True
        if not self.go(limit, lambda: not self.bell): return 0xDEAD, 0
        return self.host[4], self.host[5]


# ------------------------------------------------------------ tests
def build(out, *more):
    subprocess.run([sys.executable, HERE / "build.py", "--out", out, "--bank", str(A.bank), "--ticks", str(TICKS), *map(str, more)], check=True, stdout=subprocess.DEVNULL)
    rom = b"".join(struct.pack("<I", int(w, 16)) for w in (out / "rom.hex").read_text().split())
    return rom, (out / "image.bin").read_bytes()


def eq(what, got, want):
    if got != want: raise AssertionError(f"{what}: {got if isinstance(got, (tuple, list)) else hex(got)} and not {want if isinstance(want, (tuple, list)) else hex(want)}")


def up(d, say=0x11, limit=6_000_000):
    assert d.go(limit, lambda: d.says == say), f"the program does not say {say:#x}: {[hex(s) for s in d.said]}, pc {d.hart.pc:#x}"


def rom_alone():
    """No image: the ROM answers for ever."""
    d = Die(ROM); up(d, 0x01)
    first = d.t
    eq("ping", d.ask(1), (1, 0x524F0001))
    for c in range(16): eq(f"channel {c}", d.ask(2, 0x400300 + (c << 18)), (1, 0x42460001))
    eq("a hole", d.ask(2, 0x400500), (0x8002, 0))
    eq("write with the lock closed", d.ask(3 | 0x4003F8 << 8 & M32, 5)[0], 0x8002); eq("nothing written", len(d.writes), 0)
    eq("unknown command", d.ask(0x77), (0x8001, 0))
    eq("a command of the image", d.ask(5), (0x8001, 0))
    eq("self test", d.ask(4), (1, 0)); eq("word for the host", d.tel[9], 0)
    d.go(3 * d.wd_limit); eq("starts", d.starts, 1)
    return f"up after {first} cycles"


def rom_finds():
    """Faults that the self test has to find."""
    d = Die(ROM); up(d, 0x01)
    d.hole[(7, 0x304)] = 0x000A0707; eq("another geometry in channel 7", d.ask(4), (1, 4)); d.hole.clear()
    d.hole[(0, 0x300)] = 0; eq("channel 0 reads 0", d.ask(4), (1, 4)); d.hole.clear()
    d.dead.add(5); eq("channel 5 is silent", d.ask(4), (1, 4)); d.dead.clear()
    d.silent = 8; eq("a sensor is silent", d.ask(4), (1, 8)); d.silent = 0
    d.run &= ~4; d.hole[(2, 0x300)] = 0; eq("a channel that does not run is left out", d.ask(4), (1, 0)); d.run |= 4; d.hole.clear()
    d.ctl |= 8
    eq("wires", d.ask(4, 16), (1, 0)); eq("the words of the host are back", d.scratch, [0xC0DE0000 + c for c in range(16)]); eq("writes", len(d.writes), 80)
    d.hole[(9, 0x3F8)] = 0x55555554; eq("a wire of channel 9", d.ask(4, 16), (1, 16)); d.hole.clear()
    bad = bytearray(ROM); bad[4001] ^= 16
    d = Die(bytes(bad)); up(d, 0x01); eq("a wrong bit in the ROM", d.ask(4), (1, 1))
    eq("found at the start, too", d.tel[9], 1)
    return ""


def ram_bad():
    """Bad memories for data: cells that stay 1, stay 0 or never go back to 0, writes that disturb another word, dead address bits: told, and the die is left alone."""
    kinds = ["stuck"] * 6 + ["blind"] * 3 + ["holds", "pair", "pair"]
    for k, kind in enumerate(kinds):
        d = Die(ROM)
        any_word = lambda: 4 * d.rnd.randrange(BANK // 4)
        if kind == "stuck": d.stuck = at = ([0, BANK - 1, d.rnd.randrange(BANK)][k // 2], d.rnd.randrange(8), k & 1)
        if kind == "blind": d.blind = [4, 1 << A.bank - 1, 1 << d.rnd.randrange(3, A.bank - 1)][k - 6]
        if kind == "holds":                                     # 0 before the test, 1 only in the last but one pass: only the last pass can see it
            d.holds = at = (any_word() | 4, 2); d.data[at[0]] &= ~(1 << at[1])
        if kind == "pair":                                      # upwards seen in the second pass, downwards in the fourth
            bit, up_ = d.rnd.randrange(3, A.bank), k == 10
            a = [w for w in (any_word() for _ in range(99)) if (w >> bit & 1) != up_][0]
            at = [(w,) for w in (any_word() for _ in range(999)) if (w > a) == up_ and w != a][0]
            d.pair = (a, at[0], bit)
        up(d, 0xE1, 60 * BANK)                                  # the whole test of the memory takes some 15 cycles per byte
        if kind != "blind": eq(f"{kind} {at}, address", d.tel[12] & ~3, 0x10000000 + BANK + (at[0] & ~3))
        d.go(3 * d.wd_limit if k in (0, 7) else 20_000); eq("stands still", d.says, 0xE1); eq("starts", d.starts, 1)
    return f"{len(kinds)} memories"


def image_runs():
    """A good image starts, confirms itself, watches, writes its log."""
    d = Die(ROM); d.load(IMG); d.start(1); up(d)
    first = d.t
    eq("state", d.sts() & 0xFFFF, 0x0045)
    eq("ping", d.ask(1), (1, 0x00010000))
    d.go(20 * 16 * TICKS); eq("self test", d.tel[9], 0); eq("blocks to rewrite", d.tel[5], sum(range(16))); eq("errors", d.tel[10], 32); eq("hottest share", d.tel[8], 115)
    n = d.tel[7]; eq("entries", n, 1)
    d.irq |= 1 << 11; d.rose |= 1 << 11; d.go(3 * TICKS); eq("interrupt of channel 11", (d.ask(5, 4 * n + 1)[1], d.ask(5, 4 * n + 2)[1]), (5 << 24 | 11 << 16, 8)); eq("served", d.rose, 0)
    d.run &= ~(1 << 6); d.fatal |= 1 << 6; d.moved |= 1 << 6; d.go(3 * TICKS); eq("channel 6 stops", d.ask(5, 4 * n + 5)[1], 3 << 24 | 6 << 16); eq("and is fatal", d.ask(5, 4 * n + 9)[1], 4 << 24 | 6 << 16 | 1)
    d.dead.add(2); d.go(40 * TICKS); eq("channel 2 is silent", d.ask(5, 4 * n + 13)[1], 6 << 24 | 2 << 16 | 1); d.dead.clear()
    eq("place that does not exist", d.ask(5, 256)[0], 0x8002)
    d.ask(5, M32); eq("no restart", d.starts, 2); eq("no fault", d.tel[12], 0)
    d.host[2] = 0
    return f"confirmed after {first} cycles"


def heat():
    """Alarm, CATTRIP, limits of the host, silent sensors."""
    d = Die(ROM); d.load(IMG); d.start(1); up(d)
    d.top, d.who = 170, 9; d.go(3 * TICKS); eq("no CATTRIP at 85 C", d.trip, 0); n = d.tel[7]; eq("log", d.ask(5, 4 * (n - 1) + 1)[1], 7 << 24 | 9 << 16 | 170)
    t = d.t; d.top = 209; d.go(3 * TICKS); eq("nor at 104.5 C", d.trip, 0)
    t = d.t; d.top = 210; d.go(3 * TICKS, lambda: d.trip); eq("CATTRIP at 105 C", d.trip, 1); t = d.t - t
    d.top = 100; d.go(3 * TICKS); eq("stays", d.trip, 1); eq("lift is not touched", d.lift, 0)
    d = Die(ROM); d.load(IMG); d.start(1); up(d)
    eq("limits", d.ask(6 | 190 << 8 | 150 << 16)[0], 1); eq("alarm", d.limit, 150); d.tj = 189; d.go(3 * TICKS); eq("below", d.trip, 0); d.tj = 190; d.go(3 * TICKS); eq("CATTRIP at the host's limit, from tj", d.trip, 1)
    d.silent = 1 << 4; d.go(3 * TICKS); n = d.tel[7]; eq("silent sensor", (d.ask(5, 4 * (n - 1) + 1)[1], d.ask(5, 4 * (n - 1) + 2)[1]), (9 << 24 | 16, 16))
    return f"CATTRIP {t} cycles after the sensor"


def back():
    """An image that is damaged in the memory, one that never confirms itself, one that jumps into nothing: the old one comes back; without one, the ROM."""
    d = Die(ROM); d.load(IMG); d.start(1); up(d)
    b = bytearray(IMG); b[2000] ^= 1; d.load(bytes(b)); d.start(1); up(d); eq("damaged: the old image runs", (d.active, d.good), (1, [0, 1]))
    b = bytearray(IMG[:-4]); struct.pack_into("<I", b, 12, 0x30000000); b += struct.pack("<I", zlib.crc32(b)); d.load(bytes(b)); d.start(1)
    n = d.starts; up(d); eq("wrong start address: the old image runs", (d.active, d.good), (1, [0, 1])); eq("starts of the bad one, then one of the old", d.starts - n, 4)
    d.good, d.next = [0, 0], 0
    b = bytearray(IMG); b[4] ^= 4; d.load(bytes(b)); d.start(1); up(d, 0x01); eq("no good image: the ROM", d.ask(1), (1, 0x524F0001))
    d.ctl |= 2
    return ""


def hangs():
    """The program stands still: the watchdog, the log keeps what was before."""
    d = Die(ROM); d.load(IMG); d.start(1); up(d)
    n = d.tel[7]; pc = d.hart.pc
    old = d.hart.step
    d.hart.step = lambda: (setattr(d.hart, "pc", pc), old())[1] if not d.bitten else old()             # stands on one instruction
    d.go(2 * d.wd_limit, lambda: d.starts == 3); eq("started again", d.starts, 3); up(d)
    kinds = [d.ask(5, 4 * k + 1)[1] >> 24 for k in range(d.tel[7])]; eq("log", kinds[n:], [2, 1])
    return ""


def turned():
    """A bit of the program turns over while it runs, in a place that is not executed: found; the other image runs, then the ROM."""
    d = Die(ROM); d.load(IMG); d.start(1); up(d); d.load(IMG); d.start(1); up(d); eq("two good images", (d.good, d.active), ([1, 1], 0))
    text = IMG.index(b"\0" * 4, 16)                              # a word of zeros is no instruction
    for left, say in (([0, 1], 0x11), ([0, 0], 0x01)):
        b = bytearray(d.images[d.active]); b[text] ^= 1; d.images[d.active] = bytes(b)
        n = d.starts; t = d.t
        most = 2 * (len(IMG) // 4 // (TICKS // 3200 + 1) + 20)       # rounds: twice around, a piece in each
        assert d.go(most * TICKS, lambda: d.starts > n), "it is not found"
        t = d.t - t; d.go(6_000_000, lambda: d.good == left and d.says == say); eq("good images", (d.good, d.says), (left, say))
    return f"found after {t} cycles"


def full():
    """An image that fills its memory: its sum takes the longest time, and the watchdog must not bite."""
    b = bytearray(IMG[:-4]); struct.pack_into("<I", b, 4, BANK); b += random.Random(3).randbytes(BANK - 4 - len(b)); b += struct.pack("<I", zlib.crc32(b))
    d = Die(ROM); d.load(bytes(b)); d.start(1); up(d)
    eq("starts", (d.starts, d.bites, d.tries), (2, 0, 0)); eq("self test", d.ask(4), (1, 0)); t = d.t
    d.go(1100 * TICKS); eq("goes on", (d.starts, d.good), (2, [0, 1]))
    return f"confirmed after {t} cycles, {len(b)} bytes"


def clock():
    """The low word of the timer turns over (after 43 s): the rounds go on, and the core still sleeps between them."""
    ticks, n = 20_000, 40                                       # rounds of 2,000 cycles leave no time to sleep
    with tempfile.TemporaryDirectory() as t: img = build(Path(t), "--ticks", ticks)[1]
    d = Die(ROM, t=(1 << 32) - 1_500_000); d.load(img); d.start(1); up(d)
    done = []
    for over in range(2):
        s, b = d.steps, d.tel[1]
        d.go(n * ticks); done.append((d.steps - s, d.tel[1] - b)); eq("on this side", d.t >> 32, over)
        d.go(1 << 32, lambda: d.t >> 32)
    assert all(abs(r - n) < 3 for _, r in done), f"rounds: {done}"
    assert done[1][0] < 1.2 * done[0][0], f"the core does not sleep any more, {done[0][0]} and {done[1][0]} instructions"
    return f"{done[0][0]} instructions in {n} rounds before, {done[1][0]} after it"


def product():
    """Rounds of 1 ms and the watchdog of the product: how long the starts take, at 100 MHz (--bank 15: with its memories, too)."""
    with tempfile.TemporaryDirectory() as t: img = build(Path(t), "--ticks", 100_000)[1]
    d = Die(ROM); d.wd_limit = 1 << 22
    up(d, 0x01); word = d.t; eq("ping", d.ask(1), (1, 0x524F0001)); answer = d.t
    d.load(img); d.start(1); t = d.t; up(d); good = d.t - t
    k = int.from_bytes(img[12:16], "little") - 0x10000000                       # the same image, but its first instruction jumps to itself
    b = bytearray(img[:-4]); b[k:k + 4] = struct.pack("<I", 0x6F); b += struct.pack("<I", zlib.crc32(b))
    n = d.starts; d.load(bytes(b)); d.start(1); t = d.t; up(d, limit=40_000_000)
    eq("the old image runs", (d.active, d.good), (1, [0, 1])); eq("three starts of the bad one, one that drops it, one of the old", d.starts - n, 5)
    ms = [f"{c / 1e5:.2f} ms" for c in (word, answer, good, d.t - t)]
    return f"the ROM speaks after {ms[0]} and answers after {ms[1]}; an image has confirmed itself {ms[2]} after its start; the old one is back {ms[3]} after a new one that hangs at once"


TESTS = [rom_alone, rom_finds, ram_bad, image_runs, heat, back, hangs, turned, full, clock, product]
if __name__ == "__main__":
    out = A.keep or Path(tempfile.mkdtemp(prefix="fw_"))
    ROM, IMG = build(out)
    bad = 0
    for t in TESTS:
        if A.tests and t.__name__ not in A.tests: continue
        try:
            print(f"passed  {t.__name__}: {t.__doc__.splitlines()[0]} {t() or ''}", flush=True)
        except AssertionError as e:
            bad += 1
            print(f"FAILED  {t.__name__}: {e}", flush=True)
    print(f"{len(IMG)} bytes of image, {bad} failed")
    sys.exit(bool(bad))
