"""Sustained bandwidth of hbm_ctrl on the timing-checked HBM4 model, per traffic pattern.

All numbers are GB/s of one HBF channel, that is of eight pseudo-channels in lockstep; with N_PC=1
the commands are the same and only the data are narrower. Results go to hbm_efficiency.json, one
entry per rate and preset. Every run also checks all data and all timing rules.
US = microseconds per case (default 100), ONLY = names of the cases to run, KNOBS = settings.
"""
import json
import os
from pathlib import Path

import cocotb

import hbm4_cfg
import ring_traces
from bench import KNOBS, N_PC, PRESET, RATE, clean, cycles, drain, drive, limits, rates, snap, start

US = int(os.environ.get("US", 100))
ONLY = os.environ.get("ONLY", "").split(",") if os.environ.get("ONLY") else None
KNOB = {k: int(v) for k, v in (x.split("=") for x in os.environ.get("KNOBS", "").split(",") if x)}
OUT = Path(os.environ["RESULTS"]) / "hbm_efficiency.json"
LAP = 24 * 64                                   # words after which the bank pairs repeat
RING = 43 * LAP                                 # about 16 MB, whole laps
FULL, R205, R192, HALF = 1024, 820, 768, 410    # words per 1024 cycles: port limit, 205, 192 and 102.5 GB/s
W, R, K = 1, 2, 4

STEADY = {
    "write_only": dict(on=W),
    "read_only": dict(on=R),
    "write_read_1_1": dict(on=W | R, mode=1, size=4 * LAP + 1024),  # a full ring makes both rates equal
    "write_and_read": dict(on=W | R),                               # nothing holds either back
    "write_192_and_read": dict(on=W | R, w_rate=R192),              # flash at full speed into the ring, reads take the rest
    "blocks_only": dict(on=K),                                      # random 4 KiB blocks
    "weights_only": dict(on=K, k_seq=1),                            # blocks one after the other
    "ring_205": dict(on=W | R, w_rate=HALF, r_rate=HALF),
    "ring_205_blocks": dict(on=W | R | K, w_rate=HALF, r_rate=HALF),
    "ring_205_weights": dict(on=W | R | K, w_rate=HALF, r_rate=HALF, k_seq=1),
    "ring_205_blocks_share_20": dict(on=W | R | K, w_rate=HALF, r_rate=HALF, o_k_share=51),
    "write_205_blocks": dict(on=W | K, w_rate=R205),
    "read_205_blocks": dict(on=R | K, r_rate=R205),
    "all_as_fast_as_possible": dict(on=W | R | K),
}


def save(name, value):
    key = f"{RATE}_{PRESET}" + ("_" + os.environ["NAME"] if os.environ.get("NAME") else "")
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    e = old.setdefault(key, {})
    e["about"] = dict(pin_rate_mbps=RATE, preset=PRESET, n_pc_simulated=N_PC, unit="GB/s per HBF channel (8 pseudo-channels)", limits_calculated=limits(),
                      settings={**{k: v for k, v in hbm4_cfg.controller(RATE, PRESET).items() if k in KNOBS}, **KNOB})
    e[name] = value
    OUT.write_text(json.dumps(old, indent=1))
    cocotb.log.info("%s %s", name, json.dumps(value))


def energy(a, b, n):
    """Device core energy of the model, pJ per bit moved, and the average power of one pseudo-channel."""
    d = {k: b["dev_" + k] - a["dev_" + k] for k in ("e_act", "e_rd", "e_wr", "e_ref", "e_bg", "rd", "wr")}
    total = sum(d[k] for k in ("e_act", "e_rd", "e_wr", "e_ref", "e_bg"))
    bits = 256 * (d["rd"] + d["wr"])
    return dict(core_pj_per_bit=round(total / bits, 2) if bits else None, core_mw_per_pc=round(total / n, 1))


async def fresh(dut, **values):
    assert await drain(dut), "traffic hangs"
    for k in KNOBS:
        getattr(dut, "o_" + k).value = values.get("o_" + k, KNOB.get(k, 0xFFFF))
    base = dict(on=0, mode=0, k_seq=0, size=RING, w_base=0, r_base=4 * RING, k_base=1 << 18, k_size=1 << 18, w_rate=FULL, r_rate=FULL, k_rate=FULL, behind=LAP)
    t = {**base, **{k: v for k, v in values.items() if not k.startswith("o_")}}
    drive(dut, **{**t, "on": 0, "place": int(t["mode"] == 1)})        # a ring starts with the write stream ahead
    await cycles(1)
    drive(dut, on=t["on"], place=0)
    await cycles(20)


async def clear(dut):
    drive(dut, clear=1)
    await cycles(1)
    drive(dut, clear=0)


def wanted(name):
    return ONLY is None or name in ONLY


@cocotb.test()
async def steady(dut):
    """Constant traffic after a warm-up of 5 us."""
    await start(dut, **KNOB)
    n = 1000 * US
    for name, t in STEADY.items():
        if not wanted(name):
            continue
        await fresh(dut, **t)
        await cycles(5000)
        await clear(dut)
        a = snap(dut)
        await cycles(n)
        b = snap(dut)
        clean(b, name)
        save(name, {**rates(a, b, n), "words_behind_write": b["w_late_max"], "words_behind_read": b["r_late_max"], **energy(a, b, n)})


@cocotb.test()
async def ring_distance(dut):
    """The write stream 0 to 23 rows ahead of the read stream, both 102.5 GB/s, blocks as fast as possible."""
    if not wanted("ring_distance"):
        return
    await start(dut, **KNOB)
    n = 200 * US
    got = []
    for d in range(24):
        assert await drain(dut)
        lead = int(dut.wp.value) % RING - int(dut.rp.value) % RING
        await fresh(dut, on=W | R | K, w_rate=HALF, r_rate=HALF, r_base=4 * RING + (lead - 64 * d) % LAP)
        await cycles(5000)
        a = snap(dut)
        await cycles(n)
        b = snap(dut)
        clean(b, f"distance {d}")
        got.append(rates(a, b, n))
    f = {k: [g[k] for g in got] for k in ("write", "read", "attention", "total")}
    save("ring_distance", {k: dict(mean=round(sum(v) / 24, 1), lowest=min(v), at_rows=v.index(min(v))) for k, v in f.items()})


@cocotb.test()
async def ring_trace(dut):
    """One layer as recorded in the full M4 simulation, without and with attention traffic."""
    for name in ring_traces.CASES:
        t = ring_traces.load(name)
        assert t["highest"] < 65536 - 1024, "the trace needs a larger ring"
        for on, what in ((0, ""), (K, "_blocks")):
            if not wanted(name + what):
                continue
            await start(dut, **KNOB)
            await fresh(dut, mode=1, size=65536, behind=t["behind"], prof_at=t["at"], prof_n=t["us"])
            drive(dut, prof_on=1, on=on)
            a = snap(dut)
            n = 1000 * t["us"]
            await cycles(n)
            b = snap(dut)
            clean(b, name)
            asked = [sum(round(4 * x[i]) for x in t["rate"]) / 4 / t["us"] for i in (0, 1)]
            save(name + what, {**rates(a, b, n), "asked_write": round(asked[0], 1), "asked_read": round(asked[1], 1), "words_behind_write": b["w_late_max"],
                               "words_behind_read": b["r_late_max"], "still_behind_at_the_end": [b["w_late"], b["r_late"]], **energy(a, b, n)})
