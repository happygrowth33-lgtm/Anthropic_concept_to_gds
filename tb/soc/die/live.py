"""Execute the records emitted by ctl_tile, with modeled compute endpoints and DMA readback weights."""

import os
from collections import defaultdict, deque
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

import rules
import soc_ref
import test_ref


def readback(folder, model, seed, ch, expected):
    file = Path(folder) / model / str(seed) / f"ch{ch}.bin"
    raw = np.fromfile(file, dtype=np.uint8)
    assert raw.size == expected.size, (file, raw.size, expected.size)
    lanes = raw.reshape(-1, 4, 4096).transpose(1, 0, 2).copy()
    assert np.array_equal(lanes, expected), f"wrong DMA image for {model}, seed {seed}, channel {ch}"
    return lanes


class Live:
    def __init__(self, ref, folder, nodes, tok, engine=None):
        self.ref, self.nodes, self.tok = ref, nodes, tok
        t = ref.t
        mem = soc_ref.load(t, ref.data)
        for (stack, ch), data in mem.flash.items():
            assert stack == 0
            if engine is None:
                mem.flash[stack, ch] = readback(folder, ref.model, ref.seed, ch, data)
        assert set(mem.flash) == {(0, 0), (0, 1)}
        self.play = soc_ref.Play(t, mem, trace=True)
        self.play.kernels = getattr(engine, "kernels", None)
        self.engine = engine
        if engine is None and (exe := os.environ.get("DIE_ENGINE")):
            from expert import Engine

            self.engine = Engine(exe, f"engine_{ref.model}_{ref.waves}_{ref.seed}", t, mem, ref.seed)
        self.pending = defaultdict(deque)
        self.expected = defaultdict(list)
        for step, no, node, d, h, addr, data in ref.log.writes:
            self.expected[step, no, node].append((d, h, addr, data.tobytes()))
        # The independent oracle multiplies entire matrices without the step table.
        self.case = test_ref.Case(ref.model, ref.seed, ref.steps, layers=3)
        self.checked = self.completed = self.skipped = 0

    def issue(self, step, no, kind, packet):
        for node in packet.targets():
            assert node in self.nodes.of
            self.pending[node, packet.data].append((step, no, kind))

    def ready(self, node, v):
        queue = self.pending.get((node, v))
        if not queue or queue[0][2] != "eng_layer":
            return True
        f = rules.unpack_record("eng_layer", v)
        return sum(c[-1] for c in self.play.nodes[0, *node].cho) >= f["lasts"]

    def execute(self, node, v):
        record = self.begin_record(node, v)
        if record:
            kind, x, f = record
            self.commit_record(node, v, f, getattr(self.play, kind)(x, f))

    def begin_record(self, node, v):
        queue = self.pending.get((node, v))
        if not queue:  # setup records
            return
        step, no, kind = queue.popleft()
        p = self.play
        x = p.nodes[0, *node]
        f = rules.unpack_record(kind, v)
        p.step, p.no, p.at, p.out = step, no, x.id, []
        p.tr = NS(
            step=step,
            no=no,
            node=x.id,
            kind=kind,
            rec=v.to_bytes(64, "little"),
            ask=[],
            hwr=[],
            hwq=[],
            act=[],
            cho=[],
            event=[],
            flash=[],
            add=[],
        )
        return kind, x, f

    def commit_record(self, node, v, f, after):
        # The arithmetic may have taken many package cycles. Commit all
        # writes before issuing the counter update for this record.
        p = self.play
        step, no, kind = p.tr.step, p.tr.no, p.tr.kind
        x = p.nodes[0, *node]
        if self.engine:
            self.engine.collect(p.tr)
            if kind == "eng_layer":
                p.out = self.engine.run(p.tr, f, p.out)
        actual = [(d, h, addr, data.tobytes()) for d, h, addr, data in p.out]
        assert actual == self.expected.pop((step, no, x.id), []), (step, no, node, kind, "write mismatch")
        for d, h, addr, data in p.out:
            p.m.put(d, h, addr, data)
            p.log.writes.append((step, no, x.id, d, h, addr, data))
        if after:
            after()
        if p.tr.cho:
            for engine in p.z.engine:
                self.nodes.go(self.nodes.of[tuple(engine)])
        if p.tr.event:
            self.tok.events[step, node, v] = p.tr.event
        self.completed += 1

    def boundary(self, s):
        if not s:
            return
        p, case = self.play, self.case
        t, mem = p.t, p.m
        # Read the new inputs from the controller after their register and HBM checks.
        r = t.region("numbers")
        mem.put(0, 0, r["base"], self.tok.m.hbm.read(0, 0, r["base"], r["units"] * 64))
        for (h, rho), (_, length, live, _, _, acc) in self.tok.table.items():
            e = mem.table[0, h][rho]
            e.len, e.live, e.acc = length, live, acc
        step = s - 1
        R, q = case.S["num"].shape
        T = test_ref.token(test_ref.DEMO, 0, 0, np.arange(R * q))
        req = np.repeat(np.arange(R), q)
        wrote = [(2 * d + h, a, -(-len(b) // 64), no) for n, no, _, d, h, a, b in p.log.writes if n == step]
        count, skipped = test_ref.compare(
            test_ref.Memory(t, mem, writes=wrote), case.want[step], case.M, case.W, T, req, f"step {step}"
        )
        self.checked += count
        self.skipped += skipped
        told = {token: best for n, _, _, token, best, _ in p.log.tokens if n == step}
        assert np.array_equal(np.array([told[int(i)] for i in T]).reshape(R, q), case.want[step]["best"])
        if s < self.ref.steps:
            numbers = mem.get(0, 0, r["base"], r["units"]).view("<u4")
            assert np.array_equal(numbers[T].reshape(R, q), case.want[s]["num"])
            assert np.array_equal([mem.table[0, 0][i].len for i in range(R)], case.want[s]["len"])

    def finish(self, logger):
        p = self.play
        assert not self.expected and not any(self.pending.values())
        assert self.completed == len(self.ref.log.traffic)
        assert sorted(p.log.tokens) == sorted(self.ref.log.tokens)
        assert sorted(p.log.flash) == sorted(self.ref.log.flash) and p.log.flash
        assert np.array_equal(p.m.half[0, 0], self.ref.mem.half[0, 0])
        if self.engine:
            assert not self.engine.stream and self.engine.layers == self.ref.steps * len(p.t.kinds)
            logger.info(f"ENGINE layers={self.engine.layers} quarters={self.engine.quarters} PASS")
        logger.info(
            f"LIVE completions={self.completed} writes={len(p.log.writes)} flash_ranges={len(p.log.flash)} "
            f"reported_tokens={len(p.log.tokens)} values={self.checked} reused_regions={self.skipped} PASS"
        )
