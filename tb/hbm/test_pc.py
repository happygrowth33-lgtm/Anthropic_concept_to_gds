"""The device model against hand-made sequences and against trace_check.py."""
import json
import os
from collections import Counter
from pathlib import Path

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge

import hbm4_cfg
import trace_check as tc

WORK = Path(os.environ["WORK"])
PAR = {k: int(v) for k, v in (p.split("=") for p in os.environ["HBM_PARAMS"].split(",") if p)}
RATE, PRESET = PAR.get("RATE", 9375), hbm4_cfg.PRESETS[PAR.get("PRESET", 0)]
FIELDS = ["ck", "act", "pre", "ap", "rd", "wr", "refpb", "refab", "hit", "busy", "raa", "e_act", "e_rd", "e_wr", "e_ref", "e_bg"]


def stat(sig):
    v = int(sig.value)
    n = len(FIELDS)
    return {f: v >> 64 * (n - 1 - i) & (1 << 64) - 1 for i, f in enumerate(FIELDS)}


@cocotb.test()
async def rules(dut):
    plan = json.loads((WORK / "want.json").read_text())
    dut.rst_n.value, dut.go.value, dut.n_cmd.value = 0, 0, plan["n"]
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    await ClockCycles(dut.clk, 3)
    dut.rst_n.value, dut.go.value = 1, 1
    await RisingEdge(dut.done)
    s = stat(dut.stat)
    cmd, model = tc.load(next(WORK.glob("*.trace")))
    assert len(model) == plan["n"], f"{len(model)} commands in the trace, {plan['n']} sent"
    # 1. hand-made sequences: exactly the expected rules, command by command
    want = plan["want"]
    wrong = [(i, want[i], tc.names(int(model[i]))) for i in range(len(want)) if set(want[i]) != set(tc.names(int(model[i])))]
    assert not wrong, f"{len(wrong)} sequence commands judged differently (index, expected, model): {wrong[:5]}"
    # 2. the independent checker agrees on every command of the whole trace
    mine = tc.check(cmd, RATE, PRESET)
    diff = np.flatnonzero(mine != model)
    for i in diff[:5]:
        cocotb.log.info("command %d %s: model %s, checker %s", i, {k: int(v[i]) for k, v in cmd.items()}, tc.names(int(model[i])), tc.names(int(mine[i])))
    assert len(diff) == 0, f"{len(diff)} of {len(model)} verdicts differ"
    n_rule = Counter(r for m in model[len(want):] for r in tc.names(int(m)))
    bad = np.flatnonzero(model)
    assert int(dut.n_viol.value) == len(bad) and int(dut.first_ck.value) == cmd["t"][bad[0]] and int(dut.first_rules.value) == model[bad[0]]
    # 3. counters
    k = cmd["kind"]
    count = dict(act=k == tc.ACT, pre=k <= tc.PREAB, ap=k >= tc.RDA, rd=(k == tc.RD) | (k == tc.RDA), wr=(k == tc.WR) | (k == tc.WRA), refpb=k == tc.REFPB, refab=k == tc.REFAB)
    count["pre"] &= k != tc.ACT
    for f, m in count.items():
        assert s[f] == m.sum(), f"{f}: {s[f]} counted, {m.sum()} sent"
    e = hbm4_cfg.energy()
    assert s["busy"] == 2 * (s["rd"] + s["wr"]) and abs(s["e_rd"] - s["rd"] * e["rd"]) < 1e-4 * s["e_rd"] and abs(s["e_act"] - s["act"] * e["act"]) < 1e-4 * s["e_act"]
    legal = int((model == 0).sum())
    cocotb.log.info("%d commands, %d legal, %d not; same verdict everywhere; rules hit by random traffic: %s", len(model), legal, len(bad), dict(n_rule))
    out = Path(os.environ["RESULTS"]) / "hbm_model_check.json"
    old = json.loads(out.read_text()) if out.exists() else {}
    old[f"{RATE}_{PRESET}"] = dict(commands=len(model), sequences=len(want), legal=legal, broken=len(bad), differing_verdicts=0, rules_hit=dict(sorted(n_rule.items())))
    out.write_text(json.dumps(old, indent=1))
