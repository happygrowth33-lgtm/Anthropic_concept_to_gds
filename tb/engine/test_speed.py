"""How fast the engine is with the timing of the product: experts of real size, 192 GB/s of flash and 205 GB/s of HBM per channel.

The numbers do not matter here, only when things happen (tb/engine/fast_models.sv), and nobody looks at the sums. All channels of a
stack do the same, so some of them are enough: each has the groups and the rates of the product, the dispatcher copies all activations
and only the words of the missing channels are left out (cfg_part). They would take a tenth of the chain, see the runs with 16 channels in test_dispatch.py.
The pause between two layers, the ring and the time in which the choices come in are scaled with the number of experts. Activations are written during
the pause; one line per token stands for all of them.
  MODEL=<m4, v41f>  EXPERTS=<of the 96 on this stack>  LAYERS  ATT=<pause between two layers, in layers>  RING=<layers in the HBM ring>
  ROUTE=<list of: even, zipf<a>, same<p>>  even: all experts equally likely   zipf<a>: weight 1 / rank**a, ranks dealt out anew in every layer
      same<p>: only the share p of the tokens draws for itself, each of the others takes the choices of one of these
  SKIP=<layers before the measurement starts>  WORST=1  the stack with the most lots instead of any stack   RES=<experts that stay in HBM>
  SPACES=<gate+up live, down live, gate+up background, down background>  split of the activation RAMs   LEAD, AHEAD=<see cfg_lead and cfg_ahead in expert_engine.sv>
Every run is a line of results/engine_speed.json; a repeated run replaces its line.
"""
import json
import os
from pathlib import Path

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import First, RisingEdge, Timer
from net import Shape
from streams import rng
from test_dispatch import pack, spaces
from test_engine import step

E = os.environ.get
WORK = Path(E("WORK"))
P = {k: int(v) for k, v in (a.split("=") for a in E("ENG_PARAMS").split(",") if a)}
NCH, ROWS, HA_W = P["NCH"], P["ROWS"], P.get("HA_W", 13)
# channels of a stack, hidden, expert hidden, numbers per scale, choices, tokens of a layer, spaces for gate+up and down inputs: live, background, lead
MODELS = {"m4": (16, 7168, 5120, 16, 4, 1024, (1, 3), (1, 1), 1), "v41f": (16, 5120, 2304, 32, 6, 768, (2, 3), (2, 3), 2),
          "small": (2, 1024, 640, 16, 4, 384, (1, 3), (1, 1), 1)}      # small enough for the real tiles: they must take the same time as the stand-ins
STACKS, SHARE = 4, 96                                       # experts of a layer: 384
MODEL, LAYERS, EXPERTS, RES = E("MODEL", "m4"), int(E("LAYERS", 4)), int(E("EXPERTS", 24)), int(E("RES", 0))
AHEAD = int(E("AHEAD", 0))
ATT, RING, WORST, SKIP = float(E("ATT", 0.235)), float(E("RING", 0.5)), int(E("WORST", 0)), int(E("SKIP", 2))
SPACES = [int(v) for v in E("SPACES", "").split(",") if v]
KEYS = ("model", "stand_ins", "route", "worst_stack", "channels", "rows", "experts", "resident", "layers", "pause", "ring_layers", "part_slots", "spaces", "lead", "ahead")
clock = None


def choices(r, tokens, k, route):
    """(tokens, k) numbers of experts of the whole layer."""
    n = STACKS * SHARE
    kind, a = route.rstrip("0123456789."), float(route.lstrip("evnzipfsam") or 0)
    m = round(a * tokens) if kind == "same" else tokens
    slope = a * np.log(r.permutation(n) + 1.0) if kind == "zipf" else 0.0
    own = np.argsort(slope - r.gumbel(size=(m, n)), 1)[:, :k]                       # without repetition, in proportion to the weights
    return own[r.permutation(np.r_[np.arange(m), r.integers(0, m, tokens - m)])]


def on_stack(r, picks):
    """Renumber: the simulated experts of one stack come first."""
    load = np.bincount(picks.ravel(), minlength=STACKS * SHARE).reshape(STACKS, SHARE)
    s = int((-(-load // ROWS)).sum(1).argmax()) if WORST else 0
    order = np.r_[np.arange(s * SHARE, (s + 1) * SHARE), np.arange(0, s * SHARE), np.arange((s + 1) * SHARE, STACKS * SHARE)]
    here = r.permutation(SHARE)
    order[:SHARE] = order[:SHARE][here]
    number = np.argsort(order)
    return number[picks]


async def run(dut, route):
    global clock
    nch, hid, inter, per, k, tokens, live, back, lead = MODELS[MODEL]
    lead = int(E("LEAD", lead))
    if SPACES:
        live, back = SPACES[:2], SPACES[2:]
    shape, r, nf = Shape(nch, hid, inter, per), rng(570, *route.encode()), EXPERTS - RES
    part = (shape.lines[0], shape.lines[1] * NCH // nch) if NCH != nch else (0, 0)
    words = sum(shape.beats)                                # 256-byte words of an expert on a channel
    each_ns = sum(shape.pages) * 4 * 4096 / 192             # what the link needs for an expert
    layer_ns, pause = nf * each_ns, round(ATT * EXPERTS * each_ns)      # the pause does not depend on where the experts are
    ring = min(round(RING * nf * words), 1 << HA_W)
    if clock is None or clock.done():
        clock = cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    (WORK / "x.hex").write_text("0\n")
    await step(dut, rst_n=0, load=0, start=0, cfg_nf=nf, cfg_nr=RES, cfg_first=0, cfg_ktop=k - 1, cfg_s32=per == 32,
               cfg_grps=pack(shape.grps, 6), cfg_units=pack(shape.units, 7), cfg_pad=pack(shape.pad, 6), cfg_pages=pack(shape.pages, 16),
               cfg_exp_i=0, cfg_exp_o=0, cfg_exp_d=0, cfg_ring=ring, cfg_rwords=words, cfg_rdown=shape.beats[0], cfg_tr=2000, cfg_lat=100, cfg_rate=192, cfg_retry_pm=0,
               cfg_stall_pm=0, cfg_hrate=205, cfg_hlat=150, cfg_hstop=0, cfg_wstop=0, cfg_rest=0, cfg_seed=1, cfg_layers=LAYERS + 1, cfg_tokens=tokens, cfg_lines=1,
               cfg_att=max(1, round(pause - tokens - tokens * k * (1 - EXPERTS / SHARE))), cfg_due=0, cfg_part=pack(part, 8), cfg_ahead=AHEAD, **spaces(*shape.lines, live, back, lead))
    await Timer(5, "ns")
    await step(dut, rst_n=1)
    names = ("cycles", "n_hbf", "n_hw", "n_hr", "n_live", "n_back", "n_dn", "n_up", "n_cm", "n_as", "n_wait", "t_weight", "t_sum")
    at, lots = [], []
    for _ in range(LAYERS):
        picks = on_stack(r, choices(r, tokens, k, route))
        (WORK / "c.hex").write_text("\n".join(f"{16256 << 16 | int(e):08x}" for e in picks.ravel()) + "\n")
        load = np.bincount(picks.ravel(), minlength=STACKS * SHARE)[:EXPERTS]
        lots.append((int(load.sum()), int((-(-load // ROWS)).sum()), int(load.max()), int((load == 0).sum())))
        await step(dut, cfg_due=NCH * int((picks < EXPERTS).any(1).sum()), start=1)
        await step(dut, start=0)
        still, last = 0, None
        await Timer(10, "ns")
        while not int(dut.ready.value):
            await First(RisingEdge(dut.ready), Timer(2000, "ns"))
            now = [int(getattr(dut, n).value) for n in ("n_hbf", "n_hr", "n_live", "n_back", "n_sum", "n_as")]
            still = still + 1 if now == last else 0
            last = now
            assert still * 2000 < 40000 + 2 * pause, f"stuck: {now}"
        at.append({n: int(getattr(dut, n).value) for n in names})
        dut._log.info(f"SPEED {MODEL} {route} layer {len(at) - 1}: {at[-1]}, choices, lots, longest list, empty experts {lots[-1]}")
    assert int(dut.viol.value) == 0
    # The first layer starts with an empty ring and all its tokens late, so it does not count.
    a, b = at[SKIP - 1], at[-1]
    d = {n: b[n] - a[n] for n in names}
    span, bytes_ = d["cycles"], (LAYERS - SKIP) * nf * words * 256
    res = dict(model=MODEL, stand_ins=bool(int(E("STANDINS"))), route=route, worst_stack=bool(WORST), channels=NCH, rows=ROWS, experts=EXPERTS, resident=RES, layers=LAYERS, tokens=tokens, choices=k, pause=ATT, ring_layers=round(ring / nf / words, 3),
               part_slots=1 << P.get("PART_LG", 5), spaces=[*live, *back], lead=lead, ahead=AHEAD, words_per_row=4 * (shape.lines[0] * (live[0] + back[0]) + shape.lines[1] * (live[1] + back[1])),
               layer_us=round(layer_ns / 1000, 1), measured_layer_us=round(span / (LAYERS - SKIP) / 1000, 1), speed_up=round(EXPERTS * each_ns * (LAYERS - SKIP) / span, 4), useful_gbs=round(bytes_ / span, 1), link_gbs=round(d["n_hbf"] * 64 / NCH / span, 1),
               of_the_link=round(layer_ns * (LAYERS - SKIP) / span, 4), through_ring=round(d["n_hw"] / NCH * 256 / bytes_, 3),
               hbm_gbs=round((d["n_hw"] + d["n_hr"]) * 256 / NCH / span, 1), choices_here=[x[0] for x in lots], lots=[x[1] for x in lots], longest_list=max(x[2] for x in lots), empty=sum(x[3] for x in lots),
               tile_a=round(d["n_live"] / NCH / span, 3), tile_b=round(d["n_back"] / NCH / span, 3),
               chain_out=round(d["n_dn"] / 4 / span, 3), chain_back=round(d["n_up"] / 4 / span, 3), commands=round(d["n_cm"] / span, 4), activation_store=round(d["n_as"] / span, 3),
               wait_per_word=round(d["n_wait"] / d["n_up"], 3), most_rows_behind_a_tile=int(dut.m_rows.value), most_ring_mb=round(int(dut.m_ring.value) * 256 / 1e6, 2), most_lots=int(dut.m_lots.value),
               weight_to_sum_ns=[x["t_sum"] - x["t_weight"] for x in at])
    path = Path(E("RESULTS"), "engine_speed.json")
    old = json.loads(path.read_text()) if path.exists() else []
    old = [x for x in old if any(x.get(n, 0) != res[n] for n in KEYS)]      # runs from the time before cfg_ahead stand for 0
    path.write_text("[" + ",\n ".join(json.dumps(x) for x in old + [res]) + "]\n")
    dut._log.info(f"SPEED {res}")


@cocotb.test()
async def speed(dut):
    for route in E("ROUTE", "even").split(","):
        await run(dut, route)
