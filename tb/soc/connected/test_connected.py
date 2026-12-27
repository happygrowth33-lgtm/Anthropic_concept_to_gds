"""One clock timeline, two controller programs and four booted base dies."""
import os
from pathlib import Path

import cocotb
from cocotb.triggers import Timer, gather
from cocotb.utils import get_sim_time

import mini_ctl
from expert import A, Engine
from images import MODELS


class ConnectedEngine(Engine):
    """Drive the in-process adapter queues and consume only its returned packets."""

    def __init__(self, package, net, core, t):
        self.package = package
        self.net = net
        self.t, self.site = t, A.Site()
        self.folder = Path(os.environ["WORK"]) / f"core{core}"
        self.layers = self.quarters = self.consumed = 0
        self.stream, self.history, self.records = {}, [], {}
        self.const = self.active = None

    async def wait_stacks(self):
        while int(self.package.opened.value) != 15:
            await Timer(100, "ns")
        self.net._log.info("All four HBF stacks open")

    def finished(self, step, no, record):
        key = step, self.t.entries[no]["layer"]
        if self.active is None:
            acts, choices = self.stream[key]
            assert acts and choices and self.const is not None
            layer = self.records.pop((step, no))
            assert A.split(layer)[-1] == record
            words = [] if self.layers else [(0, 4, self.const)]
            words.extend([(0, 2, layer), *acts, *choices])
            assert 0 < len(words) <= len(self.net.inbox)
            for i, (src, place, word) in enumerate(words):
                self.net.inbox[i].value = (src << 637) | (place << 634) | word
            self.net.count.value = len(words)
            self.net.post.value = self.layers + 1
            self.active = key
            self.start = get_sim_time("ns")
            self.net._log.info(f"SUBMIT step={step} layer={key[1]} inputs={len(words)}")
            return False
        assert self.active == key
        assert get_sim_time("ns") - self.start < 500_000, ("engine timeout", key)
        return int(self.net.complete.value) == self.layers + 1

    def run(self, tr, fields, writes):
        key = tr.step, self.t.entries[tr.no]["layer"]
        assert self.active == key and not fields["wait_val"]
        self.active = None
        result = self.consume(tr, fields, writes, key, *self.stream.pop(key), history=self.history)
        self.net._log.info(f"RETURN step={tr.step} layer={key[1]} quarters_so_far={self.quarters}")
        return result


def counts(dut, name, d, c, p):
    return (int(getattr(dut, name).value) >> (32 * (8 * d + 4 * c + p))) & 0xFFFFFFFF


@cocotb.test(timeout_time=3_000_000, timeout_unit="ns")
async def package(dut):
    cores = [(dut.cpu0, dut.eng0.u_net), (dut.cpu1, dut.eng1.u_net)]
    for cpu, _ in cores:
        cpu.rst_n.value = 0
    waves, seed = int(os.environ["WAVES"]), int(os.environ["MINI_SEED"])

    async def execute(d):
        cpu, net = cores[d]
        await mini_ctl.check(cpu, MODELS[d], waves, seed, connected=lambda t: ConnectedEngine(dut, net, d, t))
        assert int(net.complete.value) == int(net.post.value) == 6

    async def monitor():
        while True:
            await Timer(50_000, "ns")
            totals = [sum(counts(dut, "beats", d, c, p) for c in (0, 1) for p in range(4)) for d in (0, 1)]
            dut._log.info(f"PROGRESS open={int(dut.opened.value):04b} returned_beats={totals}")

    watcher = cocotb.start_soon(monitor())
    await gather(execute(0), execute(1))
    watcher.cancel()
    for d, model in enumerate(MODELS):
        expected = int(os.environ[f"SIZE{d}"]) * 2 // 4
        for s in range(4):
            c = s % 2
            lanes = range(d ^ (s // 2), 4, 2)
            pages = [counts(dut, "pages", d, c, p) for p in lanes]
            beats = [counts(dut, "beats", d, c, p) for p in lanes]
            assert pages == [expected] * 2, (d, s, pages, expected)
            assert beats == [n * 64 for n in pages], (d, s, beats)
            dut._log.info(f"PATH die={d} model={model} stack={s} pages={sum(pages)} beats={sum(beats)} PASS")
    dut._log.info(f"PACKAGE seed={seed} waves={waves} cpus=2 stacks=4 paths=8 steps=2 layers=3 PASS")
