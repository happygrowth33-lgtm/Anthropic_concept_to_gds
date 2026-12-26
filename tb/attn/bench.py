"""Traffic around the FP8 tile: one loop per clock cycle drives every port and notes every result.

The tests put work into a program of steps ("load a bank", "start a job") that runs in order, as a
controller would do it: a bank is loaded when it is free, a job starts after its operands.
"""
import os

import cocotb
import numpy as np
import ref
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge, Timer

P = {k: int(v) for k, v in (p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p)}
ROWS, BANK_LG, NR, YF_LG = P.get("ROWS", 8), P.get("BANK_LG", 7), P.get("NR", 64), P.get("YF_LG", 7)
NP = max(1, ROWS // NR)                             # result ports
R_W = (ROWS - 1).bit_length()
Y_MASK = (1 << 52) - 1
C0, K0 = 47274, 25                                  # log2(e) / 16 for plain E4M3 inputs


def signed(v, w=52):
    return v - (1 << w) if v >> (w - 1) else v


class Port:
    """A valid/ready pair we drive: the head of the queue stays until it is taken."""

    def __init__(self, dut, name, fields, gap):
        self.v, self.r = getattr(dut, name + "_valid"), getattr(dut, name + "_ready")
        self.f = [getattr(dut, f) for f in fields]
        self.q, self.gap, self.on = [], gap, False
        self.v.value = 0

    def drive(self, rng, allowed=True):
        if not self.on and self.q and allowed and rng.random() >= self.gap:
            for s, x in zip(self.f, self.q[0]):
                s.value = x
            self.v.value, self.on = 1, True

    def sample(self):                               # read only phase
        self.hit = self.on and int(self.r.value)
        return self.hit

    def after(self):
        if self.hit:
            self.q.pop(0)
            self.v.value, self.on = 0, False


class Bench:
    unproven = False                                # a run whose results have not been compared (or were wrong)

    def __init__(self, dut, seed, gap=0.0, stall=0.0, lat=(20, 20), kgap=0.0, mix=False, c=C0, k=K0, hold=0):
        """gap: pauses on driven ports, stall: ready low on y, o and kr, lat: memory latency in cycles,
        kgap: pauses between words, mix: words of different blocks interleaved, hold: no sum leaves in
        the first cycles."""
        assert not (Bench.unproven and "FAILFAST" in os.environ), "stopped, the run before has failed"   # for mutate.py
        Bench.unproven = True
        self.dut, self.rng = dut, np.random.default_rng([20261224, seed])
        self.gap, self.stall, self.lat, self.kgap, self.mix, self.c, self.k, self.hold = gap, stall, lat, kgap, mix, c, k, hold
        self.x = Port(dut, "x", ["x_bank", "x_row", "x_addr", "x_data"], gap)
        self.job = Port(dut, "job", ["job_att", "job_bank", "job_tok", "job_tag", "job_addr", "job_beats", "job_outs", "job_psum"], gap)
        self.blk = Port(dut, "blk", ["blk_addr", "blk_len", "blk_last"], gap)
        self.prog, self.mem, self.next_addr = [], {}, 1
        self.pq = [[] for _ in range(NP)]           # partial sums per port
        self.y_want, self.y_got = [[] for _ in range(NP)], [[] for _ in range(NP)]
        self.o_want, self.o_got = [], []
        self.flying = []                            # [due, tag, words left]
        self.cycle = self.reads = self.fails = 0
        self.tag = 0

    async def start(self):
        d = self.dut
        cocotb.start_soon(Clock(d.clk, 1, "ns").start())
        d.rst_n.value = d.kd_valid.value = d.p_valid.value = d.y_ready.value = d.o_ready.value = d.kr_ready.value = 0
        d.cfg_c.value, d.cfg_k.value = self.c, self.k
        await Timer(5, "ns")
        await RisingEdge(d.clk)
        d.rst_n.value = 1

    # ------------------------------------------------------------------------------ work
    def store(self, data):
        """bytes -> 4 KiB blocks in memory at a random place, returns the block address.
        The rest of the last block holds codes that must never reach a multiplier."""
        data = np.asarray(data, np.uint8).ravel()
        n = -(-len(data) // 4096)
        data = np.concatenate([data, np.full(n * 4096 - len(data), 0x7F, np.uint8)]).reshape(n, 4096)
        a = self.next_addr
        self.next_addr += n + int(self.rng.integers(0, 3))
        for i in range(n):
            self.mem[a + i] = ref.pack_block(data[i])
        return a

    def words(self, bank, x):
        """x: codes [rows, 64 * words] -> what goes to the load port"""
        x = np.asarray(x, np.uint8)
        words = [(bank, r, a, ref.to_int(x[r, a * 64:a * 64 + 64])) for r in range(len(x)) for a in range(x.shape[1] // 64)]
        if BANK_LG == 6:                            # beyond word 63 the other bank goes on
            words = [(bank ^ (a >> 6), r, a & 63, w) for bank, r, a, w in words]
        return words

    def load(self, bank, x, mix=False, late=None):
        """mix: the words in any order, late: so many cycles between the last two of them"""
        words = self.words(bank, x)
        if mix:
            words = [words[i] for i in self.rng.permutation(len(words))]
        if late is not None:
            self.prog.append(("load", words[:-1]))
            self.wait(late)
            words = words[-1:]
        self.prog.append(("load", words))

    def wait(self, cycles):
        """before the next step"""
        self.prog.append(("wait", int(cycles)))

    def idle(self):
        """no bank is busy when the next step begins"""
        self.prog.append(("idle",))

    def matmul(self, w, x, bank=0, psum=None, load=True):
        """w: codes [outputs, inputs], x: codes [rows, inputs]"""
        outs, n_in = w.shape
        tok, tag = len(x), self.tag
        self.tag = (self.tag + 1) & 255
        if load:
            self.load(bank, x)
        self.prog.append(("job", (0, bank, tok, tag, self.store(w), n_in // 64, outs, int(psum is not None)), []))
        y = ref.matmul(w, x)
        if psum is not None:
            y = y + psum
        for p in range(NP):
            for o in range(outs):
                for r in range(NR * p, min(tok, NR * p + NR)):
                    self.y_want[p].append((int(o == outs - 1 and r == min(tok, NR * p + NR) - 1), tag, o, r - NR * p, int(y[o, r])))
                    if psum is not None:
                        self.pq[p].append(int(psum[o, r]) & Y_MASK)
        return tag

    def attend(self, q, blocks, lens, bank=0, load=True):
        """q: codes [rows, 256], blocks: codes [n, 16, 256]"""
        tok, tag = len(q), self.tag
        self.tag = (self.tag + 1) & 255
        if load:
            self.load(bank, q)
        lst = [(self.store(b), int(n), int(i == len(blocks) - 1)) for i, (b, n) in enumerate(zip(blocks, lens))]
        self.prog.append(("job", (1, bank, tok, tag, 0, 0, 0, 0), lst))
        o, state = ref.attend(q, blocks, lens, self.c, self.k)
        for r in range(tok):
            for g in range(48):
                v = sum(int(o[r, 4 * g + j]) << 16 * j for j in range(4))
                self.o_want.append((int(r == tok - 1 and g == 47), tag, r, g, v))
        return o, state

    # ------------------------------------------------------------------------------ clock
    def _program(self, busy):
        """Hand the next step to its port when the one before is through."""
        while self.prog and not self.x.q and not self.job.q:
            step = self.prog[0]
            if step[0] == "wait":
                if step[1] > 0:
                    self.prog[0] = ("wait", step[1] - 1)
                    return
            elif step[0] == "idle":
                if busy:
                    return
            elif step[0] == "load":
                if any(busy >> w[0] & 1 for w in step[1]):
                    return
                self.x.q.extend(step[1])
            else:
                self.job.q.append(step[1])
                self.blk.q.extend(step[2])
            self.prog.pop(0)

    def _memory(self):
        """Pick the word that arrives in this cycle."""
        d, f = self.dut, self.flying
        due = [i for i, e in enumerate(f) if e[0] <= self.cycle]
        if not due or self.rng.random() < self.kgap:
            d.kd_valid.value = 0
            return
        i = due[0]
        if self.mix:
            i = due[int(self.rng.integers(len(due)))]
        else:                                       # finish a block that has begun
            i = next((j for j in due if len(f[j][2]) < 16), i)
        e = f[i]
        d.kd_valid.value, d.kd_tag.value, d.kd_data.value = 1, e[1], e[2].pop(0)
        if not e[2]:
            f.pop(i)

    async def run(self, limit=None, cycles=None):
        """Until all expected results are there, or for a number of cycles. The limit grows with the work:
        a port gives away one result per cycle at most, and fewer if it has to wait."""
        d, rng = self.dut, self.rng
        most = max(len(self.o_want), *map(len, self.y_want))
        limit = limit or 200000 + int(2 * most / (1 - self.stall))
        end = self.cycle + limit
        p_on = p_was = [False] * NP
        busy, idle = 0, 0
        while True:
            # drive
            self._program(busy)
            for port in (self.x, self.job, self.blk):
                port.drive(rng)
            self._memory()
            d.kr_ready.value = int(rng.random() >= self.stall)
            yr = sum(int(rng.random() >= self.stall and self.cycle >= self.hold) << p for p in range(NP))
            orr = int(rng.random() >= self.stall)
            d.y_ready.value, d.o_ready.value = yr, orr
            if any(self.pq):
                p_on = [on or (bool(q) and rng.random() >= self.gap) for on, q in zip(p_on, self.pq)]
                d.p_data.value = sum(q[0] << 52 * p for p, q in enumerate(self.pq) if p_on[p])
            if p_on != p_was:
                d.p_valid.value = sum(int(on) << p for p, on in enumerate(p_on))
                p_was = p_on
            # sample
            await ReadOnly()
            busy = int(d.x_busy.value)
            for port in (self.x, self.job, self.blk):
                port.sample()
            if int(d.kr_valid.value) and int(d.kr_ready.value):
                self.reads += 1
                self.flying.append([self.cycle + int(rng.integers(self.lat[0], self.lat[1] + 1)), int(d.kr_tag.value),
                                    list(self.mem[int(d.kr_addr.value)])])
            yv = int(d.y_valid.value) & yr
            if yv:
                bus = int(d.y_bus.value)
                for p in range(NP):
                    if yv >> p & 1:
                        b = bus >> 83 * p
                        self.y_got[p].append((b >> 82 & 1, b >> 74 & 255, b >> 58 & 65535, b >> 52 & 63, signed(b & Y_MASK)))
            if orr and int(d.o_valid.value):
                b = int(d.o_bus.value)
                self.o_got.append((b >> 78 + R_W & 1, b >> 70 + R_W & 255, b >> 70 & (1 << R_W) - 1, b >> 64 & 63, b & (1 << 64) - 1))
            ph = int(d.p_ready.value) if any(p_on) else 0
            await RisingEdge(d.clk)
            self.cycle += 1
            if self.job.hit:                        # x_busy rises with the next cycle
                att, bank = self.job.q[0][:2]
                busy |= 3 if BANK_LG == 6 and not att else 1 << bank
            for port in (self.x, self.job, self.blk):
                port.after()
            for p in range(NP):
                if p_on[p] and ph >> p & 1:
                    self.pq[p].pop(0)
                    p_on = p_on[:p] + [False] + p_on[p + 1:]
            done = len(self.o_got) >= len(self.o_want) and all(len(g) >= len(w) for g, w in zip(self.y_got, self.y_want))
            idle = idle + 1 if done else 0          # a few more cycles: nothing may follow, and the bank of a
            if idle > 40 + ROWS or (cycles and self.cycle >= cycles):   # job is free only when its last beat has passed all rows
                break
            assert self.cycle < end, (f"no end after {limit} cycles: y {[len(g) for g in self.y_got]} of {[len(w) for w in self.y_want]}, "
                                      f"o {len(self.o_got)} of {len(self.o_want)}")
        d.p_valid.value = 0
        Bench.unproven = cycles is None             # a run cut short is not going to be compared

    def check(self):
        assert not any(self.pq), "partial sums left over"
        for name, got, want in [(f"y{p}", self.y_got[p], self.y_want[p]) for p in range(NP)] + [("o", self.o_got, self.o_want)]:
            assert len(got) == len(want), f"{name}: {len(got)} results, expected {len(want)}"
            bad = [i for i in range(len(want)) if got[i] != want[i]]
            assert not bad, f"{name}: {len(bad)} of {len(want)} differ, first at {bad[0]}: {got[bad[0]]}, expected {want[bad[0]]}"
        assert int(self.dut.x_busy.value) == 0, "a bank stays busy"
        Bench.unproven = False
        return sum(map(len, self.y_want)), 4 * len(self.o_want)
