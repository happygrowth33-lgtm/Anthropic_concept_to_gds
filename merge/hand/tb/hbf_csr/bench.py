"""Python side of tb_hbf_csr.sv: hands over commands, reads the trace, matches answers with commands."""
import os
import random
from collections import defaultdict, deque

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Event, RisingEdge, Timer

from ref import ADM, Csr, flash_status

PARAMS = dict(PL_LG=4, BLK_LG=4, LB_W=3, ZB_LG=1, CNT_W=10, TMO_LG=12, SEV_LG=6, WAIT_LG=8, RST_GAP=64, US_NS=1000, S_US=20,
              ASK_LG=20, OLD_LG=14, RUN_LG=26)
PARAMS.update((k, int(v)) for k, v in (a.split("=") for a in os.environ.get("HBF_PARAMS", "").split(",") if a))
SRC = dict(we=0, lv=1, be=2, he=3)
HEAT = bool(os.environ.get("HBF_HEAT"))         # hbf_therm is in the design (MGT=2): the tests set the temperature, it finds the state and
if HEAT:                                        # sends the events of source `he`
    del SRC["he"]
EV = dict(READ=1, PROG=2, ERASE=3, REFRESH=4, RETIRE=5, SPARE=6, HEAT=7, LINK=8, TABLE=9, JOB=10)


class Cmd:
    """One command of the host and what came back."""
    def __init__(self, port, wr, addr, user, ln, cid, data):
        self.port, self.wr, self.addr, self.user, self.ln, self.id, self.data = port, wr, addr, user, ln, cid, data
        self.flash = user & 3 == 0
        self.beats = []                 # (status, info, data) of every beat, or the one answer of a write
        self.done = None                # cycle of the last answer
        self.want = None

    def __repr__(self):
        return f"{'write' if self.wr else 'read'} port {self.port} id {self.id:04x} addr {self.addr:09x} user {self.user:03x} len {self.ln}"


class Bench:
    def __init__(self, dut):
        self.dut, self.clk = dut, dut.clk
        self.rng = random.Random(cocotb.RANDOM_SEED)
        self.pl, self.lb, self.bk = PARAMS["PL_LG"], PARAMS["LB_W"], PARAMS["BLK_LG"]
        self.ref = Csr(self.pl, self.lb, self.bk, PARAMS["ZB_LG"])
        self.push_q, self.push_ev = deque(), Event()
        self.open = defaultdict(deque)  # (port, is it a write, id): commands without all their answers, oldest first
        self.side = deque()
        self.sided = []                 # finished accesses of the sideband
        self.burst = [None] * 4         # read burst that is coming in
        self.lines = defaultdict(list)  # all other lines of the trace by their letter
        self.trace = None
        self.cmds = []

    def set(self, **kv):
        if HEAT and kv.keys() & {"light", "severe", "shutdown"}:        # 0.5 C a step, default thresholds: 84, 100, 105 C
            self.hot = getattr(self, "hot", {}) | {k: v for k, v in kv.items() if k in ("light", "severe", "shutdown")}
            kv["st_tj"] = max((v for k, v in dict(light=180, severe=205, shutdown=215).items() if self.hot.get(k)),
                              default=kv.get("st_tj", 50) % 160)
        for k, v in kv.items():
            getattr(self.dut, k).value = v

    async def start(self, cold=True, **kv):
        """Clock, reset, first cycles."""
        if self.trace is None:
            for level in (1, 0):                # an edge of the reset before the first one of the clock: until then the registers hold
                self.dut.rst_n.value = level    # anything, and a check that joins two properties with "and" speaks during a reset, too
                await Timer(1, "ns")
            cocotb.start_soon(Clock(self.clk, 1, "ns").start())
            await ClockCycles(self.clk, 2)
            self.trace = open(os.environ["TRACE"])
            cocotb.start_soon(self._pusher())
        d = self.dut
        for s in ("fatal light severe shutdown ces flush shst st_safe st_start st_copy st_avg st_units st_pages st_erases st_pec_sum st_retired "
                  "st_bad st_pec_max p_ar p_aw p_w p_r p_b p_fa p_fr p_sb p_ev w_late r_stop b_stop f_hold h_stop lost ao_dead bm_dead "
                  "bq_dead ad_hold er_hold sj_hold n_way pe_both ad_bad_e ad_bad_s ad_bad_at tr_flash pu_go lk_stat far").split():
            getattr(d, s).value = 0
        self.hot = {}
        self.set(st_spare_min=4, st_share=0xFFFF, st_tj=50, f_lat=40, d_ao=6, d_bq=6, d_ad=30, d_ask=6, d_rest=20, pe_gap=32, lk_gap=40,
                 run=1)
        self.set(cold=int(cold), rst_n=0, tr_flush=1, n_link=self.rng.choice((0, 1, 2, 2, 3, 7)), **kv)
        await ClockCycles(self.clk, 5)
        self.set(tr_flush=0)
        self.trace.seek(0, 2)           # what earlier tests of this run have written
        self.dut.rst_n.value = 1
        await ClockCycles(self.clk, 3)

    async def reset(self, cold=False, **kv):
        """A reset in the middle of everything: nothing of what was under way is answered."""
        self.push_q.clear()
        self.set(cold=int(cold), rst_n=0, n_link=self.rng.choice((0, 1, 2, 2, 3, 7)), **kv)
        await ClockCycles(self.clk, 5)
        await self.sync()
        self.open.clear()
        self.side.clear()
        self.burst = [None] * 4
        self.dut.rst_n.value = 1
        await ClockCycles(self.clk, 3)

    async def _pusher(self):
        d = self.dut
        while True:
            if not self.push_q:
                d.pu_go.value = 0
                self.push_ev.clear()
                await self.push_ev.wait()
            kind, port, data = self.push_q.popleft()
            d.pu_kind.value, d.pu_port.value, d.pu_data.value, d.pu_go.value = kind, port, data, 1
            await RisingEdge(self.clk)

    def push(self, kind, port, data):
        self.push_q.append((kind, port, data))
        self.push_ev.set()

    # ---------------------------------------------------------------- commands
    def cmd(self, port, wr, addr, user=2, ln=0, cid=ADM, data=0):
        c = Cmd(port, wr, addr, user, ln, cid, data)
        self.open[port, wr, cid].append(c)
        self.cmds.append(c)
        self.push(int(wr), port, data << 67 | cid << 53 | addr << 17 | ln << 9 | user)
        return c

    def flash(self, port, wr, page, beat=0, n=1, cid=0, user=0):
        return self.cmd(port, wr, page << 12 | beat << 6, user, n - 1, cid)

    def reg_rd(self, port, off, n=1, mmio=1, cid=ADM):
        return self.cmd(port, False, off << 8 | 0x20, 2 | mmio << 2, n - 1, cid)

    def reg_wr(self, port, off, value, n=1, mmio=1, cid=ADM):
        return self.cmd(port, True, off << 8 | 0x20, 2 | mmio << 2, n - 1, cid, value)

    def sb(self, wr, off, value=0, mmio=1):
        a = dict(wr=int(wr), off=off, value=value, mmio=mmio)
        self.side.append(a)
        self.push(2, 0, int(wr) << 53 | mmio << 52 | off << 32 | value)
        return a

    def link_counters(self):
        """New random values in the counters of the link."""
        self.ref.link = [self.rng.getrandbits(32) for _ in range(8)]
        self.dut.lk_stat.value = sum(w << 32 * i for i, w in enumerate(self.ref.link))

    def aon(self, off, value):
        self.ref.aon[off] = value
        self.push(6, 0, off // 4 << 32 | value)

    def event(self, src, kind, code=0, info=0, lvl=0, phys=0, page=0):
        e = EV[kind] << 40 | code << 36 | info << 33 | lvl << 30 | phys << 23 | page
        self.push(3, SRC.get(src, SRC["be"]), e)
        return e

    def page(self, ch, page, lvl=0, ncorr=0, uecc=0, erased=0):
        self.push(4, ch, uecc << 30 | erased << 29 | ncorr << 26 | lvl << 23 | page)

    def link(self, code):
        self.push(5, 0, code)

    # ---------------------------------------------------------------- trace
    async def sync(self):
        """Read everything that has been written so far."""
        self.dut.tr_flush.value = 1
        await ClockCycles(self.clk, 2)
        self.dut.tr_flush.value = 0
        for line in self.trace.read().split("\n"):
            if line:
                self._line(line.split())

    def _line(self, w):
        kind, cyc = w[0], int(w[1])
        if kind not in "RFBS":
            self.lines[kind].append(w[1:])
            return
        if kind == "S":
            assert self.side, "an answer on the sideband that nobody wants"
            a = self.side.popleft()
            assert (a["wr"], a["mmio"], a["off"]) == (int(w[2]), int(w[3]), int(w[4], 16))
            a.update(data=int(w[6], 16), err=int(w[7]), done=cyc)
            self.sided.append(a)
            return
        port, cid, user = int(w[2]), int(w[3], 16), int(w[4], 16)
        q = self.open[port, kind == "B", cid]
        assert q, f"answer without a command: {w}"
        c = q[0]
        st, info = user >> 2 & 15, user >> 6
        # a wrong type here means that a younger command has overtaken an older one with the same ID
        assert user & 3 == c.user & 3, f"{c}: answer of type {user & 3} at {cyc}, not in order"
        if kind == "R":
            assert self.burst[port] in (None, c), f"burst broken up at {cyc}: {c}"
            last, data = int(w[6]), int(w[7], 16)
            c.beats.append((st, info, data))
            assert last == (len(c.beats) == c.ln + 1), f"{c}: last = {last} after {len(c.beats)} beats"
            assert int(w[5], 16) == (2 if st else 0), f"{c}: resp"
            self.burst[port] = None if last else c
        elif kind == "F":
            last = 1
            c.beats.append((st, info, int(w[7], 16)))
            assert int(w[5]) == c.ln + 1 and w[6] == "1", f"{c}: beats of the flash burst: {w}"
            if st not in (2, 9, 0xA):
                assert int(w[7], 16) == c.addr, f"{c}: data of address {w[7]}, not in order"
        else:
            last = 1
            c.beats.append((st, info, 0))
            assert int(w[5], 16) == (2 if st else 0), f"{c}: resp"
            if c.flash and st not in (0xD, 9):
                assert info == c.addr >> 6 & 7, f"{c}: answer {info} of another command, not in order"
        if last:
            c.done = cyc
            q.popleft()

    async def until(self, done, what, limit=200_000, step=20):
        """Wait for something, but not for ever."""
        for _ in range(0, limit, step):
            if done():
                return
            await ClockCycles(self.clk, step)
        raise AssertionError(f"{what}: not within {limit} cycles")

    def job_runs(self):
        """Does the block management work, or is it asked to?"""
        return int(self.dut.er_on.value) or int(self.dut.sj_on.value) or int(self.dut.ad_valid.value)

    async def idle(self, limit=40_000, side=True):
        """Until everything has been answered."""
        d = self.dut
        left = limit
        while self.push_q or int(d.pu_go.value) or int(d.n_todo.value) or side and int(d.n_side.value):
            step = min(200, left) if left < limit else 20
            await ClockCycles(self.clk, step)
            left -= step
            if left <= 0:
                await self.sync()
                raise AssertionError(f"no answer after {limit} cycles: {[c for q in self.open.values() for c in q][:8]}, "
                                     f"sideband {len(self.side)}")
        await self.sync()

    async def quiet(self, limit=20_000):
        """... and no event is waiting any more."""
        await self.idle(limit)
        await self.until(lambda: not int(self.dut.n_ev.value), "all events taken", limit)
        await ClockCycles(self.clk, 200)
        await self.sync()

    def check(self, cmds=None):
        """Compare the answers of commands other than flash with the reference, in the given order."""
        for c in self.cmds if cmds is None else cmds:
            if c.flash:
                continue
            want = self.ref.command(c.wr, c.addr, c.user, c.ln, c.data)
            assert c.done is not None, f"{c}: not answered"
            assert len(want) == len(c.beats), f"{c}: {len(c.beats)} answers, not {len(want)}"
            for i, (a, b) in enumerate(zip(c.beats, want)):
                allowed = b if isinstance(b, (set, list)) else [b]
                assert any(a[:2] == x[:2] and (x[2] is None or a[2] == x[2]) for x in allowed), \
                    f"{c}, data {c.data:x}, beat {i}: got {a[0]:x}/{a[1]} {a[2]:x}, want " + \
                    " or ".join(f"{x[0]:x}/{x[1]} {'?' if x[2] is None else format(x[2], 'x')}" for x in allowed)
        if cmds is None:
            self.cmds = []

    def check_flash(self, cmds=None, refused=()):
        """Flash commands: answered by the cores, or refused with one of these {(status of a read, of a write, info)}. A read is also
        refused with 0xA, but only if there is a write to its page at its port (when: see order in test_route.py)."""
        writes = {(c.port, c.addr >> 12) for c in self.cmds if c.flash and c.wr}
        for c in self.cmds if cmds is None else cmds:
            if not c.flash:
                continue
            assert c.done is not None, f"{c}: not answered"
            st, info = c.beats[0][:2]
            if not c.wr and c.beats[0] == (0xA, 0, 0):
                assert (c.port, c.addr >> 12) in writes, f"{c}: no write to its page is pending"
                c.refused = True
                continue
            if (st, info) in {(w if c.wr else r, i) for r, w, i in refused} and (c.wr or c.beats[0][2] == 0):
                c.refused = True
                continue
            c.refused = False
            assert (st, info) == (flash_status(c.addr), c.addr >> 6 & 7 if c.wr else 0), f"{c}: {st:x}/{info}"

    def check_side(self, accesses=None):
        for a in self.sided if accesses is None else accesses:
            st, _, data = self.ref.register(a["wr"], a["mmio"], a["off"], a["value"]) if a["mmio"] else (1, 0, 0)
            assert a["err"] == (st != 0), f"sideband {a}: status {st}"
            assert data is None or a["data"] == data, f"sideband {a}: want {data:x}"
        if accesses is None:
            self.sided = []

    def pauses(self, most=160):
        """New random pauses everywhere; often none at all."""
        pick = lambda: self.rng.choice([0, 0, self.rng.randrange(most)])
        self.set(**{p: pick() for p in ("p_ar", "p_aw", "p_w", "p_r", "p_b", "p_fa", "p_fr", "p_sb", "p_ev")}, w_late=self.rng.randrange(2))
