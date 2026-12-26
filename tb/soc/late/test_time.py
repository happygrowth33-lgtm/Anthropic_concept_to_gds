"""How long does a layer take when a flash channel is late?

What must come out is written down before the circuit is asked: a channel that stands still for D costs its layer D at most, the layers after it
nothing, and no part and no lot is lost or done twice (rules.py). The time without a disturbance is that of a layer with the same choices: either in a run of
its own, or, with "same", of the undisturbed layers of the same run, in which every layer has the same choices.

  RUNS = file with a JSON list of runs, each {name, model, experts, layers, same, pause, ring, spaces, lead, bound, seed, tr, late: [event, ...]}
     event ["silent", channel, layer, part, us]            the link of the channel says nothing for so long, from the moment on at which it has passed `part` parts of the layer
           ["page", channel, layer, part, page, lane, us]  this page of the part takes so much longer in the flash
     pause and ring in layers (attention between two layers; words kept in HBM), spaces and lead as in tb/engine/test_speed.py, bound: the new circuit's setting
  OUT = file, one line of JSON per run
"""
import json
import os
from hashlib import md5
from pathlib import Path

import cocotb
import numpy as np
import rules
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, First, RisingEdge, Timer
from net import Shape
from test_dispatch import pack, spaces

E = os.environ.get
WORK, OUT = Path(E("WORK")), Path(E("OUT", Path(E("RESULTS")) / "late_time.jsonl"))
P = {k: int(v) for k, v in (a.split("=") for a in E("ENG_PARAMS").split(",") if a)}
NCH, ROWS, HA_W, PART_LG = P["NCH"], P["ROWS"], P["HA_W"], P["PART_LG"]
STACK, LAYER = 96, 384                                  # experts of a layer on a stack, and on four of them
# channels, hidden, inner, numbers per scale, choices, tokens; pause and ring at 294K tokens from the runs of the complete channel
MODELS = {"m4": dict(shape=(16, 7168, 5120, 16), k=4, tokens=1024, pause=0.4849, ring=0.488, spaces=(1, 3, 1, 1), lead=1),
          "v41f": dict(shape=(16, 5120, 2304, 32), k=6, tokens=768, pause=0.6376, ring=0.464, spaces=(2, 3, 2, 3), lead=2)}
clock = None


async def step(dut, **values):
    await FallingEdge(dut.clk)
    for k, v in values.items():
        getattr(dut, k).value = int(v)


async def reset(dut, **values):
    """Settings and a falling edge of rst_n between two edges of the clock: the bench opens its files at that edge, and no clock edge sees the circuits before their first reset."""
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    for k, v in values.items():
        if k != "cfg_bad" or hasattr(dut, k):
            getattr(dut, k).value = int(v)
    await Timer(200, "ps")
    dut.rst_n.value = 0


def per_channel(v):
    v = int(v.value)
    return [v >> 32 * i & 0xffffffff for i in range(NCH)]


def write_late(path, events, nf, shape):
    """What goes wrong, for the bench: see tb_late.sv."""
    at = rules.order(nf)
    kinds = {i: k for k, i in at.items()}
    lines = []
    for ev in events:
        what, ch, layer, part = ev[:4]
        if what == "silent":
            ns = 0xffffffff if ev[4] < 0 else round(ev[4] * 1000)
            lines.append((1, ch, 2 * nf * layer + part, ns))
        else:
            kind, e = kinds[part]
            page = (layer * nf + e) * sum(shape.pages) + (shape.pages[0] if kind else 0) + ev[4]
            lines.append((2, ch, page << 2 | ev[5], round(ev[6] * 1000)))
    lines.sort(key=lambda x: (x[0], x[1]))                       # each reader of the file finds its own records in this order; page events in order of time as given
    path.write_text("".join(f"{k << 60 | c << 56 | w << 32 | n:016x}\n" for k, c, w, n in lines) + f"{0:016x}\n")


async def run(dut, o):
    global clock
    m = MODELS[o["model"]]
    nf, nr, layers, k, tokens = o["experts"], o.get("resident", 0), o["layers"], m["k"], m["tokens"]
    split, lead = o.get("spaces", m["spaces"]), o.get("lead", m["lead"])
    shape, r = Shape(*m["shape"]), np.random.default_rng([20261226, o.get("seed", 1)])
    nch, n = shape.nch, nf + nr
    part = (shape.lines[0], shape.lines[1] * NCH // nch) if NCH != nch else (0, 0)
    words, each = sum(shape.beats), sum(shape.pages) * 4 * 4096 / 192    # 256-byte words of an expert on a channel; ns on the link
    pause, ring = round(o.get("pause", m["pause"]) * nf * each), min(round(o.get("ring", m["ring"]) * nf * words), 1 << HA_W)
    ring = max(ring, 2 * words)
    sp = spaces(*shape.lines, split[:2], split[2:], lead)
    if clock is None or clock.done():
        clock = cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    (WORK / "x.hex").write_text("0\n")
    write_late(WORK / "late.hex", o.get("late", []), nf, shape)
    await reset(dut, load=0, start=0, cfg_nf=nf, cfg_nr=nr, cfg_first=0, cfg_ktop=k - 1, cfg_s32=shape.per == 32, cfg_grps=pack(shape.grps, 6), cfg_units=pack(shape.units, 7),
               cfg_pad=pack(shape.pad, 6), cfg_pages=pack(shape.pages, 16), cfg_exp_i=0, cfg_exp_o=0, cfg_exp_d=0, cfg_ring=ring, cfg_rwords=words, cfg_rdown=shape.beats[0],
               cfg_tr=o.get("tr", 2000), cfg_lat=100, cfg_rate=o.get("rate", 192), cfg_retry_pm=0, cfg_stall_pm=0, cfg_hrate=o.get("hrate", 205), cfg_hlat=150, cfg_hstop=0, cfg_wstop=0, cfg_rest=0, cfg_seed=1,
               cfg_layers=layers + 1, cfg_tokens=tokens, cfg_lines=1, cfg_att=max(1, round(pause - tokens - tokens * k * (1 - n / STACK))), cfg_due=0, cfg_part=pack(part, 8),
               cfg_bound=o.get("bound", 0), cfg_fault=int(E("FAULT", 0)), cfg_copy=0, cfg_span=1, cfg_bad=0xffffff, **sp)
    await Timer(5, "ns")
    await step(dut, rst_n=1)
    split_at = lambda v, w, cnt: [v >> w * i & (1 << w) - 1 for i in range(cnt)]
    book = rules.Layers(WORK / "events.txt", NCH, ROWS, nf, nr, shape.grps, shape.units, split_at(sp["cfg_sa"], 10, 4), split_at(sp["cfg_qa"], 10, 8))
    look = lambda: dict(t=int(dut.cycles.value), words=per_channel(dut.c_words), ring=per_channel(dut.c_ring), dry=per_channel(dut.c_dry), part=per_channel(dut.c_part))
    old, rows, stuck = look(), [], None

    def result():
        return {**{x: o.get(x) for x in ("name", "model", "experts", "layers", "seed", "same", "late", "bound", "resident", "tr")}, "channels": NCH, "pause": o.get("pause", m["pause"]), "ring": round(ring / nf / words, 3),
                "spaces": list(split), "lead": lead, "circuit": E("CIRCUIT", ""), "read_us": round(nf * each / 1000, 1), "rows": rows, "stuck": stuck, "rules": "kept"}

    for la in range(layers):
        if not (o.get("same") and la):
            picks = np.argsort(r.random((tokens, LAYER)), 1)[:, :k]      # all experts are equally likely
        (WORK / "c.hex").write_text("\n".join(f"{16256 << 16 | int(e):08x}" for e in picks.ravel()) + "\n")
        await step(dut, cfg_due=NCH * int((picks < n).any(1).sum()), start=1)
        await step(dut, start=0)
        still, last = 0, None
        await Timer(10, "ns")
        while not int(dut.ready.value):
            await First(RisingEdge(dut.ready), Timer(2000, "ns"))
            now = [int(getattr(dut, x).value) for x in ("n_hbf", "n_hr", "n_live", "n_back", "n_sum")]
            still = still + 1 if now == last else 0
            last = now
            if still * 2000 > 60000 + 2 * pause:
                stuck = dict(layer=la, t=int(dut.cycles.value), part=per_channel(dut.c_part), words=per_channel(dut.c_words), done=int(dut.n_done.value), due=int(dut.cfg_due.value))
                break
        if stuck:
            dut._log.info(f"TIME {o['name']}: STUCK {stuck}")
            break
        await Timer(20, "ns")
        got, new = book.check(picks), look()
        rows.append(dict(us=round((got["end"] - old["t"]) / 1000, 2), after_choice_us=round(got["after_choice"] / 1000, 2), lots=got["lots"], live=[round(x / got["groups"], 3) for x in got["groups_live"]],
                         ring=[round((b - a) / (nf * words), 3) for a, b in zip(old["ring"], new["ring"])], dry_us=[round((b - a) / 1000, 2) for a, b in zip(old["dry"], new["dry"])],
                         gap_us=[round(x / 1000, 2) for x in per_channel(dut.c_gap)], ahead=int(dut.m_ahead.value)))
        dut._log.info(f"TIME {o['name']} layer {la}: {rows[-1]}")
        OUT.with_name(f"{o['name']}_{E('CIRCUIT', 'x')}.part").write_text(json.dumps(result()) + "\n")     # a long run can be read before its end
        old = dict(new, t=got["end"])
        if (WORK / "stop").exists():                     # somebody has seen enough of this run
            (WORK / "stop").unlink()
            break
    assert int(dut.viol.value) == 0, "a flash reader broke a rule"
    with open(OUT, "a") as f:
        f.write(json.dumps(result()) + "\n")
    if E("DIGEST"):                                      # to compare two circuits event by event and cycle by cycle
        with open(E("DIGEST"), "a") as f:
            f.write(f"{o['name']}: {int(dut.cycles.value)} cycles, events {md5((WORK / 'events.txt').read_bytes()).hexdigest()}\n")
    if E("KEEP"):                                        # when each part passed on each channel, for a look by eye
        (WORK / f"events_{o['name']}.txt").write_text((WORK / "events.txt").read_text())


@cocotb.test()
async def late(dut):
    for o in json.loads(Path(E("RUNS")).read_text()):
        await run(dut, o)
