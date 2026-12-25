"""Ready/valid streams for cocotb: one loop drives all inputs and reads all outputs."""
import json
import os
from pathlib import Path

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge, Timer

SEED = int(os.environ.get("SEED", 20261224))


def rng(*key):
    return np.random.default_rng([SEED, *key])


def save(name, res):
    """vec_<name>.json; parameters other than the default ones go into the name."""
    tag = "".join("_" + p.replace("=", "") for p in os.environ["VEC_PARAMS"].split(",") if p)
    Path(os.environ["RESULTS"], f"vec_{name}{tag}.json").write_text(json.dumps(res, indent=1) + "\n")


def words(v, width):
    """(n, k) whole numbers to n Python integers, first number in the lowest bits."""
    out = []
    for part in np.array_split(v, max(1, v.size >> 16)):
        raw = np.zeros((*part.shape, width), np.uint8)
        for b in range(width):
            raw[:, :, b] = (part >> min(b, 63)) & 1
        rows = np.packbits(raw.reshape(len(part), -1), axis=1, bitorder="little")
        out += [int.from_bytes(row.tobytes(), "little") for row in rows]
    return out


clock = None


async def reset(dut, **inputs):
    """Start the clock (1 GHz) if it stands still, set the inputs given, hold reset for some cycles."""
    global clock
    if clock is None or clock.done():
        clock = cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    for k, v in inputs.items():
        getattr(dut, k).value = v
    dut.rst_n.value = 0
    await Timer(5, "ns")
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)


class Source:
    """Sends items, dicts of port name -> value. gap: chance of a pause before an item, per cycle."""

    def __init__(self, dut, valid, ready, items, gap=0.0, after=None):
        self.valid, self.ready = getattr(dut, valid), getattr(dut, ready)
        self.items = iter(items)
        self.dut, self.gap, self.after = dut, gap, after
        self.h = {}
        self.busy = self.done = False
        self.sent = 0
        self.first = self.last = None

    def drive(self, r, now):
        if self.busy or self.done:
            return
        if (self.gap and r.random() < self.gap) or (self.after and not self.after()):
            self.valid.value = 0
            return
        item = next(self.items, None)
        if item is None:
            self.done = True
            self.valid.value = 0
            return
        for k, v in item.items():
            if k not in self.h:
                self.h[k] = getattr(self.dut, k)
            self.h[k].value = v
        self.valid.value = 1
        self.busy = True

    def sample(self, now):
        if self.busy and int(self.ready.value):
            self.busy = False
            self.sent += 1
            self.first = now if self.first is None else self.first
            self.last = now


class Sink:
    """Collects tuples of the named ports. stall: chance of not being ready, per cycle; may be a function of the cycle."""

    def __init__(self, dut, valid, ready, ports, want, stall=0.0):
        self.valid, self.ready = getattr(dut, valid), getattr(dut, ready) if ready else None
        self.ports = [getattr(dut, p) for p in ports]
        self.want, self.stall = want, stall
        self.got = []
        self.first = self.last = None
        self.r = 1

    def drive(self, r, now):
        if self.ready is None:
            return
        s = self.stall(now) if callable(self.stall) else self.stall
        self.r = int(not s or r.random() >= s)
        self.ready.value = self.r

    def sample(self, now):
        if self.r and int(self.valid.value):
            self.got.append(tuple(int(p.value) for p in self.ports))
            self.first = now if self.first is None else self.first
            self.last = now

    @property
    def done(self):
        return len(self.got) >= self.want


async def play(dut, sources, sinks, r, quiet=3000, settle=40, cut=0):
    """Run until every source is empty and every sink has what it wants, then a little longer.

    cut: stop after so many cycles, in the middle of everything; a reset has to follow.
    """
    now, still, seen = 0, 0, None
    everything = sources + sinks
    left = None
    while not cut or now < cut:
        for p in everything:
            p.drive(r, now)
        await ReadOnly()
        for p in everything:
            p.sample(now)
        await RisingEdge(dut.clk)
        now += 1
        state = [s.sent for s in sources] + [len(s.got) for s in sinks]
        still = still + 1 if state == seen else 0
        seen = state
        assert still < quiet, f"nothing moves after {now} cycles: sent {[s.sent for s in sources]}, got {[len(s.got) for s in sinks]} of {[s.want for s in sinks]}"
        if all(p.done for p in everything):
            left = settle if left is None else left - 1
            if left == 0:
                break
    if cut:
        assert not all(p.done for p in everything), "cut too late: nothing was under way"
        return now
    for s in sinks:
        assert len(s.got) == s.want, f"{len(s.got)} results, expected {s.want}"
    return now
