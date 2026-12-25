"""Command lists for tb_hbm_pc.sv: every rule at its limit and one clock below, then random traffic."""
import json
import random

import hbm4_cfg
from trace_check import ACT, PRE, PREAB, REFAB, REFPB

PRESETS = hbm4_cfg.PRESETS
RD, WR, RDA, WRA = "RD", "WR", "RDA", "WRA"


def word(t, op, sid=0, bg=0, ba=0, arg=0):
    if isinstance(op, str):
        c = 1 << 13 | (op[0] == "W") << 12 | (op[-1] == "A") << 11 | sid << 9 | bg << 8 | ba << 5 | arg
        return t << 25 | 1 << 24 | c
    return t << 25 | 1 << 23 | op << 20 | sid << 18 | bg << 17 | ba << 14 | arg


def limits(T):
    """(rule or rules at their limit, commands: (time, command, bank, row or column), rules broken in any case).

    The last command of a sequence moves one clock earlier in the second run. Banks are (stack ID, group, bank)."""
    a, a2, b, s1 = (0, 0, 0), (0, 0, 1), (0, 1, 0), (1, 0, 0)        # a2 same group, b other group, s1 other stack ID
    w_end = T["WL"] + T["BL"]
    o = 1000                                                         # columns this late have no row timing left
    opened = lambda *banks: [(200 * i, ACT, x) for i, x in enumerate(banks)]
    p = max(T["tRAS"] + 1, T["tRC"] - T["tRP"] + 1)                  # precharge so late that tRC is over with tRP
    pre_a = [(0, ACT, a), (p, PRE, a)]
    auto = max(T["tRAS"] + 1, T["tRCDRD"] + 1 + T["tRTP"]) + T["tRP"]        # after a read as early as possible
    first = max(auto, T["tRC"])
    which = [r for r, t in (("tRP", auto), ("tRC", T["tRC"])) if t == first]
    refs = lambda n, sid=0: [(i * T["tRFCpb"], REFPB, (sid, i // 8 % 2, i % 8)) for i in range(n)]
    late = 9 * T["tREFI"]
    s = T["tRRDS"]
    r = T["tRREFD"]                                                  # a refresh and three activates, if they fit into the window
    mixed = [("tFAW", [(0, REFPB, a), (r, ACT, b), (r + s, ACT, s1), (r + 2 * s, ACT, (1, 1, 0)), (T["tFAW"], ACT, (2, 0, 0))], set())]
    return (mixed if r + 3 * s < T["tFAW"] else []) + [
        ("tRC", [(0, ACT, a), (T["tRC"], ACT, a)], {"ACT_OPEN"}),
        ("tRAS", [(0, ACT, a), (T["tRAS"] + 1, PRE, a)], set()),
        ("tRP", pre_a + [(p + T["tRP"], ACT, a)], set()),
        ("tRP", [(0, ACT, a), (o, RDA, a), (o + T["tRTP"] + T["tRP"], ACT, a)], set()),
        ("tRP", [(0, ACT, a), (o, WRA, a), (o + w_end + T["tWR"] + T["tRP"], ACT, a)], set()),
        (which, [(0, ACT, a), (T["tRCDRD"] + 1, RDA, a), (first, ACT, a)], set()),
        ("tRP", pre_a + [(p + T["tRP"], REFPB, a)], set()),
        ("tRCDRD", [(0, ACT, a), (T["tRCDRD"] + 1, RD, a)], set()),
        ("tRCDWR", [(0, ACT, a), (T["tRCDWR"] + 1, WR, a)], set()),
        ("tRRDS", [(0, ACT, a), (T["tRRDS"], ACT, b)], set()),
        ("tRRDS", [(0, ACT, a), (T["tRRDS"], ACT, s1)], set()),
        ("tRRDL", [(0, ACT, a), (T["tRRDL"], ACT, a2)], set()),
        ("tFAW", [(0, ACT, a), (s, ACT, b), (2 * s, ACT, s1), (3 * s, ACT, (1, 1, 0)), (T["tFAW"], ACT, (2, 0, 0))], set()),
        ("tCCDS", opened(a, b) + [(o, RD, a), (o + 2, RD, b)], set()),
        ("tCCDS", opened(a, s1) + [(o, WR, a), (o + 2, WR, s1)], set()),
        ("tCCDL", opened(a, a2) + [(o, RD, a), (o + T["tCCDL"], RD, a2)], set()),
        ("tCCDL", opened(a) + [(o, WR, a), (o + T["tCCDL"], WR, a)], set()),
        ("tCCDR", opened(a, s1) + [(o, RD, a), (o + T["tCCDR"], RD, s1)], set()),
        ("tRTW", opened(a, s1) + [(o, RD, a), (o + T["tRTW"], WR, s1)], set()),
        ("tWTRS", opened(a, b) + [(o, WR, a), (o + w_end + T["tWTRS"], RD, b)], set()),
        ("tWTRL", opened(a, a2) + [(o, WR, a), (o + w_end + T["tWTRL"], RD, a2)], set()),
        ("tRTP", opened(a) + [(o, RD, a), (o + T["tRTP"], PRE, a)], set()),
        ("tRTP", opened(a, b) + [(o, RD, a), (o + T["tRTP"], PREAB, a)], set()),
        ("tWR", opened(a) + [(o, WR, a), (o + w_end + T["tWR"], PRE, a)], set()),
        ("tWR", opened(a) + [(o, WR, a), (o + w_end + max(T["tWR"] - T["tRTP"], T["tWTRL"]), RDA, a)], set()),
        ("tPPD", opened(a, b) + [(o, PRE, a), (o + T["tPPD"], PRE, b)], set()),
        ("ROW_BUS", opened(a) + [(o, ACT, b), (o + 2, PRE, a)], set()),
        ("tRFCab", [(0, REFAB, a), (T["tRFCab"], ACT, a)], set()),
        ("tRFCab", [(0, REFAB, a), (T["tRFCab"], REFPB, a)], set()),
        ("tRFCpb", [(0, REFPB, a), (T["tRFCpb"], ACT, a)], set()),
        ("tRFCpb", [(0, REFPB, a), (T["tRFCpb"], REFAB, a)], set()),
        ("tRREFD", [(0, REFPB, a), (T["tRREFD"], ACT, b)], set()),
        ("tRREFD", [(0, REFPB, a), (T["tRREFD"], REFPB, s1)], set()),
        ("tRC", [(0, ACT, a), (T["tRC"], REFAB, a)], {"REF_OPEN"}),
        ("tRP", pre_a + [(p + T["tRP"], REFAB, a)], set()),
        ("REF_SET", refs(16) + [(16 * T["tRFCpb"] , REFPB, (0, 1, 0))], set()),
        ("ACT_OPEN", [(0, ACT, a), (o, ACT, a)], {"ACT_OPEN"}),
        ("COL_CLOSED", pre_a + [(o, RD, a)], {"COL_CLOSED"}),
        ("COL_CLOSED", opened(a) + [(o, RDA, a), (o + 50, WR, a)], {"COL_CLOSED"}),
        ("REF_OPEN", [(0, ACT, a), (o, REFPB, a)], {"REF_OPEN"}),
        ("REF_SET", refs(3) + [(4 * T["tRFCpb"], REFPB, a)], {"REF_SET"}),
        ("ADDRESS", [(0, ACT, (3, 0, 0))], {"ADDRESS"}),
        ("ADDRESS", [(0, ACT, a, 12288)], {"ADDRESS"}),
        ("tREFI", [(0, REFAB, a), (late, REFPB, a)], set()),
        ("tREFI", [(0, REFAB, a), (late + 1, REFPB, a)], {"tREFI"}),
    ]


def sequences(T):
    """All of them in one list, separated by enough time and an all-bank refresh; returns words and expected rules."""
    words, want, t0, waited = [], [], 100, False
    for rule, seq, always in limits(T):
        exact = rule in ("ACT_OPEN", "COL_CLOSED", "REF_OPEN", "ADDRESS", "tREFI") or (rule == "REF_SET" and always)
        for less in ((0,) if exact else (0, 1)):
            t0 += 2000
            words += [(t0, PREAB, (0, 0, 0), 0), (t0 + 500, REFAB, (0, 0, 0), 0)]
            # after a sequence that waits 9 x tREFI for one bank, all other banks are later still
            want += [set(), {"tREFI"} if waited else set()]
            waited = rule == "tREFI"
            t0 += 500 + T["tRFCab"] + 700
            for i, (t, op, bank, *arg) in enumerate(seq):
                end = i == len(seq) - 1
                words.append((t0 + t - (less if end else 0), op, bank, arg[0] if arg else 0))
                want.append(set() if not end else set(always) | (set([rule] if isinstance(rule, str) else rule) if less else set()))
            t0 += seq[-1][0]
    return words, want, t0


def random_part(rng, t, n):
    """Commands at random distances around the limits, few banks at a time so that they meet."""
    out, last = [], {True: -1, False: -1}
    banks = []
    for i in range(n):
        if i % 150 == 0:
            banks = [(rng.randrange(3), rng.randrange(2), rng.randrange(8)) for _ in range(rng.randrange(1, 9))]
            pace = rng.choice([(1, 3), (0, 12), (4, 60), (0, 160)])
            if rng.random() < 0.2:
                t += 1500
                out.append((t, PREAB, (0, 0, 0), 0))
                last[False] = t
                t += 100
        op = rng.choices([ACT, PRE, PREAB, REFPB, REFAB, RD, WR, RDA, WRA], [22, 14, 1, 5, 0.3, 24, 24, 5, 5])[0]
        x = rng.random()
        t += rng.randrange(*pace) if x < 0.95 else rng.randrange(100, 700) if x < 0.9995 else rng.randrange(3000, 90000)
        is_col = isinstance(op, str)
        if last[is_col] >= t:
            t = last[is_col] + 1
        last[is_col] = t
        out.append((t, op, rng.choice(banks), rng.randrange(32) if is_col else rng.randrange(12288) if op == ACT else 0))
    return out, t


def write(build, rate, preset, n_random=250000):
    T = hbm4_cfg.device(rate, preset)
    words, want, t = sequences(T)
    more, t = random_part(random.Random(rate + len(preset)), t + 5000, n_random)
    # row and column commands of one clock are handed over together, the column command is judged first
    lines = [word(t, op, *bank, arg) for t, op, bank, arg in words + more]
    with open(build / "list.hex", "w") as f:
        f.write("\n".join(f"{x:x}" for x in lines))
    (build / "want.json").write_text(json.dumps(dict(n=len(lines), t=t, want=[sorted(w) for w in want])))
