#!/usr/bin/env python3
"""Second opinion on HBM4 timing: checks a dumped command trace against the rules.

  python tb/hbm/trace_check.py <trace file> <rate Mb/s> [preset]

Written from the rule list below, not from hbm4_pc.sv: the model keeps running state, this
looks up "the last command of kind X in group Y before command i" for all commands at once.

Rules, times in device clocks (hbm4_params.json). An activate (ACT) lasts two clock edges;
ACT+1 below means that the time counts from its second edge.
  ACT to ACT       same bank tRC; same bank group (and stack ID) tRRDL, otherwise tRRDS
  ACT+1 to RD/WR   same bank tRCDRD / tRCDWR          ACT+1 to PRE   same bank tRAS
  PRE to ACT/REF   same bank tRP; an auto-precharge starts at the later of ACT+1+tRAS and
                   RD+tRTP or WR+WL+2+tWR
  RD/WR to PRE     same bank tRTP / WL+2+tWR           PRE to PRE     tPPD
  RD to RD         same bank group tCCDL, same stack ID tCCDS, other stack ID tCCDR
  WR to WR         same bank group tCCDL, otherwise tCCDS
  RD to WR         tRTW                                WR to RD       WL+2+tWTRS, same bank group WL+2+tWTRL
  WR to RD with auto-precharge, same bank: WL + 2 + max(tWR - tRTP, tWTRL)
  REFpb            counts as an ACT for tRC, tRRD and tFAW; to another bank tRREFD, same bank tRFCpb;
                   every bank once per set of 16 (one stack ID), tRFCpb between two sets
  REFab            all banks closed for tRP, tRC after their ACT, tRFCpb after a REFpb; then tRFCab
  tFAW             at most 4 of ACT and REFpb within it
  tREFI            no bank waits longer than 9 x tREFI
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hbm4_cfg  # noqa: E402

RULES = ["ACT_OPEN", "COL_CLOSED", "REF_OPEN", "ADDRESS", "ROW_BUS", "tRC", "tRAS", "tRP", "tRCDRD", "tRCDWR", "tRRDS", "tRRDL", "tFAW",
         "tCCDS", "tCCDL", "tCCDR", "tRTW", "tWTRS", "tWTRL", "tRTP", "tWR", "tPPD", "tRFCab", "tRFCpb", "tRREFD", "REF_SET", "tREFI", "WR_DATA"]
ACT, PRE, PREAB, REFPB, REFAB, RD, WR, RDA, WRA = 0, 1, 2, 3, 4, 8, 9, 10, 11
NONE = -(10 ** 6)                       # time of an event that never happened


def load(path):
    """Returns the commands and the rules the model says they broke."""
    w = np.fromfile(path, dtype="<u8")
    note = (w >> np.uint64(63)).astype(bool)
    at = np.flatnonzero(~note)
    c = w[at]
    f = lambda sh, n: ((c >> np.uint64(sh)) & np.uint64((1 << n) - 1)).astype(np.int64)
    cmd = dict(t=f(24, 39), kind=f(20, 4), sid=f(18, 2), bg=f(17, 1), ba=f(14, 3), arg=f(0, 14))
    mask = np.zeros(len(c), np.int64)
    n = np.flatnonzero(note)
    mask[np.searchsorted(at, n) - 1] = (w[n] & np.uint64(0xFFFFFFF)).astype(np.int64)
    keep = cmd["kind"] != 15            # write data that came at the wrong time is not a command
    return {k: v[keep] for k, v in cmd.items()}, mask[keep]


class Last:
    """Finds the last event of a group before a given command."""

    def __init__(self, idx, group, time, n):
        order = np.lexsort((idx, group))
        self.n, self.key, self.idx, self.time = n + 1, group[order] * (n + 1) + idx[order], idx[order], time[order]

    def pos(self, i, group):
        """Position of the last event of the group with index below i, or -1."""
        p = np.searchsorted(self.key, group * self.n + i) - 1
        ok = p >= 0
        ok[ok] = self.key[p[ok]] // self.n == group[ok]
        return np.where(ok, p, -1)

    def before(self, i, group):
        p = self.pos(i, group)
        return np.where(p >= 0, self.time[p] if len(self.time) else NONE, NONE)

    def index(self, i, group):
        p = self.pos(i, group)
        return np.where(p >= 0, self.idx[p] if len(self.idx) else -1, -1)

    def first_after(self, i, group):
        """Position of the first event of the group with index above i, or -1."""
        p = np.searchsorted(self.key, group * self.n + i, side="right")
        ok = p < len(self.key)
        ok[ok] = self.key[p[ok]] // self.n == group[ok]
        return np.where(ok, p, -1)


def check(cmd, rate, preset="slow"):
    """Mask of broken rules per command."""
    T = hbm4_cfg.device(rate, preset)
    nsid, rows = hbm4_cfg.S["stack_ids"], hbm4_cfg.S["rows"]
    t, kind, sid, arg = cmd["t"], cmd["kind"], cmd["sid"], cmd["arg"]
    grp = sid * 2 + cmd["bg"]
    bank = grp * 8 + cmd["ba"]
    n = len(t)
    i_all = np.arange(n)
    out = np.zeros(n, np.int64)
    zero = np.zeros(n, np.int64)

    def flag(name, idx, broken):
        out[idx[broken]] |= 1 << RULES.index(name)

    sel = lambda *k: np.flatnonzero(np.isin(kind, k))
    last = lambda idx, g: Last(idx, g[idx], t[idx], n)
    act, rd, wr, refpb, refab = sel(ACT), sel(RD, RDA), sel(WR, WRA), sel(REFPB), sel(REFAB)
    col, row_c, pre = sel(RD, RDA, WR, WRA), np.flatnonzero(kind < 8), sel(PRE, PREAB)
    act_bank, act_grp, act_any = last(act, bank), last(act, grp), last(act, zero)
    rd_bank, wr_bank, rd_grp, wr_grp = last(rd, bank), last(wr, bank), last(rd, grp), last(wr, grp)
    refab_any, refpb_any, refpb_bank = last(refab, zero), last(refpb, zero), last(refpb, bank)

    # Events that close a bank; an all-bank precharge is one event for each of the 64 numbers.
    pab = sel(PREAB)
    one = sel(PRE, RDA, WRA)
    c_idx = np.concatenate([one, np.repeat(pab, 64)])
    c_bank = np.concatenate([bank[one], np.tile(np.arange(64), len(pab))])
    order = np.lexsort((c_bank, c_idx))
    c_idx, c_bank = c_idx[order], c_bank[order]
    close = Last(c_idx, c_bank, t[c_idx], n)

    def state(idx, b):
        """For commands idx and banks b: is the bank open, time of its last ACT, start of its last precharge."""
        a = act_bank.index(idx, b)
        ta = np.where(a >= 0, t[a], NONE)
        p = close.first_after(np.where(a >= 0, a, 0), b)                    # the first close after that ACT counts
        ci = np.where((p >= 0) & (a >= 0), close.idx[p] if len(close.idx) else 0, n)
        closed = ci < idx
        ci = np.where(closed, ci, 0)
        k, tc = kind[ci], t[ci]
        auto = np.maximum(tc + np.where(k == WRA, T["WL"] + T["BL"] + T["tWR"], T["tRTP"]), ta + 1 + T["tRAS"])
        start = np.where(closed, np.where(k >= 8, auto, tc), NONE)
        return (a >= 0) & ~closed, ta, start

    # addresses and the row command pins
    flag("ADDRESS", col, sid[col] >= nsid)
    named = sel(ACT, PRE, REFPB)
    flag("ADDRESS", named, (sid[named] >= nsid) | ((kind[named] == ACT) & (arg[named] >= rows)))
    flag("ROW_BUS", row_c, t[row_c] - act_any.before(row_c, zero[row_c]) < 2)
    flag("tRFCab", row_c, t[row_c] - refab_any.before(row_c, zero[row_c]) < T["tRFCab"])

    # activates and per-bank refreshes
    x = sel(ACT, REFPB)
    is_open, ta, start = state(x, bank[x])
    flag("ACT_OPEN", x, is_open & (kind[x] == ACT))
    flag("REF_OPEN", x, is_open & (kind[x] == REFPB))
    flag("tRC", x, t[x] - ta < T["tRC"])
    flag("tRP", x, ~is_open & (t[x] - start < T["tRP"]))
    for g in range(8):
        d = t[x] - act_grp.before(x, np.full(len(x), g))
        flag("tRRDL", x, (grp[x] == g) & (d < T["tRRDL"]))
        flag("tRRDS", x, (grp[x] != g) & (d < T["tRRDS"]))
    flag("tFAW", x[4:], t[x[4:]] - t[x[:-4]] < T["tFAW"])
    flag("tRFCpb", x, t[x] - refpb_bank.before(x, bank[x]) < T["tRFCpb"])
    p = refpb_any.pos(x, zero[x])
    for back in range(T["tRREFD"] + 1):                                      # every earlier refresh inside the window
        q = p - back
        hit = q >= 0
        if len(refpb):
            r = refpb_any.idx[np.maximum(q, 0)]
            hit &= t[x] - t[r] < T["tRREFD"]
            flag("tRREFD", x, hit & (bank[r] != bank[x]))
        if not hit.any():
            break

    # precharges
    flag("tPPD", pre, t[pre] - last(pre, zero).before(pre, zero[pre]) < T["tPPD"])
    for idx, banks in ((sel(PRE), None), (pab, range(64))):
        for b in (range(1) if banks is None else banks):
            bb = bank[idx] if banks is None else np.full(len(idx), b)
            is_open, ta, _ = state(idx, bb)
            since = lambda e: np.where(e.index(idx, bb) > act_bank.index(idx, bb), e.before(idx, bb), NONE)
            flag("tRAS", idx, is_open & (t[idx] - ta - 1 < T["tRAS"]))
            flag("tRTP", idx, is_open & (t[idx] - since(rd_bank) < T["tRTP"]))
            flag("tWR", idx, is_open & (t[idx] - since(wr_bank) < T["WL"] + T["BL"] + T["tWR"]))

    # columns
    is_open, ta, _ = state(col, bank[col])
    flag("COL_CLOSED", col, ~is_open)
    w = np.isin(kind[col], (WR, WRA))
    flag("tRCDRD", col, is_open & ~w & (t[col] - ta - 1 < T["tRCDRD"]))
    flag("tRCDWR", col, is_open & w & (t[col] - ta - 1 < T["tRCDWR"]))
    for g in range(8):
        gg = np.full(len(col), g)
        d_rd, d_wr = t[col] - rd_grp.before(col, gg), t[col] - wr_grp.before(col, gg)
        same, same_sid = grp[col] == g, sid[col] == g // 2
        flag("tCCDL", col, same & np.where(w, d_wr, d_rd) .__lt__(T["tCCDL"]))
        flag("tCCDS", col, ~same & np.where(w, d_wr < T["tCCDS"], same_sid & (d_rd < T["tCCDS"])))
        flag("tCCDR", col, ~w & ~same_sid & (d_rd < T["tCCDR"]))
        flag("tRTW", col, w & (d_rd < T["tRTW"]))
        flag("tWTRS", col, ~w & (d_wr < T["WL"] + T["BL"] + T["tWTRS"]))
        flag("tWTRL", col, ~w & same & (d_wr < T["WL"] + T["BL"] + T["tWTRL"]))
    ra = sel(RDA)
    since = np.where(wr_bank.index(ra, bank[ra]) > act_bank.index(ra, bank[ra]), wr_bank.before(ra, bank[ra]), NONE)
    flag("tWR", ra, t[ra] - since < T["WL"] + T["BL"] + max(T["tWR"] - T["tRTP"], T["tWTRL"]))

    # all-bank refresh
    for b in range(64 if len(refab) else 0):
        bb = np.full(len(refab), b)
        is_open, ta, start = state(refab, bb)
        flag("REF_OPEN", refab, is_open)
        flag("tRC", refab, t[refab] - ta < T["tRC"])
        flag("tRP", refab, ~is_open & (t[refab] - start < T["tRP"]))
        flag("tRFCpb", refab, t[refab] - refpb_bank.before(refab, bb) < T["tRFCpb"])

    # order and interval of refreshes: few commands, walk through them
    limit = (T["refresh_postpone"] + 1) * T["tREFI"]
    done, full, fresh = [set() for _ in range(4)], [NONE] * 4, [0] * 64
    for i in np.sort(np.concatenate([refpb, refab])):
        if kind[i] == REFAB:
            if any(t[i] - fresh[b] > limit for b in range(16 * nsid)):
                out[i] |= 1 << RULES.index("tREFI")
            done, full, fresh = [set() for _ in range(4)], [NONE] * 4, [t[i]] * 64
            continue
        s, b = sid[i], bank[i]
        if b in done[s] or t[i] - full[s] < T["tRFCpb"]:
            out[i] |= 1 << RULES.index("REF_SET")
        if t[i] - fresh[b] > limit:
            out[i] |= 1 << RULES.index("tREFI")
        done[s].add(b)
        fresh[b] = t[i]
        if len(done[s]) == T["refpb_set"]:
            done[s], full[s] = set(), t[i]
    return out


def names(mask):
    return [r for i, r in enumerate(RULES) if mask >> i & 1]


def refresh_average(cmd, rate, end=None):
    """Fewest refreshes of any bank against the number due; both may differ by the postponed ones."""
    T = hbm4_cfg.device(rate)
    end = int(end if end is not None else cmd["t"][-1]) if len(cmd["t"]) else 0
    bank = cmd["sid"] * 16 + cmd["bg"] * 8 + cmd["ba"]
    n = np.bincount(bank[cmd["kind"] == REFPB], minlength=64)[:16 * hbm4_cfg.S["stack_ids"]] + (cmd["kind"] == REFAB).sum()
    return int(n.min()), end / T["tREFI"]


if __name__ == "__main__":
    cmds, said = load(sys.argv[1])
    found = check(cmds, int(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "slow")
    bad = np.flatnonzero(found)
    print(f"{len(found)} commands, {len(bad)} break a rule; the model reported {np.count_nonzero(said)}; {'same' if (said == found).all() else 'DIFFERENT'} verdicts")
    for i in bad[:10]:
        print({k: int(v[i]) for k, v in cmds.items()}, names(int(found[i])))
    sys.exit(bool(len(bad)) or not (said == found).all())
