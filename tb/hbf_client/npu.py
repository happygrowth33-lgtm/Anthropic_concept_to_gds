"""The NPU side of the bench: activations in, results out, and what the monitor at the AXI ports has seen."""
import json
import os
from pathlib import Path

import cocotb
import m4
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, Timer

WORK = Path(os.environ["WORK"])
CASE = json.loads(os.environ["CASE"])
PARAMS = {"ROWS": 2, "BANK_LG": 5, "HA_W": 17, "BLK_LG": 10, "LB_W": 6, "SPARES": 4, "MEM_LG": 17, "HM_LG": 18} | json.loads(os.environ["PARAMS"])
SIDE, LANES = os.environ["SIDE"], os.environ["NPU"] == "lanes"
LINK = 192                                      # bytes per ns: the channel of table 2


def shape_cfg():
    """Groups on this channel, units per group, padding beats and pages of the two parts of an expert."""
    out = dict(grps=[], units=[], pad=[], pages=[])
    for o, i in m4.SHAPE:
        units = i // (8 * m4.PER)
        beats = o // 32 * units * (m4.PER // 2 + 1)
        out["grps"].append(o // 32)
        out["units"].append(units)
        out["pages"].append(-(-beats // 64))
        out["pad"].append(-beats % 64)
    return out


SHAPE = shape_cfg()
PAGES = 4 * sum(SHAPE["pages"])                 # of an expert on this channel
IMAGE = 1 << PARAMS["MEM_LG"] - 6               # pages of the flash image


def each():
    """The runs of one simulation, one after the other. EACH=ATT=0:LAYERS=1/ATT=0.235 makes two, with these settings on top of
    the others; without EACH there is one. CASE holds the settings of the present run."""
    whole = dict(CASE)
    for part in whole.pop("EACH", "").split("/"):
        CASE.clear()
        CASE.update(whole | dict(x.split("=", 1) for x in part.split(":") if x))
        yield len(part)


def pack(a, bits):
    return sum(int(b) << (bits * i) for i, b in enumerate(a))


class Npu:
    """One simulation: clock, reset, the stream of experts and its check."""

    def __init__(self, dut):
        self.d = dut
        self.at = {n: 0 for n in ("y.hex", "pages.log", "trace.log", "host.log", "nand.log")}

    async def start(self, **cfg):
        d = self.d
        base = dict(cfg_tr=2000, cfg_tr_blk=0, cfg_tr_wl=0, cfg_lat=100, cfg_tprog=75_000, cfg_ters=3_000_000, cfg_rber=0, cfg_shift_pm=0,
                    cfg_stall_pm=0, cfg_pfail_pm=0, cfg_rate=LINK, cfg_hold_pm=0, bk_valid=0, bk_op=0, bk_page=0, bk_data=0, tj=100,
                    w_go=0, r_go=0, w_addr0=0, w_step=4096, r_addr0=0, r_step=4096, w_len=63, w_most=64, r_len=63, r_most=64, w_user=0, r_user=0,
                    w_mem=0, w_mstep=64, w_n=0, w_gap=0, w_span=0, r_mem=0, r_mstep=64, r_n=0, r_gap=0, r_span=0, hm_we=0, hm_addr=0, hm_d=0,
                    sb_go=0, sb_we=0, sb_mmio=1, sb_addr=0, sb_wdata=0, again=0, go=0, cfg_stage=1, cfg_ring=1 << PARAMS["HA_W"], cfg_s32=int(m4.PER == 32),
                    cfg_grps=pack(SHAPE["grps"], 6), cfg_units=pack(SHAPE["units"], 7), cfg_pad=pack(SHAPE["pad"], 6), cfg_pages=pack(SHAPE["pages"], 16),
                    cfg_hrate=205, cfg_hlat=150, cfg_layers=2, cfg_experts=8, cfg_first=0, cfg_att=0, cfg_gather=1000, cfg_kinds=2, cfg_pitch=m4.PITCH,
                    cfg_tok=min(4, PARAMS["ROWS"]), cfg_use=0, x_we=0, x_row=0, x_addr=0, x_data=0, flush=0)
        for k, v in {**base, **cfg}.items():
            getattr(d, k).value = v
        self.cfg = {**base, **cfg}
        cocotb.start_soon(Clock(d.clk, 1, "ns").start())
        d.rst_n.value, d.hbf_rst_n.value, d.pwr_n.value = 0, 0, 0
        await Timer(7, "ns")
        await self.reset()

    async def reset(self):
        d = self.d
        await RisingEdge(d.clk)
        d.pwr_n.value = 1
        d.hbf_rst_n.value = 1
        d.rst_n.value = 1
        await ClockCycles(d.clk, 2)

    async def again(self):
        """Reader and sequencer from the start, for one more stream. Channel and control processor do not notice."""
        await self.set(go=0, again=1)
        await ClockCycles(self.d.clk, 4)
        await self.set(again=0)
        await ClockCycles(self.d.clk, 4)

    async def set(self, **kw):
        for k, v in kw.items():
            getattr(self.d, k).value = v
        self.cfg |= kw
        await RisingEdge(self.d.clk)

    async def load_x(self):
        """The activations stay for the whole run."""
        if LANES:
            return
        d, tok = self.d, self.cfg["cfg_tok"]
        _, x = m4.stream_case(m4.SHAPE, tok)
        d.x_we.value = 1
        base = 0
        for codes, scales in sum(x, []):
            for t in range(tok):
                for a, word in enumerate(m4.pack_x(codes[t], scales[t])):
                    d.x_row.value, d.x_addr.value, d.x_data.value = t, base + a, int(word)
                    await RisingEdge(d.clk)
            base += codes.shape[1] // 16
        d.x_we.value = 0
        await RisingEdge(d.clk)

    async def stream(self, layers, experts, limit_us=None):
        """All experts of all layers once. Ends when the last result, or the last beat of the lanes, is there."""
        d = self.d
        await self.set(cfg_layers=layers, cfg_experts=experts)
        total = layers * experts * PAGES
        t0 = int(d.now.value)
        ends = []

        async def end():
            await RisingEdge(d.done)
            ends.append(int(d.now.value) - t0)
        watch = cocotb.start_soon(end())
        await self.set(go=1)
        last, still, patience = None, 0, 40 + 3 * (self.cfg["cfg_att"] + self.cfg["cfg_first"]) // 5000
        patience = max(patience, (limit_us or 0) // 5)
        while not (ends and int(d.n_page.value) + int(d.n_lost.value) >= total):
            await Timer(5000, "ns")
            now = [int(getattr(d, k).value) for k in ("n_y", "n_beat", "n_hr")]
            still = still + 1 if now == last else 0
            last = now
            if still >= patience:
                watch.cancel()
                raise AssertionError(f"stuck: results, beats, HBM words {now}, pages lost {int(d.n_lost.value)}")
        await self.set(go=0)
        await ClockCycles(d.clk, 20)
        return dict(pages=total, finish_us=round(ends[0] / 1000, 1))

    async def flushed(self):
        """The log of the monitor is complete now."""
        for v in (0, 1, 0):
            await self.set(flush=v)
            await ClockCycles(self.d.clk, 2)

    def new(self, name):
        """Whole lines of a log file since the last call."""
        with open(WORK / name) as f:
            f.seek(self.at[name])
            text = f.read()
        text = text[:text.rfind("\n") + 1]
        self.at[name] += len(text)
        return text.splitlines()

    def results(self, layers, experts, kinds=2, changed=()):
        """Every result against exact integers. Returns their number."""
        d, tok = self.d, self.cfg["cfg_tok"]
        if LANES:
            assert int(d.n_wrong.value) == 0, f"{int(d.n_wrong.value)} wrong beats"
            return int(d.n_beat.value)
        exp = m4.stream_expected(m4.SHAPE, tok)
        seen, bad = set(), 0
        for ln in self.new("y.hex"):
            *key, h = ln.split()
            l, e, k, g, r = key = tuple(map(int, key))
            assert key not in seen, f"result {key} came twice"
            seen.add(key)
            bad += h != exp[(l * experts + e) % kinds % 2, k, 0, g, r]
        want = layers * experts * tok * sum(SHAPE["grps"])
        assert len(seen) == want and bad == 0, f"{len(seen)} of {want} results, {bad} wrong"
        return want * 32

    async def pages(self):
        """Array of request, end, port, page, questions, worst status: one line per page."""
        await self.flushed()
        return np.array([ln.split() for ln in self.new("pages.log")], np.int64).reshape(-1, 6)

    async def measure(self, layer_us=None):
        """What the reader got, seen from its AXI ports."""
        d = self.d
        v = {k: int(getattr(d, k).value) for k in ("n_cmd", "n_page", "n_beat", "n_again", "n_later", "n_advice", "n_lost", "t_first", "t_last",
                                                   "open_max", "open_sum", "senses", "n_fatal", "n_refresh")}
        pg = await self.pages()
        span = v["t_last"] - v["t_first"]
        good = pg[np.isin(pg[:, 5], (0, 2, 6, 9, 10))]          # worst status on the way: also those that came later
        lat = np.sort(good[:, 1] - good[:, 0])
        q = lambda f: int(lat[min(len(lat) - 1, int(f * len(lat)))])
        return dict(gbs=round(v["n_page"] * 4096 / span, 1), stack_tbs=round(v["n_page"] * 4096 / span * 16 / 1000, 3),
                    window=f"first to last beat at the reader's ports, {span} ns", pages=v["n_page"],
                    lat_ns=dict(median=q(.5), p99=q(.99), p999=q(.999), longest=int(lat[-1])),
                    open_avg=round(v["open_sum"] / span, 1), open_max=v["open_max"], retries=v["n_again"], later=v["n_later"],
                    advised=v["n_advice"], lost=v["n_lost"], senses=v["senses"])
