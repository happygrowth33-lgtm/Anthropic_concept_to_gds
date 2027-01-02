#!/usr/bin/env python3
"""Plays a step table without data and refuses everything that soc.md section 14 names.

  python tools/soc/check_table.py demo_a [--waves 2] [--layers 1] [--reuse]        prints what is wrong, the number of records and the time of the controller
  check(table) -> list of texts, empty = accepted

How it works. (1) Every record is looked at alone: fields, masks, shapes that the circuits can do. (2) The table is sent and played with the queues of the
nodes; that gives one possible order of the ends, or shows that all stand still. (3) Counters:
a wait must name the sum of whole records, and everybody who adds later must himself wait for all who added before; then the wait says for certain who is done.
From this follows for every record the set of records that are surely done when it starts.
From the same sets it follows when nothing reads the flash (QUIET, LEAD and WINDOW in the head), and whether pages go into a block in order and to its end.
(4) In this order every read and write is entered into a map of the memory with one place per 64 bytes: who wrote it, who has read it since. A read needs a
writer that is surely done and that belongs to the same region of the plan (activations: to the same layer),
else old content of another region would do as well; a write needs that all readers of the old content are surely done."""
import argparse
import bisect
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rules as U                                                       # noqa: E402
from rules import BLOCK, ceil                                           # noqa: E402

RECORD_NS = 300                                                         # the controller sends an entry in at most 150 cycles of 2 ns (soc.md section 13)
ids = lambda b: [i for i in range(b.bit_length()) if b >> i & 1]


class Access:
    """a set of runs of units: half m, first units a, the token line v of each run (None: no token), n units each, who (number of the node)"""
    def __init__(s, what, m, a, n, v=None, who=None, fmt=None, write=False, names=None, layer=False, whole=False, gap=()):
        # gap: units of a run that hold nothing, nobody need read them
        s.what, s.n, s.fmt, s.write, s.names, s.layer, s.whole, s.gap = what, int(n), fmt, write, names, layer, whole, gap
        s.a = np.atleast_1d(np.asarray(a, np.int64))
        s.m, s.v, s.who = (None if x is None else np.broadcast_to(np.asarray(x, np.int64), s.a.shape).ravel() for x in (m, v, who))
        s.a = s.a.ravel()

    def units(s):
        """(half, unit, line, node), one value per unit"""
        k = np.arange(s.n)
        w = lambda x: None if x is None else np.repeat(x, s.n)
        return w(s.m), (s.a[:, None] + k).ravel(), w(s.v), w(s.who)


class Map:
    """who has written every place, who has read it since"""
    def __init__(s, halves, n, H=0):
        s.w, s.r = np.full((halves, n), -1, np.int32), np.zeros((halves, n), np.int32)
        s.sets, s.no = [frozenset()], {frozenset(): 0}
        s.last = np.zeros((halves, n), np.int32)                        # to find places that a record writes twice
        # two dies, H halves each: a record can only write a line whole on both dies, so of two copies one may stay unread. 0: one die
        s.H = H

    def id(s, x):
        if x not in s.no: s.no[x] = len(s.sets); s.sets.append(x)
        return s.no[x]


class Check:
    big = False                                                         # a table at product size, see check_chip.py
    WINDOW = 1 << 15                                                    # a counter may be less than this far from a value that somebody waits for

    def __init__(s, t):
        s.t, s.z, s.out, s.n = t, t.die, [], len(t.entries)
        s.f = [{**dict.fromkeys(U.REC[e["kind"]], 0), **e["f"]} for e in t.entries]
        s.kind = [e["kind"] for e in t.entries]
        # values have 16 bits, sums of a long step may have more: every value is the next one of its kind after the last value for the same counter
        last = {}
        for k, f in zip(s.kind, s.f):
            for a, b in (("wait_cnt", "wait_val"), ("wait2_cnt", "wait2_val")):
                c = U.CLASS[k], f.get(a, 0)
                if c[1]: last[c] = f[b] = last.get(c, 0) + (f[b] - last.get(c, 0) + (1 << 15) & 0xFFFF) - (1 << 15)
        s.nodes = [(x, y, k) for k in ("tile", "vec", "eng", "ctl", "port") for x in range(10) if s.z.mask(k)[0] >> x & 1 for y in range(17)
                if s.z.mask(k)[1] >> y & 1]
        s.index = {(x, y): i for i, (x, y, k) in enumerate(s.nodes)}
        s.memo = {}
        s.live = len(t.reqs) * t.q                                      # slots from here on belong to no request

    def lives(s, v): return s.z.slot(v) < s.live                        # line v belongs to a request

    def mine(s, i, v):
        """line v belongs to the wave of record i. With own = 1 tiles work on pairs of sets: with an odd number of sets per wave they also compute lines of the
        next wave, from whatever stands in the places of this one; nobody reads the results"""
        w = s.t.entries[i]["wave"]
        if w is None or w < 0: return np.ones(len(v), bool)
        (a, b), at = s.t.waves[w], v // s.z.line_set
        return (a <= at) & (at <= b)

    def bad(s, no, text):
        e = s.t.entries[no] if no is not None else None
        s.out.append(text if e is None else f"record {no} ({e['kind']}, layer {e.get('layer')}, wave {e.get('wave')}): {text}")

    def reach(s, xm, ym):
        """nodes of a mask as bits; how many pairs of it are no node"""
        if (xm, ym) not in s.memo:
            b = none = 0
            for x in ids(xm):
                for y in ids(ym):
                    if (x, y) in s.index: b |= 1 << s.index[x, y]
                    else: none += 1
            s.memo[xm, ym] = b, none
        return s.memo[xm, ym]

    def of(s, cls): return s.reach(*s.z.mask(cls))[0]

    # ------------------------------------------------------------------------------------------------------- (1) every record alone
    def forms(s):
        z, t = s.z, s.t
        tag = {}
        # Tiles that read a block of weights together find each other by the last two bits of the tag. This needs three things: every record goes to all tiles,
        # also to idle ones; tags count up by one (both below);
        # a tile gives a record back when it has ended, so that it has at most as many open as there are numbers. Then all tiles count the same, and the slowest
        # one is never more than three records behind.
        if sum(z.queues["tile"]) > 4: s.bad(None, "tiles hold more records than group reads can be told apart by two bits of the tag")
        for i, e in enumerate(t.entries):
            f, k, cls = s.f[i], e["kind"], U.CLASS[e["kind"]]
            try: U.pack_entry(e)
            except (AssertionError, KeyError) as x: s.bad(i, f"does not fit into an entry: {x}"); continue
            to, none = s.reach(e["xm"], e["ym"])
            if none or to & ~s.of(cls): s.bad(i, "its mask names places without a node of its kind")
            if to != s.of(cls): s.bad(i, "its mask does not reach all nodes of its kind: every one of them has to add")
            if f.get("op") != U.OP[k]: s.bad(i, "op does not fit the kind")
            if e["queue"] != (0 if cls != "eng" else {"eng_layer": 0, "eng_copy": 1, "eng_const": 2}[k]): s.bad(i,
                    f"queue {e['queue']} is not the one of this kind")
            if bool(e.get("last")) != (i == s.n - 1): s.bad(i, "`last` stands at another record than the last one")
            if f.get("tag", 0) != tag.get(cls, 0) & 255: s.bad(i,
                    "tags of a kind of node must count up by one, group reads of records side by side are told apart by them")
            tag[cls] = tag.get(cls, 0) + 1
            to, none = s.reach(f.get("add_xm", 0), f.get("add_ym", 0))
            if none: s.bad(i, "its ADD names places without a node")
            if not f.get("add_val"): s.bad(i, "adds nothing: nobody can know when it is done")
            if f.get("add_cnt", 0) == 0: s.bad(i, "adds to counter 0, which always is 0")
            if f.get("add_far", 0) > 2 or f.get("add_far", 0) and z.D == 1: s.bad(i, "add_far names a die that is not there")
            if f.get("wait_cnt", 0) == 0 and f.get("wait_val", 0) or f.get("wait2_cnt", 0) == 0 and f.get("wait2_val", 0): s.bad(i,
                    "waits for a value of counter 0")
            if cls == "tile": s.tile_form(i, f, k)
            elif k == "vec_run":
                if f["unit"] >= z.clusters: s.bad(i, f"cluster {f['unit']} is not there")
                if f["prog"] not in U.PROG_AT: s.bad(i, f"no program begins at {f['prog']:x}")
            elif k == "vec_norm":
                if f["unit"] >= z.clusters: s.bad(i, f"cluster {f['unit']} is not there")
                if f["fset"] > 1: s.bad(i, f"set {f['fset']} of the frequencies: a vector tile has two, 0 and 1")
            elif k == "eng_layer":
                if f["set"]: s.bad(i, "the second set of constants is not loaded")
        s.copies()
        return not s.out

    def copies(s):
        """rule KEEP of the base die: a block that is written again keeps its old pages until the last new one stands. A rewrite goes from page 0 to the last
        page of the block, else the old block is held for ever, and with four of them a plane has no spare block left"""
        next_, last = {}, {}                                            # (engines, channel, block) -> next page of every plane
        for i, f in enumerate(s.f):
            if s.kind[i] != "eng_copy" or not f["write"] or f["list"]: continue
            block, page, plane = U.flash_page(f["page"], f["lane"])
            at = np.arange(page * U.PLANES + plane, page * U.PLANES + plane + f["count"]) + block * s.z.block_pages * U.PLANES
            for b in np.unique(at // (s.z.block_pages * U.PLANES)).tolist():
                key = s.t.entries[i]["xm"], s.t.entries[i]["ym"], f["channel"], b
                n, a = next_.setdefault(key, np.zeros(U.PLANES, int)), at[at // (s.z.block_pages * U.PLANES) == b] % (s.z.block_pages * U.PLANES)
                last[key] = i
                for r in np.unique(a // U.PLANES).tolist():
                    p = a[a // U.PLANES == r] % U.PLANES
                    if (n[p] != r).any(): s.bad(i,
                            f"writes page {r} of block {b}, plane {p[n[p] != r][0]} expects page {n[p][n[p] != r][0]}: pages of a block are written in their order"); break
                    n[p] = r + 1
        for key, n in next_.items():
            open_ = np.flatnonzero((n > 0) & (n < s.z.block_pages))
            if len(open_): s.bad(last[key],
                    f"the rewrite of block {key[3]} in channel {key[2]} stops at page {n[open_[0]]} of {s.z.block_pages} in {len(open_)} planes: the old block is held for ever (rule KEEP). Go on to the last page or release it")

    def tile_form(s, i, f, k):
        z = s.z
        if 1 << f["gx"] > z.cols or 1 << f["gy"] > z.rows_y: return s.bad(i, "its rectangle is larger than a half")
        n1 = f.get("outs", 0) * (1 if f["e4"] else 2)
        if f["beats1"] + 1 > 128: s.bad(i, "more than 128 beats")
        if k == "tile_mat":
            if f["beats1"] > 1 and (f["xbase"] | f["xstep"] | f["xshare"]) % 4: s.bad(i, "its operands do not begin at a word of 256 bytes")
            if n1 not in (64, 128) and n1 % 256 or not n1: s.bad(i, f"{f['outs']} outputs per share do not fill whole words")
            if f["base"] % BLOCK: s.bad(i, "weights do not begin at a block")
            if f["outs"] * (f["beats1"] + 1) > f["bstep"] * BLOCK and f["gx"] + f["gy"]: s.bad(i, "shares of the weights overlap (bstep)")
            if f["wconv"]: s.bad(i, "weights in FP4 are not there yet")
            if f["slast"] >= z.sets: s.bad(i, "more sets than the die has")
            if n1 >= 256 and (f["dest"] % 4 or f["tstep"] % 4 or f["lstep"] % 4): s.bad(i, "a result does not begin at a word of 256 bytes")
        elif k == "tile_att":
            q, hg = f["q1"] + 1, f["hg1"] + 1
            if f["chosen"] and f["chains"] == 0 and hg > z.rows: s.bad(i, "more heads than rows")
            Tc = 1 if f["chosen"] else z.rows // (1 << f["chains"]) // hg
            if not Tc: return s.bad(i, "more heads than rows")
            Tg = f["tg1"] + 1
            if Tg * Tc < q: s.bad(i, "tokens of a request without a chain")
            if ceil(q, Tc) < Tg: s.bad(i, "more chains per list than its tokens need")
            if (1 << f["gx"] + f["gy"] + f["chains"]) // Tg == 0: s.bad(i, "a rectangle has no room for one list")
            today = {} if s.big else dict(chains=0, srca=1, chosen=1, srcb=0, causal=1, sink=0, bias=0, shared=0, chunk=0, pool=0, glg=0, p1=0, kevery=0,
                    kconv=0, beats1=3, kesize=4, voff=1, outs=192, unit=4)
            for n, v in today.items():
                if f[n] != v if n in f else v: s.bad(i, f"{n} = {f.get(n)}: the attention tile can do {v} only until step 14")
            if not f["chosen"] and Tc > 1: s.bad(i, "a chain serves several tokens")
            if f["top"] * 8 > f["listep"] * 64: s.bad(i, "the list is longer than its line")
            if f["srca"] and not f["top"]: s.bad(i, "an empty list")
        elif not s.big: s.bad(i, "this kind of record is not there yet")

    # ------------------------------------------------------------------------------------------------------- (2) send and play
    def play(s):
        """one possible order: s.order = records in the order of their ends. The machine only ever gets more possible (counters rise), so if one order comes to
        the end, all do."""
        z, e = s.z, s.t.entries
        masks = {s.reach(r["xm"], r["ym"])[0] for r in e} | {s.reach(r["f"].get("add_xm", 0), r["f"].get("add_ym", 0))[0] for r in e} | {s.of(k)
                for k in ("tile", "vec", "eng", "ctl", "port")}
        parts = [(1 << len(s.nodes)) - 1]                               # nodes that no mask tells apart behave alike
        for m in masks: parts = [p for a in parts for p in (a & m, a & ~m) if p]
        s.parts, count = parts, [bin(p).count("1") for p in parts]
        s.cls = [s.nodes[ids(p)[0]][2] for p in parts]
        to = {m: [i for i, p in enumerate(parts) if p & m] for m in masks}
        s.to = [to[s.reach(r["xm"], r["ym"])[0]] for r in e]
        s.adds = []                                                     # per record: [(part, amount)]
        for r, mine in zip(e, s.to):
            f = {**dict.fromkeys(("add_val", "add_far", "add_xm", "add_ym"), 0), **r["f"]}
            amount = sum(count[p] for p in mine) * f["add_val"] * (z.D if f.get("add_far") == 2 else 1)
            s.adds.append([(p, amount) for p in to[s.reach(f["add_xm"], f["add_ym"])[0]]])
        cnt = np.zeros((len(parts), 64), np.int64)
        queue, wire, left = {(p, q): [] for p in range(len(parts)) for q in range(3)}, 0, [len(m) for m in s.to]
        s.order, s.sums = [], {}                                        # sums[(part, counter)] = [(record, sum with it)]
        marks, waiting, s.feeds, got = 0, 0, {}, []
        need = {i: s.f[i]["lasts"] for i in range(s.n) if s.kind[i] == "eng_layer"}
        choose = {i: s.choices(i) for i in range(s.n) if s.kind[i] == "vec_run" and U.PROG_AT[s.f[i]["prog"]] in ("choose", "route")}
        s.choose = choose
        done_at = [set() for _ in e]
        while len(s.order) < s.n:
            moved = False
            while wire < s.n and all(len(queue[p, e[wire]["queue"]]) < z.queues[s.cls[p]][e[wire]["queue"]] for p in s.to[wire]):
                for p in s.to[wire]: queue[p, e[wire]["queue"]].append(wire)
                wire += 1; moved = True
            for (p, q), waits in queue.items():
                while waits:
                    i = waits[0]
                    f = s.f[i]
                    if any(cnt[p, f.get(a, 0)] < f.get(b, 0) for a, b in (("wait_cnt", "wait_val"), ("wait2_cnt", "wait2_val"))): break
                    # all choices of the layer must be there; they come in the order in which the vector tiles end
                    if i in need:
                        have = sum(m for _, m in got)
                        if have < need[i]: break
                        took, mine = 0, []
                        while took < need[i]: k, m = got.pop(0); mine.append(k); took += m
                        if took > need[i]: s.bad(i, f"waits for {need[i]} senders of choices, but {took} belong together")
                        s.feeds[i] = mine
                        waiting = 0
                    if i in choose:                                     # more packets than places: somebody has to take them
                        head = next((queue[a, 0][0] for a in range(len(parts)) if s.cls[a] == "eng" and queue[a, 0]), None)
                        if waiting + choose[i][1] > z.cho_places and head is None: break
                    waits.pop(0)
                    left[i] -= 1; moved = True
                    if left[i] == 0:
                        s.order.append(i)
                        if i in choose: got.append((i, choose[i][2])); waiting += choose[i][1]
                        for g, amount in s.adds[i]:
                            c = f["add_cnt"]
                            cnt[g, c] += amount
                            s.sums.setdefault((g, c), []).append((i, int(cnt[g, c])))
            if not moved: break
        if len(s.order) < s.n:
            first = [w[0] for w in queue.values() if w]
            s.bad(None, f"the step stands still after {len(s.order)} of {s.n} records; {s.n - wire} are not sent yet, first ones waiting: "
                    + ", ".join(f"{i} ({s.kind[i]}: counter {s.f[i].get('wait_cnt', 0)} for {s.f[i].get('wait_val', 0)}, {s.f[i].get('wait2_cnt', 0)} for {s.f[i].get('wait2_val', 0)})" for i in sorted(set(first))))
            return False
        if got: s.bad(None, f"choices of the records {[k for k, _ in got]} belong to no eng_layer")
        return True

    def par(s, i):
        prog, tok, flags, par, at = U.unpack_args(s.f[i])
        if par not in s.t.par: raise ValueError(f"no parameter block at {par}")
        return prog, tok, flags, U.unpack_par(prog, s.t.par[par]), at

    def par_at(s, i): return U.unpack_args(s.f[i])[3]

    def choices(s, i):
        """of a record `choose`: [tokens], most packets that one vector tile sends, marks that reach an engine"""
        prog, tok, _, par, _ = U.unpack_args(s.f[i])
        z, k = s.z, U.unpack_streams(s.t.par[par])["cho"] if prog == "route" else s.par(i)[3]["k"]
        per = [sum(1 << z.low for _ in U.groups_of(z, tok, 0, v)) for v in range(z.vecs)]
        return None, max(1, ceil(max(per), U.tokens_per_packet(k))), z.vecs * z.D

    # ------------------------------------------------------------------------------------------------------- (3) counters
    def counters(s):
        """before[i]: bits of all records that are surely done when i starts (eng_layer: when it begins to work)"""
        t, n = s.t, s.n
        deps, waited = [set() for _ in range(n)], {}
        for i in range(n):
            f = s.f[i]
            for a, b in (("wait_cnt", "wait_val"), ("wait2_cnt", "wait2_val")):
                c, v = f.get(a, 0), f.get(b, 0)
                if not c: continue
                for p in s.to[i]:
                    line = s.sums.get((p, c), [])
                    k = next((k for k, (_, x) in enumerate(line) if x >= v), None)
                    if v == 0: s.bad(i, f"waits for counter {c} to be 0: that is no wait"); continue
                    if k is None: s.bad(i, f"waits for {v} at counter {c}, it only gets {line[-1][1] if line else 0}"); continue
                    if line[k][1] != v: s.bad(i,
                            f"waits for {v} at counter {c}; that lies inside the sum of record {line[k][0]} ({line[k - 1][1] if k else 0} to {line[k][1]})")
                    deps[i] |= {r for r, _ in line[:k + 1]}
                    waited.setdefault((p, c), {}).setdefault(k + 1, i)
                    grow = line[-1][1] & 0xFFFF
                    have = sum(m for w, m in t.entries[i]["patches"] if w == b) & 0xFFFF
                    if grow != have: s.bad(i, f"{b} grows by {have} per step, counter {c} by {grow}")
        s.before, s.read = [0] * n, [0] * n                             # read[i]: these have at least read all they need
        place = {r: k for k, r in enumerate(s.order)}
        for i in s.order:
            b = c = 0
            for d in deps[i]:
                if place[d] >= place[i]: s.bad(i, f"needs record {d}, which ends later")
                b |= s.before[d] | 1 << d
                c |= s.read[d]
            # choices that have arrived say that their record has read its logits, not that it is done: it also writes to memory
            for d in s.feeds.get(i, ()): b |= s.before[d]; c |= s.read[d] | 1 << d
            s.before[i], s.read[i] = b, b | c
        for (p, c), ks in waited.items():
            line = s.sums[p, c]
            for k, i in ks.items():
                need = sum(1 << r for r, _ in line[:k])
                for r, _ in line[k:]:
                    if need & ~s.before[r]:
                        s.bad(i, f"counter {c} is shared against the rule: record {r} may add to it before record {ids(need & ~s.before[r])[0]} has; then the sum {line[k - 1][1]} says nothing")
                        break
        s.window(waited)
        groups = [(i, s.feeds[i]) for i in s.order if i in s.feeds]
        # choices carry no layer: those of the next one may come only when all of this one are there
        for (i, a), (j, b) in zip(groups, groups[1:]):
            for r in b:
                if any(not s.before[r] >> q & 1 for q in a): s.bad(r,
                        f"its choices may reach the engine before those of record {a[0]}, which belong to an earlier eng_layer"); break
        # the end of the step
        end = [p for p in range(len(s.parts)) if s.cls[p] == "ctl"][0]
        c, v = t.end
        line = s.sums.get((end, c), [])
        if not line or line[-1][1] != v: s.bad(None, f"the head waits for {v} at counter {c} of the controller, it gets {line[-1][1] if line else 0}")
        done = 0
        for r, _ in line: done |= s.before[r] | 1 << r
        if done != (1 << n) - 1: s.bad(ids((1 << n) - 1 & ~done)[0], f"the step may end before it is done ({n - bin(done).count('1')} records of this kind)")
        s.care(end)
        for i, e in enumerate(t.entries):                               # patches that are no waits
            rest = [(w, m) for w, m in e["patches"] if w not in ("wait_val", "wait2_val")]
            want = [("step", 1)] if s.kind[i] == "eng_layer" else [((7 + U.PROG["sample"].index("step"), 0),
                    1)] if s.kind[i] == "vec_run" and U.PROG_AT[s.f[i]["prog"]] == "sample" else []
            if rest != want: s.bad(i, f"patches {rest}, it needs {want}")
            first = 0 if not want else s.f[i]["step"] if s.kind[i] == "eng_layer" else U.unpack_args(s.f[i])[4]["step"]
            if first: s.bad(i, f"names step {first} in the first step, the controller counts from 0")

    # cycles from the begin of the step before which record i cannot start; tables of the small die know no times
    def soonest(s, i): return 0

    def care(s, ctl):
        """the time in which nothing reads the flash, and what the head promises for the care of worn blocks (sw/ctl/care.c, play.c). A page 0 needs an erase
        and a program in one piece, and the program only starts a page that ends inside the window"""
        t, z, page0 = s.t, s.z, 64 * (s.z.erase + s.z.prog)
        quiet, window, lead, word, pause, may_wait = (int(s.words[k]) for k in (3, 4, 5, 11, 20, 21))
        if not (quiet or window or lead or word or pause or may_wait): return
        ms = lambda n: f"{n / 1e6:.3f} ms"
        read = [i for i in range(s.n) if s.kind[i] == "eng_layer" or s.kind[i] == "eng_copy" and not s.f[i]["write"]]
        if not quiet or not window or not word: s.bad(None, "the care of the flash needs QUIET, WINDOW and buffers"); return
        if t.care is None: s.bad(None, "the head speaks of a window, the maker has named no time after the last read (Table.care)"); return
        c, v = quiet & 63, quiet >> 16
        line = s.sums.get((ctl, c), [])
        if not line or line[-1][1] != v: s.bad(None,
                f"the head opens the window after {v} at counter {c} of the controller, a step brings {line[-1][1] if line else 0}")
        done = 0
        for r, _ in line: done |= s.before[r] | 1 << r
        for i in read:
            if not done >> i & 1: s.bad(i, "may still read the flash when its window opens"); break
        for first in {s.t.entries[i]["queue"]: i for i in reversed(read)}.values():      # the others stand behind it in the queue of the engine
            if s.soonest(first) < lead: s.bad(first,
                    f"may read the flash {ms(s.soonest(first))} after the begin of a step, the head promises LEAD = {ms(lead)}")
        if pause and pause <= lead: s.bad(None, f"a pause of {ms(pause)} does nothing, LEAD is {ms(lead)}")
        if window < page0: s.bad(None, f"WINDOW = {ms(window)}: page 0 of a block needs an erase and a program, {ms(page0)}, so no block is ever written again")
        if window != t.care["tail"] + (pause or lead): s.bad(None,
                f"WINDOW = {ms(window)} is not the time from the last read to the end of the step, {ms(t.care['tail'])}, and then the {'pause' if pause else 'lead'}, {ms(pause or lead)}")
        if lead < page0 and (pause <= lead or may_wait): s.bad(None,
                f"LEAD = {ms(lead)} is shorter than an erase and a program, {ms(page0)}: a page that is under way when a step begins ends after its first read, and its plane answers late. Then no step may begin before the window is over: PAUSE above LEAD, and no block that may wait")

    def window(s, waited):
        """counters and values have 16 bits, a node looks at the sign of the difference: while a record waits, its counter may be less than 32,768 steps behind
        or ahead"""
        late, s.far = {}, 0
        for (p, c), ks in waited.items():
            line = s.sums[p, c]
            if line[-1][1] < s.WINDOW: continue                         # not even a whole step can do harm
            amount = {}
            for (r, x), y in zip(line, [0] + [x for _, x in line]): amount[r] = x - y
            for i, f in enumerate(s.f):
                if p not in s.to[i]: continue
                for a, b in (("wait_cnt", "wait_val"), ("wait2_cnt", "wait2_val")):
                    if f.get(a, 0) != c or not c: continue
                    if (p, i) not in late:                              # the record before in the same queue: when it has started, this one is looked at
                        same = [k for k in range(max(0, i - 200), i) if p in s.to[k] and s.t.entries[k]["queue"] == s.t.entries[i]["queue"]]
                        late[p, i] = s.before[same[-1]] if same else 0
                    low = sum(n for r, n in amount.items() if late[p, i] >> r & 1)
                    high = sum(n for r, n in amount.items() if not s.before[r] >> i & 1)
                    s.far = max(s.far, f[b] - low, high - f[b])
                    if f[b] - low >= s.WINDOW or high - f[b] >= s.WINDOW: s.bad(i,
                            f"counter {c} may stand at {low} to {high} while this record waits for {f[b]}: 16 bits cannot tell the difference")

    # ------------------------------------------------------------------------------------------------------- (4) reads and writes of a record
    def halves(s): return [(d, h) for d in range(s.z.D) for h in range(s.z.H)]

    def tile_mat(s, i, f):
        z = s.z
        gx, gy = 1 << f["gx"], 1 << f["gy"]
        N, beats, outs = gx * gy, f["beats1"] + 1, f["outs"]
        c, p = (x.ravel() for x in np.meshgrid(np.arange(z.cols), np.arange(z.rows_y)))
        mi, gn = z.rect(c, p, gx, gy)
        set_ = f["sfirst"] + gn
        on = (set_ >= f.get("slow", 0)) & (set_ <= f["slast"])
        if not on.any(): s.bad(i, "no rectangle has anything to do"); return []
        if not s.big and f["slast"] - f["sfirst"] - max(0, -f["sfirst"]) >= z.tiles // N - max(0, -f["sfirst"]): s.bad(i, "more sets than rectangles")
        mi, set_, tile = mi[on], set_[on], np.flatnonzero(on)
        out, n1 = [], ceil(outs * (1 if f["e4"] else 2), 64)
        for d, h in s.halves():
            m = d * z.H + h
            fs = (h if f["own"] else m) * N + mi
            T = z.row_tokens(d, set_[:, None], f["own"])
            dt, ht, v = z.cut(T)
            who = np.repeat((m * z.tiles + tile)[:, None], z.rows, 1)
            out.append(Access("weights", m, f["base"] + mi * f["bstep"] * BLOCK, outs * beats, fmt="e4m3", names="w_", layer=True))
            if not f["keep"]: out.append(Access("operands", d * z.H + ht, f["xbase"] + v * f["xstep"] + fs[:, None] * f["xshare"], beats, v, who, "e4m3"))
            for dd in range(z.D) if f["both"] else [None]:
                out.append(Access("results", (dt if dd is None else dd) * z.H + ht, f["dest"] + v * f["tstep"] + fs[:, None] * f["lstep"], n1, v, who,
                        "e4m3" if f["e4"] else "bf16", write=True, whole=True))
        return out

    @staticmethod
    def start(r): return r["base"] + (r["v0"] * r["step"] if r["wave"] is not None else 0)

    def alive(s, i, a):
        """region of the running step in which unit a lies for record i"""
        if "uses" not in s.memo:
            s.memo["uses"] = [[] for _ in range(s.n)]
            for r in s.t.plan:
                if r["wave"] is not None:
                    for k in r["by"]: s.memo["uses"][k].append(r)
        return next((r for r in s.memo["uses"][i] if s.start(r) <= a < s.start(r) + r["units"]), None)

    def cuts(s):
        """a matrix lies in memory once, cut for one shape: every record that reads it must have this shape, whatever its wave; its operands and results must
        belong to the slice and the groups of these weights. And every matrix is read as a whole, in every wave, by its own layer"""
        z, ws, read = s.z, sorted((r for r in s.t.plan if r["name"].startswith("w_")), key=lambda r: r["base"]), {}
        at = [r["base"] for r in ws]
        for i, f in enumerate(s.f):
            if s.kind[i] != "tile_mat": continue
            gx, gy = 1 << f["gx"], 1 << f["gy"]
            set_ = f["sfirst"] + z.rect(*(x.ravel() for x in np.meshgrid(np.arange(z.cols), np.arange(z.rows_y))), gx, gy)[1]
            set_ = set_[(set_ >= f.get("slow", 0)) & (set_ <= f["slast"])]
            if not len(set_): s.bad(i, "no rectangle has anything to do"); continue
            v = z.cut(z.row_tokens(0, set_[:1], f["own"]))[2]
            k = bisect.bisect_right(at, f["base"]) - 1
            w = ws[k] if k >= 0 and f["base"] < at[k] + ws[k]["units"] else None
            if w is None: s.bad(i, "its weights lie in no matrix of the plan"); continue
            part = s.matrix_shape(i, f, gx * gy, w, int(f["xbase"] + v.ravel()[0] * f["xstep"]), int(f["dest"] + v.ravel()[0] * f["tstep"]))
            e = s.t.entries[i]
            if w["layer"] != e["layer"]: s.bad(i, f"a record of layer {e['layer']} reads the weights {w['key']}")
            read.setdefault((w["key"], e["wave"]), set()).add(part)
        for w in ws:
            for k in range(len(s.t.waves)):
                gone = set(range(w["slices"] * w["turns"])) - read.get((w["key"], k), set())
                if gone: s.bad(None, f"no record of wave {k} reads part {min(gone)} of {w['key']}")

    def matrix_shape(s, i, f, N, w, xa, ya):
        for a, b in (("outs", f["outs"]), ("beats", f["beats1"] + 1), ("bstep", f["bstep"]), ("N", N)):
            if w[a] != b: return s.bad(i, f"{w['name']} lies as {w[a]} {a}, the record says {b}")
        k, rest = divmod(f["base"] - w["base"], N * f["bstep"] * BLOCK)
        if rest: return s.bad(i, "its weights begin inside a share")
        x, y = s.alive(i, xa), s.alive(i, ya)
        if x is None or y is None: return                               # told by the map
        sl, hh = divmod(k, w["turns"])
        want = sl * w["beats"] + (hh * w["F"] * f["xshare"] if w["groups"] > 1 else 0)
        if f["xshare"] != (x["step"] // w["groups"] if w["groups"] > 1 else 0): s.bad(i,
                f"steps by {f['xshare']} units from group to group, {x['name']} has {w['groups']} groups in {x['step']} units")
        if x.get("pieces", 1) > 1 and not x.get("inside"): s.bad(i, f"its operands {x['name']} lie in {x['pieces']} slices that nobody has added")
        if f["e4"] and w["slices"] > 1: s.bad(i, "slices of a matrix are added in BF16, its results are E4M3")
        if f["xbase"] - x["base"] != want: s.bad(i, f"operands from unit {f['xbase'] - x['base']} of a line on, slice {sl} needs {want}")
        n1 = ceil(f["outs"] * (1 if f["e4"] else 2), 64)
        want = sl * y["lstep"] + hh * w["F"] * f["lstep"] if n1 % 4 == 0 else k * w["F"] * f["lstep"]
        if f["dest"] - y["base"] != want: s.bad(i, f"results at {f['dest'] - y['base']} of the region, slice {sl} belongs to {want}")
        return k

    def asked(s): pass                                                  # product tables: attention and scans against the model file. The small ones are played

    def tile_att(s, i, f):
        z, t, out = s.z, s.t, []
        kb, n1 = U.line_units(f["beats1"] + 1), f["outs"] * (1 if f["e4"] else 2)
        vb, R = U.line_units(ceil(n1, 64)), len(t.reqs)
        span = s.span(f["koff"])
        for d, h in s.halves():
            m, qs, ls, os, ks = d * z.H + h, [], [], [], []
            for _, c, p, _, _ in [x for x in z.tile_nodes(d) if x[0] == h]:
                for ch in z.att_share(f, d, c, p, lambda n: n < R):
                    on = ch["head"] >= 0
                    if not on.any(): s.bad(i, "a chain without a token"); continue
                    v, j, who = ch["line"][on], ch["head"][on], m * z.tiles + p * z.cols + c
                    if len(set(v.tolist())) > 1 and f["chosen"]: s.bad(i, "a chain with a list of its own serves several tokens")
                    qs += [(f["qbase"] + a * f["qstep"] + b * kb, a, who) for a, b in zip(v, j)]
                    os += [(f["dest"] + a * f["tstep"] + b * vb + ch["part"] * f["lstep"], a, who) for a, b in zip(v, j)]
                    ls += [(f["list"] + v[0] * f["listep"] + 4 * ch["g"] * f["lgstep"], v[0], who)]
                    ks += [(span * z.lines + int(z.line(d, ch["rho"] * (f["q1"] + 1) + k)), v[0], who) for k in range(int(ch["tau"][on][0]) + 1)]
            if not qs: continue
            x = lambda q: np.array(q, np.int64).T
            for what, q, n, fmt, k in (("queries", qs, f["beats1"] + 1, "e4m3", dict(names="query")),
                    ("list", ls, ceil(f["top"] * 8, 64), "items", dict(names="lists", layer=True)),
                    ("results", os, vb, "e4m3" if f["e4"] else "bf16", dict(names="o", write=True, whole=True))):
                a, v, who = x(q)
                out.append(Access(what, m, a, n, v, who, fmt, **k))
            a, v, who = x(ks)
            out.append(Access("entries", m, a, 1, None, who, "kv"))
        if not out: s.bad(i, "no chain has anything to do")
        return out

    def eng_copy(s, i, f): s.bad(i, "no table has copies between flash and memory yet: their places are not checked"); return []

    def span(s, koff):
        """number of the layer whose lists begin at koff"""
        L = s.t.model["layer"][s.t.kinds[0]]["attention"]["stored"] // 4
        if koff % L or koff // L >= len(s.t.kinds): raise ValueError(f"koff {koff} is no layer of the lists")
        return koff // L

    def vec_run(s, i, f):
        z, t = s.z, s.t
        prog, tok, flags, c, at = s.par(i)
        if tok[3] == 0 or tok[2] >= tok[3] or tok[0] + tok[1] > z.sets or not tok[1]: raise ValueError(f"no tokens: {tok}")
        g = [(d, h, first, d * z.vecs + v) for d in range(z.D) for v in range(z.vecs) for h, first in U.groups_of(z, tok, d, v)]
        n = 1 << z.low
        m, v = np.repeat([d * z.H + h for d, h, _, _ in g], n), np.concatenate([first + np.arange(n) for _, _, first, _ in g])
        who, die = np.repeat([w for _, _, _, w in g], n), np.repeat([d * z.H for d, _, _, _ in g], n)
        R, out = lambda what, base, step, size, fmt, **k: Access(what, m, base + v * step, size, v, who, fmt, **k), []
        small = lambda x, step: x if step < 4 else U.up(x, 4)           # whole words are moved
        fixed = lambda what, a, size, fmt, names, layer=True: out.append(Access(what, sorted(set(die.tolist())), np.full(len(set(die.tolist())), a),
                U.up(size, 4), None, None, fmt, names=names, layer=layer))
        def made(what, base, a="", names=None, ok=slice(None)):         # results of tiles: pieces
            for k in range(c[a + "pieces"]): out.append(Access(what, m[ok], (base + k * c[a + "lstep"] + v * c[a + "tstep"])[ok],
                    small(ceil(c[a + "outs"] * 2, 64), c[a + "tstep"]), v[ok], who[ok], "bf16", names=names))
        D = c.get("D", 0)
        fixed("parameters", s.par_at(i), 4, None, "par", False)
        if prog == "embed":
            fixed("token numbers", at["numbers"], ceil(z.tokens * 4, 64), "u32", "numbers", False)
            fixed("embeddings", at["table"], t.V * c["tstep"], "bf16", "embed", False)
            out.append(R("residual", at["out"], c["rstep"], c["rstep"], "bf16", write=True, whole=True, names="r"))
            if D != t.D or c["tstep"] != ceil(2 * D, 64): s.bad(i, "wrong size of an embedding")
            if c["q"] != t.q: s.bad(i, "another number of tokens per request than the model")
        elif prog == "forward":
            out.append(R("residual", at["r"], c["rstep"], ceil(2 * D, 64), "bf16", names="r"))
            fixed("gains", at["gain"], ceil(2 * D, 64), "fp16", "gain_")
            for k in range(c["nadd"]): out.append(R("addend", at["add"] + k * c["astride"], c["atstep"], ceil(2 * D, 64), "bf16"))
            if c["per_stack"]: out.append(R("choices", at["choices"], c["cstep"], small(ceil(c["k"], 8), c["cstep"]), "cho", names="choices"))
            if flags & U.FLAG["store"]: out.append(R("new residual", at["r_out"], c["rstep"], c["rstep"], "bf16", write=True, whole=True, names="r"))
            out.append(R("operands", at["x"], c["xstep"], c["xstep"], "e4m3", write=True, whole=True))
            if flags & U.FLAG["act"]:
                a = c["abase"] + z.token(m % z.H, v) * c["alen"]
                if a.max() + D // 128 > z.act_words: raise ValueError(f"activations up to word {a.max() + D // 128}, the store has {z.act_words}")
                out.append(Access("activations", 0, a, D // 128, None, who, "act", write=True))
            if D != t.D: s.bad(i, "residual of another size")
            y = s.alive(i, at["add"] + int(v[0]) * c["atstep"]) if c["nadd"] else None
            if y and y["pieces"] != c["nadd"]: s.bad(i, f"adds {c['nadd']} of {y['pieces']} parts")
            if y and (y["name"] == "sums") != bool(c["per_stack"]): s.bad(i, "sums of the stacks need the choices of the token")
        elif prog == "rope":
            H, q = c["heads"], c["q"]
            made("queries", at["yq"], "q"); made("keys and values", at["yk"], "k", "y_kv")
            fixed("gains", at["gain_q"], 8, "fp16", "gain_q"); fixed("gains", at["gain_k"], 8, "fp16", "gain_k")
            out.append(R("queries", at["q"], c["qstep"], c["qstep"], "e4m3", write=True, whole=True, names="query"))
            live = s.lives(v)
            out.append(Access("new entries", m[live], s.span(at["koff"]) * z.lines + v[live], 1, None, who[live], "kv", write=True))
            a = t.model["layer"][t.kinds[0]]["attention"]
            if (H, q, c["kesize"]) != (a["heads"], t.q, a["stored"] // 64): s.bad(i, "other heads, tokens or entries than the model")
            if c["qpieces"] * c["qouts"] < H * 256 or c["kpieces"] * c["kouts"] < a["stored"]: s.bad(i, "fewer numbers than queries or entries need")
        elif prog == "relay":
            made("results", at["y"], ok=s.lives(v))                     # the attention writes nothing for lines without a request, so they are not read
            if c["q"] != t.q: s.bad(i, "another number of tokens per request than the model")
            if at["gain"]: fixed("gains", at["gain"], ceil(2 * c["pieces"] * c["outs"], 64), "fp16", "gain_")
            full = {k * c["xlstep"] + j for k in range(c["pieces"]) for j in range(ceil(c["outs"], 64))}
            out.append(R("operands", at["x"], c["xstep"], c["xstep"], "e4m3", write=True, whole=True, gap=[k for k in range(c["xstep"]) if k not in full]))
            if c["pieces"] * c["xlstep"] > c["xstep"] or c["outs"] > c["xlstep"] * 64: s.bad(i, "operands are longer than their line")
        elif prog == "choose":
            made("logits", at["logits"], names="y_router")
            fixed("bias", at["bias"], ceil(4 * c["experts"], 64), "s24", "bias")
            out.append(R("choices", at["choices"], c["cstep"], c["cstep"], "cho", write=True, whole=True, names="choices"))
            if (c["experts"], c["k"]) != (t.model["moe"]["experts"], t.model["moe"]["choices"]) or c["pieces"] * c["outs"] < c["experts"]: s.bad(i,
                    "other experts or choices than the model")
            if c["q"] != t.q: s.bad(i, "another number of tokens per request than the model")
        elif prog == "sample":
            made("logits", at["logits"], names="y_head")
            fixed("token numbers", at["numbers"], ceil(z.tokens * 4, 64), "u32", "numbers", False)
            if (c["vocab"], c["q"]) != (t.V, t.q) or c["pieces"] * c["outs"] < c["vocab"]: s.bad(i, "another vocabulary or number of tokens than the model")
        return out

    def eng_layer(s, i, f):
        z, t, c = s.z, s.t, s.t.consts
        T = np.concatenate([z.token(h, first + np.arange(1 << z.low)) for r in s.feeds[i] for d in range(z.D) for v in range(z.vecs) for h,
                first in U.groups_of(z, U.unpack_args(s.f[r])[1], d, v)])
        d, h, v = z.cut(T)
        S, l = z.D * z.H, t.entries[i].get("layer")
        out = [Access("sums", d * z.H + h, f["sbase"] + v * f["sstep"] + k * f["kstep"], U.up(ceil(t.D, 32), 4), v, np.full(len(v), k), "bf16", write=True,
                whole=True, names="sums") for k in range(S)]
        A = s.act_step()
        a = f["abase"] + T * A
        if a.max() + A > z.act_words: raise ValueError(f"activations up to word {a.max() + A}, the store has {z.act_words}")
        out.append(Access("activations", 0, a, ceil(t.D, 128) * (1 + c.get("digits", 0)), None, T, "act"))
        pages, beats = c["nf"] * sum(t.shape_e["pages"]), c["nr"] * sum(t.shape_e["beats"])
        at = s.with_experts(l)                                          # only layers with experts have pages
        if l is not None and (f["page"] != at * pages or f["res"] != z.ring_words + at * beats): s.bad(i,
                f"pages from {f['page']} and residents from {f['res']}, layer {l} lies at {at * pages} and {z.ring_words + at * beats}")
        if f["res"] + beats > t.border * 16 - z.store_words: s.bad(i, "residents reach into the store of down results")
        if f["layer"] != l: s.bad(i, "wrong label for the layer")
        top = int.from_bytes(np.float32(t.model["moe"].get("limit", 0)).tobytes()[2:], "little")      # BF16; no limit: 0
        if (f["climg"], f["climu"]) != (top, top): s.bad(i, f"limits of gate and up are {f['climg']:x} and {f['climu']:x}, the model file says {top:x}")
        if len(set(T.tolist())) != len(T): s.bad(i, "a token comes from two records")
        return out

    # ------------------------------------------------------------------------------------------------------- maps
    def region(s, i, x):
        """the region of an access; tells what is wrong with the place"""
        z, r = s.z, None
        lo, hi = int(x.a.min()), int(x.a.max()) + x.n
        for q in s.t.plan:
            if s.start(q) <= lo and hi <= s.start(q) + q["units"] and (q["by"] is None or i in q["by"]): r = q; break
        if r is None:
            near = [q["key"] for q in s.t.plan if s.start(q) <= lo < s.start(q) + q["units"]]
            s.bad(i, f"{x.what}: units {lo} to {hi - 1} lie in no region that belongs to this record" + (f" (they begin in {near[0]})" if near else ""))
            return None
        if x.names and not r["name"].startswith(x.names): s.bad(i, f"{x.what} lie in the region {r['key']}"); return None
        if x.fmt and r.get("fmt") and r["fmt"] != x.fmt: s.bad(i, f"{x.what} are {x.fmt}, the region {r['key']} holds {r['fmt']}"); return None
        if r.get("half") is not None and (x.m % z.H != r["half"]).any(): s.bad(i, f"{x.what}: {r['key']} is in half {r['half']} only"); return None
        l = s.t.entries[i].get("layer")
        if x.layer and l is not None and r["layer"] not in (None, l): s.bad(i, f"{x.what} belong to layer {r['layer']}"); return None
        if x.v is not None and r["step"]:                               # everything of a token stands in its line
            whole = r["lines"] * r["step"]
            o = x.a - (r["base"] + r["v0"] * r["step"])
            for e in (0, x.n - 1):
                q = (o + e) % whole // r["step"] + r["v0"]
                if (q != x.v).any():
                    k = np.flatnonzero(q != x.v)[0]
                    s.bad(i, f"{x.what} of line {x.v[k]} lie in line {q[k]} of {r['key']}"); return None
        return r

    def enter(s, i, x, map_, off, name, by=None):
        """a read or write in a map. by: records whose content may be read here (None: of everybody)"""
        m, a, v, who = x.units()
        a, own = a - off, None if v is None else s.mine(i, v)
        if own is not None and not x.write and not own.all(): m, a, v = m[own], a[own], v[own]
        if (a < 0).any() or (a >= map_.w.shape[1]).any(): s.bad(i, f"{x.what} outside of the {name}"); return
        w, r, b = map_.w[m, a], map_.r[m, a], s.before[i]
        where = lambda ok: f"half {m[np.flatnonzero(ok)[0]]}, unit {int(a[np.flatnonzero(ok)[0]] + off)}"
        for k in np.flatnonzero(np.bincount(w + 1)) - 1:                # the numbers that occur, without sorting
            if k < 0:
                # lines without a request may stay empty: their results count for nobody
                if not x.write and (v is None or s.lives(v[w < 0]).any()): s.bad(i,
                        f"{x.what}: {int((w < 0).sum())} units that nobody has written ({name}, {where(w < 0)})"); return
            elif k == i:
                s.bad(i, f"{x.what}: {'written twice' if x.write else 'read what the record itself writes'} ({name}, {where(w == k)})"); return
            elif not b >> int(k) & 1:
                s.bad(i, f"{x.what}: record {k} may still be writing here ({name}, {where(w == k)})"); return
            elif not x.write and by is not None and int(k) not in by:
                s.bad(i, f"{x.what}: here still stands what record {k} wrote, which has nothing to do with this one ({name}, {where(w == k)})"); return
        ids_ = np.flatnonzero(np.bincount(r))
        if x.write:
            for q in ids_:
                if q == 0:
                    ok = (r == 0) & (w >= 0)
                    if ok.any(): s.bad(i, f"{x.what}: written twice, nobody has read what record {w[ok][0]} wrote ({name}, {where(ok)})"); return
                else:
                    late = [k for k in map_.sets[q] if not s.read[i] >> k & 1]
                    if late: s.bad(i, f"{x.what}: record {late[0]} may still have to read what stands here ({name}, {where(r == q)})"); return
            k = np.arange(len(a), dtype=np.int32)
            map_.last[m, a] = k
            if (map_.last[m, a] != k).any(): s.bad(i, f"{x.what}: written twice by the same record ({name})"); return
            if x.whole and (x.n % 4 or (x.a % 4).any()):                # a word of 256 bytes comes from one node, as a whole
                word = (m * map_.w.shape[1] + a + off % 4) // 4
                o = np.argsort(word, kind="stable")
                k, n = np.unique(word[o], return_counts=True)
                if (n != 4).any(): s.bad(i, f"{x.what}: a word of 256 bytes is written in part ({name})"); return
                if (who[o].reshape(-1, 4) != who[o].reshape(-1, 4)[:, :1]).any(): s.bad(i,
                        f"{x.what}: a word of 256 bytes is written by several nodes ({name})"); return
            map_.w[m, a] = i
            free = np.tile(np.isin(np.arange(x.n), x.gap), len(x.a)) if v is None else np.tile(np.isin(np.arange(x.n), x.gap), len(x.a)) | ~s.lives(v) | ~own
            # gaps and lines without a request: nobody need read them, they count as read by the writer
            map_.r[m, a] = free * map_.id(frozenset([i]))
        else:
            new = np.zeros(ids_[-1] + 1, np.int32)
            new[ids_] = [map_.id(map_.sets[q] | {i}) for q in ids_]
            map_.r[m, a] = new[r]
            if map_.H:                                                  # the copy of the same record on the other die counts as read, too
                m = (m + map_.H) % (2 * map_.H)
                k = (map_.w[m, a] == w) & (map_.r[m, a] == 0)
                map_.r[m[k], a[k]] = map_.id(frozenset([i]))

    def with_experts(s, l): return l

    def act_step(s): return 64                                          # words of a token in the activation store: today's circuit, section 9

    def lists(s): return len(s.t.kinds)                                 # one list of keys and values per layer

    def memory(s):
        z, t = s.z, s.t
        work = [r for r in t.plan if r["wave"] is not None]
        lo, hi = min(map(s.start, work)), max(s.start(r) + r["units"] for r in work)
        s.mem, act, kv = Map(z.D * z.H, hi - lo, z.H if z.D > 1 else 0), Map(1, z.act_words), Map(z.D * z.H, s.lists() * z.lines)
        weights = {}
        for i in s.order:
            e = t.entries[i]
            try: todo = getattr(s, s.kind[i])(i, s.f[i])
            except (ValueError, KeyError, IndexError, AssertionError) as x: s.bad(i, f"cannot be played: {x}"); continue
            if s.kind[i] == "tile_mat": s.members(i, s.f[i])
            for x in todo:
                if x.fmt == "act": s.enter(i, x, act, 0, "activation store", s.of_layer(e["layer"]))
                elif x.fmt == "kv": s.enter(i, x, kv, 0, "lists of keys and values")
                else:
                    r = s.region(i, x)
                    if r is None: continue
                    if r["wave"] is None:
                        if x.write: s.bad(i, f"{x.what} would overwrite {r['key']}")
                    else: s.enter(i, x, s.mem, lo, r["key"], r["by"])
        for m, name in ((s.mem, "memory"), (act, "activation store"), (kv, "lists")):
            left = (m.w >= 0) & (m.r == 0)
            for i in np.unique(m.w[left]):                              # told once per record; what belongs to a line without a request is no fault
                h, a = np.nonzero(left & (m.w == i))
                if m is s.mem:
                    r = s.alive(int(i), int(a[0]) + lo)
                    if r is not None:
                        dead = ~s.lives((a + lo - s.start(r)) % (r["lines"] * r["step"]) // r["step"] + r["v0"])
                        h, a = h[~dead], a[~dead]
                        name = r["key"]
                if len(a): s.bad(int(i), f"{len(a)} units are written and never read ({name}, half {h[0]}, unit {a[0] + (lo if m is s.mem else 0)})")

    def of_layer(s, l): return s.memo.setdefault(("layer", l), {i for i, e in enumerate(s.t.entries) if e["layer"] == l})

    def members(s, i, f):
        """group reads: as many askers as the port is told"""
        z = s.z
        gx, gy = 1 << f["gx"], 1 << f["gy"]
        reached = {(s.nodes[k][0], s.nodes[k][1]) for k in ids(s.reach(s.t.entries[i]["xm"], s.t.entries[i]["ym"])[0])}
        ask, words = {}, {}
        for h, c, p, x, y in z.tile_nodes(0):
            r = z.mat_share(f, 0, h, c, p)
            if r is None or (x, y) not in reached: continue
            ask[h, r[0]] = ask.get((h, r[0]), 0) + 1
            words[int(r[2][0]) >> z.lg] = words.get(int(r[2][0]) >> z.lg, 0) + 1
        if any(n != U.rects_at_work(z, f) for n in ask.values()): s.bad(i,
                f"weights are asked for by {sorted(set(ask.values()))} tiles, the port waits for {U.rects_at_work(z, f)}")
        if f["xshare"] == 0 and any(n != z.H * gx * gy for n in words.values()): s.bad(i,
                f"operands are asked for by {sorted(set(words.values()))} tiles, the port waits for {z.H * gx * gy}")

    def banks(s):
        """operands that stay in the tile"""
        load, last = {}, None
        for i in range(s.n):
            if U.CLASS[s.kind[i]] != "tile": continue
            f = s.f[i]
            what = (s.kind[i], *[f.get(k) for k in ("xbase", "xstep", "xshare", "beats1", "gx", "gy", "sfirst", "slast", "own", "qbase", "nfirst")])
            if f["keep"]:
                if load.get(f["bank"]) != what: s.bad(i, "keep = 1, but this bank holds other operands")
                if last != f["bank"]: s.bad(i, "keep = 1, but the record before used the other bank")
            else:
                if last == f["bank"]: s.bad(i, "the operand banks do not take turns")
                load[f["bank"]] = what
            last = f["bank"]

    def plan(s):
        """places alone: nothing overlaps while both live"""
        z, open_ = s.z, []
        for q in sorted(s.t.plan, key=s.start):
            open_ = [o for o in open_ if s.start(o) + o["units"] > s.start(q)]
            for o in open_:
                a, b = o["by"], q["by"]
                if a is None or b is None: clash = True
                else:
                    A, B = sum(1 << k for k in a), sum(1 << k for k in b)
                    clash = any(A & ~s.read[k] for k in b) and any(B & ~s.read[k] for k in a)      # neither is all of one done before all of the other
                if clash: s.bad(None, f"the regions {o['key']} and {q['key']} overlap while both live")
            open_.append(q)
            if s.start(q) < s.t.border * z.ports * BLOCK: s.bad(None, f"the region {q['key']} lies in the part of the ring, the residents or the store")
        have = z.places * z.ports * BLOCK
        if s.t.top > have: s.bad(None, f"more memory than a half has: {s.t.top * 64 / 1e9:.1f} of {have * 64 / 1e9:.1f} GB")

    def head(s):
        """image and lists before the first step"""
        import mktable
        t, z = s.t, s.z
        w, entries, raw = mktable.decode(z, t.image())
        s.words = w
        if len(entries) != s.n or any(a["f"] != {**{k: 0 for k in a["f"]}, **b["f"]}
                or (a["kind"], a["queue"], a["xm"], a["ym"], a["last"]) != (b["kind"], b["queue"], b["xm"], b["ym"], b["last"]) for a,
                b in zip(entries, t.entries)): s.bad(None, "the image does not hold these records")
        zero = {}
        for p in t.setup:
            if p.kind == "REG" and p.addr >> 18 & 3 == 1 and (p.addr & 0x3FFFF) * 4 < 256 and p.data == 0:
                for k in ids(s.reach(p.xm, p.ym)[0]): zero.setdefault(k, set()).add(p.addr & 0x3FFFF)
        # at its own node the program looks at END, QUIET and ERROR only, and sets them to 0 itself when it starts a table
        own = s.of("ctl")
        for i, f in enumerate(s.f):
            e = t.entries[i]
            for c, xm, ym in ((f.get("wait_cnt", 0), e["xm"], e["ym"]), (f.get("wait2_cnt", 0), e["xm"], e["ym"]),
                    (f.get("add_cnt", 0), f.get("add_xm", 0), f.get("add_ym", 0))):
                if c and any(c not in zero.get(k, ()) for k in ids(s.reach(xm, ym)[0] & ~own)): s.bad(i,
                        f"counter {c} is not set to 0 before the first step"); return
        for p in t.setup:
            at = (p.addr & 0x3FFFF) * 4 - U.R.REGS["NODE"]
            if p.kind == "REG" and 0 <= at < 0x18 and s.reach(p.xm, p.ym)[0] & s.of("port"):
                s.bad(None, "the list changes the settings of the HBM controllers (hbm_cfg_t), k_share stands alone at +0x218")
        have = {(p.xm, p.ym, (p.addr & 0x3FFFF) * 4): p.data for p in t.setup if p.kind == "REG"}
        if have.get((*z.mask("eng"), U.R.REGS["NODE"] + 8)) != t.store or t.store % 16 or t.store + z.store_words > t.border * 16:
            s.bad(None, "STORE of the engines does not name the place of the plan")
        for k in ("tile", "vec", "eng", "port"):
            if (*z.mask(k), U.R.REGS["ERR_ADD"]) not in have: s.bad(None, f"nobody hears of errors of a node of kind {k}: ERR_ADD is not set")
        ram = {}                                                        # programs of the vector tiles: cluster -> {byte: word}
        for p in t.setup:
            at = (p.addr & 0x3FFFF) * 4 - U.R.REGS["RAM"]
            if p.kind != "REG" or at < 0: continue
            if s.reach(p.xm, p.ym)[0] != s.of("vec"): s.bad(None, "a program goes to other nodes than all vector tiles"); return
            ram.setdefault(at // U.RAM, {})[at % U.RAM] = p.data
        if ram:
            if sorted(ram) != list(range(z.clusters)) or any(ram[u] != ram[0] for u in ram): s.bad(None, "not every cluster gets the same programs")
            else:
                if sorted(ram[0]) != list(range(U.FIRST, U.FIRST + 4 * len(ram[0]), 4)): s.bad(None, "the programs have gaps or do not begin at their place")
                for i, f in enumerate(s.f):
                    if s.kind[i] == "vec_run" and f["prog"] not in ram[0]: s.bad(i, f"program {U.PROG_AT[f['prog']]} is not loaded"); break
        const = {(p.xm, p.ym): U.unpack_record("eng_const", p.data) for p in t.setup if p.kind == "REC"}
        for h, (x, y) in enumerate(z.engine):
            c = const.get((1 << x, 1 << y))
            if c is None: s.bad(None, f"engine {h} gets no constants"); continue
            if c["first"] != h * t.per_stack or (c["nf"] + c["nr"]) != t.per_stack: s.bad(None, f"engine {h} has the wrong experts")
            for x in s.constants(c): s.bad(None, f"constants of engine {h}: {x}")

    def constants(s, c):
        """eng_const against the model file: how an expert lies on a channel, and the spaces for activations beside an FP4 tile"""
        z, m, out = s.z, s.t.model["moe"], []
        two = lambda n, w: (c[n] & (1 << w) - 1, c[n] >> w)
        per, beats = 32 if c["s32"] else 16, []
        if (per == 32) == (m["weight"] == "fp4_16"): out.append("numbers per scale")
        for i, (rows, inputs) in enumerate(((2 * m["width"], m["input"]), (m["input"], m["width"]))):      # gate and up together, down
            g, u, p, q = (two(n, w)[i] for n, w in (("grps", 6), ("units", 7), ("pages", 16), ("pad", 6)))
            beats.append(g * u * (per // 2 + 1))                        # of 64 bytes, the scales in front
            if (g * 32 * z.nch, u * 8 * per) != (rows, inputs): out.append(f"part {i} is no matrix of {rows} x {inputs}")
            if 64 * p - q != beats[i]: out.append(f"part {i}: pages less pad are not its length")
        if (c["rdown"], c["rwords"]) != (beats[0], sum(beats)): out.append("lengths in the ring")
        if c["ktop"] != m["choices"] - 1: out.append("choices of a token")
        if c["ring"] % sum(beats) or not 2 * sum(beats) <= c["ring"] <= z.ring_words: out.append("the ring holds whole experts, two at least, and not more than its places")
        if not 1 <= c["lead"] or c["ahead"] > c["lead"]: out.append("lead, ahead")
        # spaces: masks for running tokens (low half) and for those from the ring (high half); a space begins at its 10-bit address
        used, lines = [], (m["input"] // 64, m["width"] // 64)
        for mask, w, at, n, what in ((c["smask"], 4, c["sa"], lines[0], "gate and up"), (c["qmask"], 8, c["qa"], lines[1], "down")):
            live, back = mask & (1 << w) - 1, mask >> w
            if not live or not back or live & back: out.append(f"spaces for {what}: none for one of the two uses, or one for both")
            used += [(at >> 10 * i & 1023, n) for i in ids(live | back)]
        used.sort()
        if any(a + n > b for (a, n),
                (b, _) in zip(used, used[1:])) or used[-1][0] + used[-1][1] > z.act_lines: out.append("spaces beside the tiles overlap or do not fit")
        return out

    def run(s, memory=True):
        if not s.forms(): return s.out
        s.head(); s.banks()
        try: ok = s.play()
        except (ValueError, KeyError) as x: s.bad(None, f"cannot be played: {x}"); return s.out
        if not ok: return s.out
        s.counters()
        s.plan(); s.cuts(); s.asked()
        if memory: s.memory()
        return s.out


def check(t):
    if not hasattr(t, "first"): return Check(t).run()
    import check_chip                                                   # a table of mkchip.py
    return check_chip.Chip(t).run()


def play_time(t): return len(t.entries) * RECORD_NS / 1e3               # microseconds per step


if __name__ == "__main__":
    import time
    import mktable
    a = argparse.ArgumentParser()
    a.add_argument("model")
    a.add_argument("--die", default="demo")
    a.add_argument("--waves", type=int, default=1)
    a.add_argument("--layers", type=int)
    a.add_argument("--reuse", action="store_true")
    a = a.parse_args()
    t = mktable.make(a.model, a.die, a.waves, a.layers, a.reuse)
    t0 = time.time()
    out = check(t)
    for x in out: print("  ", x)
    print(f"{a.model}, {a.die}, {len(t.waves)} waves, {len(t.kinds)} layers{', places used again' if a.reuse else ''}: {len(t.entries)} records, {len(t.entries) / max(1, len(t.kinds)):.1f} per layer, the controller sends for at most {play_time(t):.1f} us per step; {'accepted' if not out else f'REFUSED, {len(out)} faults'} ({time.time() - t0:.1f} s)")
    sys.exit(bool(out))
