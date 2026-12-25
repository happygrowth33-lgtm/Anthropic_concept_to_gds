"""Requests, logs and checks of the link bench.

Nothing here is taken from the RTL: what must come out follows from the AXI rules
and from the requests, and the flits are read by the message formats of AXI over
UCIe 0.7 (chapters 4 to 6: flit geometry, protocol header, message layouts, credit
codes). The specification itself was not at hand. The formats are those that the
maker of the open core wrote down from it for his own checker, separate from the
design (hw/ip/aou/dv/uvm/env/checker/aou_fdi_wire_pkg.sv in his repository).
"""
import os
from pathlib import Path

import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge, Timer
import cocotb

WORK = Path(os.environ.get("WORK", "."))
P = dict(p.split("=") for p in os.environ.get("LINK_PARAMS", "").split(",") if p)
DEPTH = dict(RX_R=960, RX_B=44, RX_AR=44, RX_AW=44, RX_W=960, RD_MO=64, WR_MO=32, CREDIT_GAP=0)
DEPTH.update({k: int(v) for k, v in P.items()})
CH = ("ar", "r", "aw", "w", "b")
LINES = 1 << 30                                     # 64-byte lines of a 36-bit address
U32 = np.uint32

CMD = np.dtype([("gap", "u4"), ("id", "u4"), ("addr", "u8"), ("len", "u4"), ("user", "u4")])
DEFAULT = dict(cfg_lat=11, cfg_err=0, cfg_trdy_pm=0, cfg_skew=0, cfg_late=1, cfg_fill=0, do_retrain=0, do_linkerror=0, cfg_lost=10, load=0, run=0,
               cfg_max_rd=64, cfg_max_wr=64, cfg_same_id=0, cfg_w_lead=1, cfg_idle_pm=0, cfg_mlat=1, cfg_mjit=0,
               cfg_ilv=1, cfg_meta=0, cfg_shuffle=0, cfg_holes=0, cfg_grants=0, cfg_nops=0, cfg_profile=0, cfg_wrong=0, log_open=0, log_flush=0, csr_valid=0, csr_write=0, csr_addr=0, csr_wdata=0, test_no=0)


def four(v):
    """One 10- or 16-bit setting per port as a packed array."""
    return list(v) if isinstance(v, (list, tuple)) else [v] * 4


def pack(vals, w):
    return sum(int(v) << (w * i) for i, v in enumerate(vals))


# ---------------------------------------------------------------- driving the bench
_session = [0]                                      # one per reset: the logs run from the first flit on


async def reset(dut, wait_up=True, **kw):
    """Settings, reset, and by default the wait for the link. Starts the clock if it does not run yet."""
    before = dut.clk.value
    await Timer(500, "ps")
    if dut.clk.value == before:
        cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    for f in WORK.glob("t*_*"):
        f.unlink()
    _session[0] += 1
    await configure(dut, **{**DEFAULT, "hr_pm": 0, "dq_pm": 0, **kw})
    dut.n_ar.value = 0
    dut.n_aw.value = 0
    dut.test_no.value = _session[0]
    dut.rst_n.value = 1
    await Timer(2, "ns")
    dut.rst_n.value = 0
    dut.log_open.value = 1
    await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)
    dut.log_open.value = 0
    await Timer(8, "ns")
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    if wait_up:
        for _ in range(3000):
            await RisingEdge(dut.clk)
            if int(dut.link_ready.value) == 3:
                break
        assert int(dut.link_ready.value) == 3, "the link does not come up"
        await Timer(100, "ns")                      # all credits have arrived


READY = ("r_pm", "b_pm", "ar_pm", "aw_pm", "w_pm")   # cycles per 1000 without ready, one number or one per port
GROUP = dict(hr_pm=("r_pm", "b_pm"), dq_pm=("ar_pm", "aw_pm", "w_pm"))      # all that the NPU takes, all that the base die takes


async def configure(dut, **kw):
    for k, v in kw.items():
        for name in GROUP.get(k, (k,)):
            if name in READY:
                getattr(dut, "cfg_" + name).value = pack(four(v), 10)
            else:
                getattr(dut, name).value = v


async def csr(dut, side, addr, data=None):
    """One access to a register of the link core, side 0 = NPU."""
    dut.csr_addr.value, dut.csr_write.value = addr, int(data is not None)
    dut.csr_wdata.value = data or 0
    dut.csr_valid.value = 1 << side
    for _ in range(200):
        await ReadOnly()
        if (int(dut.csr_ready.value) >> side) & 1:
            v = (int(dut.csr_rdata.value) >> (32 * side)) & 0xFFFFFFFF
            await RisingEdge(dut.clk)
            dut.csr_valid.value = 0
            await RisingEdge(dut.clk)
            return v
        await RisingEdge(dut.clk)
    assert False, "register access never answered"


async def start(dut, ar, aw):
    """Hand the requests of all ports to the bench and let them run. Returns the cycle."""
    for ch, cmds in (("ar", ar), ("aw", aw)):
        for p in range(4):
            if len(cmds[p]):
                write_cmds(WORK / f"t{_session[0]}_{ch}{p}.hex", cmds[p])
    dut.n_ar.value = pack([len(c) for c in ar], 16)
    dut.n_aw.value = pack([len(c) for c in aw], 16)
    dut.load.value = 1
    await RisingEdge(dut.clk)
    dut.load.value = 0
    dut.run.value = 1
    return int(dut.cycle.value)


async def finish(dut, ar, aw, ports=range(4), reads=True, writes=True, limit=200_000, quiet=3000):
    """Wait until the given ports have all their beats and responses."""
    want_r = [int((c["len"] + 1).sum()) for c in ar]
    want_b = [len(c) for c in aw]
    last, still = None, 0
    for _ in range(limit // 100):
        await Timer(100, "ns")
        got = [int(dut.n_r[p].value) for p in range(4)] + [int(dut.n_b[p].value) for p in range(4)]
        if all((got[p] >= want_r[p] or not reads) and (got[4 + p] >= want_b[p] or not writes) for p in ports):
            await Timer(200, "ns")                  # the last credits travel back
            return
        still = still + 100 if got == last else 0
        last = got
        assert still < quiet, f"stuck: beats {got[:4]} of {want_r}, responses {got[4:]} of {want_b}"
    assert False, f"too slow: beats {got[:4]} of {want_r}, responses {got[4:]} of {want_b}"


async def play(dut, ar=None, aw=None, **kw):
    """Run one set of requests to the end; returns the logs."""
    none = np.zeros(0, CMD)
    ar, aw = ar or [none] * 4, aw or [none] * 4
    since = await start(dut, ar, aw)
    await finish(dut, ar, aw, **kw)
    return await logs(dut, since), ar, aw


async def logs(dut, since):
    """What has crossed the interfaces; the AXI channels from cycle `since` on, the flits from the reset on."""
    dut.run.value = 0
    dut.log_flush.value = 1
    await RisingEdge(dut.clk)
    dut.log_flush.value = 0
    await RisingEdge(dut.clk)
    return Logs(_session[0], since)


def write_cmds(path, c):
    v = [(int(g) << 67) | (int(i) << 53) | (int(a) << 17) | (int(l) << 9) | int(u)
         for g, i, a, l, u in zip(c["gap"], c["id"], c["addr"], c["len"], c["user"])]
    path.write_text("\n".join(f"{x:024x}" for x in v) + "\n")


def cmds(n, **kw):
    c = np.zeros(n, CMD)
    for k, v in kw.items():
        c[k] = v
    return c


# ----------------------------------------------------------------------- contents
def content(line, salt=0):
    """The 512-bit word of a line, as 16 32-bit words."""
    line = np.asarray(line, dtype=np.uint64).astype(U32)
    with np.errstate(over="ignore"):
        x = (line ^ U32(salt))[:, None] * U32(0x9E3779B1) + np.arange(16, dtype=U32)[None] * U32(0x85EBCA77)
        x ^= x >> U32(15)
        x *= U32(0x2C1B3C6D)
        x ^= x >> U32(12)
    return x


SALT_W = 0x5A5A1234


def meta(addr, ident, beat):
    """Response code and user bits the memory model attaches when cfg_meta is on."""
    with np.errstate(over="ignore"):
        m = (np.asarray(addr, np.uint64).astype(U32) * U32(0x9E3779B1)) ^ (np.asarray(ident).astype(U32) * U32(0x85EBCA77)) \
            ^ (np.asarray(beat).astype(U32) * U32(0x2C1B3C6D))
        m ^= m >> U32(13)
        m *= U32(0xC2B2AE35)
        m ^= m >> U32(16)
    return m & U32(7), (m >> U32(3)) & U32(511)


# --------------------------------------------------------------------------- logs
class Logs:
    def __init__(self, n, since=0):
        self.since = since
        for side in "hd":
            for ch, words in zip(CH, (5, 18, 5, 18, 2)):
                raw = np.fromfile(WORK / f"t{n}_{side}_{ch}.bin", "<u4").reshape(-1, words)
                d = dict(t=raw[:, 0].astype(np.int64), id=raw[:, 1] & 0x3FFF)
                if ch in ("ar", "aw"):
                    d.update(port=(raw[:, 1] >> 14) & 0xFF, addr=raw[:, 2].astype(np.uint64) | (raw[:, 3].astype(np.uint64) << np.uint64(32)),
                             len=raw[:, 4] & 0xFF, user=(raw[:, 4] >> 8) & 0x1FF)
                else:
                    d.update(port=(raw[:, 1] >> 14) & 0x1F, user=(raw[:, 1] >> 19) & 0x1FF, resp=(raw[:, 1] >> 28) & 7, last=raw[:, 1] >> 31)
                    if words == 18:
                        d["data"] = raw[:, 2:]
                late = d["t"] >= since
                setattr(self, f"{side}_{ch}", {k: v[late] for k, v in d.items()})
        self.tx = [Flits(np.fromfile(WORK / f"t{n}_tx{s}.bin", "<u4").reshape(-1, 65)) for s in range(2)]
        self.rx = [np.fromfile(WORK / f"t{n}_rx{s}.bin", "<u4").reshape(-1, 2) for s in range(2)]

    def arrivals(self, side):
        """Cycle in which each good flit reached `side`: valid, and not taken back in the next cycle."""
        t, flag = self.rx[side][:, 0].astype(np.int64), self.rx[side][:, 1]
        valid = t[(flag & 1) == 1]
        return valid[~np.isin(valid + 1, self.cancels(side))]

    def cancels(self, side):
        """Cycles in which `side` was told to forget a flit."""
        return self.rx[side][(self.rx[side][:, 1] & 2) == 2, 0].astype(np.int64)


def port(d, p):
    m = d["port"] == p
    return {k: v[m] for k, v in d.items()}


# -------------------------------------------------------------------------- flits
G_OFF = np.array([2 + 64 * (g // 12) + 5 * (g % 12) for g in range(48)])
START_BIT = [(62, 4 + g) for g in range(4)] + [(63, g) for g in range(8)] + [(64, 4 + g) for g in range(4)] + [(65, g) for g in range(8)]
START_BIT += [(b + 128, i) for b, i in START_BIT]
CREDIT = np.array([0, 1, 4, 8, 16, 32, 64, 128])
MISC, WREQ, RREQ, WDATA, RDATA, WRESP, WFULL = range(7)
CLASS = ("wreq", "rreq", "wdata", "rdata", "wresp")
SIZE = {WDATA: (8, 15, 30), RDATA: (8, 14, 27), WFULL: (7, 14, 27)}


class Flits:
    """Messages and credits of the flits one side has sent."""

    def __init__(self, raw):
        self.t = raw[:, 0].astype(np.int64)
        f = raw[:, 1:].copy().view("u1").reshape(-1, 256)
        self.bytes, n = f, len(f)
        if os.environ.get("HOST") == "model":           # its empty flits count as flits without a message
            f[(f[:, 0] >> 6) == 0] = [0xC0] + [0] * 255
        assert ((f[:, 0] >> 6) == 3).all(), "a flit without the protocol identifier of a streaming protocol flit"
        gran = f[:, G_OFF[:, None] + np.arange(5)].reshape(-1, 5)
        start = np.stack([(f[:, b] >> i) & 1 for b, i in START_BIT], 1).reshape(-1).astype(bool)
        at = np.nonzero(start)[0]
        h = gran[at]
        kind, rp, dlen = h[:, 0] >> 4, (h[:, 0] >> 2) & 3, h[:, 0] & 3
        assert (kind <= WFULL).all(), "reserved message type"
        size = np.select([kind == WREQ, kind == RREQ, kind == WRESP], [3, 3, 1], 0)
        for k, s in SIZE.items():
            size = np.where(kind == k, np.array(s + (0,))[dlen], size)
        op = (h[:, 0] >> 1) & 7                         # of a Misc message
        act = (kind == MISC) & (op == 2)
        grant = (kind == MISC) & (op == 4)
        first = act & ((((h[:, 0] & 1) << 3) | (h[:, 1] >> 5)) == 0)    # ActivateReq: four granules
        size = np.where(grant, 2, np.where(first, 4, np.where(act, 1, size)))
        assert (size > 0).all(), "a message of unknown length"
        assert (at[1:] >= (at + size)[:-1]).all(), "two messages overlap"
        assert not len(at) or at[-1] + size[-1] <= len(gran), "the last message is cut off"
        used = np.zeros(len(gran) + 1, int)
        np.add.at(used, at, 1)
        np.add.at(used, at + size, -1)
        self.used = np.cumsum(used)[:-1].reshape(n, 48).sum(1) if n else np.zeros(0, int)
        assert not gran[np.cumsum(used)[:-1] == 0].any(), "a granule outside of any message is not zero"
        self.kind, self.rp, self.dlen, self.size, self.at, self.gran = kind, rp, dlen, size, at, gran
        self.flit = at // 48                            # where the message starts
        self.end = (at + size - 1) // 48                # and ends
        self.grants = np.nonzero(grant)[0]

    def message(self, i):
        return self.gran[self.at[i]: self.at[i] + self.size[i]].reshape(-1)

    def credits(self):
        """Credits handed to the other side: (flit, plane, class, granules)."""
        word = self.bytes[:, 128].astype(int) | (self.bytes[:, 129].astype(int) << 8)
        rows = []
        for c in range(5):
            code = (word >> (3 * c)) & (3 if c == 4 else 7)
            hit = np.nonzero(code)[0]
            rows += [(int(i), int(word[i] >> 14), c, int(CREDIT[code[i]])) for i in hit]
        for i in self.grants:
            bits = int.from_bytes(self.message(i).tobytes(), "big")
            for c in range(5):
                for q in range(4):
                    w = 2 if c == 4 else 3
                    s = 7 + 48 + 2 * q if c == 4 else 7 + 3 * (4 * c + q)
                    code = (bits >> (80 - s - w)) & ((1 << w) - 1)
                    if code:
                        rows.append((int(self.end[i]), q, c, int(CREDIT[code])))
        rows = np.array(rows, int).reshape(-1, 4)
        return rows[np.argsort(rows[:, 0], kind="stable")]

    def spent(self):
        """Credits used by the messages: (flit of the first granule, plane, class, granules)."""
        cls = np.select([self.kind == WREQ, self.kind == RREQ, (self.kind == WDATA) | (self.kind == WFULL), self.kind == RDATA,
                         self.kind == WRESP], [0, 1, 2, 3, 4], -1)
        m = cls >= 0
        return np.stack([self.flit[m], self.rp[m], cls[m], self.size[m]], 1).astype(int)

    def share(self, lo=None, hi=None):
        """Use of the bytes of all flits sent in the cycles lo..hi (of all flit slots: one per cycle)."""
        m = np.ones(len(self.t), bool) if lo is None else (self.t >= lo) & (self.t < hi)
        fm = m[self.flit]
        slots = len(self.t) if lo is None else hi - lo
        g = {k: int(self.size[fm & (self.kind == v)].sum()) * 5 for k, v in
             dict(read_data=RDATA, write_data=WFULL, write_data_strobes=WDATA, ar=RREQ, aw=WREQ, b=WRESP, misc=MISC).items()}
        n_data = int((fm & np.isin(self.kind, (RDATA, WFULL, WDATA))).sum())
        total = 256 * slots
        res = {k: round(v / total, 5) for k, v in g.items() if v}
        return dict(slots=int(slots), flits=int(m.sum()), payload=round(64 * n_data / total, 5), messages=res,
                    message_bytes=round(sum(g.values()) / total, 5))


def check_credits(log):
    """No side ever sends what it has no credit for, and each gives away all the room it has and no more."""
    def arrival(side, flit):                            # a flit still under way has not arrived
        t = np.concatenate([log.arrivals(side), np.full(256, np.iinfo(np.int64).max)])
        return t[flit]

    worst = {}
    for s in range(2):                                  # s sends messages, 1-s owns the buffers
        buf = [3 * DEPTH["RX_AW"], 3 * DEPTH["RX_AR"], DEPTH["RX_W"], 48, 2] if s == 0 else [6, 6, 48, DEPTH["RX_R"], DEPTH["RX_B"]]
        spent, given = log.tx[s].spent(), log.tx[1 - s].credits()
        t_give, t_out = arrival(s, given[:, 0]), log.tx[1 - s].t[given[:, 0]]
        t_use, t_in = log.tx[s].t[spent[:, 0]], arrival(1 - s, spent[:, 0])
        for q in range(4):
            for c in range(5):
                g, u = (given[:, 1] == q) & (given[:, 2] == c), (spent[:, 1] == q) & (spent[:, 2] == c)
                # at the sender: received minus used, at every use
                gt, gn = t_give[g], np.concatenate([[0], np.cumsum(given[g, 3])])
                ut, un = t_use[u], np.cumsum(spent[u, 3])
                if len(ut):
                    left = gn[np.searchsorted(gt, ut, side="left")] - un
                    assert left.min() >= 0, f"side {s} plane {q} {CLASS[c]}: {-left.min()} granules sent without credit"
                    worst[(s, q, CLASS[c])] = int(left.min())
                # at the owner: given out minus arrived never exceeds the buffer, and the whole buffer is on offer
                ot, on = t_out[g], np.cumsum(given[g, 3])
                it, inn = t_in[u], np.concatenate([[0], np.cumsum(spent[u, 3])])
                most = (on - inn[np.searchsorted(it, ot, side="right")]).max(initial=0)
                assert most == buf[c], f"side {1-s} plane {q} {CLASS[c]}: {most} credits for {buf[c]} granules"
    return worst


# ------------------------------------------------------------------ what must be true
def same(a, b, keys, what):
    for p in range(4):
        x, y = port(a, p), port(b, p)
        n = min(len(x["t"]), len(y["t"]))
        for k in keys:
            wrong = x[k][:n] != y[k][:n]
            bad = np.nonzero(wrong.any(1) if wrong.ndim == 2 else wrong)[0]
            assert not len(bad), f"{what} port {p}: {k} differs at transfer {bad[0]}: {x[k][bad[0]]} became {y[k][bad[0]]}"
        assert len(x["t"]) == len(y["t"]), f"{what} port {p}: {len(x['t'])} went in, {len(y['t'])} came out"
        assert (y["t"][:n] > x["t"][:n]).all(), f"{what} port {p}: out before in"


def check(log, ar, aw, written=None, meta_on=False):
    """Everything arrived, unchanged, in order, and every read got the right 64-byte words.

    written: numbers of the 64-byte lines the NPU had written before these reads began.
    """
    # 1. requests were taken in the order given
    for p in range(4):
        for ch, want in (("ar", ar[p]), ("aw", aw[p])):
            got = port(getattr(log, "h_" + ch), p)
            assert len(got["t"]) == len(want), f"port {p}: {len(got['t'])} of {len(want)} {ch} requests taken"
            for k in ("id", "addr", "len", "user"):
                assert (got[k] == want[k]).all(), f"port {p} {ch} {k}"
    # 2. each channel of each port is a wire with delay
    same(log.h_ar, log.d_ar, ("id", "addr", "len", "user"), "AR")
    same(log.h_aw, log.d_aw, ("id", "addr", "len", "user"), "AW")
    same(log.h_w, log.d_w, ("data", "last"), "W")
    same(log.d_r, log.h_r, ("id", "data", "resp", "last", "user"), "R")
    same(log.d_b, log.h_b, ("id", "resp", "user"), "B")
    # 3. seen from the NPU alone: every read is answered with the contents of its address
    for p in range(4):
        r, b = port(log.h_r, p), port(log.h_b, p)
        beats = int((ar[p]["len"] + 1).sum())
        assert len(r["t"]) == beats, f"port {p}: {len(r['t'])} of {beats} beats"
        # the k-th beat with an ID belongs to the k-th beat asked of that ID
        n = ar[p]["len"].astype(int) + 1
        q = np.repeat(np.arange(len(n)), n)
        beat = np.arange(beats) - np.repeat(np.cumsum(n) - n, n)
        want = np.argsort(ar[p]["id"][q], kind="stable")
        got = np.argsort(r["id"], kind="stable")
        assert (r["id"][got] == ar[p]["id"][q][want]).all(), f"port {p}: beats with IDs nobody asked for"
        line = (ar[p]["addr"][q] >> np.uint64(6)) + beat.astype(np.uint64)
        exp = content(line)
        if written is not None and len(line):
            hit = np.isin(line, written)
            exp[hit] = content(line[hit], SALT_W)
        bad = np.nonzero((r["data"][got] != exp[want]).any(1))[0]
        assert not len(bad), f"port {p}: {len(bad)} wrong beats, first for address {int(line[want][bad[0]]) << 6:x}"
        last = beat == ar[p]["len"][q]
        assert (r["last"][got] == last[want]).all(), f"port {p}: rlast"
        rs, us = meta(ar[p]["addr"][q], ar[p]["id"][q], beat) if meta_on else (np.zeros(beats, U32),) * 2
        assert (r["resp"][got] == rs[want]).all() and (r["user"][got] == us[want]).all(), f"port {p}: rresp or ruser"
        # writes: one response each, same rule
        assert len(b["t"]) == len(aw[p]), f"port {p}: {len(b['t'])} of {len(aw[p])} write responses"
        want, got = np.argsort(aw[p]["id"], kind="stable"), np.argsort(b["id"], kind="stable")
        assert (b["id"][got] == aw[p]["id"][want]).all(), f"port {p}: responses with IDs nobody used"
        rs, us = meta(aw[p]["addr"], aw[p]["id"], np.full(len(aw[p]), 1000)) if meta_on else (np.zeros(len(aw[p]), U32),) * 2
        assert (b["resp"][got] == rs[want]).all() and (b["user"][got] == us[want]).all(), f"port {p}: bresp or buser"
        w = port(log.h_w, p)
        n = aw[p]["len"].astype(int) + 1
        q = np.repeat(np.arange(len(n)), n)
        beat = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
        assert (w["data"] == content((aw[p]["addr"][q] >> np.uint64(6)) + beat.astype(np.uint64), SALT_W)).all(), "bench: write data"
    # 4. the wire: flits lost and repeated or not, both sides agree; messages match the transfers
    for s in range(2):                                  # the last ones may still be under way
        n, sent = len(log.arrivals(1 - s)), len(log.tx[s].t)
        assert sent - 255 <= n <= sent, f"side {s}: {sent} flits sent, {n} arrived"
    k = [np.bincount(f.kind[f.t[f.flit] >= log.since], minlength=7) for f in log.tx]
    assert k[0][RREQ] == len(log.h_ar["t"]) and k[0][WREQ] == len(log.h_aw["t"]) and k[0][WFULL] == len(log.h_w["t"]) and k[0][WDATA] == 0
    assert k[1][RDATA] == len(log.d_r["t"]) and k[1][WRESP] == len(log.d_b["t"])
    assert k[0][RDATA] == 0 and k[0][WRESP] == 0 and k[1][RREQ] == 0 and k[1][WREQ] == 0


def window(t, lo=0.25, hi=0.9):
    """A stretch of steady state: from the first quarter of the transfers to nine tenths."""
    return int(t[int(len(t) * lo)]), int(t[int(len(t) * hi)])


def gbps(d, lo, hi):
    return 64.0 * int(((d["t"] >= lo) & (d["t"] < hi)).sum()) / (hi - lo)


def pages(n, port_no, first=0, ident=None, user=0, slots=64, gap=0):
    """n page reads or writes of one port as an hbf_rd_lane numbers them: ID {port, slot, 6'b0}, every fourth page."""
    k = np.arange(n)
    return cmds(n, gap=gap, id=((port_no << 12) | ((k % slots) << 6)) if ident is None else ident,
                addr=((first + k.astype(np.uint64)) * np.uint64(4) + np.uint64(port_no)) * np.uint64(4096), len=63, user=user)


def singles(n, port_no, first=0, user=0, slots=64, gap=0):
    """n 64-byte reads, 64 per page: ID {port, slot, beat}."""
    k = np.arange(n)
    pg, bt = k // 64, k % 64
    return cmds(n, gap=gap, id=(port_no << 12) | ((pg % slots) << 6) | bt,
                addr=((first + pg.astype(np.uint64)) * np.uint64(4) + np.uint64(port_no)) * np.uint64(4096) + bt.astype(np.uint64) * np.uint64(64),
                len=0, user=user)


def runs(n, port_no, beats):
    """n reads of `beats` 64-byte words, one after the other in memory, each with its own ID."""
    k = np.arange(n)
    return cmds(n, id=(port_no << 12) | (k % 4096), addr=(np.uint64(port_no) << np.uint64(34)) + k.astype(np.uint64) * np.uint64(64 * beats), len=beats - 1)
