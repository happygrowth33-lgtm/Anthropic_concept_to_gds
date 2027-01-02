#!/usr/bin/env python3
"""Time of a table at product size, record by record.

  python tools/soc/table_time.py minimax-m4 --context 114400 --waves 2 [--layer 6] [--list]        length of the gap before the experts of a layer, time of the
      layer, what the time is made of

What a record costs comes from its own fields and its parameter block, never from the model file: cycles of the tiles, bytes from and to HBM, over the bridge,
into the vector tiles, packets of activations. The records are played with the queues of the nodes
(in order, 4 and 16 places), the two operand banks, the counters of the table, one record per 0.3 us from the controller. Bandwidths are shared as in the time
model (studies/soc_arch/play.py, play_core.c), whose numbers stand in H; there a step of
the chain is played as a whole and may overtake steps of other waves, here a record starts when the ones before it in its queue have started."""
import argparse
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mkchip                                                           # noqa: E402
import rules as U                                                       # noqa: E402
from mkchip import mf                                                   # noqa: E402

H = dict(eff=.95, hbm=.97, lat=.8, link=236e3, lanes=16, norm=64, write=4.096e6, row6=2.048e6, vout=4.096e6, act=1e3, record=.3, RD=12.8e6, WR=16.384e6,
        L=192e3 * 64)
# eff: share of the cycles of a tile that count; lat: us from the end of a record to the start of what waits for it; link: bytes per us and direction; lanes,
# norm: steps with 32 bits and numbers through norm_rope_q8 per ns and cluster;
# write: bytes per us that all ports take from the nodes (64 GB/s each); row6, vout: bytes per us into and out of all vector tiles; act: packets of activations
# per us (every engine takes one per ns); RD, WR, L: HBM reads, writes, flash links, bytes per us
KINDS = ("hbm", "link", "write", "vin", "vout", "act")


def cost(t, i, W=None):
    """record i -> dict(load: (us, HBM bytes), work: (us, {resource: bytes}), tiles: active tiles of a half as bits (tile records), unit)"""
    z, e = t.die, t.entries[i]
    f, k = {**dict.fromkeys(U.REC[e["kind"]], 0), **e["f"]}, e["kind"]
    wr = H["RD"] / H["WR"]                                              # a byte written keeps HBM busy as long as this many read
    dies = z.D
    if k in ("tile_mat", "tile_att", "tile_scan"):
        gx, gy = 1 << f["gx"], 1 << f["gy"]
        c, p = (x.ravel() for x in np.meshgrid(np.arange(z.cols), np.arange(z.rows_y)))
        gn = z.rect(c, p, gx, gy)[1]
        beats, N, F = f["beats1"] + 1, gx * gy, z.H * gx * gy           # F: shares of a die
        load = z.rows * beats / 1e3
    if k == "tile_mat":
        s = f["sfirst"] + gn
        on = (s >= f.get("slow", 0)) & (s <= f["slast"])
        sets = len(set(s[on].tolist()))
        width = f["outs"] * (1 if f["e4"] else 2)
        made = sets * z.rows * F * width                                # bytes a die makes
        cross = made if f["both"] else 0 if f["own"] else made / 2
        store = made * dies * (dies if f["both"] else 1)
        operands = 0 if f["keep"] else sets * z.rows * beats * 64 * dies * (1 if f["xshare"] == 0 else F)      # a part of the line for each share
        w = dict(hbm=2 * z.H * N * f["outs"] * beats * 64 + store * wr, link=cross, write=store)
        return dict(load=(0 if f["keep"] else load, operands), work=(f["outs"] * beats / 1e3 / H["eff"], w), tiles=bits(on))
    if k == "tile_att":
        C, Hg, q = 1 << f["chains"], f["hg1"] + 1, f["q1"] + 1
        S = N * C // (f["tg1"] + 1)
        n = f["nfirst"] + gn * S
        reqs = {r for g in set(gn.tolist()) for r in range(f["nfirst"] + g * S, f["nfirst"] + g * S + S)} & t.alive
        on = np.array([any(r in t.alive for r in range(a, a + S)) for a in n])
        per = f["beats1"] + 1 + ceil(f["outs"], 64)                     # beats of key and value
        lists = []                                                      # (entries, bytes of an entry, chosen by every token on its own)
        if f["srca"]: lists.append((f["top"] << f["unit"], f["kesize"] * (36 if f["kconv"] else 64), True, 1 << f["unit"]))
        if f["srcb"]: lists.append((f["win"], f["wesize"] * 64, False, 1))
        ent = sum(x[0] for x in lists)
        read = sum((mf.fetched(a, u, b, t.context, "pair") if own else a * b) * (q if own else f["tg1"] + 1) for a, b, own, u in lists) * len(reqs) * dies * z.H
        vb = f["tstep"] // Hg * 64
        made = len(reqs) * z.H * q * Hg * vb                            # bytes a die makes
        store = made * dies * (dies if f["both"] else 1)
        operands = len(reqs) * z.H * dies * q * Hg * beats * 64
        cyc = max(ent * per, z.rows * f["outs"] / 8) + 200
        return dict(load=(load, operands), work=(cyc / 1e3 / H["eff"], dict(hbm=read + store * wr, link=made if f["both"] else 0, write=store)), tiles=bits(on))
    if k == "tile_scan":
        Hd, q, P, Tg = f["hg1"] + 1, f["q1"] + 1, f["p1"] + 1, f["tg1"] + 1
        Tq = ceil(q, Tg)
        n = f["nfirst"] + gn
        m = n if f["merge"] else n // P
        on = np.array([a // Tg in t.alive for a in m])
        bank = {0: 128, 1: 112, 2: 120}[f["kconv"]]
        if f["merge"]:                                                  # reads the parts and writes the best: 8 bytes per unit
            b = int(on.sum()) * z.H * dies * Tq * (f["k1"] + 1) * 8
            return dict(load=(.1, 0), work=(Tq * P * (f["k1"] + 1) / 1e3 / H["eff"], dict(hbm=b * P + b * wr, write=b)), tiles=bits(on))
        keys = ceil(t.context, 1 << f["kevery"])
        if f["limlg"]: keys = min(keys, 1 << f["limlg"])
        per = max(Tq * Hd * beats, z.rows * beats, Tq * bank / 2 / (1 << f["unit"]))
        cyc = max(1, ceil(keys, P * bank)) * per
        read = len(set((n[on] // P // Tg).tolist())) * z.H * dies * keys * beats * 64 * (.5625 if f["kconv"] == 1
                else .53125) * (len(set((n[on] // P % Tg).tolist())) if Tg > 1 else 1) * min(1, z.tiles / (P * Tg))
        lists = int(on.sum()) * z.H * dies * Tq * (f["k1"] + 1) * 8
        return dict(load=(load, 0), work=(cyc / 1e3 / H["eff"], dict(hbm=read + int(on.sum()) * z.H * dies * Tq * Hd * beats * 64 + lists * wr, write=lists)),
                tiles=bits(on))
    if k == "vec_run":
        prog, tok, flags, par, _ = U.unpack_args(f)
        # tokens on the first vector tile, the others have as many or fewer
        lines = [[h, v0 + k] for h, v0 in U.groups_of(z, (*tok[:2], 0, 1) if flags & U.FLAG["single"] else tok, 0, 0) for k in range(1 << z.low)]
        live = [1 for h, v in lines if int(z.slot(v)) // t.q in t.alive]
        mine = ceil(len(live) - tok[2], tok[3]) if flags & U.FLAG["single"] else len(live)
        x = streams(t, prog, par)
        frac = 1 - .75 ** t.model["moe"]["choices"] if "moe" in t.model else 1      # share of the stacks that have a choice of a token
        rd = wt = far = 0
        for a in x["streams"]:
            b = a["size"] * 64 * a["pieces"] * (frac if a["flags"] & U.STREAM_FLAG["part"] else 1)
            if a["flags"] & U.STREAM_FLAG["write"]:
                wt += b * (dies if a["flags"] & U.STREAM_FLAG["both"] else 1)
                far += b if a["flags"] & U.STREAM_FLAG["both"] else 0
            else: rd += b
        n = mine * z.vecs * dies                                        # tokens of this record in the package
        us = mine * max(x["steps"] / H["lanes"], x["nums"] / H["norm"], rd / 256, wt / 256) / 1e3
        return dict(load=(0, 0), work=(us, dict(hbm=n * (rd + wt * wr), link=n / dies * far, write=n * wt, vin=n * rd, vout=n * wt, act=n * x["act"])), tiles=0,
                unit=f["unit"])
    return dict(load=(0, 0), work=(0, {}), tiles=0)


ceil = U.ceil
def bits(on): return sum(1 << int(i) for i in np.flatnonzero(on))


def streams(t, prog, par):
    """what a program reads and writes per token; the programs of the small die (embed, sample) have their own blocks"""
    if prog == "embed":
        c = U.unpack_par(prog, t.par[par])
        return dict(nums=0, steps=0, act=0, streams=[dict(size=c["tstep"], pieces=1, flags=0), dict(size=c["rstep"], pieces=1, flags=1)])
    if prog == "sample":
        c = U.unpack_par(prog, t.par[par])
        return dict(nums=0, steps=c["vocab"], act=0, streams=[dict(size=ceil(c["outs"] * 2, 64), pieces=c["pieces"], flags=0)])
    return U.unpack_streams(t.par[par])


def share(flows, k, total):
    """who wants little gets it, the others share the rest -> {flow: bytes per us}"""
    want = sorted((f["left"][k] / f["us"] if f["us"] > 1e-9 else math.inf, j) for j, f in enumerate(flows) if f["left"].get(k, 0) > 1)
    out, n = {}, len(want)
    for w, j in want:
        out[j] = min(w, total / n)
        total -= out[j]; n -= 1
    return out


def play(t, records, k=0.0, cap=0.0, order=True, trace=None):
    """plays these records, whose first ones wait for nothing any more at time 0 (lat later). k: share of HBM that reads of the nodes get for sure, cap: bytes
    that the ring may take meanwhile. order = False: a record of a vector or attention tile may overtake others in its queue.
    -> us, bytes in the ring, {resource: us in use}, [(record, start, end)]"""
    z, E = t.die, t.entries
    C = {i: cost(t, i) for i in records}
    mine = set(records)
    # counters: sums that every class of node will have seen, the start value is what the records before these have added
    seen, need = {}, {}
    pos = {i: n for n, i in enumerate(records)}
    # what a record waits for: the records of this list whose adds are part of the sum
    adds = {}
    for i in records:
        f = E[i]["f"]
        adds.setdefault(f["add_cnt"], []).append(i)
    deps = {i: [r for r in t.deps_of[i] if r in mine] for i in records}
    masks = {C[i]["tiles"] for i in records if C[i]["tiles"]}
    parts = [(1 << z.tiles) - 1]                                        # tiles that always work together
    for m in masks: parts = [p for a in parts for p in (a & m, a & ~m) if p]
    todo = {("tile", p): [i for i in records if U.CLASS[E[i]["kind"]] == "tile"] for p in range(len(parts))}
    todo["vec"] = [i for i in records if U.CLASS[E[i]["kind"]] == "vec"]
    active = {i: [p for p, m in enumerate(parts) if m & C[i]["tiles"]] for i in records if U.CLASS[E[i]["kind"]] == "tile"}
    sent, wire, clock, x, ends, start, begun = set(), list(records), 0.0, 0.0, {}, {}, set()
    flows, used, stamp = [], dict.fromkeys(("tile", "vec", *KINDS), 0.0), []
    next_send = 0.0
    busy_unit = {}                                                      # cluster -> record
    # per part of the tiles: record that loads, records loaded, record that works
    bank = {p: dict(load=None, ready=[], work=None) for p in range(len(parts))}
    loaded = {}
    left_v = {}
    ok = lambda i: all(r in ends and ends[r] + H["lat"] <= clock + 1e-9 for r in deps[i]) and (deps[i] or clock >= H["lat"] - 1e-9)
    guard = 0
    while len(ends) < len(records):
        guard += 1
        assert guard < 200000, "the player does not come to an end"
        moved = True
        while moved:
            moved = False
            # the controller: in order, if all queues of the kind have a place
            while wire and next_send <= clock + 1e-9:
                i = wire[0]
                if U.CLASS[E[i]["kind"]] == "tile": full = any(sum(1 for r in todo["tile", p] if r in sent) >= z.queues["tile"][0] for p in range(len(parts)))
                else: full = sum(1 for r in todo["vec"] if r in sent) >= z.queues["vec"][0]
                if full: break
                wire.pop(0); sent.add(i); next_send = max(next_send, clock - 5) + H["record"] if clock > 0 else 0.0
                moved = True
            # attention tiles
            for p, b in bank.items():
                q = todo["tile", p]
                while q and q[0] in sent and p not in active[q[0]] and ok(q[0]): q.pop(0); moved = True      # nothing to do here
                if q and q[0] in sent and b["load"] is None and len(b["ready"]) + (b["work"] is not None) < 2 and ok(q[0]) and p in active[q[0]]:
                    i = q.pop(0)
                    begun.add(i); start.setdefault(i, clock)
                    us, n = C[i]["load"]
                    if us > 0 or n > 0:
                        b["load"] = i
                        flows.append(dict(what=("load", i, p), us=us,
                                left=dict(hbm=n * bin(parts[p] & C[i]["tiles"]).count("1") / bin(C[i]["tiles"]).count("1"))))
                    else: b["ready"].append(i)
                    moved = True
            # a record works when all its tiles are ready: they read the weights together
            for i in sorted({b["ready"][0] for b in bank.values() if b["ready"]}):
                if all(bank[p]["ready"] and bank[p]["ready"][0] == i and bank[p]["work"] is None for p in active[i]):
                    for p in active[i]: bank[p]["ready"].pop(0); bank[p]["work"] = i
                    flows.append(dict(what=("work", i, None), us=C[i]["work"][0], left=dict(C[i]["work"][1])))
                    moved = True
            # vector tiles: records start in order, each on its own cluster
            for i in list(todo["vec"]):
                if i not in sent: break
                u = C[i]["unit"]
                if u not in busy_unit and ok(i):
                    busy_unit[u] = i; todo["vec"].remove(i); start[i] = clock
                    flows.append(dict(what=("vec", i, u), us=C[i]["work"][0], left=dict(C[i]["work"][1])))
                    moved = True
                elif order: break
        # rates
        fill = H["L"] if x < cap - 1 else 0.0
        rate = {}
        RD, WR = H["RD"] * H["hbm"], H["WR"] * H["hbm"]
        rate["hbm"] = share(flows, "hbm", RD * max(k, 1 - fill / WR))
        if fill: fill = min(H["L"], WR * max(0.0, 1 - sum(rate["hbm"].values()) / RD))
        for r, total in (("link", H["link"]), ("write", H["write"]), ("vin", H["row6"]), ("vout", H["vout"]), ("act", H["act"])): rate[r] = share(flows, r,
                total)
        d = math.inf
        for j, f in enumerate(flows):
            if f["us"] > 1e-9: d = min(d, f["us"])
            for r, n in f["left"].items():
                if n > 1: d = min(d, n / rate[r][j])
        if fill: d = min(d, (cap - x) / fill)
        if wire and next_send > clock + 1e-9: d = min(d, next_send - clock)
        for i in {q[0] for q in todo.values() if q} | set(todo["vec"][:12]):
            w = max([ends[r] + H["lat"] for r in deps[i] if r in ends] or [H["lat"]])
            if w > clock + 1e-9: d = min(d, w - clock)
        assert d < math.inf, (clock, "stands still", [(q, v[:2]) for q, v in todo.items() if v], wire[:3])
        d = max(d, 1e-6)
        clock += d; x += fill * d
        if any(f["what"][0] == "work" for f in flows): used["tile"] += d
        if any(f["what"][0] == "vec" for f in flows): used["vec"] += d
        keep = []
        for j, f in enumerate(flows):
            f["us"] = max(0.0, f["us"] - d)
            for r in list(f["left"]):
                if f["left"][r] > 1:
                    f["left"][r] -= rate[r][j] * d
                    used[r] += rate[r][j] * d / dict(hbm=RD, link=H["link"], write=H["write"], vin=H["row6"], vout=H["vout"], act=H["act"])[r]
                if f["left"][r] <= 1: f["left"][r] = 0
            if f["us"] > 1e-9 or any(f["left"].values()): keep.append(f); continue
            what, i, p = f["what"]
            if what == "load": bank[p]["load"] = None; bank[p]["ready"].append(i)
            elif what == "work":
                for q in active[i]: bank[q]["work"] = None
                ends[i] = clock
            else: del busy_unit[p]; ends[i] = clock
            if what != "load": stamp.append((i, start[i], clock))
        flows = keep
    return clock, x, used, stamp


def prepare(t):
    """who waits for whom, from the counters: t.deps_of[record] = the records whose ADDs bring the counters of its nodes to the values it waits for; t.alive =
    numbers of the requests that live"""
    import bisect
    z, E = t.die, t.entries
    t.alive = {r for a, n in t.first for r in range(a, a + n)}
    mask = {c: z.mask(c) for c in ("tile", "vec", "eng", "ctl")}
    size = {c: bin(m[0]).count("1") * bin(m[1]).count("1") for c, m in mask.items()}
    line, waits = {}, {}                                                # (kind of node, counter) -> sums in the order of the table; values somebody waits for
    for i, e in enumerate(E):
        f = e["f"]
        for c, m in mask.items():
            if m[0] & ~f["add_xm"] == 0 and m[1] & ~f["add_ym"] == 0:
                a = line.setdefault((c, f["add_cnt"]), [])
                a.append((i, (a[-1][1] if a else 0) + size[U.CLASS[e["kind"]]] * f["add_val"] * (z.D if f["add_far"] == 2 else 1)))
        for a, b in (("wait_cnt", "wait_val"), ("wait2_cnt", "wait2_val")):
            if f.get(a, 0): waits.setdefault((U.CLASS[e["kind"]], f[a]), set()).add(f[b])
    waits = {k: sorted(v) for k, v in waits.items()}
    t.deps_of = {}
    for i, e in enumerate(E):
        f, d, c = e["f"], set(), U.CLASS[e["kind"]]
        for a, b in (("wait_cnt", "wait_val"), ("wait2_cnt", "wait2_val")):
            if f.get(a, 0):
                w = waits[c, f[a]]
                k = bisect.bisect_left(w, f[b])
                before = w[k - 1] if k else 0                           # the records before that belong to an earlier wait
                got = [r for r, s in line[c, f[a]] if before < s <= f[b]]
                assert got, (i, "waits for nobody")
                d |= set(got)
        t.deps_of[i] = sorted(d)
    return t


def soonest(t, records):
    """us from the begin of a step before which a record that waits for all of `records` cannot start, however fast everything else is. Three things count: what
    a record waits for; a tile works on one record after the other in the order of the table;
    the bytes of all records that must be done over the pins of HBM and over the bridge. Without the 0.8 us per step and the losses of the time model, so it is
    never too long. prepare() first."""
    if not hasattr(t, "early"): t.early, t.busy = [], [0.0] * t.die.tiles
    # E[i]: earliest end of record i, records that are done then (bits), bytes of HBM and of the bridge; busy: earliest end of the last record of every tile
    E, busy = t.early, t.busy
    if not hasattr(t, "bytes_"): t.bytes_ = []
    for i in range(len(E), max(records) + 1):
        d = t.deps_of[i] if U.CLASS[t.entries[i]["kind"]] != "eng" else []      # records of the engine are sent early and wait in their own queue
        c = cost(t, i)
        (lu, lb), (wu, w) = c["load"], c["work"]
        t.bytes_.append((lb + w.get("hbm", 0), w.get("link", 0)))
        assert all(x < i for x in d), (i, "waits for a later record")
        before = 0
        for x in d: before |= E[x][1]
        at = max((E[x][0] for x in d), default=0.0)
        if d: at = max(at, *(sum(t.bytes_[x][k] for x in bits_of(before)) / r for k, r in ((0, H["RD"]), (1, H["link"]))))
        if c["tiles"]:
            on = [k for k in range(t.die.tiles) if c["tiles"] >> k & 1]
            at = max(at + max(lu, lb / H["RD"]), *(busy[k] for k in on))
            wu *= H["eff"]
        at += max(wu, w.get("hbm", 0) / H["RD"], w.get("link", 0) / H["link"])
        if c["tiles"]:
            for k in on: busy[k] = at
        E.append((at, before | 1 << i))
    done = 0
    for i in records: done |= E[i][1]
    return max(max(E[i][0] for i in records), *(sum(t.bytes_[x][k] for x in bits_of(done)) / r for k, r in ((0, H["RD"]), (1, H["link"]))))


def bits_of(b): return [i for i in range(b.bit_length()) if b >> i & 1]


def chain_of(t, layer):
    """records of a layer before its experts, in the order of the table: everything up to the choices"""
    out = []
    for i, e in enumerate(t.entries):
        if e["layer"] != layer or e["kind"] == "eng_layer": continue
        if any(b in ("w_shared", "w_shared_d")
                for b in [weights(t, i)]) or e["kind"] == "vec_run" and U.PROG_AT[e["f"]["prog"]] == "gated" and "shared" in t.ops[t.kinds[layer]]["matrix"][-1]["n"] + "".join(m["n"] for m in t.ops[t.kinds[layer]]["matrix"]): continue
        out.append(i)
    return out


def weights(t, i):
    if t.entries[i]["kind"] != "tile_mat": return None
    if not hasattr(t, "w_at"): t.w_at = sorted((r["base"], r["base"] + r["units"], r["name"]) for r in t.plan if r["name"].startswith("w_"))
    import bisect
    b = t.entries[i]["f"]["base"]
    k = bisect.bisect(t.w_at, (b, 1 << 60, "")) - 1
    return t.w_at[k][2]


def main():
    a = argparse.ArgumentParser()
    a.add_argument("model")
    a.add_argument("--context", type=int, default=114400)
    a.add_argument("--waves", type=int, default=1)
    a.add_argument("--layer", type=int, default=6)
    a.add_argument("--share", type=float, default=0.0)
    a.add_argument("--list", action="store_true")
    a.add_argument("--short", action="store_true", help="one line per step of the chain")
    a.add_argument("--free", action="store_true", help="records may overtake each other in the queues")
    a.add_argument("--low-end", action="store_true", help="with the proposed field for the first set of a wave")
    a = a.parse_args()
    t = prepare(mkchip.make(a.model, a.context, a.waves, a.layer + 1, low_end=a.low_end))
    r = chain_of(t, a.layer)
    us, x, used, stamp = play(t, r, k=a.share, order=not a.free)
    print(f"{a.model}, {a.context} tokens, {len(t.waves)} waves, layer {a.layer} ({t.kinds[a.layer]}): {len(r)} records before the experts, {us:.1f} us;",
            ", ".join(f"{k} {v:.0f}" for k, v in used.items()), "us in use")
    name = lambda i: U.PROG_AT[t.entries[i]["f"]["prog"]] if t.entries[i]["kind"] == "vec_run" else (weights(t, i) or t.entries[i]["kind"])
    if a.short:
        steps = {}
        for i, s, e in stamp:
            g = steps.setdefault((t.entries[i]["wave"], t.entries[i]["f"]["add_cnt"]), [1e9, 0, [], 0, 0, 0])
            g[0], g[1], g[3] = min(g[0], s), max(g[1], e), g[3] + 1
            g[4] += cost(t, i)["work"][0]; g[5] += cost(t, i)["work"][1].get("hbm", 0) + cost(t, i)["load"][1]
            if name(i) not in g[2]: g[2].append(name(i))
        for (w, _), g in sorted(steps.items(),
                key=lambda x: x[1][0]): print(f"  w{w} {g[0]:8.1f} to {g[1]:8.1f} = {g[1] - g[0]:6.1f} us  {g[3]:3d} records, work {g[4]:7.1f} us, HBM {g[5] / 1e6:7.1f} MB  {', '.join(g[2])}")
    if a.list:
        for i, s, e in sorted(stamp, key=lambda y: y[1]):
            f = t.entries[i]
            what = name(i)
            c = cost(t, i)
            print(f"  {i:4d} w{f['wave']} {what:12s} {s:8.2f} to {e:8.2f}   load {c['load'][0]:6.2f} us {c['load'][1] / 1e6:7.1f} MB, work {c['work'][0]:7.2f} us", ", ".join(f"{k} {v / 1e6:.2f}" for k, v in c["work"][1].items() if v))


if __name__ == "__main__": main()
