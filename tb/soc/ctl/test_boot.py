"""Tests of the boot ROM (sw/ctl/out/rom.hex): every way to start, damaged programs, a loader over the probe. The check sum is calculated here from its text in docs/design/ctl.md."""
import os

import cocotb
from cocotb.triggers import Timer

from bench import Bench, WORK
from boot_image import FLAG, GO, RAM, SCRATCH, program, rom_image


@cocotb.test()
async def ways(dut):
    """RAM, HBM, register bus, loader: the program runs, on both dies; the ROM says what it does."""
    b = Bench(dut)
    rom = rom_image()
    for die in (0, 1):
        for way in (1, 2, 3, 0):
            img = program(b.r, 300)
            b.poke(FLAG, 0)
            start = int(dut.u_n.value)
            if way == 2:
                b.hbm.w.clear()
                b.hbm.write(die, 0, 0, img + bytes(-len(img) % 64))
            if way == 3:
                dut.rb_file.value = 0
                with open(os.path.join(WORK, "bus.hex"), "w") as f: f.write("\n".join(f"{int.from_bytes(img[i:i + 4], 'little'):08x}" for i in range(0, len(img), 4)) + "\n")
                await Timer(1, "ps")
                dut.rb_file.value = 1
                await Timer(1, "ps")
            t0 = b.cyc()
            await b.start(rom, img if way == 1 else b"", strap=way, die=die)
            if way == 0:
                j = b.j
                await b.until(lambda: b"waiting" in b.uart_got(start), 100000, 200, "ROM waits")
                await b.cycles(100000)
                assert int(dut.hang.value) == 0, "waiting for a loader is no fault"
                await j.reset()
                await j.on()
                await j.mem_write(RAM, [int.from_bytes(img[i:i + 4], "little") for i in range(0, len(img), 4)])
                t0 = b.cyc()
                await j.mem_write(SCRATCH, [GO])
            await b.flag(FLAG, 400000, 0x600D)
            t = b.cyc() - t0
            await b.cycles(10 * 16 * 20)
            assert b.word(FLAG + 4) == die
            said = b.uart_got(start)
            assert said.endswith(b"#"), said
            assert b.words(RAM, len(img) // 4) == [int.from_bytes(img[i:i + 4], "little") for i in range(0, len(img), 4)], "the program in the RAM is the one that was given"
            dut._log.info(f"NUMBER boot way {way}, die {die}: {len(img)} bytes started after {t} cycles, says {said.decode(errors='replace')!r}")
            assert int(dut.hang.value) == 0
            b.check()


@cocotb.test()
async def damaged(dut):
    """One wrong bit anywhere, a cut or silly length, no program at all, an impossible way: nothing is started, the ROM says so, the alarm goes up, and a loader can still help."""
    b = Bench(dut)
    rom = rom_image()
    good = program(b.r, 100)
    cases = []
    for _ in range(10):
        x = bytearray(good)
        k = b.r.randrange(len(x))
        x[k] ^= 1 << b.r.randrange(8)
        cases.append((1, bytes(x), f"bit in byte {k:x}"))
    for n in (0, 4, 0x9C, 0x20000, 0x1FC00 + 4, len(good) - 4, len(good) + 4, len(good) + 1, 0xFFFFFFFC):
        x = bytearray(good)
        x[0x84:0x88] = n.to_bytes(4, "little")
        cases.append((1, bytes(x), f"length {n:x}"))
    x = bytearray(good)
    x[-8:-4], x[-4:] = x[-4:], x[-8:-4]
    cases += [(1, bytes(x), "two words changed places"), (1, b"", "no program"), (3, None, "silent register bus"), (b.r.randrange(4, 16), good, "impossible way")]
    b.r.shuffle(cases)
    for way, x, what in cases:
        start = int(dut.u_n.value)
        b.poke(FLAG, 0)
        dut.rb_dead.value = int(x is None)
        await b.start(rom, x or b"", strap=way)
        await b.until(lambda: int(dut.hang.value) == 1, 600000, 500, f"alarm ({what})")
        assert b.word(FLAG) == 0, f"{what}: started all the same"
        said = b.uart_got(start)
        assert b"ctl: ok" not in said and b"program" in said, (what, said)
    # a loader helps after a fault
    dut.rb_dead.value = 0
    j = b.j
    await j.reset()
    await j.on()
    await j.mem_write(RAM, [int.from_bytes(good[i:i + 4], "little") for i in range(0, len(good), 4)])
    await j.mem_write(SCRATCH, [GO])
    await b.flag(FLAG, 100000, 0x600D)
    dut._log.info(f"NUMBER damaged programs: {len(cases)} of {len(cases)} refused, alarm each time")
