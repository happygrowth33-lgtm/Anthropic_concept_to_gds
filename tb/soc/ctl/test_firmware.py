"""The program sw/ctl on the whole tile (ctl_tile): its own ROM, memories, packet interface, registers of the DMA and chains of the links; around it the models of nodes.py. What the virtual controller (fw_virt.py) shows with
many seeds is shown here once more on the circuit, and here the times are measured. Started by run.py firmware."""
import hashlib
import os
from pathlib import Path

import cocotb

import rig
from packets import ADDR, KIND, get
from rig import AT, E, packets_of, same
from sim_port import SimRig
from tables import copies, m4, v41, wild
from virt import hexwords

FW = Path(os.environ["FW"])
FAST = dict(tile=(100, 900), vec=(50, 500), eng_layer=(500, 2000))


def image(short=False):
    f = Path(os.environ["FW16"]) if short else FW                           # blocks of 16 pages (run.py)
    return hexwords(f / "rom.hex"), (f / "ctl.bin").read_bytes()


def note(dut, text): dut._log.info("NUMBER " + text)


async def begin(dut, die=0, short=False, **k):
    rom, ram = image(short)
    g = SimRig(dut, die=die, **k)
    if short:
        for f in g.dma.flash: f.pages = 16
    note(dut, f"program {hashlib.sha256(ram).hexdigest()[:16]}, {len(ram)} bytes")
    await g.start(rom, ram)
    t0 = g.P.now
    await g.ready()
    note(dut, f"from the reset to the program that waits for commands: {g.P.now - t0} cycles")
    return g


async def one(dut, die, seed):
    g = await begin(dut, die, times=FAST)
    a, b = m4(2, seed), v41(1, seed)
    for name, t, steps in (("M4", a, 2), ("V4.1-Flash", b, 2), ("copies", copies(), 1)):
        const = rig.engine_split(name, seed) if name in rig.SPLIT else []       # registers of the expert engines, other ones for every model
        t.setup = rig.zero_all() + const
        n, c0, w0 = len(g.sent), g.P.now, int(dut.awake.value)
        waits = g.box("waits")
        assert await g.play(t, steps) == 0, (name, g.faults())
        rec = [x for x in g.sent[n:] if x[1].kind == KIND["REC"]]
        same([p for _, p in g.sent[n:]], const + packets_of(t, range(steps)), name)
        rec = rec[len(const):]
        gaps = sorted(y[0] - x[0] for x, y in zip(rec, rec[1:]))
        note(dut, f"{name} on die {die}: {len(rec)} records as expected in {steps} steps, {g.box('waits') - waits} times a wait for a place, cycles between two records: least {gaps[0]}, middle {gaps[len(gaps) // 2]}; "
                  f"{g.P.now - c0} cycles, the core was awake in {int(dut.awake.value) - w0}")
    g.good()


@cocotb.test()
async def models(dut):
    """Tables of M4 and V4.1-Flash and copy records, one after the other by the same program without a restart: exactly the records of the model, in their order, with the patches from step to step."""
    await one(dut, 0, dut_seed())


@cocotb.test()
async def models_die1(dut):
    await one(dut, 1, dut_seed() + 100)


def dut_seed(): return cocotb.RANDOM_SEED


@cocotb.test()
async def random_table(dut):
    """Every bit and every patch at random; places come back late, so the program waits often."""
    t = wild(40, dut_seed())
    g = await begin(dut, run=False, times=dict(vec=(20, 3000)))
    g.b.lat = (30, 300)
    t.end = (0, 0)
    from tables import END
    t.end = (END, 1)
    sent = [0]

    def over(p):
        if p.kind == KIND["REC"]:
            sent[0] += 1
            if sent[0] % 40 == 0: g.P.later(100, lambda: g.P.add(END, 1))
        return False
    g.b.hooks.append(over)
    assert await g.play(t, 4) == 0, g.faults()
    same([p for _, p in g.sent], packets_of(t, range(4)), "random table")
    note(dut, f"random table: {sent[0]} records as expected, {g.box('waits')} times a wait for a place")
    g.good()


@cocotb.test()
async def rate(dut):
    """Cycles per record when nothing holds the program up: places come back at once, HBM answers after 100 to 200 cycles (the round trip in the network). Limit 150 cycles (R16)."""
    from tables import END
    g = await begin(dut, run=False, times=dict(vec=(1, 2)), flight=(1, 2))
    for name, lat in (("near", (30, 60)), ("far", (100, 200)), ("very far", (300, 400))):
        g.b.lat = lat
        t = m4(3, dut_seed())
        n0 = len(t.entries)
        t.end, t.setup = (END, 1), rig.zero_all()
        sent = [0]

        def over(p, sent=sent):
            if p.kind == KIND["REC"]:
                sent[0] += 1
                if sent[0] == n0: g.P.later(5, lambda: g.P.add(END, 1))
            return False
        g.b.hooks.append(over)
        n, w = len(g.sent), g.box("waits")
        assert await g.play(t, 1) == 0, g.faults()
        g.b.hooks.remove(over)
        rec = [x for x in g.sent[n:] if x[1].kind == KIND["REC"]]
        assert len(rec) == n0
        gaps = [y[0] - x[0] for x, y in zip(rec, rec[1:])]
        note(dut, f"rate, HBM {name} ({lat[0]} to {lat[1]} cycles): {(rec[-1][0] - rec[0][0]) / (n0 - 1):.1f} cycles per record on average, longest gap {max(gaps)}, first record {rec[0][0] - g.sent[n][0]} cycles after the first packet of the play, "
                  f"{g.box('waits') - w} waits for a place")
        if name != "very far": assert (rec[-1][0] - rec[0][0]) / (n0 - 1) <= 150
    g.good()


@cocotb.test()
async def events(dut):
    """An event wakes the program, is worked on and its place goes back; times of this way, and of many events at once from all nodes."""
    from packets import QUEUES
    g = await begin(dut, run=False)
    lat = []
    for k in range(12):
        t0, n = g.P.now, len(g.sent)
        g.senders.send(1 + k % 8, 6, 4, [k, 0])                             # type 4: heat; the program has no task for it and tells it in the box
        await g.until(lambda: len(g.sent) > n, 5000, "the place comes back", 5)
        p = g.sent[-1][1]
        assert p.kind == KIND["ACK"] and p.targets() == [(1 + k % 8, 6)], str(p)
        lat.append(g.sent[-1][0] - t0)
    n = len(g.sent)
    who = [q for q in QUEUES if q != (0, 6) and (q[0] == 0 or q[1] == 6)]
    t0 = g.P.now
    for i in range(40):
        x, y = who[i % len(who)]
        g.senders.send(x, y, 4, [i, 0])
    await g.until(lambda: len(g.sent) == n + 40, 40000, "all places come back")
    note(dut, f"event: {min(lat)} to {max(lat)} cycles from the packet to its place that goes back, out of sleep; 40 at once in {g.sent[-1][0] - t0} cycles")
    assert g.box("n_faults") == 52
    g.good(None)


@cocotb.test()
async def too_early(dut):
    """PLAY while a link does not work: refused with E_FLASH, the channel and the state of its link, and nothing has left but reads of the HBM (the head of the table); a link that comes back within a
    millisecond is waited for, then the table is played. All kinds of commands and all ways of starting: fw_care.py, too_early."""
    g = await begin(dut, times=FAST)
    t, c = m4(1, dut_seed()), g.r.randrange(32)
    link = g.links[c >> 4]

    def out(): return sum(p.kind != KIND["REQ"] for _, p in g.sent)
    link.alone[c & 15] = 3 << 16                                            # ready, but lost while in use
    t0 = g.P.now
    assert await g.play(t, 1) == E["flash"] and g.faults() == [(E["flash"], c, 3 << 16, 0)] and not out(), (c, g.box("result"), g.faults(), out())
    note(dut, f"PLAY with channel {c} down: refused after {g.P.now - t0} cycles, 0 packets")
    link.alone[c & 15] = 0
    back = []
    g.P.later(30000, lambda: (back.append((g.P.now, out())), link.alone.clear()))
    assert await g.play(t, 2) == 0, g.faults()
    assert back and back[0][1] == 0, "a packet left before the link was there"
    same([p for _, p in g.sent], packets_of(t, range(2)), "after the links")
    note(dut, f"the link of channel {c} comes: first packet {next(t for t, p in g.sent if p.kind != KIND['REQ']) - back[0][0]} cycles later, {out()} packets")
    g.good(1)


@cocotb.test()
async def way2(dut):
    """The real program is loaded by the ROM from HBM, through the window."""
    rom, ram = image()
    for die in (0, 1):
        g = SimRig(dut, die=die, times=FAST)
        g.b.hbm.write(die, 0, 0, ram + bytes(-len(ram) % 64))
        await g.start(rom, b"", strap=2)
        t0 = g.P.now
        await g.ready()
        note(dut, f"started from HBM on die {die} after {g.P.now - t0} cycles")
        t = m4(1, dut_seed())
        assert await g.play(t, 1) == 0
        same([p for _, p in g.sent], packets_of(t, range(1)), "after a start from HBM")
        g.good()
        g.end()
