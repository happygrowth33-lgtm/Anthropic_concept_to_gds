"""Drives the block management, one input vector per cycle, and holds every step of it against model.py.

The engine works on one step at a time. Python sees when a step writes its result (state and kind of the step are
among the signals of the bench), lets the model do the same step and compares: answers, events, look-ups, at quiet
moments the complete tables. Where the design may choose (which of the free blocks with the same wear, which of the
waiting jobs comes first) the model takes over its choice after checking that it was allowed.
"""
import os
import random
from collections import deque
from pathlib import Path

import cocotb
from cocotb.triggers import FallingEdge

import fields
from model import (ASK, BAD, CLEAR, DONE, ERASE, ERFAIL, FAIL, FREE, FULL, LETGO, NONE, OPEN, SWAP, TABLE, USED, Entry, Model, Phy, Settings, Wrong, need)
from start import power_up

P = dict(p.split("=") for p in os.environ["BLK_PARAMS"].split(",") if p)
PL_LG, BLK_LG, LB_W, SPARES = (int(P.get(k, d)) for k, d in (("PL_LG", 4), ("BLK_LG", 3), ("LB_W", 3), ("SPARES", 2)))
NP, NB, NX, PAGES, ZB = 1 << PL_LG, 1 << LB_W, (1 << LB_W) + SPARES, 1 << BLK_LG, 1
ZONES = NB >> ZB
INTO, OUT = fields.lists(PL_LG, BLK_LG, LB_W)
AT_I, AT_O = fields.places(INTO), fields.places(OUT)
W_I = sum(n for *_, n in INTO)
STEPS, KINDS = fields.steps((Path(os.environ["RTL"]) / "hbf_blk_eng.sv").read_text())
PB = fields.PB_W
WAIT_EV = 16                                # cycles between the last read of a block and what makes it change hands
LONG = 40 * NP * NB + 20000                 # more than everything that goes through the tables takes
QUEUE = 2000                                # cycles that a report about too many reads may wait for the engine


def num(b, p):
    return b << PL_LG | p


def split(v):
    return v >> PL_LG, v & NP - 1


class Bench:
    def __init__(self, dut, wls=1, keep=0, rd_limit=1 << 19, lost_limit=2, seed=None):
        self.d = dut
        self.rng = random.Random(cocotb.RANDOM_SEED if seed is None else seed)
        self.m = Model(PL_LG, BLK_LG, LB_W, SPARES, ZB)
        self.inp = {}
        self.k = 0
        self.last = dict.fromkeys(("st", "kind", "s_b", "s_bo", "s_p", "s_pg", "s_second", "s_phys", "er_valid"), 0)
        self.last["st"] = "IDLE"
        self.settings(wls=wls, keep=keep, rd_limit=rd_limit, lost_limit=lost_limit)
        self.now = Settings(wls, keep, lost_limit, rd_limit)    # what the engine sees of them in this cycle
        self.at = {}                        # {state of the engine: what it saw when it was last in it}
        self.limits = deque()               # (cycle, rd_limit): since when it is as it is
        self.forget()
        self.latency = {}
        self.erased = []
        self.stop = 0
        self.adopt, self.torn = False, {}
        self.work = {}                      # {what: cycles since when it is under way}

    def settings(self, **kw):
        """At any time, whatever is under way: each decision is judged by what the engine sees in that cycle."""
        self.inp |= {f"cfg_{k}": v for k, v in kw.items()}

    def forget(self):
        """Everything that is under way in the bench, at the beginning and after a reset."""
        for k in ("wb_valid", "lk_valid", "mp_valid", "ue_valid", "ev_valid", "ed_valid", "ad_valid", "bm_req", "bq_req", "tb_valid", "walk",
                  "er_ready", "ib_ready", "ad_stop"):
            self.inp[k] = 0
        self.inp["lv_ready"] = 1
        self.wq = deque()                   # questions of the write path: (op, block, plane, page, what happens with the answer)
        self.asked = None
        self.lk, self.mp = None, [None, None]       # look-ups of the last cycles, with the right answers
        self.mp1 = [None, None]
        self.evq = [deque(), deque()]
        self.lk_q, self.mp_q, self.ue_q = deque(), [deque(), deque()], [deque(), deque()]
        self.gone = [deque(), deque()]      # lost pages on their way to the engine: (page, the list may have been full)
        self.ev_at = [-99] * NP             # last cycle with a read of this plane
        self.events = []
        self.tb, self.tb_in = deque(), deque()
        self.job, self.done = None, {}
        self.er_todo, self.ed_todo = deque(), deque()
        self.ed_said = [0] * NP
        self.bm = self.bq = None
        self.bq_new = self.bm_new = None
        self.dirt = 0
        self.vo = 0

    # ---------------------------------------------------------------- one cycle
    async def cycle(self, n=1):
        for _ in range(n):
            await FallingEdge(self.d.clk)
            self.sample(int(self.d.mon_i.value), int(self.d.mon_o.value))
            self.drive()

    def drive(self):
        v = 0
        for k, x in self.inp.items():
            pos, mask = AT_I[k]
            v |= (x & mask) << pos
        self.d.drv.value = v

    def sample(self, vi, vo):
        self.k += 1
        self.vo = vo
        for what, there in (("question", self.asked), ("erase", self.m.job_e), ("job", self.m.job_s), ("ib", self.m.ib)):
            self.work[what] = self.work.get(what, 0) + 1 if there else 0
        i = lambda k: vi >> AT_I[k][0] & AT_I[k][1]
        o = lambda k: vo >> AT_O[k][0] & AT_O[k][1]
        try:
            self.look_back(o)
            self.step(i, o)
            self.pins(i, o)
            need(not o("idle") or max(self.work.values()) < 5, "idle, although there is work:", self.work)
            self.look(i)
        except Wrong as e:
            raise Wrong(f"cycle {self.k}: {e}") from None

    def look_back(self, o):
        """Answers to the look-ups of the cycles before."""
        if self.lk:
            what, (ret, over, blank) = self.lk
            got = o("lk_retired"), o("lk_over"), o("lk_blank")
            need(got[0] == ret and (ret or got[1:] == (over, blank)), f"flags of block {what}: {got} instead of {(ret, over, blank)}")
        for c in range(2):
            if self.mp1[c]:
                b, p, g, n, dont = self.mp1[c]
                got = o("mr_phys") >> c * PB & 127
                need(dont or got == n, f"page {g} of block {b}.{p} looked for in {got} instead of {n}")
                if not dont:
                    self.answered(b, p, g, n)
        need(o("ue_retire") == 0, "a read gives a block up")
        self.lk, self.mp1, self.mp = None, self.mp, [None, None]

    def heard(self, b, p, g):
        """The engine deals with a lost page. Those before it have been left out, which is allowed only with a full list."""
        q = self.gone[p & 1]
        while q:
            page, full = q.popleft()
            if page == (b, p, g):
                return
            need(full, f"lost page {page[2]} of block {page[0]}.{page[1]} forgotten")
            self.m.did("lost page left out, the list was full")
        raise Wrong(f"lost page {g} of block {b}.{p}, which nobody has reported")

    def answered(self, b, p, g, n):
        """For the tests: the sense that follows a look-up."""

    # ---------------------------------------------------------------- steps of the engine
    def step(self, i, o):
        m, was = self.m, self.last
        st, kind = STEPS[o("st")], KINDS[o("kind")]
        b, bo, p, g, k, s = (was[x] for x in ("s_b", "s_bo", "s_p", "s_pg", "kind", "st"))
        if s in ("ACT", "PUT", "NON3", "DEC"):
            m.at = dict(choice=self.at.get("SEL"), entry=self.at.get(s), drop=(self.at.get("NON1"), self.at.get("NON2")))
        if o("wa_valid"):
            need(self.asked is not None, "an answer without a question")
            op, wb, wp, wg, then, t0 = self.asked
            self.asked = None
            ans = tuple(o(k) for k in ("wa_status", "wa_info", "wa_phys", "wa_erase", "wa_next"))
            m.wb(op, wb, wp, wg, ans)
            self.latency.setdefault((op, wg == 0), []).append(self.k - t0)
            self.work["question"] = 0
            if then:
                then(*ans)
        if s == "REL":
            m.leave(self.at["REL"].lost_limit)
        passed = s == "DEC" and st == "IDLE"
        if k == "K_UE" and (s == "ACT" or passed):
            self.heard(b, p, g)
        if k == "K_UE" and s == "ACT":
            m.lost(b, p, g)
        elif k == "K_OV" and s == "DEC":
            m.too_often(b, p, was["s_phys"], min(x for _, x in self.limits))
        elif k in ("K_SWAP", "K_FREE", "K_MARK", "K_CLEAR") and passed:
            m.pass_over(k, b, bo, p)
        elif s == "ACT" and k == "K_SWAP":
            m.swap(b, bo, p, was["s_second"])
        elif s == "ACT" and k == "K_CLEAR":
            m.clear(b, p)
        elif s == "ACT" and k == "K_FREE":
            m.let_go(b, p)
        elif s == "ACT" and k == "K_MARK":
            m.mark(b, p)
        elif s == "ACT" and k == "K_SCRUB":
            m.erased(p, self.ed_said[p])
        if o("er_valid") and not was["er_valid"]:
            m.erase(o("er_plane"), o("er_phys"))
            self.erased.append((o("er_plane"), o("er_phys")))
        if o("tab_dirty"):
            self.dirt += 1
        if st == "IDLE" and not self.inp.get("own"):    # the step before this cycle has shown all it did
            need(not m.leaving, "blocks that were not released:", m.leaving)
            need(bool(self.dirt) == bool(m.dirty), f"tab_dirty {self.dirt} times, {m.dirty} blocks became bad or retired")
            self.dirt = m.dirty = 0
        if o("ad_done"):
            m.finish(o("ad_dop"), o("ad_status"), o("ad_left"))
            self.done[o("ad_dop")] = (o("ad_status"), o("ad_left"))
        if st == "RD1":                         # a new step of the engine
            self.at.clear()
        v = o("s_cfg")
        self.at[st] = self.now = Settings(v >> 23, v >> 22 & 1, v >> 20 & 3, v & 0xFFFFF)
        if not self.limits or self.limits[-1][1] != self.now.rd_limit:
            self.limits.append((self.k, self.now.rd_limit))
        while len(self.limits) > 1 and self.limits[1][0] < self.k - QUEUE:
            self.limits.popleft()
        self.last = dict(st=st, kind=kind, er_valid=o("er_valid") and not i("er_ready"),
                         **{x: o(x) for x in ("s_b", "s_bo", "s_p", "s_pg", "s_second", "s_phys")})

    # ---------------------------------------------------------------- pins with a handshake
    def pins(self, i, o):
        m, x, rng = self.m, self.inp, self.rng
        # write path
        if i("wb_valid") and o("wb_ready"):
            self.asked = (*self.wq.popleft(), self.k)
        if self.wq and self.asked is None:
            op, b, p, g, _ = self.wq[0]
            x |= dict(wb_valid=1, wb_op=op, wb_block=num(b, p), wb_page=g)
        else:
            x["wb_valid"] = 0
        # reads for the counters
        for c in range(2):
            if i("ev_valid") >> c & 1 and o("ev_ready") >> c & 1:
                b, p, n = self.evq[c].popleft()
                m.read(p, n)
                self.ev_at[p] = self.k
        self.pair("ev", [q[0] if q else None for q in self.evq], ("ev_block", LB_W + PL_LG, lambda e: num(e[0], e[1])), ("ev_phys", PB, lambda e: e[2]))
        # Secure Erase
        x["ed_valid"] = 0
        if o("er_valid") and i("er_ready"):
            self.er_go(o("er_plane"), o("er_phys"))
        x["er_ready"] = self.er_take()
        if self.ed_todo and self.ed_todo[0][0] <= self.k:
            _, p, bad = self.ed_todo.popleft()
            self.ed_said[p] = bad
            x |= dict(ed_valid=1, ed_plane=p, ed_fail=bad)
        # contents that are gone
        if o("ib_valid"):
            need(m.ib, "ib_valid without a reason")
            need(split(o("ib_block")) == m.ib[0], f"ib_block {split(o('ib_block'))} instead of {m.ib[0]}")
            if i("ib_ready"):
                m.ib.pop(0)
        x["ib_ready"] = self.ib_take()
        # jobs
        if i("ad_valid") and o("ad_ready"):
            m.start(*self.job)
            self.job = None
        if self.job:
            op, a, b, z = self.job
            x |= dict(ad_valid=1, ad_op=op, ad_a=a, ad_b=b, ad_zones=z)
        else:
            x["ad_valid"] = 0
        if i("ad_stop"):
            m.stop()
        x["ad_stop"] = self.stop
        # questions of the registers
        if o("bm_ack"):
            idx, before = self.bm
            self.bm = None
            got, now = int(self.d.bm_data.value), self.bitmap(idx)
            need(before & ~got == 0 and got & ~now == 0, f"bitmap of retired blocks, word {idx}")
            m.did("bitmap")
        if self.bm_new is not None and self.bm is None:
            self.bm, self.bm_new = (self.bm_new, self.bitmap(self.bm_new)), None
        x |= dict(bm_req=int(self.bm is not None), bm_idx=self.bm[0] if self.bm else 0)
        if o("bq_ack"):
            b, p = self.bq
            self.bq = None
            self.same(b, p, o("bq_map"), "bq_map")
            n = m.e[b, p].phys
            if n <= NX:
                self.same_phy(p, n, o("bq_phy"), "bq_phy")
            m.did("entries read by the registers")
        if self.bq_new is not None and self.bq is None:
            self.bq, self.bq_new = self.bq_new, None
        x |= dict(bq_req=int(self.bq is not None), bq_block=num(*self.bq) if self.bq else 0)
        # hbf_boot
        if i("tb_valid") and o("tb_ready"):
            we, sel, n, p, v = self.tb.popleft()
            if not we:
                self.tb_in.append((sel, n, p, v))
        if self.tb:
            we, sel, n, p, v = self.tb[0]
            x |= dict(tb_valid=1, tb_we=we, tb_sel=sel, tb_addr=num(n, p), tb_wdata=v if we else 0)
        else:
            x["tb_valid"] = 0
        if o("tb_rvalid"):
            sel, n, p, check = self.tb_in.popleft()
            check(sel, n, p, o("tb_rdata"))
        self.walked = o("walk_done")
        # events
        if o("lv_valid") and i("lv_ready"):
            v = o("lv_event")
            self.events.append((v >> 40, v >> 36 & 15, v >> 33 & 7, v >> 23 & 127, v & 0x7FFFFF))
            need(v >> 30 & 7 == 0, "lvl of an event")
        while self.events and m.events:
            got, want = self.events.pop(0), m.events.pop(0)
            need(got == want, f"event {got} instead of {want}")
        x["lv_ready"] = self.lv_take()

    def pair(self, name, what, *ports):
        x = self.inp
        x[f"{name}_valid"] = sum(1 << c for c in range(2) if what[c] is not None)
        for port, w, f in ports:
            x[port] = sum((f(what[c]) if what[c] is not None else self.rng.getrandbits(w)) << c * w for c in range(2))

    # how the bench answers; tests put their own behaviour in here
    def er_take(self):
        return 1

    def er_go(self, p, n):
        self.ed_todo.append((max(self.k + 40, self.ev_at[p] + WAIT_EV), p, 0))

    def ib_take(self):
        return 1

    def lv_take(self):
        return 1

    # ---------------------------------------------------------------- look-ups
    def look(self, i):
        """What is asked in this cycle, and what the answer has to be: the state behind the step of this cycle."""
        m = self.m
        if i("lk_valid"):
            blk, p = i("lk_block") >> PL_LG, i("lk_block") & NP - 1
            self.lk = ((blk, p), m.flags(blk, p) if blk < NB else (1, 0, 0))
        for c in range(2):
            if i("mp_valid") >> c & 1:
                v, g = i("mp_block") >> c * (LB_W + PL_LG), i("mp_page") >> c * BLK_LG & PAGES - 1
                b, p = v >> PL_LG & NB - 1, v & NP - 1
                e, n = m.e[b, p], m.where(b, p, g)
                dont = e.retired or e.phys == NONE
                if not dont and not e.blank:
                    m.check_page(b, p, g, n)
                self.mp[c] = (b, p, g, n, dont)
            if i("ue_valid") >> c & 1:
                v = i("ue_page") >> c * 23 & 0x7FFFFF
                p, g, b = v & NP - 1, v >> PL_LG & PAGES - 1, v >> PL_LG + BLK_LG
                if b < NB:
                    self.gone[c].append(((b, p, g), len(self.gone[c]) >= 8))
        x = self.inp
        x["lk_valid"] = 0
        if self.lk_q:
            b, p = self.lk_q.popleft()
            x |= dict(lk_valid=1, lk_block=num(b, p))
        self.pair("mp", [q.popleft() if q else None for q in self.mp_q], ("mp_block", LB_W + PL_LG, lambda e: num(e[0], e[1])), ("mp_page", BLK_LG, lambda e: e[2]))
        self.pair("ue", [q.popleft() if q else None for q in self.ue_q], ("ue_page", 23, lambda e: (e[0] << BLK_LG | e[2]) << PL_LG | e[1]))

    # ---------------------------------------------------------------- comparisons
    def bitmap(self, idx):
        v = 0
        for j in range(512):
            b, p = split(idx << 9 | j)
            v |= (b >= NB or self.m.e[b, p].retired) << j
        return v

    def same(self, b, p, v, who):
        e = self.m.e[b, p]
        got = Entry.unpack(v)
        # `phys` of a block without contents and `next` behind a retirement are nobody's business, but they are the same all the same
        need(got.pack() == e.pack(), f"{who}: block {b}.{p}: {got} instead of {e}")

    def same_phy(self, p, n, v, who):
        x, got = self.m.f[p][n], Phy.unpack(v)
        if self.adopt:
            free = self.torn.get((p, n), ())
            if "state" in free and got.state == BAD:
                x.state = BAD
            if "lost" in free and got.lost == 0:
                x.lost = 0
            if self.before(x.reads, got.reads, 6) or ("reads" in free and got.reads == 0):
                x.reads = got.reads
        late = 6 if self.k - self.ev_at[p] < 12 else 0      # reads that are still on their way to the counter
        need((got.state, got.lost, got.pec) == (x.state, x.lost, x.pec) and self.before(x.reads, got.reads, late),
             f"{who}: physical block {n} of plane {p}: {got} instead of {x}")

    @staticmethod
    def before(now, then, reads):
        """Was the count `then`, at most so many reads ago?"""
        if then > now >= FULL - 63:                         # it has gone round
            then -= 64
        return now - reads <= then <= now

    def check_tb(self, sel, n, p, v):
        (self.same_phy(p, n, v, "tb") if sel else self.same(n, p, v, "tb"))

    async def compare(self):
        """All tables, by way of the port of hbf_boot."""
        for p in range(NP):
            self.tb.extend((0, 0, b, p, self.check_tb) for b in range(NB))
            self.tb.extend((0, 1, n, p, self.check_tb) for n in range(NX + 1))
        await self.until(lambda: not self.tb and not self.tb_in, "answers of tb_*", LONG)

    async def until(self, cond, what, limit=20000):
        for _ in range(limit):
            if cond():
                return
            await self.cycle()
        raise Wrong(f"cycle {self.k}: waited too long for {what}")

    # ---------------------------------------------------------------- longer things
    async def start(self, tables=None):
        self.d.misuse.value = 0
        self.drive()
        await power_up(self.d.clk, self.d.rst_n)
        await FallingEdge(self.d.clk)
        self.d.rst_n.value = 1
        self.inp |= dict(own=1)
        await self.cycle(2)
        self.last["st"] = "IDLE"
        self.load()
        await self.until(lambda: not self.tb, "writes of the tables", LONG)
        await self.walk()
        return self

    def load(self):
        """The tables of the model into the design, as hbf_boot does it."""
        for p in range(NP):
            self.tb.extend((1, 0, b, p, self.m.e[b, p].pack()) for b in range(NB))
            self.tb.extend((1, 1, n, p, self.m.f[p][n].pack()) for n in range(NX + 1))

    async def walk(self):
        await self.cycle(8)
        self.m.walk(self.now.lost_limit)
        self.inp["walk"] = 1
        t0 = self.k
        await self.until(lambda: self.walked, "walk_done", LONG)
        self.walk_took = self.k - t0
        self.inp["walk"] = 0
        await self.compare()
        await self.cycle(40)                # a division takes 33
        self.numbers()
        self.m.invariants()
        self.inp["own"] = 0
        await self.cycle(3)

    def out(self, k):
        return self.vo >> AT_O[k][0] & AT_O[k][1]

    def numbers(self):
        want = self.m.stats()
        bad = {k: (self.out(k), want[k]) for k in want if self.out(k) != want[k]}
        need(not bad, "numbers (is, should be):", bad)

    async def reset(self):
        """In the middle of whatever is going on, then a warm start: the tables are as they were."""
        m, was = self.m, self.last
        st = STEPS[int(self.d.o.value) >> AT_O["st"][0] & AT_O["st"][1]]
        # A step that writes more than once, and was not at its end: this is what may be in the tables already
        self.torn = {}
        if self.asked and was["kind"] == "K_WB":
            op, _, p, g, *_ = self.asked
            b = self.asked[1]
            e = m.e[b, p]
            if op == ERFAIL or op == OPEN:
                mine = m.op[p][1] if m.opening(b, p) else e.phys
                limits = [self.at[x].lost_limit for x in ("NON1", "NON2") if x in self.at]
                self.torn = {(p, n): {"state"} for n in range(NX) if (op == ERFAIL and n == mine) or any(m.weak(m.f[p][n], x) for x in limits)}
            elif op == DONE and g == 0:
                self.torn = {(p, m.op[p][1] if m.opening(b, p) else e.phys): {"reads"}}
        elif was["kind"] == "K_CLEAR":
            self.torn = {(was["s_p"], n): {"lost"} for n in range(NX)}
        elif was["kind"] == "K_SCRUB" and m.fly[was["s_p"]] is not None:
            self.torn = {(was["s_p"], m.fly[was["s_p"]]): {"reads"}}
        m.did("reset in state " + st)
        m.cut()
        self.d.rst_n.value = 0
        self.forget()
        self.stop = 0
        self.inp["own"] = 1
        self.drive()
        self.last |= dict(st="IDLE", kind="K_TB", er_valid=0)
        await self.cycle(self.rng.randrange(2, 6))
        self.d.rst_n.value = 1
        await self.cycle(2)
        self.adopt = True                   # reads that were on their way to the counters are lost
        await self.walk()
        self.adopt = False

    def ask(self, op, b, p, g, then=None):
        self.wq.append((op, b, p, g, then))

    async def question(self, op, b, p, g):
        """One question and its answer."""
        got = []
        self.ask(op, b, p, g, lambda *a: got.append(a))
        await self.until(lambda: got, "wa_valid", 2000)
        return got[0]

    async def write(self, b, p, g=None, fail=0, erfail=0):
        """One page, from OPEN to DONE or FAIL. The status that the host gets."""
        g = (0 if self.m.e[b, p].blank or self.m.e[b, p].failed else self.m.e[b, p].next) if g is None else g
        a = await self.question(OPEN, b, p, g)
        while a[0] == 0 and erfail and g == 0:
            erfail -= 1
            await self.cycle(WAIT_EV)
            a = await self.question(ERFAIL, b, p, 0)
        if a[0] == 0:
            await self.cycle(WAIT_EV)
            a = await self.question(FAIL if fail else DONE, b, p, g)
        return a[0]

    async def fill(self, b, p, pages=PAGES):
        for g in range(pages):
            need(await self.write(b, p, g) == 0, f"page {g} of block {b}.{p} not written")

    async def read_all(self, planes=None, ev=False):
        """Every page of the planes is looked for; the model compares what is there."""
        for p in planes if planes is not None else range(NP):
            for b in range(NB):
                self.lk_q.append((b, p))
                self.mp_q[p & 1].extend((b, p, g) for g in range(PAGES))
        await self.until(lambda: not self.lk_q and not any(self.mp_q), "look-ups", LONG)
        await self.cycle(3)

    async def job_done(self, op, a=0, b=0, zones=0, wait=True, limit=60000):
        self.done.pop(op, None)
        self.job = (op, a, b, zones)
        if wait:
            await self.until(lambda: op in self.done, "ad_done", limit)
            return self.done[op][0]

    async def rest(self):
        """Until nothing is under way, then everything is compared."""
        await self.until(lambda: self.out("idle") and not (self.wq or self.asked or self.job or self.m.job_e or self.m.job_s or self.ed_todo or any(self.evq)), "quiet", 60000)
        await self.cycle(40)
        self.numbers()
        await self.compare()
        need(not self.m.events and not self.events, "events", self.events, self.m.events)
        need(all(full for q in self.gone for _, full in q), "lost pages that the engine has not heard of", self.gone)
        self.m.invariants()
