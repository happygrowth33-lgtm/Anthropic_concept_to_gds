"""Experts of MiniMax M4, DeepSeek-V4.1-Flash and other open models, layer after layer, from HBF through HBM or directly into the FP4 tile.

Every result is compared with exact integers. The runs differ in how long the tokens
of a layer take to arrive (attention) and in whether the stream may pass through HBM.
  MODEL=<m4, v41f, v4pro, ..., small, small32>  shape of the experts and numbers per scale, see m4.py
  PACK=<LAYERS x EXPERTS>  experts lie one behind the other in flash (MEM_LG large enough), otherwise each starts on the same plane
  SEQ=1  with PACK: the parts lie in the order in which they are read (needs RES=0), so no plane is asked for more pages than its neighbours
  ATT=<fractions of a layer's stream time>  STAGE=<0,1>  LAYERS, EXPERTS  TR, SENSE  HRATE=<HBM bytes per cycle>
  RING=<fractions of a layer the ring may hold, default all of 2**HA_W words>  TOK=<tokens per expert>
  FIRST=<fraction of a layer before the first tokens, stands for draft model and dense layers>
  RES=<experts of a layer that stay in HBM>
  HOT=<every n-th expert has more tokens than rows>  LOTS=<that many times, 2 to 4>  NIL=<every n-th expert is wanted by nobody>
  MIN_GBS=<fail below this read rate of the channel>
"""
import json
import os
from pathlib import Path

import cocotb
import m4
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

P = {k: int(v) for k, v in (p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p)}
E = os.environ.get
ROWS = P.get("ROWS", 4)
TOKS = [min(int(v), ROWS) for v in E("TOK", "4").split(",")]
FIRST = float(E("FIRST", 0))
WORK, OUT = Path(E("WORK")), Path(E("RESULTS")) / f"{E('TAG')}.json"
TR, SENSE = int(E("TR", 2000)), [int(v) for v in E("SENSE", "0,0").split(",")]
LAYERS, EXPERTS = int(E("LAYERS", 4)), int(E("EXPERTS", 8))
HRATE = [int(v) for v in E("HRATE", "205").split(",")]
RING = [float(v) for v in E("RING", "0").split(",")]
HOT, LOTS, NIL, RES = int(E("HOT", 0)), int(E("LOTS", 2)), int(E("NIL", 0)), int(E("RES", 0))
SHAPE = m4.SHAPE
seen, rows = 0, []


def shape_cfg():
    """Groups on this channel, units per group, padding beats and pages of the two parts."""
    out = dict(grps=[], units=[], pad=[], pages=[], beats=[])
    for o, i in SHAPE:
        units = i // (8 * m4.PER)
        beats = o // 32 * units * (m4.PER // 2 + 1)
        out["grps"].append(o // 32)
        out["units"].append(units)
        out["beats"].append(beats)
        out["pages"].append(-(-beats // 64))
        out["pad"].append(-beats % 64)
    return out


async def run(dut, name, att=0.0, stage=1, hrate=205, layers=LAYERS, experts=EXPERTS, retry=0, tr=TR, sense=SENSE, gather=1000, ring=0.0, tok=TOKS[0], first=FIRST, hot=HOT, nlots=LOTS, nil=NIL, res=RES, pause=0, hstop=0, hlat=150):
    global seen
    sets = 2 if hot else 1
    c, (w, x) = shape_cfg(), m4.stream_case(SHAPE, tok, sets=sets)
    lots = [0 if nil and e % nil == nil - 1 else nlots if hot and e % hot == 0 else 1 for e in range(experts)]
    pages = sum(c["pages"])
    assert experts <= 128, "tb_m4.sv keeps account of 128 experts per layer (NE)"
    layer_ns = (experts - res) * pages * 4 * 4096 / 192     # what the link needs for one layer
    words = 1 << P.get("HA_W", 15)
    if ring:
        words = min(words, round(ring * layer_ns * 192 / 256))
    v = lambda a, bits: sum(int(b) << (bits * i) for i, b in enumerate(a))
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    for k, val in dict(cfg_stage=stage, cfg_ring=words, cfg_s32=int(m4.PER == 32), cfg_grps=v(c["grps"], 6), cfg_units=v(c["units"], 7), cfg_pad=v(c["pad"], 6),
                       cfg_pages=v(c["pages"], 16), cfg_tr=tr, cfg_tr_blk=sense[1], cfg_tr_wl=sense[0],
                       cfg_lat=100, cfg_rate=192, cfg_hrate=hrate, cfg_hlat=hlat, cfg_hstop=hstop, cfg_retry_pm=retry, cfg_layers=layers,
                       cfg_experts=experts, cfg_first=round(first * layer_ns), cfg_att=round(att * layer_ns), cfg_gather=gather, cfg_pause=pause, cfg_pitch=m4.PITCH, cfg_seq=m4.SEQ, cfg_tok=tok, cfg_hot=hot, cfg_lots=nlots, cfg_nil=nil,
                       cfg_res=res, cfg_words=sum(c["beats"]), cfg_down=c["beats"][0],
                       go=0, x_we=0, rst_n=0).items():
        getattr(dut, k).value = val
    await Timer(5, "ns")
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)
    dut.x_we.value = 1
    base = 0
    for codes, scales in sum(x, []):                    # the activations stay for the whole run
        for t in range(tok):
            for a, word in enumerate(m4.pack_x(codes[t], scales[t])):
                dut.x_row.value, dut.x_addr.value, dut.x_data.value = t, base + a, int(word)
                await RisingEdge(dut.clk)
        base += codes.shape[1] // 16
    dut.x_we.value = 0
    await RisingEdge(dut.clk)
    t0 = int(dut.cycles.value)
    dut.go.value = 1
    last, still = -1, 0
    while not int(dut.done.value):
        await Timer(5000, "ns")
        now = int(dut.n_y.value) + int(dut.n_hbf.value) + int(dut.n_hr.value)
        still = still + 1 if now == last else 0
        last = now
        assert still < 40 + max(att, first) * layer_ns / 5000, f"stuck: {[int(getattr(dut, k).value) for k in ('n_y', 'n_hbf', 'n_hw', 'n_hr', 'n_tile')]}"
    dut.go.value = 0
    total = layers * (experts - res) * pages * 4 * 4096
    for _ in range(1000):                               # the stream may end with weights that nobody wants
        if int(dut.n_hbf.value) * 64 >= total:
            break
        await Timer(1000, "ns")
    await Timer(20, "ns")
    assert int(dut.viol.value) == 0 and int(dut.ev_fatal.value) == 0
    # every result, bit for bit
    lines = (WORK / "y.hex").read_text().split("\n")[seen:-1]
    seen += len(lines)
    exp = m4.stream_expected(SHAPE, tok, sets)
    keys, bad = set(), 0
    for ln in lines:
        *key, h = ln.split()
        l, e, k, j, g, r = key = tuple(map(int, key))
        assert key not in keys and j < lots[e], f"result {key} came twice or for a lot that does not exist"
        keys.add(key)
        bad += h != exp[(l * experts + e) % 2, k, j % sets, g, r]
    want = layers * sum(lots) * tok * sum(c["grps"])
    assert len(keys) == want and bad == 0, f"{len(keys)} of {want} results, {bad} wrong"
    # the whole run, first byte to last byte of the flash stream
    span = int(dut.t_last.value) - int(dut.t_first.value)
    staged = int(dut.n_hw.value) * 256
    assert int(dut.n_hbf.value) * 64 == total or retry
    assert int(dut.n_hr.value) * 256 == staged or hot or nil or res
    trace = [list(map(int, ln.split())) for ln in (WORK / "y.hex.trace").read_text().split("\n")[:-1]]
    start = max(i for i, r in enumerate(trace) if r[0] == 0)
    rows.append(dict(case=name, sources=E("SOURCES"), date=E("DATE"), slots=int(E("SLOTS")), model=m4.MODEL, tr_ns=tr, tr_wl=sense[0], tr_blk=sense[1], planes=4 << P.get("BANK_LG", 5), rows=ROWS, tokens=tok,
                     layers=layers, experts=experts, layer_us=round(layer_ns / 1000, 1), first=first, att=att, stage=stage, hbm_gbs=hrate, ring_mb=round(words * 256 / 1e6, 2),
                     **(dict(hot=hot, lots=nlots) if hot else {}), **(dict(nil=nil) if nil else {}), **(dict(res=res) if res else {}),
                     hbf_gbs=round(total / span, 1), stack_tbs=round(total / span * 16 / 1000, 2), staged_share=round(staged / total, 4),
                     finish_us=round((int(dut.cycles.value) - t0) / 1000, 1), results=len(keys) * 32, wrong=bad, order="as read" if m4.SEQ else "expert by expert" if m4.PACK else "all from the same plane",
                     stack_tflops=round(2 * layers * sum(lots) * tok * sum(o * i for o, i in SHAPE) / span * 16 / 1000, 1),
                     trace=[r[1:] for r in trace[start:]]))
    OUT.write_text("[" + ",\n ".join(json.dumps(r) for r in rows) + "]\n")
    dut._log.info("M4 " + " ".join(f"{k}={v}" for k, v in rows[-1].items() if k != "trace"))
    assert rows[-1]["hbf_gbs"] >= float(E("MIN_GBS", 0)), f"{rows[-1]['hbf_gbs']} GB/s"
    return rows[-1]


if E("FUNC"):                                           # short runs that visit the corners
    CASES = [("live", dict(att=0.0, gather=0)), ("staged", dict(att=0.4)), ("no_hbm", dict(att=0.4, stage=0)),
             ("slow_hbm", dict(att=0.3, hrate=96)), ("retries", dict(att=0.3, retry=200, tr=700)), ("late", dict(att=1.5, gather=9000)),
             # more tokens than rows, and none: tokens there before the weights, half way, long after
             ("lots_live", dict(att=0.0, gather=0, hot=2, nlots=3)), ("lots_mixed", dict(att=0.4, hot=2, nlots=2, nil=5)),
             ("lots_all", dict(att=0.25, hot=1, nlots=4, hrate=512)), ("lots_late", dict(att=1.5, gather=9000, hot=3, nlots=3, nil=2)),
             # further lots come late, HBM stands still at any moment or answers while the next group is being asked for
             ("lots_apart", dict(att=0.25, hot=1, nlots=3, pause=1000, hstop=5)),
             ("lots_quick", dict(att=0.25, hot=1, nlots=3, pause=1000, hlat=4, hrate=1000)),
             ("nobody", dict(att=0.6, nil=2)), ("nobody_no_hbm", dict(att=0.3, stage=0, nil=3)),
             # a slot used again: its last part, wanted by nobody, left groups in the ring (experts 5 and 7 of a layer), the next one, 128 parts
             # later, has its tokens before its weights (experts 6 and 8, seven layers on)
             ("slots_again", dict(att=0.4, nil=2, experts=9, layers=9)),
             # some experts stay in HBM: alone with the stream, with staging, with lots and without tokens
             ("res_live", dict(att=0.0, gather=0, res=2)), ("res_staged", dict(att=0.5, res=2)), ("res_no_ring", dict(att=0.3, stage=0, res=3)),
             ("res_lots", dict(att=0.4, res=3, hot=2, nlots=3, nil=5)), ("res_most", dict(att=0.5, res=5, hrate=512))]
else:
    CASES = [(f"att{a}_stage{s}_hbm{h}" + (f"_ring{r:g}" if r else "") + (f"_tok{t}" if len(TOKS) > 1 else ""),
              dict(att=float(a), stage=int(s), hrate=h, ring=r, tok=t))
             for a in E("ATT", "0.235").split(",") for s in E("STAGE", "0,1").split(",") for h in HRATE for r in RING for t in TOKS]

for _name, _kw in CASES:
    def _make(name=_name, kw=_kw):
        async def t(dut):
            await run(dut, name, **kw)
        t.__name__ = t.__qualname__ = "m4_" + name.replace(".", "p")
        return cocotb.test()(t)
    globals()["m4_" + _name] = _make()
