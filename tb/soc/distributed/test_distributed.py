"""A single three-layer job. Both physical engines must return correct partial sums."""
import os
from pathlib import Path

import cocotb
from cocotb.triggers import Timer, gather

# tb/m4.py reserves MODEL for physical engine shapes.
if os.environ.get("MODEL") in ("demo_a", "demo_b"):
    os.environ["PACKAGE_MODEL"] = os.environ.pop("MODEL")

import mini_ctl
from kernels import Kernels
from expert import Engine
from test_connected import ConnectedEngine, counts


class Pipeline(Engine):
    def __init__(self, dut, nets, t):
        self.t, self.const = t, None
        self.stream, self.records = {}, {}
        self.ends = [ConnectedEngine(dut, net, i, t) for i, net in enumerate(nets)]
        for engine in self.ends:
            engine.stream, engine.records = self.stream, self.records

    @property
    def layers(self):
        return sum(engine.layers for engine in self.ends)

    @property
    def quarters(self):
        return sum(engine.quarters for engine in self.ends)

    async def wait_stacks(self):
        await self.ends[0].wait_stacks()

    def owner(self, no):
        return self.ends[self.t.entries[no]["layer"] % 2]

    def finished(self, step, no, record):
        end = self.owner(no)
        end.const = self.const
        return end.finished(step, no, record)

    def run(self, tr, fields, writes):
        return self.owner(tr.no).run(tr, fields, writes)


@cocotb.test(timeout_time=3_000_000, timeout_unit="ns")
async def distributed(dut):
    dut.cpu0.rst_n.value = dut.cpu1.rst_n.value = 0
    waves, seed = int(os.environ["WAVES"]), int(os.environ["MINI_SEED"])
    model, size = os.environ["PACKAGE_MODEL"], int(os.environ["PAGES"])
    nets = [dut.die[d].engine.u_net for d in (0, 1)]

    async def boot_peer():
        await Timer(6, "ns")
        other = mini_ctl.SimRig(dut.cpu1, die=1, run=False, seed=seed)
        fw = Path(os.environ["FW"])
        await other.start(mini_ctl.virt.hexwords(fw / "rom.hex"), (fw / "ctl.bin").read_bytes())
        await other.ready()
        dut._log.info("BOOT CPU1 firmware ready")
        return other

    async def monitor():
        while True:
            await Timer(10_000, "ns")
            totals = [sum(counts(dut, "beats", d, c, p) for c in (0, 1) for p in range(4)) for d in (0, 1)]
            dut._log.info(f"PROGRESS open={int(dut.opened.value):04b} returned_beats={totals}")

    watcher = cocotb.start_soon(monitor())
    kernels = Kernels(os.environ["KERNEL_BUILD"])

    def connect(t):
        pipeline = Pipeline(dut, nets, t)
        pipeline.kernels = kernels
        return pipeline

    try:
        peer, _ = await gather(boot_peer(), mini_ctl.check(dut.cpu0, model, waves, seed, connected=connect))
    finally:
        kernels.close()
    assert all(kernels.totals[name] for name in ("attention", "matrix", "norm_rope_unit"))
    assert kernels.totals["router_top4" if model == "demo_a" else "route6"] > 0
    dut._log.info(f"KERNELS {dict(kernels.totals)} PASS")
    watcher.cancel()
    assert peer.box("n_faults") == 0
    for d, net in enumerate(nets):
        layers = 4 if d == 0 else 2
        assert int(net.complete.value) == int(net.post.value) == layers
        expected = size // 12 * layers
        for c in (0, 1):
            s = 2*d+c
            pages = [counts(dut, "pages", d, c, p) for p in range(4)]
            beats = [counts(dut, "beats", d, c, p) for p in range(4)]
            assert pages == [expected] * 4 and beats == [expected * 64] * 4, (s, pages, beats)
            by_chan = [(int(dut.returns.value) >> (32*(s*16+k))) & 0xffffffff for k in range(16)]
            assert by_chan == [8*len(range(k, expected//2, 16)) for k in range(16)], (s, by_chan)
            assert all(by_chan) and sum(by_chan) == sum(pages)
            dut._log.info(f"PATH stack={s} channels={by_chan} pages={sum(pages)} beats={sum(beats)} PASS")
    dut._log.info(f"DISTRIBUTED model={model} seed={seed} waves={waves} channels=64 steps=2 layers=3 PASS")
