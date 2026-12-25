"""The control processor of the bench: what host.py needs to know about it, and the start of the complete channel."""
import os

from cocotb.triggers import ClockCycles, FallingEdge, First, Lock, RisingEdge, Timer
from host import Hbf
from npu import IMAGE, PARAMS

SAVED = os.environ["SAVED"] == "1"                  # the experts were written the day before
PATIENCE_US = float(os.environ.get("PATIENCE_US", 20_000))      # longest job of the copy engine


class Port:
    """The copy engine npu_copy, and registers over the sideband."""

    def __init__(self, npu):
        self.n, self.d = npu, npu.d
        self.lock = {k: Lock() for k in "wrs"}
        self.lines = {"W": [], "R": []}
        self.us = {"W": [], "R": []}            # latencies of all bursts so far, ns

    async def until(self, sig, level, what):
        """Wait for the level of a signal of one bit."""
        await RisingEdge(self.d.clk)
        if int(sig.value) != level:
            end = Timer(PATIENCE_US, "us")
            assert await First(RisingEdge(sig) if level else FallingEdge(sig), end) is not end, what
        await RisingEdge(self.d.clk)

    async def reg(self, offset, value=None):
        d = self.d
        async with self.lock["s"]:
            d.sb_we.value, d.sb_mmio.value, d.sb_addr.value, d.sb_wdata.value, d.sb_go.value = value is not None, 1, offset, value or 0, 1
            await ClockCycles(d.clk, 2)
            d.sb_go.value = 0
            await self.until(d.sb_done, 1, f"no answer to the access to register {offset:x}")
            assert not int(d.sb_bad.value), f"register {offset:x} refuses"
            return int(d.sb_q.value)

    async def job(self, k, addr, mem, n, step=4096, mstep=64, len=63, user=0, most=64, gap=0, span=0):
        d, letter = self.d, k.upper()
        async with self.lock[k]:
            for name, v in dict(addr0=addr, step=step, len=len, user=user, mem=mem, mstep=mstep, n=n, gap=gap, span=span, most=most, go=1).items():
                getattr(d, f"{k}_{name}").value = v
            await ClockCycles(d.clk, 3)
            getattr(d, f"{k}_go").value = 0
            await self.until(getattr(d, f"{k}_busy"), 0, f"job {k} {addr:x} x {n} does not end")
            await ClockCycles(d.clk, 2)
            for ln in self.n.new("host.log"):
                self.lines[ln[0]].append([int(x) for x in ln.split()[1:]])
            mine, self.lines[letter] = self.lines[letter], []
            assert sorted(x[1] for x in mine) == list(range(n)), f"{n} bursts, {len(mine)} answers"
            self.us[letter] += [x[4] for x in mine]
            return [(st, info) for _, _, st, info, *_ in sorted(mine, key=lambda x: x[1])]

    async def write(self, *a, **k):
        return await self.job("w", *a, **k)

    async def read(self, *a, **k):
        return await self.job("r", *a, **k)

    async def beats(self, mem, n):
        out = []
        for i in range(n):
            self.d.hm_addr.value = mem + i
            await ClockCycles(self.d.clk, 2)
            out.append(int(self.d.hm_q.value))
        return out

    async def poke(self, mem, beats):
        for i, x in enumerate(beats):
            self.d.hm_addr.value, self.d.hm_d.value, self.d.hm_we.value = mem + i, x, 1
            await RisingEdge(self.d.clk)
        self.d.hm_we.value = 0
        await RisingEdge(self.d.clk)

    async def wait(self, us):
        await Timer(max(1, round(us * 1000)), "ns")

    def irq(self):
        return int(self.d.irq.value)


async def channel(npu, images=1, open_rows=0, **start):
    """Starts the complete channel as the firmware does. If the core dies are new, the flash image is written so many times,
    one behind the other, but not its last `open_rows` rows of pages. Returns the driver."""
    host = Hbf(Port(npu), scratch=1 << PARAMS["HM_LG"] - 1, backup=lambda page: page % IMAGE * 64)
    real = {k: npu.cfg[k] for k in ("cfg_tprog", "cfg_ters")}
    await npu.set(cfg_tprog=1000, cfg_ters=2000)                # start and first load are not measured
    up = await host.start(**start)
    assert up == (3 if SAVED else 1), f"start {up}"
    if not SAVED:
        rows = images * IMAGE // host.planes
        assert images * IMAGE % host.planes == 0 and rows <= host.rows * host.blocks, "the image does not fit"
        rows -= open_rows
        for b in range(-(-rows // host.rows)):
            await host.load(b, lambda r: host.page(b, r) % IMAGE * 64, min(host.rows, rows - b * host.rows))
    await host.settled()
    await npu.set(**real)
    return host
