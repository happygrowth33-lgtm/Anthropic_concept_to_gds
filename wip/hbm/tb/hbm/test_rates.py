"""What a request of single words costs, and what it does to the ring: ns per request and GB/s, beside the limits of piece_limits.py.

  US = microseconds per case (default 60), ONLY = names of cases, a semicolon between them (part of the name is enough), KNOBS as in test_eff.py, NAME = tail of the entry's name
  LIST = <file of record_list.py>,... with PLUS=+klist=<file>: a real record instead

One entry per rate and preset in hbm_pieces.json. Every run checks all data and all timing rules. Longest waits of port R: `read_waits_at_port_max` = cycles that a
read stands at the port, `read_from_offer_max` = from its first cycle there to its data, `late` = part of the reads that took longer than 256 cycles.
"""
import json
import os
from pathlib import Path

import cocotb

import piece_limits
from bench import KINDS, KNOBS, N_PC, PRESET, RATE, clean, cycles, drain, drive, rates, snap, start
from test_eff import FULL, HALF, K, KNOB, LAP, R, R192, RING, W, fresh

US = int(os.environ.get("US", 60))
ONLY = [x for x in os.environ.get("ONLY", "").split(";") if x]
OUT = Path(os.environ["RESULTS"]) / "hbm_pieces.json"
NAMES = {"one": "one word", "two_same_parity": "two, same parity", "two_different_parity": "two, different parity", "pair": "one pair",
         "entry": "entry of V4.1-Flash", "entry_moved": "entry, scales moved", "all": "all 16"}
# The ring is one buffer: reads follow the writes 24 to 60 rows behind, so both slow down together when port K takes more than is left.
BESIDE = {"alone": dict(on=K), "ring": dict(on=W | R | K, mode=1, size=5 * LAP // 2 + 1024, w_rate=HALF, r_rate=HALF), "writes": dict(on=W | K, w_rate=R192)}
SHARES = (0, 51, 128, 255)


def wanted(name):
    return not ONLY or any(x in name for x in ONLY)


def save(name, value):
    key = f"{RATE}_{PRESET}" + ("_" + os.environ["NAME"] if os.environ.get("NAME") else "") + ("_whole" if os.environ.get("DUT") == "whole" else "")
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    old.setdefault(key, {"about": dict(pin_rate_mbps=RATE, preset=PRESET, n_pc_simulated=N_PC, us=US)})[name] = value
    OUT.write_text(json.dumps(old, indent=1))
    cocotb.log.info("%s %s", name, json.dumps(value))


def late(dut, cells=4):
    """part of the reads of port R that took 64 x cells cycles or more"""
    v = int(dut.r_hist.value)
    h = [v >> 32 * i & 0xFFFFFFFF for i in range(64)]
    return round(sum(h[cells:]) / max(1, sum(h)), 5)


async def case(dut, name, n, warm=4000, **traffic):
    await fresh(dut, **traffic)
    await cycles(warm)
    drive(dut, clear=1)
    await cycles(1)
    drive(dut, clear=0)
    a = snap(dut)
    await cycles(n)
    b = snap(dut)
    clean(b, name)
    r = rates(a, b, n)
    return {k: r[k] for k in ("ns_per_request", "write", "read", "attention", "acts_per_us", "refreshes_per_us", "refreshes_forced", "turns_per_us", "block_latency", "block_latency_max", "read_latency",
                              "read_latency_max", "read_waits_at_port_max", "read_from_offer_max")} | dict(late=late(dut), words_behind_write=b["w_late_max"], words_behind_read=b["r_late_max"])


@cocotb.test(skip=bool(os.environ.get("LIST")))
async def pieces(dut):
    """Every kind of request alone, beside the ring and beside the writes of the flash stream, with every share."""
    await start(dut, **KNOB)
    left = piece_limits.beside(RATE, PRESET)
    for kind, title in NAMES.items():
        f = piece_limits.formula(piece_limits.CASES[title], RATE, PRESET)
        for other, t in BESIDE.items():
            for share in SHARES if other != "alone" else (0,):
                name = f"{kind}, {other}" + (f", share {share}" if other != "alone" else "")
                if not wanted(name):
                    continue
                r = await case(dut, name, 1000 * US, 20000 if other == "ring" else 4000, k_kind=KINDS.index(kind), o_k_share=share, **t)
                data = f["data_today"] / (1 if other == "alone" else left["ring" if other == "ring" else "writes"])
                save(name, dict(ns_per_request=r.pop("ns_per_request"), limit_activates=round(f["act_ref"], 2), limit_data=round(data, 2), **r))


@cocotb.test(skip=not os.environ.get("LIST"))
async def record(dut):
    """All requests of one port in one attention record, in their order, 32 under way."""
    name = os.environ["LIST"]
    for other, t in {"alone": {}, "ring": {k: v for k, v in BESIDE["ring"].items() if k != "on"}, "writes": dict(w_rate=R192, size=RING // 2)}.items():
        for share in SHARES if other != "alone" else (0,):
            if not wanted(f"{other}, share {share}"):
                continue
            await start(dut, **KNOB, k_share=share)
            await fresh(dut, on={"alone": 0, "ring": W | R, "writes": W}[other], w_base=1 << 24, k_base=0, o_k_share=share, **t)
            await cycles(4000)
            a = snap(dut)
            drive(dut, on={"alone": K, "ring": W | R | K, "writes": W | K}[other], k_list=1)
            n = 0
            while True:
                await cycles(10)
                n += 10
                s = snap(dut) if n % 100 == 0 else None
                if int(dut.k_left_n.value) == 0 and int(dut.n_kq.value) == int(dut.n_kf.value) and int(dut.k_at.value) == int(dut.n_kq.value):
                    break
                assert n < 2_000_000, f"the record does not end: {s}"
            b = snap(dut)
            clean(b, name)
            r = rates(a, b, n)
            save(f"record {name}, {other}, share {share}", dict(cycles=n, requests=b["n_kf"], words=b["n_kd"], ns_per_request=r["ns_per_request"], attention=r["attention"], write=r["write"], read=r["read"],
                                                                read_from_offer_max=b["r_all_max"], block_latency=r["block_latency"], block_latency_max=r["block_latency_max"], acts_per_us=r["acts_per_us"]))


STREAMS = {"ring": BESIDE["ring"], "ring, reads seldom": dict(on=W | R | K, w_rate=HALF, r_rate=30), "flash stream, reads seldom": dict(on=W | R | K, w_rate=R192, r_rate=30),
           "both as fast as possible": dict(on=W | R | K), "copies, no writes": dict(on=R | K, mode=3, size=1 << 20, r_base=1 << 23, r_rate=100),
           "copies, few writes": dict(on=W | R | K, mode=3, size=1 << 20, r_base=1 << 23, w_rate=30, r_rate=100),
           "copies beside the flash stream": dict(on=W | R | K, mode=3, size=1 << 20, r_base=1 << 23, w_rate=R192, r_rate=100)}
ASK = {"blocks": dict(k_kind=0), "weights": dict(k_kind=0, k_seq=1), "one word": dict(k_kind=2), "entries": dict(k_kind=7), "any": dict(k_kind=9), "one row": dict(k_kind=6, k_size=4)}


@cocotb.test(skip=bool(os.environ.get("LIST")))
async def longest_wait(dut):
    """How long can a read of port R take? Every share beside every kind of traffic of the other two."""
    if not wanted("longest"):
        return
    await start(dut, **KNOB)
    got = {}
    for share in SHARES:
        for what, k in ASK.items():
            for name, t in STREAMS.items():
                c = await case(dut, f"longest {share} {what} {name}", 1000 * US, 12000 if name == "ring" else 4000, o_k_share=share, **t, **k)
                got[f"share {share}, {what}, {name}"] = [c["read_waits_at_port_max"] or 0, c["read_from_offer_max"] or 0, c["late"], c["read"], c["write"], c["ns_per_request"]]
        top = {n: v for n, v in got.items() if n.startswith(f"share {share},")}
        for i, name in enumerate(("at the port", "to the data")):
            n = max(top, key=lambda x: top[x][i])
            cocotb.log.info("share %d: longest %s %d cycles: %s %s", share, name, top[n][i], n, top[n])
    for name in STREAMS:
        top = {n: v for n, v in got.items() if n.endswith(", " + name) or n.split(", ", 2)[2] == name}
        cocotb.log.info("%s: longest at the port %d, to the data %d cycles", name, max(v[0] for v in top.values()), max(v[1] for v in top.values()))
    save("longest_wait", dict(columns=["cycles at the port, longest", "cycles from the offer to the data, longest", "part of the reads above 256 cycles", "GB/s of port R", "GB/s of writes", "ns per request of port K"], **got))


@cocotb.test(skip=bool(os.environ.get("LIST")))
async def refresh_storm(dut):
    """Port K full, share 255, and suddenly so many refreshes are due at once: the interval is cut to two cycles for a moment. 24 = the point from which they go first, 70 = just below the emergency."""
    if not wanted("storm"):
        return
    got = {}
    for due in (0, 24, 70):
        for what, k in {"blocks": dict(k_kind=0), "weights": dict(k_kind=0, k_seq=1), "one": dict(k_kind=2), "any": dict(k_kind=9)}.items():
            for w, r in ((HALF, HALF), (HALF, 30), (R192, HALF), (FULL, FULL)):
                await start(dut, **{**KNOB, "k_share": 255})
                await fresh(dut, on=W | R | K, w_rate=w, r_rate=r, o_k_share=255, **k)
                await cycles(4000)
                drive(dut, clear=1)
                await cycles(1)
                drive(dut, clear=0)
                for lap in range(max(2, US // 10)):
                    await cycles(1000 + 37 * lap)
                    if due:
                        drive(dut, o_t_refi=2)
                        await cycles(2 * due)
                        drive(dut, o_t_refi=0xFFFF)
                    await cycles(2500)
                s = snap(dut)
                clean(s, f"storm {due} {what} {w} {r}")
                got[f"{due} due, {what}, w {w}, r {r}"] = [s["r_wait_max"], s["r_all_max"], late(dut)]
        top = {n: v for n, v in got.items() if n.startswith(f"{due} due")}
        n = max(top, key=lambda x: top[x][1])
        cocotb.log.info("%d refreshes due at once: longest to the data %d cycles: %s %s", due, top[n][1], n, top[n])
    save("refresh_storm", dict(columns=["cycles at the port, longest", "cycles from the offer to the data, longest", "part of the reads above 256 cycles"], **got))
