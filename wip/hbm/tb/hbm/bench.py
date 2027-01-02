"""Common to the tests on tb_hbm.sv: start-up, counters, waiting without a Python step per cycle."""
import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer

import hbm4_cfg

PAR = {k: int(v) for k, v in (p.split("=") for p in os.environ["HBM_PARAMS"].split(",") if p)}
RATE, PRESET, N_PC = PAR.get("RATE", 9375), hbm4_cfg.PRESETS[PAR.get("PRESET", 0)], PAR.get("N_PC", 8)
CK_PER_CYCLE = float(hbm4_cfg.ratio(RATE))
RAW = 8 * 32 * CK_PER_CYCLE / 2                 # GB/s of eight pseudo-channels
WORD = 256                                      # bytes; one cycle is 1 ns, so words per cycle x 256 = GB/s
STAT = ["w_pair", "r_pair", "k_pair", "half", "act", "pre", "refr", "ref_late", "turn", "empty", "full"]
DEV = ["ck", "act", "pre", "ap", "rd", "wr", "refpb", "refab", "hit", "busy", "raa", "e_act", "e_rd", "e_wr", "e_ref", "e_bg"]
COUNT = ["n_w", "n_r", "n_d", "n_kq", "n_kd", "n_kf", "n_bad", "r_lat", "k_lat", "r_lat_max", "k_lat_max", "w_late_max", "r_late_max",
         "w_late", "r_late", "n_viol", "n_pin", "r_wait_max", "r_all_max", "n_diff", "n_cmp", "k_at", "k_left_n", "n_ahead"]
KINDS = ["all", "given", "one", "two_same_parity", "two_different_parity", "pair", "random", "entry", "entry_moved", "any"]      # k_kind: the words of a request of port K
KNOBS = ["k_share", "w_hi", "w_len", "r_len", "r_burst", "ref_max", "t_refi", "idle", "w_ilv"]
CAPACITY = hbm4_cfg.S["stack_ids"] * hbm4_cfg.S["banks_per_group"] * hbm4_cfg.S["rows"] * 64        # words per HBF channel
DEFAULT = dict(on=0, mode=0, k_seq=0, k_kind=0, k_mask=0xFFFF, k_low=0, k_swift=0, k_list=0, w_base=0, r_base=0, size=65536, behind=4096, k_base=65536, k_size=65536,
               w_rate=1024, r_rate=1024, k_rate=1024, r_max=512, k_max=32, pause=0, prof_on=0, prof_at=0, prof_n=0, place=0, trace_on=0, clear=0, ext=0)


def fields(sig, names, width):
    v = int(sig.value)
    n = len(names)
    return {f: v >> width * (n - 1 - i) & (1 << width) - 1 for i, f in enumerate(names)}


def snap(dut):
    s = {k: int(getattr(dut, k).value) if hasattr(dut, k) else 0 for k in COUNT}         # TEMPORARY: programs of before 17:18 have no n_ahead
    s.update(fields(dut.stat, STAT, 32))
    s.update({"dev_" + k: v for k, v in fields(dut.dev, DEV, 64).items()})
    return s


async def start(dut, **knobs):
    for k, v in DEFAULT.items():
        getattr(dut, k).value = v
    for k in KNOBS:
        getattr(dut, "o_" + k).value = knobs.get(k, 0xFFFF)
    for k in ("x_hw_valid", "x_hr_valid", "x_kr_valid", "x_hw_addr", "x_hr_addr", "x_hw_data", "x_kr_addr", "x_kr_tag", "x_kr_mask"):
        getattr(dut, k).value = 0
    dut.rst_n.value = 0
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 20)


def drive(dut, **values):
    for k, v in values.items():
        getattr(dut, k).value = v


async def cycles(n):
    await Timer(10 * n, "ns")


async def drain(dut, limit=20000):
    """Stops all generators and waits until nothing is on its way."""
    drive(dut, on=0, prof_on=0, place=0)
    for _ in range(limit // 50):
        await cycles(50)
        if int(dut.idle.value) and snap(dut)["n_d"] == snap(dut)["n_r"]:
            return True
    return False


def clean(s, where=""):
    """No broken timing rule, no wrong data, no clash on the pins."""
    assert s["n_viol"] == 0, f"{where}: {s['n_viol']} commands broke a timing rule"
    assert s["n_pin"] == 0, f"{where}: {s['n_pin']} clashes on shared pins"
    assert s["n_bad"] == 0, f"{where}: {s['n_bad']} words wrong"
    assert s["n_diff"] == 0, f"{where}: old and new controller differ in {s['n_diff']} cycles"


def limits():
    """Upper bounds by calculation: pins, bank-group rule, bus turnaround and the 256 GB/s of a port."""
    t, c = hbm4_cfg.device(RATE, PRESET), hbm4_cfg.controller(RATE, PRESET)
    pair = 2 * WORD * CK_PER_CYCLE                      # GB/s if one word pair went out per device clock
    w_ck, r_ck = 4 if c["w_ilv"] else max(4, t["tCCDL"]), max(4, t["tCCDL"])
    turn = c["g_rw"] + c["g_wr"] - w_ck - r_ck          # clocks lost per change to writing and back
    w, r = c["w_len"], c["r_len"]                       # pairs per phase when both directions never pause
    ring = 102.5 / pair                                 # word pairs per device clock, each way
    left = 1 - ring * (w_ck + r_ck + turn / w)          # part of the time that a ring of 205 GB/s leaves
    flash = 1 - 192 / pair * (w_ck + turn / w)          # and one that the flash stream at 192 GB/s leaves
    return dict(raw=round(RAW, 1), port=WORD, write=round(min(WORD, pair / w_ck), 1), read=round(min(WORD, pair / r_ck), 1),
                write_and_read=round((w + r) * pair / (w * w_ck + r * r_ck + turn), 1), attention_beside_ring_205=round(max(0, left) * pair / r_ck, 1),
                read_beside_write_192=round(max(0, flash) * pair / r_ck, 1),
                clocks_lost_per_turn=turn)


def rates(a, b, n):
    """GB/s of an HBF channel (eight pseudo-channels) between two snapshots n cycles apart."""
    d = {k: b[k] - a[k] for k in a}
    gb = lambda words: round(words * WORD / n, 1)
    pairs = d["w_pair"] + d["r_pair"] + d["k_pair"]
    busy = 2 * pairs - d["half"]                # words
    return dict(write=gb(d["n_w"]), read=gb(d["n_d"]), attention=gb(d["n_kd"]), total=gb(busy), of_raw=round(busy * WORD / n / RAW, 3),
                turns_per_us=round(1000 * d["turn"] / n, 2), acts_per_us=round(1000 * d["act"] / n, 1), refreshes_per_us=round(1000 * d["refr"] / n, 2),
                refreshes_forced=d["ref_late"], empty=round(d["empty"] / n, 3), waits_for_room=round(d["full"] / n, 3),
                read_latency=round(d["r_lat"] / d["n_d"]) if d["n_d"] else None, read_latency_max=b["r_lat_max"] if d["n_d"] else None,
                block_latency=round(d["k_lat"] / d["n_kf"]) if d["n_kf"] else None, block_latency_max=b["k_lat_max"] if d["n_kf"] else None,
                ns_per_request=round(n / d["n_kf"], 2) if d["n_kf"] else None, read_waits_at_port_max=b["r_wait_max"] if d["n_d"] else None, read_from_offer_max=b["r_all_max"] if d["n_d"] else None)
