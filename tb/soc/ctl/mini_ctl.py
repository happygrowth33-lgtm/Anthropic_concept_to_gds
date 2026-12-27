"""Demo tables on controller RTL. The die run also uses RTL routers and live endpoint computation."""

import os
import sys
import random
import struct
from collections import Counter
from pathlib import Path
import cocotb
from cocotb.triggers import Timer

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "ref"), str(HERE.parent / "die")]
import test_ctl as tc

p, virt = tc.controller(True)
p.port_node = lambda half, port: (port + 1, 0)
import prep
from sim_port import SimRig
import rig


class Endpoints(tc.Nodes):
    live = None
    connected = None

    def ready(self, g, v):
        return super().ready(g, v) and (not self.live or self.live.ready(g["all"][0], v))

    async def clocked_end(self, g, unit, v):
        await self.connected.execute_record(self.live, g["all"][0], v)
        super().end(g, unit, v)

    def end(self, g, unit, v):
        if self.connected:
            pending = self.live.pending.get((g["all"][0], v))
            if pending and hasattr(self.connected, "execute_record"):
                cocotb.start_soon(self.clocked_end(g, unit, v))
                return
            if pending and pending[0][2] == "eng_layer":
                if not self.connected.finished(*pending[0][:2], v):
                    self.m.later(100, lambda: self.end(g, unit, v))
                    return
        if self.live:
            self.live.execute(g["all"][0], v)
        super().end(g, unit, v)

    def back(self, x, y, k):
        self.m.place(x, y, k)

    def add(self, c, n, xm, ym, source=None):
        if xm & 1 and ym & (1 << p.CTL[1]):
            self.m.b.add(c, n & 0xFFFF, wait=0, source=source)
        # The counter of the controller was updated over the simulated socket.
        # tc.Nodes.add still needs to update the counters of modeled peers.
        super().add(c, n, xm, ym)


class Events(tc.Tokens):
    def end(self, node, v):
        if v & 3 or self.rules.PROG_AT.get(v >> self.prog[0] & ((1 << self.prog[1]) - 1)) != "sample":
            return
        step = (v >> (self.args + 32 * (2 + self.rules.PROG["sample"].index("step")))) & 65535
        key = step, node, v
        items = self.events.pop(key)
        for packet in items:
            w = list(struct.unpack("<16I", packet))
            assert w[0] == 2 | node[0] << 4 | node[1] << 8 and w[2] == step << 10
            for word in w[3:]:
                if word == 0xFFFFFFFF:
                    continue
                token = word >> 20 & 2047
                assert token not in self.told
                self.told[token] = word & 0xFFFFF, word >> 31
            self.lines.setdefault(node, []).append(w)
        self.push(node)


def signature(k):
    return (p.KIND[k.kind] if isinstance(k.kind, str) else k.kind, k.xm, k.ym, k.far, k.addr, k.extra, k.data)


async def check(dut, model, waves, seed, connected=None):
    steps = 2
    # Hold active-low reset over the first three rising edges before the rig
    # can observe traffic. Bench.reset still exercises its normal release.
    dut.rst_n.value = 0
    await Timer(6, "ns")
    ref = prep.make(model, waves, steps, seed, layers=3)
    t = ref.t
    g = SimRig(dut, die=0, run=False, seed=seed)
    m = g.P
    m.cnt = Counter()
    m.on_send, m.on_back = [], []
    r = random.Random(seed)
    nodes = Endpoints(p, m, r, t, False, (20, 400))
    table = {(0, i): [e.base, e.len, e.live, e.fbase, e.cap, e.acc] for i, e in enumerate(ref.tables[0][0, 0]) if e is not None}
    tok = Events(p, m, nodes, r, t, 0, table)
    tok.events = {}
    if connected or os.environ.get("KIND") == "die":
        from live import Live

        assert hasattr(dut, "mesh_idle")
        if connected:
            nodes.connected = connected(t)
            nodes.live = Live(ref, None, nodes, tok, engine=nodes.connected)
        else:
            nodes.live = Live(ref, os.environ["DIE_IMAGES"], nodes, tok)
    else:
        for row in ref.log.traffic:
            if row.event:
                tok.events.setdefault((row.step, row.node[1:], int.from_bytes(row.rec, "little")), []).extend(row.event)
        assert tok.events
    for name in ("image", "numbers", "requests"):
        reg = t.region(name)
        start = reg["base"]
        data = ref.first[0, 0][start * 64 : (start + reg["units"]) * 64].tobytes()
        if name == "image":
            assert data.startswith(t.image())
        m.hbm.write(0, 0, start, data)
    setup, issued = [], []
    n = len(t.entries)

    def verify(s):
        if s > 0:
            tok.follow()
            for (_, i), entry in tok.table.items():
                e = ref.tables[s][0, 0][i]
                assert entry == [e.base, e.len, e.live, e.fbase, e.cap, e.acc], (s, i, entry, e)
            nums = ref.numbers[s - 1].view("<u4")
            assert all(int(nums[i]) == v for i, v in tok.number.items())
        tok.look(f"boundary {s}")
        assert not tok.wrong, tok.wrong[:3]
        if nodes.live:
            nodes.live.boundary(s)

    def packet(k):
        if k.kind == p.KIND["ACK"]:
            for x, y in k.targets():
                for f in m.on_back:
                    f(x, y)
        elif k.kind in (p.KIND["REC"], p.KIND["REG"]):
            if len(setup) < len(t.setup):
                idx = len(setup)
                a, b = signature(k), signature(t.setup[idx])
                assert a == b, (idx, a[:6], b[:6], hex(a[-1] ^ b[-1]))
                if nodes.live and nodes.live.engine and k.kind == p.KIND["REC"]:
                    assert k.addr == 2 and nodes.live.engine.const is None
                    nodes.live.engine.const = k.bits()
                setup.append(k)
            elif k.kind == p.KIND["REC"]:
                s, i = divmod(len(issued), n)
                if i == 0:
                    verify(s)
                e = t.entries[i]
                assert (k.xm, k.ym, k.addr, k.far, k.data) == (e["xm"], e["ym"], e["queue"], 0, tc.record(p.R, e, s)), (
                    s,
                    i,
                    e["kind"],
                )
                if nodes.live:
                    if nodes.connected and e["kind"] == "eng_layer":
                        nodes.connected.records[s, i] = k.bits()
                    if hasattr(nodes.connected, "track"):
                        nodes.connected.track(s, i, k)
                    nodes.live.issue(s, i, e["kind"], k)
                issued.append(k)
            nodes.packet(k)
        return False

    g.b.hooks[:] = [packet]
    fw = Path(os.environ["FW"])
    await g.start(virt.hexwords(fw / "rom.hex"), (fw / "ctl.bin").read_bytes())
    await g.ready()
    if connected:
        dut._log.info(f"BOOT {model} firmware ready")
        await nodes.connected.wait_stacks()
    done = g.box("done")
    await g.command(rig.PLAY, t.image_at, t.segment, steps, 0)
    limit = 3_000_000 if hasattr(nodes.connected, "execute_record") else 1_000_000
    await g.until(lambda: g.box("done") == done + 1 or g.box("n_faults") > 0, limit, "PLAY")
    assert g.box("n_faults") == 0 and g.box("result") == 0, (g.faults(), len(setup), len(issued))
    await g.b.cycles(1500)
    verify(steps)
    assert not tok.events and not tok.wrong and not nodes.wrong
    assert all(not item["busy"] and not any(item["q"].values()) for item in nodes.of.values())
    assert len(setup) == len(t.setup) and len(issued) == n * steps == g.box("records")
    assert tok.accepted == g.box("tokens") and g.box("good") == steps
    g.good()
    if nodes.live:
        nodes.live.finish(dut._log)
        assert int(dut.mesh_idle.value) and int(dut.in_n.value) == int(dut.in_all.value)
        sent, received, copies = (int(v.value) for v in (dut.mesh_sent, dut.mesh_received, dut.mesh_copies))
        assert sent == len(g.b.out) and received > 0 and copies == sum(len(k.targets()) for _, k in g.b.out)
        dut._log.info(f"MESH sent={sent} received={received} copies={copies} PASS")
    dut._log.info(
        f"NUMBER {model} waves={waves} seed={seed} steps={steps} setup={len(setup)} records={len(issued)} checks={tok.checked} accepted={tok.accepted} PASS"
    )
    g.end()


def make_test(model, waves):
    async def run_case(dut):
        await check(dut, model, waves, int(os.environ["MINI_SEED"]))

    run_case.__name__ = f"{model}_w{waves}"
    run_case.__qualname__ = run_case.__name__
    return cocotb.test()(run_case)


demo_a_w1 = make_test("demo_a", 1)
demo_a_w2 = make_test("demo_a", 2)
demo_b_w1 = make_test("demo_b", 1)
demo_b_w2 = make_test("demo_b", 2)
