"""docs/notes/notes_hbf_die.md, "What the NPU has to do": which order of resets brings a link back for good, whatever state it is in when the software begins?
Base die, adapters, keeper and link ends are the real circuits (tb/hbf_die, kind npu, two channels). Every case: a state, a rule, random clocks and times.

states  active   the link is up (a planned reset)
        phy      both ends in LinkError
        partner  only the own end has been reset, the base die sees a lost partner
        fresh    the base die has reset its end some time ago (BUCR 01 or 10), the own end stands in LinkError: "the link is already down when BUCR is written"
        again    like fresh, but this BUCR was written only a moment ago (software that starts anew in the middle)
rules   notes    BUCR 01, wait until the own link has left Active, reset the own end at once
        cause    BUCR 01, wait until register 0x25C says 5 or 7, reset the own end
        time     BUCR 01, wait 5 us less the 300 reference cycles that T_ANSWER of the bench is shorter than that of the product, reset the own end
        hold     hold the own end in reset, BUCR 01 over the sideband, wait T_ANSWER, wait until 0x300 of the base die shows [14:12] = 7 and [3:0] = 0, let the own end go
"""
import json
import os
from pathlib import Path

import cocotb
from cocotb.triggers import Timer
from cocotb.utils import get_sim_time

from host import AON, BUCR, CAUSE, LINK, RESET_KEY, SC_OK, ST_ACTIVE, VPR, Die

E = os.environ.get
CASES, RULES, STATES = int(E("CASES", 5)), E("RULES", "hold,notes,hold,cause,hold,time").split(","), E("STATES", "active,phy,partner,fresh,again").split(",")
T_ANSWER, CUT = 100, 300                                # reference cycles: T_ANSWER of the bench, and how much shorter it is than that of the product (400)
STAY = int(E("STAY", 6000))
now = lambda: get_sim_time("ns")


async def own_link_gone(die, c):
    await die.until(lambda: die.get("h_state", c) != ST_ACTIVE, 60_000, "the own link leaves Active", 20)


async def rule_notes(die, c):
    await write(die, c, 1)
    await own_link_gone(die, c)
    await die.host_down(c)
    await die.host_up(c)


async def rule_cause(die, c):
    await write(die, c, 1)
    while await die.aon(CAUSE, c) not in (5, 7):
        await Timer(100, "ns")
    await own_link_gone(die, c)
    await die.host_down(c)
    await die.host_up(c)


async def rule_time(die, c):
    await write(die, c, 1)
    await Timer(5000 - CUT * 2 * int(die.dut.ref_half.value) // 1000, "ns")
    await own_link_gone(die, c)
    await die.host_down(c)
    await die.host_up(c)


async def rule_hold(die, c):
    await die.host_down(c)
    await write(die, c, 1)
    await Timer(round(T_ANSWER * 2 * int(die.dut.ref_half.value) / 1000) + 200, "ns")
    n = 0
    while (await die.aon(LINK, c)) & 0x700F != 0x7000:
        n += 1
        assert n < 2000, f"the base die does not come out of its reset: {await die.aon(LINK, c):#x}"
        await Timer(100, "ns")
    await die.host_up(c)


async def rule_hold2(die, c):
    """hold, with the write of BUCR repeated while the base die refuses it (status 4: this channel is in a reset now)."""
    await die.host_down(c)
    for n in range(100):
        sc, _ = await die.wr(c, BUCR, RESET_KEY | 1, mmio=1)
        if sc == SC_OK:
            break
        refused[c] = refused.get(c, 0) + 1
        await Timer(1000, "ns")
    assert sc == SC_OK, f"BUCR refused 100 times: status {sc}"
    await Timer(round(T_ANSWER * 2 * int(die.dut.ref_half.value) / 1000) + 200, "ns")
    n = 0
    while (await die.aon(LINK, c)) & 0x700F != 0x7000:
        n += 1
        assert n < 2000, f"the base die does not come out of its reset: {await die.aon(LINK, c):#x}"
        await Timer(100, "ns")
    await die.host_up(c)

refused = {}


async def write(die, c, kind):
    sc, _ = await die.wr(c, BUCR, RESET_KEY | kind, mmio=1)
    assert sc == SC_OK, f"BUCR over the sideband: status {sc}"


async def into(die, c, state):
    """Brings the channel, which works, into the state."""
    rng = die.rng
    if state == "phy":
        die.put("do_linkerror", 1, c)
        await Timer(5, "ns")
        die.put("do_linkerror", 0, c)
        await Timer(rng.randint(500, 6000), "ns")
    elif state == "partner":
        await die.host_down(c)
        if rng.random() < 0.5:
            await die.host_up(c)
        await Timer(rng.randint(10, 4000), "ns")
    elif state == "fresh":
        await write(die, c, rng.choice((1, 2)))
        await Timer(3500, "ns")
        while (await die.aon(LINK, c)) & 0x700F != 0x7000:
            await Timer(200, "ns")
        await Timer(rng.randint(10, 4000), "ns")
    elif state == "again":
        await write(die, c, rng.choice((1, 1, 2)))
        await Timer(rng.randint(0, 4000), "ns")


@cocotb.test(timeout_time=60, timeout_unit="ms")
async def rules(dut):
    die = Die(dut)
    await die.power_up()
    rng, out = die.rng, {}
    dut.tr_len.value, dut.tr_wr_pm.value = 16, 300

    async def one(c):
        for i in range(CASES * len(RULES) * len(STATES)):
            rule, state = RULES[i % len(RULES)], STATES[i // len(RULES) % len(STATES)]
            busy = rng.random() < 0.5
            if c == 0 and rng.random() < 0.3:
                dut.ref_half.value = rng.choice([2500, 3123, 5000]) + rng.randint(-20, 20)
            die.put("l_half", rng.randint(490, 510), c)
            await Timer(rng.randint(1, 3000), "ns")
            if busy:
                await die.works(c, 30)
            else:
                await die.drain(c)
            await into(die, c, state)
            t0, why = now(), ""
            try:
                await globals()[f"rule_{rule}"](die, c)
                await die.until(lambda: die.get("h_ready", c) and die.get("h_state", c) == ST_ACTIVE, 15_000, "the link comes up", 20)
                up = now() - t0
                t1 = now()
                while now() - t1 < STAY:
                    if not (die.get("h_ready", c) and not die.get("h_down", c) and die.get("h_state", c) == ST_ACTIVE):
                        why = f"up after {up:.0f} ns, gone again {now() - t1:.0f} ns later"
                        break
                    await Timer(50, "ns")
            except AssertionError as e:
                why = str(e)[:160]
            key = (rule, state)
            good, bad, times, first = out.setdefault(key, (0, 0, [], ""))
            out[key] = (good + (not why), bad + bool(why), times + ([] if why else [up]), first or why)
            if why:
                die.traffic(0, c)
                await rule_hold(die, c)
                await die.link_up(c)
            if not die.get("s_run", c) or await die.aon(CAUSE, c) >= 6 or not die.get("s_en", c):
                await die.until(lambda: die.get("s_run", c), 100_000, "the channel runs again")
                await die.enable(c)
            await die.works(c, 20)
    await die.every(one)
    die.quiet_check()
    for (rule, state), (good, bad, times, first) in sorted(out.items()):
        dut._log.info(f"RULE {rule:6s} {state:8s} back for good {good:4d}, not {bad:4d}; ns {min(times, default=0):.0f} to {max(times, default=0):.0f}{'; first: ' + first if first else ''}")
    dut._log.info(f"RULE BUCR refused with a status and written again, by channel: {refused}")
    Path(E("RESULTS"), f"reset_rule_{E('DIE_SEED')}.json").write_text(json.dumps({f"{r} {s}": [g, b, t, f] for (r, s), (g, b, t, f) in out.items()}) + "\n")
    assert not any(b for (r, _), (_, b, _, _) in out.items() if r in ("hold2",)), "the new rule has failed"
