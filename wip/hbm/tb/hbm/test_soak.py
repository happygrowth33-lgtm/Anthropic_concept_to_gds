"""Long random traffic: every command judged by the model and by trace_check.py, every word compared.

US = simulated microseconds (default 1500), SEED = seed. Each phase of 5 to 40 us draws its traffic
and, after a drain, new controller settings. PIECES=1: port K asks for single words, too (every kind of tb_hbm.sv, tags used
again in the cycle of their last word); without it, or beside the controller of before (TWIN=1), for whole blocks as ever.
"""
import json
import os
import random
from pathlib import Path

import cocotb
import numpy as np

import trace_check as tc
from bench import CAPACITY, COUNT, KINDS, KNOBS, N_PC, PRESET, RATE, clean, cycles, drain, drive, snap, start

US = int(os.environ.get("US", 1500))
SEED = int(os.environ.get("SEED", 1))
WORK = Path(os.environ["WORK"])
PIECES = bool(int(os.environ.get("PIECES", 0))) and not os.environ.get("TWIN")


def draw(rng):
    """One phase of traffic."""
    top = CAPACITY - 1
    kind = rng.choice(["collide", "collide", "ring", "ring", "streams", "blocks"])
    pace = lambda: rng.choice([1024, 1024, rng.randrange(20, 1024), rng.randrange(1, 60)])
    t = dict(mode=0, w_rate=pace(), r_rate=pace(), k_rate=pace(), pause=rng.choice([0, 0, 2, 20, 120]), r_max=rng.choice([512, 512, 1, 20, 200]),
             k_max=rng.choice([32, 32, 1, 8]), k_seq=rng.randrange(2), on=rng.choice([7, 7, 7, 3, 1, 2, 4, 5, 6]))
    if kind == "collide":
        t["size"] = rng.choice([16, 64, 200, 1024, 5000])
        t["w_base"] = rng.choice([0, 64 * rng.randrange(top // 64 - 100), top - t["size"]])
        t.update(mode=2, r_base=t["w_base"], k_base=t["w_base"] // 16, k_size=max(1, t["size"] // 16))
    elif kind == "ring":
        t["size"] = rng.choice([2048, 8192, 65536])
        t.update(mode=1, w_base=64 * rng.randrange((top - t["size"]) // 64), behind=rng.randrange(1, t["size"] - 1100))
        inside = rng.random() < 0.5
        t.update(k_base=t["w_base"] // 16 if inside else rng.randrange(top // 16 - 70000), k_size=t["size"] // 16 if inside else 65536)
    else:
        t["size"] = rng.choice([100, 4096, 100000])
        t.update(w_base=rng.randrange(top - t["size"]), r_base=rng.randrange(top - t["size"]), k_base=rng.randrange(top // 16 - 70000), k_size=rng.choice([1, 24, 65536]))
        if kind == "blocks":
            t["on"] = 4
    return kind, t


def words(rng):
    """what the requests of port K ask for in this phase"""
    return dict(k_kind=rng.choice([2, 2, 3, 4, 5, 6, 6, 7, 8, 9, 9, 0]), k_low=rng.randrange(2), k_swift=rng.randrange(2))


def settings(rng):
    k = {}
    if rng.random() < 0.6:
        k = dict(k_share=rng.choice([0, 0, 32, 64, 128, 255]), w_hi=rng.choice([1, 16, 64, 100]), w_len=rng.choice([1, 8, 64, 128, 255]), r_len=rng.choice([0, 1, 16, 64, 200]),
                 r_burst=rng.choice([1, 4, 16, 31]), ref_max=rng.choice([1, 8, 24, 48]), idle=rng.choice([1, 4, 32, 200]), w_ilv=rng.randrange(2),
                 t_refi=rng.choice([162, 162, 81]))
    return {n: k.get(n, 0xFFFF) for n in KNOBS}


@cocotb.test()
async def soak(dut):
    rng, own = random.Random(SEED), random.Random(SEED + 7000)      # one of its own, so that the traffic of a seed stays what it was
    await start(dut)
    drive(dut, trace_on=1)
    await cycles(2)
    done, phases, asked = 0, {}, {}
    while done < US:
        await drain_or_fail(dut)
        knobs = settings(rng)
        cocotb.log.info("settings %s", {n: v for n, v in knobs.items() if v != 0xFFFF})
        for n, v in knobs.items():
            getattr(dut, "o_" + n).value = v
        await cycles(50)
        for _ in range(rng.randrange(1, 4)):
            kind, t = draw(rng)
            us = rng.randrange(5, 40)
            if PIECES:
                t.update(words(own))
                asked[KINDS[t["k_kind"]]] = asked.get(KINDS[t["k_kind"]], 0) + 1
            cocotb.log.info("phase at %d us, %d us: %s %s", done, us, kind, t)
            drive(dut, **t)
            if kind == "ring":
                drive(dut, place=1)
                await cycles(1)
                drive(dut, place=0)
            await cycles(1000 * us)
            done += us
            phases[kind] = phases.get(kind, 0) + 1
            clean(snap(dut), f"{kind} {t}")
    await drain_or_fail(dut)
    await cycles(12000)                                     # idle: refresh goes on by itself
    s = snap(dut)
    clean(s, "end")
    drive(dut, trace_on=0)
    await cycles(5)
    assert s["n_r"] == s["n_d"] and s["n_kq"] == s["n_kf"], "not everything came back"
    assert PIECES or 16 * s["n_kq"] == s["n_kd"], "a block has 16 words"
    cmd, model = tc.load(next(WORK.glob("*.trace")))
    mine = tc.check(cmd, RATE, PRESET)
    n = s["dev_act"] + s["dev_pre"] + s["dev_rd"] + s["dev_wr"] + s["dev_refpb"] + s["dev_refab"]
    fewest, due = tc.refresh_average(cmd, RATE, s["dev_ck"])
    res = dict(n_pc=N_PC, rate=RATE, preset=PRESET, seed=SEED, us=done, phases=phases, commands_per_pc=n, trace_commands=len(cmd["t"]),
               violations_model=int(np.count_nonzero(model)), violations_checker=int(np.count_nonzero(mine)), words_written=s["n_w"], words_read=s["n_d"],
               words_attention=s["n_kd"], requests_attention=s["n_kf"], words_of_a_request=asked or "all", wrong_words=s["n_bad"],
               read_waits_at_port_max=s["r_wait_max"], read_from_offer_max=s["r_all_max"], pin_clashes=s["n_pin"], requests_ahead_of_a_waiting_write=s["n_ahead"], cycles_beside_old=s["n_cmp"], cycles_different=s["n_diff"], refreshes_fewest_bank=fewest, refreshes_due=round(due, 1),
               most_activates_between_refreshes=s["dev_raa"], half_pairs=s["half"], forced_refreshes=s["ref_late"])
    cocotb.log.info("%s", res)
    out = Path(os.environ["RESULTS"]) / "hbm_soak.json"
    old = json.loads(out.read_text()) if out.exists() else {}
    old[f"pc{N_PC}_{RATE}_{PRESET}_seed{SEED}" + ("_pieces" if PIECES else "") + ("_beside_old" if os.environ.get("TWIN") else "")] = res
    out.write_text(json.dumps(old, indent=1))
    assert len(cmd["t"]) == n, "trace incomplete"
    assert not mine.any(), f"checker: {tc.names(int(mine[np.flatnonzero(mine)[0]]))} at command {np.flatnonzero(mine)[0]}"
    assert fewest >= due - 9, f"a bank was refreshed {fewest} times, {due:.1f} are due"


async def drain_or_fail(dut):
    ok = await drain(dut)
    s = snap(dut)
    assert ok, f"traffic hangs: {({k: s[k] for k in COUNT})}"
