#!/usr/bin/env python3
"""What random single words of a 4 KiB block can cost at least, worked out from the timing values alone (no RTL).

  python tb/hbm/piece_limits.py [rate, default 9375] [preset, default slow]

Two ways that have to agree:
  formula  activates (tFAW, tRRD, refresh) against data time (tCCD), the larger one counts
  greedy   a small scheduler that puts every command on its device clock under all rules: the oldest request
           whose bank is free is opened, the oldest open one whose word fits next is read; one refresh of a bank per tREFI / 48.
           grid: activates only at the start of a controller cycle, as the PHY interface of hbm_ctrl wants it
A case names the words of a request; blocks are drawn at random. Beside other traffic: the time that is left, by formula.
"""
import math
import random
import sys

import hbm4_cfg

CASES = {"one word": lambda r: [r.randrange(16)],
         "two, same parity": lambda r: (lambda p: [2 * x + p for x in sorted(r.sample(range(8), 2))])(r.randrange(2)),
         "two, different parity": lambda r: sorted([2 * r.randrange(8), 2 * r.randrange(8) + 1]),
         "one pair": lambda r: (lambda c: [2 * c, 2 * c + 1])(r.randrange(8)),
         "entry of V4.1-Flash": lambda r: (lambda e: [e // 8, 2 + e])(r.randrange(14)),
         "entry, scales moved": lambda r: (lambda e: [e % 2, 2 + e])(r.randrange(14)),
         "all 16": lambda r: list(range(16))}


def greedy(words, rate, preset, n=6000, window=32, grid=True, refresh=True, seed=1):
    """ns per request of n random blocks. Two pseudo-channels share the pins: an activate takes 4 clocks for both, a column command 2."""
    t, r = hbm4_cfg.device(rate, preset), hbm4_cfg.ratio(rate)
    rng = random.Random(seed)
    nb = 16 * hbm4_cfg.S["stack_ids"]                               # banks: sid * 16 + bank group * 8 + bank
    free_at = [0] * nb                                              # next activate of a bank
    acts, last_act, last_ref = [-10 ** 6] * 4, [-10 ** 6] * 8, -10 ** 6
    last_rd = [-10 ** 6] * 8
    todo, done, now, asked = [], 0, 0, 0
    due, fresh, busy = 0.0, set(), {}
    start = None
    starts = lambda c: not grid or math.floor(math.ceil(c / r) * r) == c   # does a controller cycle start at this clock?
    while done < n:
        while len(todo) < window:                                   # request: words left per bank, bank -> [state, clock of the activate, words]
            pb = rng.randrange(nb // 2)
            sid, ba = pb // 8, pb % 8
            need = {}
            for w in words(rng):
                need.setdefault(sid * 16 + (w % 2) * 8 + ba, []).append(w)
            todo.append({b: [0, 0, ws] for b, ws in need.items()})
            asked += 1
        due += nb / t["tREFI"] if refresh else 0
        # ---- one row command
        if now - max(acts) >= 4 and starts(now) and now - acts[-4] >= t["tFAW"] and now - last_ref >= t["tRREFD"]:
            wanted = {b for q in todo for b in q}
            ok = lambda b: all(now - last_act[g] >= (t["tRRDL"] if g == b // 8 else t["tRRDS"]) for g in range(8))
            pick = None
            if due >= 1:                                            # a refresh takes the place of an activate; a bank that nobody wants, if there is one
                idle = [b for b in range(nb) if b not in fresh and free_at[b] <= now and b not in busy and ok(b)]
                idle = [b for b in idle if b not in wanted] or (idle if due > 24 else [])
                if idle:
                    b = idle[0]
                    fresh.add(b)
                    if len(fresh) == nb: fresh = set()
                    due -= 1
                    free_at[b] = now + t["tRFCpb"]
                    last_ref = now
                    pick = b
            if pick is None:
                for q in todo:
                    for b, s in q.items():
                        if s[0] == 0 and b not in busy and free_at[b] <= now and ok(b):
                            s[0], s[1] = 1, now
                            busy[b] = True
                            pick = b
                            break
                    if pick is not None: break
            if pick is not None:
                last_act[pick // 8] = now
                acts = acts[1:] + [now]
        # ---- one column command
        if now - max(last_rd) >= 2:
            for q in todo:
                hit = None
                for b, s in q.items():
                    if s[0] == 1 and now - s[1] - 1 >= t["tRCDRD"]:
                        g = b // 8
                        if all(now - last_rd[x] >= (t["tCCDL"] if x == g else t["tCCDS"] if x // 2 == g // 2 else t["tCCDR"]) for x in range(8)):
                            hit = (b, s, g)
                            break
                if hit:
                    b, s, g = hit
                    last_rd[g] = now
                    s[2].pop(0)
                    if not s[2]:
                        s[0] = 2
                        del busy[b]
                        free_at[b] = max(s[1] + t["tRC"], max(now + t["tRTP"], s[1] + 1 + t["tRAS"]) + t["tRP"])
                    if all(x[0] == 2 for x in q.values()):
                        todo.remove(q)
                        done += 1
                        if done == n // 5: start = (now, done)      # warm-up
                    break
        now += 1
    return (now - start[0]) / (done - start[1]) / float(r)


def formula(words, rate, preset, grid=True):
    """(activates, data) in ns per request. Data: every pair of words of one column and every lonely word takes the distance of two pairs, as in hbm_cols today;
    best: a lonely word takes 4 clocks (other stack ID or other bank group), a second one in the same bank tCCDL."""
    t, c, r = hbm4_cfg.device(rate, preset), hbm4_cfg.controller(rate, preset), float(hbm4_cfg.ratio(rate))
    rng = random.Random(1)
    n = 4000
    banks = slots = best = 0
    for _ in range(n):
        w = words(rng)
        banks += len({x % 2 for x in w})
        slots += len({x // 2 for x in w})
        best += max(sum(x % 2 == p for x in w) for p in (0, 1))
    faw = math.ceil(t["tFAW"] / hbm4_cfg.ratio(rate)) if grid else t["tFAW"] / r
    act = faw / 4
    refi = hbm4_cfg.P["timing"]["tREFI"]["ns"] / (16 * hbm4_cfg.S["stack_ids"])       # one refresh of a bank per so many ns
    hidden, today = 1 / (1 - act / refi), 1 / (1 - 2 * c["t_rref"] / c["t_refi"])     # a refresh takes the place of one activate; or stops the rows for 2 x t_rref per pair
    pair = c["g_rr"] / r
    return dict(act=banks / n * act, act_ref=banks / n * act * hidden, act_ref_today=banks / n * act * today, data_today=slots / n * pair, data_best=best / n * pair)


def beside(rate, preset):
    """Time that is left for port K, part of 1, beside the ring at 102.5 + 102.5 GB/s and beside writes of 192 GB/s."""
    t, c, r = hbm4_cfg.device(rate, preset), hbm4_cfg.controller(rate, preset), float(hbm4_cfg.ratio(rate))
    w_ck, r_ck = 4 if c["w_ilv"] else max(4, t["tCCDL"]), max(4, t["tCCDL"])
    turn = c["g_rw"] + c["g_wr"] - w_ck - r_ck
    left = lambda w, rd: 1 - (w / 512 * (w_ck + turn / c["w_len"]) + rd / 512 * r_ck) / r
    return dict(ring=left(102.5, 102.5), writes=left(192, 0), slot=c["g_rr"] / r)


def main():
    rate, preset = int(sys.argv[1]) if len(sys.argv) > 1 else 9375, sys.argv[2] if len(sys.argv) > 2 else "slow"
    t = hbm4_cfg.device(rate, preset)
    print(f"{rate} Mb/s, {preset}: " + ", ".join(f"{k} {t[k]}" for k in ("tFAW", "tRRDS", "tRRDL", "tCCDS", "tCCDL", "tCCDR", "tRC", "tRCDRD", "tRFCpb", "tRREFD", "tREFI")) + f" clocks of {1 / float(hbm4_cfg.ratio(rate)):.3f} ns")
    print(f"{'ns per request':24s}{'activate':>9s}{'+refresh':>9s}{'today':>7s}{'data':>7s}{'best':>7s}   greedy: {'clock':>6s}{'grid':>7s}{'grid 16':>8s}{'grid 8':>7s}")
    for name, words in CASES.items():
        f = formula(words, rate, preset)
        g = [greedy(words, rate, preset, 3000, w, grid) for w, grid in ((32, False), (32, True), (16, True), (8, True))]
        print(f"{name:24s}{f['act']:9.2f}{f['act_ref']:9.2f}{f['act_ref_today']:7.2f}{f['data_today']:7.2f}{f['data_best']:7.2f}   {'':8s}{g[0]:6.2f}{g[1]:7.2f}{g[2]:8.2f}{g[3]:7.2f}")
    b = beside(rate, preset)
    print(f"left of the data time beside the ring of 205 GB/s {b['ring']:.3f}, beside writes of 192 GB/s {b['writes']:.3f}; one place for a pair or a lonely word {b['slot']:.2f} ns:")
    for name, words in CASES.items():
        d = formula(words, rate, preset)["data_today"]
        print(f"   {name:24s} beside the ring {d / b['ring'] if b['ring'] > 0 else math.inf:7.1f} ns, beside the writes {d / b['writes'] if b['writes'] > 0 else math.inf:6.1f} ns per request")


if __name__ == "__main__":
    main()
