#!/usr/bin/env python3
"""Every order of events in a small expert engine whose channels wait for the last one (cfg_ahead, docs/design/late.md): does it always get to the end?

    python late_model.py            the sizes below, without the bound and with 1, 2 and 3 parts
    python late_model.py --faults   rules that are wrong: each has to lock up
    python late_model.py --check    the short way through the states (below) against all states, at the smallest sizes

The model has the rules of eng_maker, eng_lots and weight_stage_ctl and nothing of their timing: in every state each step that the rules allow may be the next one. A step only ever
adds something (a part passes, a lot moves on), so no run goes in circles. If every state but the last one has a step, every run ends with all parts passed and all lots served in
all channels. That is what is checked, for all states that can be reached. An assertion watches that no lot is served twice.

Short way: a step that stays possible until it is done, and that takes away no other step, may be done at once: every state without a step is still found (move the step to the
front of the run that leads there). Tile B, the end of a lot in a channel, the news, the tokens of parts that have passed, the background maker, a part that finds its tokens are
such steps. What is left to choose: the live maker takes an expert or leaves it behind; a part goes into the ring, or its tokens come first.

State: (layer, live maker, background maker, lots left per expert, lots in work, channels)
  lot      (expert, number, live, phase)       phase 0 copy the inputs, 1 gate+up in work, 2 the inputs of down are there, 3 down in work
  channel  (part at the head, its group, news of parts that have passed everywhere, layer of the last tokens, tokens on their way, marks, parts)
  tokens   (part, kind)                        kind 1: the last lot of the part, 0: more will follow, 2: nobody wants the part
  part     None before its first group or tokens, else (tokens there, kind, groups stored without tokens, groups fetched, groups in the ring, finished);
           GONE when it has left the channel, whatever way it took
  marks    parts whose present lot is through here, but not in all channels
"""
import argparse, sys, time


GONE = (1, 1, 0, 0, 0, 1)


def order(E):
    """parts of a layer in the order of the flash: (expert, 0 gate+up or 1 down)"""
    out = [(0, 0)]
    for e in range(1, E):
        out += [(e, 0), (e - 1, 1)]
    return out + [(E - 1, 1)]


class Engine:
    def __init__(s, NCH=2, lots=((1, 1), (1, 1)), G=1, R=2, NP=8, live=(1, 1), back=(1, 1), lead=1, ahead=1, fault=None, full=False):
        """lots: of every expert, layer by layer; G groups of a part; R groups in the ring; NP parts that a channel knows; live, back: spaces of the two makers (gate+up, down)"""
        s.NCH, s.lots, s.G, s.R, s.NP, s.live, s.back, s.lead, s.ahead, s.fault, s.full = NCH, lots, G, R, NP, live, back, lead, ahead, fault, full
        s.E, s.LA = len(lots[0]), len(lots)
        s.parts = [(la, e, d) for la in range(s.LA) for e, d in order(s.E)]
        s.no = {p: i for i, p in enumerate(s.parts)}
        s.N = len(s.parts)

    def start(s):
        return (0, (0, 0), 0, s.lots[0], (), ((0, 0, 0, -1, (), (), (None,) * s.N),) * s.NCH)

    def end(s, x):
        return x[0] == s.LA and all(c[0] == s.N and not c[4] and not c[5] and all(p[5] for p in c[6]) for c in x[5])

    def first(s, c):
        """the oldest part that has not left the channel"""
        i = 0
        while i < c[0] and c[6][i][5]:
            i += 1
        return i

    def tidy(s, c):
        f = s.first(c)
        return c[:6] + ((GONE,) * f + c[6][f:],) if f else c

    def used(s, c):
        """groups in the ring; of the oldest part those that were fetched for the last time are free"""
        f, n = s.first(c), 0
        for i in range(f, min(c[0] + 1, s.N)):
            p = c[6][i]
            if p:
                n += p[4] - (p[3] if i == f and p[0] and p[1] == 1 else 0)
        return n

    def steps(s, x):
        la, (e0, nz), e1, left, lots, chans = x
        once, pick, later = [], [], []                  # steps that may be done at once; real choices; steps that change nothing until their part is at the head
        passed = min(c[0] for c in chans)
        known = min(s.first(c) for c in chans) + s.NP

        def put(to, la=la, m0=(e0, nz), e1=e1, left=left, lots=lots, chans=chans):
            to.append((la, m0, e1, left, lots, tuple(sorted(map(s.tidy, chans), key=repr))))

        def send(p, kind):
            for c in chans:
                assert not (c[6][p] and c[6][p][0]) and all(t[0] != p for t in c[4]), "tokens for a part that still has some"
            return tuple(c[:4] + (tuple(sorted(c[4] + ((p, kind),))),) + c[5:] for c in chans)

        # ------------------------------------------------------------------ dispatcher
        if la < s.LA:
            n_live, n_back = sum(l[2] for l in lots), sum(not l[2] for l in lots)
            s_live, s_back = sum(l[2] and l[3] < 2 for l in lots), sum(not l[2] and l[3] < 2 for l in lots)
            free0, free1 = n_live < s.live[1] and s_live < s.live[0], n_back < s.back[1] and s_back < s.back[0]
            if s.fault == "one pool":                   # both makers may take every space
                free0 = free1 = n_live + n_back < s.live[1] + s.back[1] and s_live + s_back < s.live[0] + s.back[0]
            if e0 < s.E:
                gu, dn = s.no[la, e0, 0], s.no[la, e0, 1]
                if s.lots[la][e0] == 0:                 # nobody wants it: both parts are told so
                    p = dn if nz else gu
                    if p < known:
                        put(once, m0=(e0 + nz, 1 - nz), chans=send(p, 2))
                else:
                    if gu < passed + s.lead:            # too late to be live
                        put(pick, m0=(e0 + 1, 0))
                    if free0:
                        put(pick, m0=(e0 + 1, 0), left=left[:e0] + (s.lots[la][e0] - 1,) + left[e0 + 1:], lots=lots + ((e0, 0, 1, 0),))
            if e1 < s.E and (e1 < e0 or e0 == s.E):
                if left[e1] == 0:
                    put(once, e1=e1 + 1)
                elif free1:
                    put(pick if s.fault == "one pool" else once, left=left[:e1] + (left[e1] - 1,) + left[e1 + 1:], lots=lots + ((e1, s.lots[la][e1] - left[e1], 0, 0),))
            for i, (e, k, lv, ph) in enumerate(lots):
                if ph in (0, 2):
                    before = [l for l in lots if l[0] == e and l[1] == k - 1]
                    p = s.no[la, e, ph // 2]
                    if p < known and (not before or (ph == 0 and before[0][3] >= 2)):
                        put(once, lots=lots[:i] + ((e, k, lv, ph + 1),) + lots[i + 1:], chans=send(p, int(k == s.lots[la][e] - 1)))
            if e0 == s.E and e1 == s.E and not lots:
                put(once, la=la + 1, m0=(0, 0), e1=0, left=s.lots[la + 1] if la + 1 < s.LA else ())

        # ------------------------------------------------------------------ channels
        for i, (h, g, news, run, toks, marks, parts) in enumerate(chans):
            def me(to, h=h, g=g, news=news, run=run, toks=toks, marks=marks, parts=parts):
                put(to, chans=chans[:i] + ((h, g, news, run, toks, marks, parts),) + chans[i + 1:])

            def part(k, p):
                return parts[:k] + (p,) + parts[k + 1:]
            oldest = s.first(chans[i])
            for j, (k, kind) in enumerate(toks):        # tokens come
                if k >= oldest + s.NP:
                    continue
                p, lay = parts[k] or (0, 0, 0, 0, 0, 0), s.parts[k][0]
                to = pick if k == h or lay != run else once if k < h else later
                me(to, run=max(run, lay), toks=toks[:j] + toks[j + 1:], parts=part(k, (1, kind) + p[2:5] + (int(kind == 2 and k < h),)))
            if news < passed and not (s.fault == "lost news" and news == passed - 1 >= 1):
                me(once, news=news + 1)
            if h < s.N and h < oldest + s.NP:           # the stream: the next group of the part at the head
                tok, kind, st, rp, ring, _ = parts[h] or (0, 0, 0, 0, 0, 0)
                room, lay, go = s.used(chans[i]) < s.R, s.parts[h][0], None
                far = s.ahead and h - news + (s.fault == "last one too") >= s.ahead and lay == run
                if s.fault == "waits for its tokens":   # and not for the last channel
                    far = lay == run
                if tok and kind == 2:
                    go = (1, 2, st, rp, ring)           # dropped
                elif tok and (kind == 1 or room):
                    go = (1, kind, st, rp, ring + (kind == 0))      # into tile A, and into the ring, too, if more lots follow
                elif not tok and room and not far:
                    go = (0, 0, st + 1, rp, ring + 1)
                if go:
                    end = g + 1 == s.G
                    me(once if tok else pick, h=h + end, g=0 if end else g + 1, parts=part(h, go + (int(end and tok and kind == 2),)))
            for k in range(oldest, min(h + 1, s.N)):
                p = parts[k]
                if not p or not p[0] or p[1] == 2 or p[5]:
                    continue
                if p[3] < p[2]:                         # tile B takes a group from the ring
                    me(once, parts=part(k, p[:3] + (p[3] + 1,) + p[4:]))
                elif k < h:                             # this lot is through here
                    q = (1, 1, 0, 0, p[4], 1) if p[1] == 1 else (0, 0, s.G, 0, p[4], 0)
                    _, e, d = s.parts[k]
                    assert k not in marks, "a lot was served twice"
                    if all(k in c[5] for j, c in enumerate(chans) if j != i):       # in the last channel, too: the dispatcher moves the lot on
                        n = [j for j, l in enumerate(lots) if l[0] == e and l[3] == 1 + 2 * d]
                        assert len(n) == 1, "results of a lot that is not in work"
                        l = lots[n[0]]
                        new = tuple(c[:5] + (tuple(m for m in c[5] if m != k), part(k, q) if j == i else c[6]) for j, c in enumerate(chans))
                        put(once, lots=lots[:n[0]] + (() if d else (l[:3] + (2,),)) + lots[n[0] + 1:], chans=new)
                    else:
                        me(once, marks=tuple(sorted(marks + (k,))), parts=part(k, q))
        return once, pick, later

    def next(s, x):
        """-> the state after everything that may be done at once, and the states that a choice leads to"""
        while True:
            once, pick, later = s.steps(x)
            if s.full:
                return x, once + pick + later
            if not once:
                return x, pick or later
            x = once[0]

    def explore(s, most=3_000_000):
        """-> number of states (of the short way: those behind a choice), the first state without a step or None"""
        a = s.start()
        seen, todo, ends = {a}, [a], 0
        while todo:
            x, nx = s.next(todo.pop())
            if not nx:
                if not s.end(x):
                    return len(seen), x
                ends += 1
            for y in nx:
                if y not in seen:
                    seen.add(y)
                    todo.append(y)
            if len(seen) > most:
                return len(seen), "too many"
        assert ends, "no end"
        return len(seen), None


LOTS = [(2, ((1, 1),) * 3), (2, ((2, 1), (0, 1))), (2, ((1, 3), (1, 0))), (2, ((0, 0), (1, 1))), (2, ((1,),) * 6), (2, ((1, 2, 0), (1, 1, 1))), (2, ((1, 1, 1, 1),)),
        (3, ((1, 1), (1, 1))), (3, ((2, 1), (1, 0))), (3, ((1,),) * 6), (3, ((1, 2, 1),))]
SPACES = [((1, 1), (1, 1), 1), ((1, 3), (1, 1), 1), ((2, 3), (2, 2), 2)]        # as small as can be; M4 before this change; M4 with it
SIZES = [dict(NCH=c, lots=l, G=g, R=4 * g, NP=n, live=lv, back=bk, lead=ld) for c, l in LOTS for g, n in ((1, 8), (2, 5)) for lv, bk, ld in SPACES]     # a ring of two experts, as the engine wants it
WRONG = [("last one too", dict(R=3)), ("lost news", dict(R=3)), ("waits for its tokens", dict(lots=((1, 1, 1),), R=3)), ("one pool", dict(lots=((1, 1, 1, 1),), R=1, lead=0, ahead=0))]
TINY = [dict(NCH=1, lots=((1, 1),)), dict(NCH=2, lots=((1,),)), dict(NCH=2, lots=((1,),), R=1, NP=3), dict(NCH=2, lots=((2,),), R=1), dict(NCH=2, lots=((2,),), R=2), dict(NCH=1, lots=((1,), (1,)))]

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--faults", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    bad = 0
    if a.faults:
        for name, size in WRONG:
            n, x = Engine(fault=name, **size).explore()
            print(f"{name} {size}: {n} states, {'locks up: found' if x and x != 'too many' else 'NOT FOUND'}", flush=True)
            bad += not x or x == "too many"
    elif a.check:
        for size in TINY:
            for ahead in (0, 1):
                for fault in (None, "last one too"):
                    (n, x), (m, y) = (Engine(ahead=ahead, fault=fault, full=f, **size).explore() for f in (False, True))
                    print(f"ahead {ahead} {fault or 'right rules'} {size}: {n} of {m} states, {'locks up' if x else 'to the end'}, {'the same' if bool(x) == bool(y) else 'NOT THE SAME'}", flush=True)
                    bad += bool(x) != bool(y)
    else:
        total = 0
        for size in SIZES:
            t, ns = time.process_time(), []
            for ahead in (0, 1, 2, 3):
                n, x = Engine(ahead=ahead, **size).explore()
                ns.append(n)
                bad += x is not None
                if x is not None:
                    print(f"ahead {ahead} {size}: {n} states, NOT TO THE END: {x}", flush=True)
            total += sum(ns)
            print(f"{size}: {ns} states, {time.process_time() - t:.1f} s", flush=True)
        print(f"{len(SIZES)} sizes with 0, 1, 2, 3: {total} states, {bad} runs that do not get to the end", flush=True)
    sys.exit(bad > 0)
