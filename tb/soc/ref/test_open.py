"""Which records can be open at the same time? The number of an operand group is {1, piece + 1, tag[1:0], set, line} (soc.md 6.4, decision D26). It names one group only if

  rule 1: every tile record goes to all attention tiles of the die, tags count up by one from 0, and a tile has at most four places: then no two open records have the same last two bits of the tag;
  rule 2: the step cannot end while any record is still open on any node, because the tags begin at 0 again in the next step.

  python tb/soc/ref/test_open.py [small | model ...]      env CONTEXTS (114400,94144,8192,294912), WAVES (1,2), SLOW (0,1), LAYERS (0: all), PLANT (1: also planted faults, asked of check_table.py, too)

Rule 2 is not followed along the counters but tried: for every record one node, taken at random, never finishes it; everything else goes on as far as the counters allow (no queue holds anything back). If the counter
of the end is reached at the controller of one of the dies all the same, nobody needs this record. All records are tried at the same time, one column of numbers for each."""
import copy
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]
import numpy as np  # noqa: E402

PLACES = dict(chip=dict(dies=2, tile=[(x, y) for x in range(1, 9) for y in (1, 2, 3, 4, 8, 9, 10, 11)], vec=[(x, 6) for x in range(1, 9)], eng=[(0, 4), (0, 8)], ctl=[(0, 6)]),
              demo=dict(dies=1, tile=[(x, y) for x in (1, 2) for y in (1, 2)], vec=[(1, 3), (2, 3)], eng=[(0, 1)], ctl=[(0, 3)]))
CLASS = lambda kind: kind.split("_")[0]


def rule1(t, P):
    """-> [texts]"""
    out, n, full = [], {}, set(P["tile"])
    for i, e in enumerate(t.entries):
        c = CLASS(e["kind"])
        if e["f"].get("tag", 0) != n.get(c, 0) % 256: out.append(f"record {i} ({e['kind']}): tag {e['f'].get('tag', 0)}, it is number {n.get(c, 0)} of its class")
        n[c] = n.get(c, 0) + 1
        if c == "tile":
            to = {(x, y) for x in range(10) if e["xm"] >> x & 1 for y in range(17) if e["ym"] >> y & 1}
            if not to >= full: out.append(f"record {i} ({e['kind']}): goes to {len(to & full)} of {len(full)} attention tiles")
    return out, n.get("tile", 0)


def rule2(t, P, seed=1):
    """-> (records that nobody needs for the end, [texts])"""
    r = np.random.default_rng(seed)
    nodes = [(c, p) for c in ("tile", "vec", "eng", "ctl") for p in P[c]]
    masks = sorted({(e["xm"], e["ym"]) for e in t.entries} | {(e["f"].get("add_xm", 0), e["f"].get("add_ym", 0)) for e in t.entries})
    inside = lambda m, p: bool(m[0] >> p[0] & 1 and m[1] >> p[1] & 1)
    group = {}                                                          # nodes that every mask treats alike have the same counters
    for c, p in nodes: group.setdefault((c, tuple(inside(m, p) for m in masks)), []).append(p)
    keys = list(group)
    size = np.array([len(group[k]) for k in keys])
    where = {m: np.array([g for g, k in enumerate(keys) if k[1][j]], int) for j, m in enumerate(masks)}
    kind = np.array([k[0] for k in keys])
    n, D, out = len(t.entries), P["dies"], []
    plan, full = [], np.zeros((D, len(keys), 64), np.int64)             # full: what the records before this one give, in the order of the table
    for i, e in enumerate(t.entries):
        f, g = e["f"], np.array([k for k in where[e["xm"], e["ym"]] if kind[k] == CLASS(e["kind"])], int)
        if not len(g): out.append(f"record {i} goes to no node of its kind"); plan.append(None); continue
        waits = []
        for c, v in ((f.get("wait_cnt", 0), f.get("wait_val", 0)), (f.get("wait2_cnt", 0), f.get("wait2_val", 0))):
            if not c: continue
            have = full[:, g, c]                                        # values in a record count modulo 2^16: the one next to the sum that stands there, before it or, for records that wait for later ones, behind it
            waits.append((c, have + ((v - have + (1 << 15) & 0xFFFF) - (1 << 15))))
        to, far = where[f.get("add_xm", 0), f.get("add_ym", 0)] if f.get("add_cnt", 0) else np.zeros(0, int), f.get("add_far", 0)
        a = int(size[g].sum()) * f.get("add_val", 0)
        if len(to): full[:, to, f["add_cnt"]] += a * (D if far == 2 else 1)
        d, k = int(r.integers(D)), int(r.choice(len(g), p=size[g] / size[g].sum()))
        plan.append((g, waits, to, far, f.get("add_cnt", 0), f.get("add_val", 0), d, k))
    cnt = np.zeros((D, len(keys), 64, n + 1), np.int32)                 # the last column: nobody holds anything back
    ended, more, rounds = [None] * n, True, 0
    while more:                                                         # until nothing new can end; one round is enough if nobody waits for later records
        more, rounds = False, rounds + 1
        for i, x in enumerate(plan):
            if x is None: continue
            g, waits, to, far, c, val, d, k = x
            ok = np.ones((D, len(g), n + 1), bool)
            for w, v in waits: ok &= cnt[:, g, w] >= v[:, :, None]
            new = ok if ended[i] is None else ok & ~np.unpackbits(ended[i], axis=2, count=n + 1).view(bool)
            if not new.any(): continue
            more, ended[i] = True, np.packbits(ok, axis=2)
            if not len(to): continue
            done = new * size[g][None, :, None]                         # nodes that have ended this record; one node never does in column i
            done[d, k, i] -= new[d, k, i]
            done = done.sum(1).astype(np.int32) * val
            for q in range(D): cnt[q, to, c] += done.sum(0) if far == 2 else done[q] if far == 0 else done[D - 1 - q]
    for i, x in enumerate(plan):
        if x is not None and (ended[i] is None or not np.unpackbits(ended[i], axis=2, count=n + 1)[..., n].all()): out.append(f"record {i} never begins"); break
    c, v = t.end
    ctl = np.flatnonzero(kind == "ctl")
    end = cnt[:, ctl, c].reshape(-1, n + 1)
    if (end[:, n] & 0xFFFF != v & 0xFFFF).any(): out.append(f"the end waits for {v} at counter {c}, all records together give {end[:, n].tolist()}")
    lost = np.flatnonzero((end[:, :n] >= end[:, n:]).any(0))
    return lost, out


def look(t, P):
    a, n = rule1(t, P)
    lost, b = rule2(t, P)
    return a, b + [f"record {i} ({t.entries[i]['kind']}, layer {t.entries[i]['layer']}): the step can end while it is still open on one node" for i in lost[:3]], n, len(lost)


def plant(t, P):
    """(what, rule, table)"""
    tiles = [i for i, e in enumerate(t.entries) if e["kind"].startswith("tile")]
    k = tiles[len(tiles) // 2]

    def one(what, rule, i, **more):
        u = copy.copy(t)
        u.entries = list(t.entries)
        e = u.entries[i] = dict(t.entries[i], f=dict(t.entries[i]["f"]))
        for n, v in more.items():
            if n in ("xm", "ym"): e[n] = v
            else: e["f"][n] = v
        return what, rule, u
    e = t.entries[k]
    yield one(f"record {k} leaves out a column", 1, k, xm=e["xm"] & e["xm"] - 1)
    if P["dies"] == 2: yield one(f"record {k} goes to the north half only", 1, k, ym=e["ym"] & 0x1F)
    yield one(f"record {k} has the tag of the one before", 1, k, tag=t.entries[tiles[len(tiles) // 2 - 1]]["f"]["tag"])
    if P["dies"] == 1:
        u = copy.copy(t)
        u.entries = [dict(e, f=dict(e["f"], tag=e["f"]["tag"] + 1 & 255)) if e["kind"].startswith("tile") else e for e in t.entries]
        yield "tags begin at 1", 1, u
    vec = [i for i, e in enumerate(t.entries) if e["kind"] == "vec_run"]
    for i in (k, tiles[-1], vec[len(vec) // 2])[:3 if P["dies"] == 1 else 2]: yield forget(t, P, i)
    yield twice(t, tiles[-1])


def forget(t, P, i):
    """nobody waits for record i any more: it counts at counter 0, and whoever waited for its share asks for that much less. The table still runs to its end"""
    u, e = copy.copy(t), t.entries[i]
    u.entries = [dict(x, f=dict(x["f"])) for x in t.entries]
    f, places = e["f"], P[CLASS(e["kind"])]
    c, far = f["add_cnt"], f.get("add_far", 0)
    a = f["add_val"] * len([1 for x, y in places if e["xm"] >> x & 1 and e["ym"] >> y & 1]) * (P["dies"] if far == 2 else 1)
    for j, x in enumerate(u.entries):
        for n in ("wait", "wait2"):
            if x["f"].get(n + "_cnt", 0) != c: continue
            if j > i: x["f"][n + "_val"] = x["f"][n + "_val"] - a & 0xFFFF
            x["patches"] = [(w, m - a & 0xFFFF if w == n + "_val" else m) for w, m in x["patches"]]
    used = {x["f"].get(n, 0) for x in t.entries for n in ("add_cnt", "wait_cnt", "wait2_cnt")} | {t.end[0]}
    u.entries[i]["f"].update(add_cnt=next((n for n in range(1, 58) if n not in used), 0))                      # a counter that nobody else uses, if there is one
    if c == t.end[0]: u.end = (c, t.end[1] - a & 0xFFFF)
    return f"nobody waits for record {i} ({e['kind']}, layer {e['layer']}) any more, all values are {a} less", 2, u


def twice(t, i):
    u = copy.copy(t)
    f = t.entries[i]["f"]
    u.entries = t.entries[:i + 1] + [dict(t.entries[i], f=dict(f, tag=f["tag"] + 1 & 255), last=0)] + t.entries[i + 1:]
    return f"a second copy of record {i} that nobody waits for", 2, u


def main(names):
    import check_table
    import mkchip
    import mktable
    env = lambda n, d: [int(x) for x in os.environ.get(n, d).split(",")]
    bad, planted, total = 0, int(os.environ.get("PLANT", 1)), 0
    todo = []
    for name in names or ["small", "minimax-m4", "deepseek-v4.1-flash"]:
        if name == "small": todo += [(f"{a}, {w} waves, {l} layers", "demo", lambda a=a, w=w, l=l: mktable.make(a, "demo", waves=w, layers=l)) for a in ("demo_a", "demo_b") for w in (1, 2) for l in (1, 2, 3)]
        else: todo += [(f"{name}, {x} tokens, {w} waves{', field slow' if s else ''}", "chip", lambda name=name, x=x, w=w, s=s: mkchip.make(name, x, w, env("LAYERS", "0")[0] or None, low_end=bool(s)))
                       for s in env("SLOW", "0,1") for x in env("CONTEXTS", "114400,94144,8192,294912") for w in env("WAVES", "1,2")]
    for k, (name, die, make) in enumerate(todo):
        c0 = time.process_time()
        try: t = make()
        except (AssertionError, KeyError, ValueError) as x: print(f"no table  {name}: the maker says {type(x).__name__} {str(x)[:120]}", flush=True); continue
        P = PLACES[die]
        a, b, n, lost = look(t, P)
        total += len(t.entries)
        bad += bool(a or b)
        print(f"{'FAILS' if a or b else 'good '}  {name}: {len(t.entries)} records, {n} of them on all {len(P['tile'])} attention tiles of {P['dies']} dies with tags in a row; {lost} that the end does not need"
              + (f"; first objection: {(a + b)[0]}" if a or b else "") + f"; {time.process_time() - c0:.1f} s", flush=True)
        if not planted or a or b or die == "chip" and any(name.split(",")[0] == x[0].split(",")[0] for x in todo[:k]): continue
        for what, rule, u in plant(t, P):
            x = look(u, P)
            his = [str(q) for q in check_table.check(u) if "image does not hold" not in str(q)]
            his = [q for q in his if rule == 2 and "may end before" in q] + his                                # his sentence for rule 2, if it comes at all
            seen = any(rule == 1 or "can end while" in q for q in x[rule - 1])
            bad += not seen or not his
            print(f"       rule {rule}, planted, {what}: {'red, ' + x[rule - 1][0] if seen else 'NOT SEEN'} | check_table.py: {his[0][:150] if his else 'ACCEPTED'}", flush=True)
    print(f"{'PASS' if not bad else 'FAIL'}: {total} records of {len(todo)} tables")
    return bad > 0


if __name__ == "__main__": raise SystemExit(main(sys.argv[1:]))
