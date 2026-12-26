"""Whole tables against my own rules of order (order.py): who is certain to be over before whom, and does every pair that touches the same 64 bytes have an order?

  python tb/soc/ref/test_order.py [demo_a demo_b]      env WAVES (1,2), STEPS (3), REUSE (0,1: places of regions used again)

What a record touches comes from the play of the reference (soc_ref.py), for the attention tiles once more from my share formulas (foot.py); both have to agree. The activation store of the engine counts as memory too."""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]
import numpy as np  # noqa: E402

import foot  # noqa: E402
from cover import fields, live_tokens  # noqa: E402
from order import Order  # noqa: E402
from shares import DEMO, I, whole  # noqa: E402

PLACES = {0: {0: 4, 1: 4, 2: 1}}                                        # queues of 5.5: engine adapter; tiles 4, vector tiles 16


def places(node, q): return PLACES[0][q] if node[0] == 0 else 16 if node[1] == 3 else 4


def play(t, ref, data, steps, order=None):
    """-> log of the reference, the table of requests and the lists as they were in every step"""
    mem = ref.load(t, data)
    p, tables = ref.Play(t, mem, order), []
    for s in range(steps):
        tables.append({(d, h, r): dict(base=e.base, cap=e.cap, len=e.len) for (d, h), es in mem.table.items() for r, e in enumerate(es) if e is not None and e.live})
        p.play(s)
        ref.between_steps(t, mem, {x[3]: x[4:] for x in p.log.tokens if x[0] == s})
    return p.log, tables


def touches(log, z=DEMO):
    """[(step, record, node, write, space, first unit, units)]"""
    out = [(s, r, n[1:], 0, 2 * d + h, a, k) for s, r, n, d, h, a, k in log.reads]
    out += [(s, r, n[1:], 1, 2 * d + h, a, -(-len(b) // 64)) for s, r, n, d, h, a, b in log.writes]
    for s, r, n, e, a, k in log.act: out.append((s, r, n[1:], int(e is not None), 16, a, k))
    return out


def tiles(t, log, tables, data, z=DEMO):
    """What every record of a tile touches, from my formulas, against the log. -> number of (node, unit) pairs"""
    R, q = np.asarray(data["num"]).shape
    got = {}
    for s, r, n, d, h, a, k in log.reads:
        if t.entries[r]["kind"].startswith("tile"): got.setdefault((s, r, 0), []).append((n[0] << 9 | n[2] << 4 | n[1], int(whole(d, h, a)), k))
    for s, r, n, d, h, a, b in log.writes:
        if t.entries[r]["kind"].startswith("tile"): got.setdefault((s, r, 1), []).append((n[0] << 9 | n[2] << 4 | n[1], int(whole(d, h, a)), -(-len(b) // 64)))
    n = 0
    for s, table in enumerate(tables):
        live = {(d, h): {r for a, b, r in table if (a, b) == (d, h)} for d in range(z.dies) for h in range(z.halves)}
        for r, e in enumerate(t.entries):
            if not e["kind"].startswith("tile"): continue
            f = fields(e)
            f.update(top=e["f"].get("top", 0))
            if e["kind"] == "tile_mat":
                m = foot.mat(z, f)
                reads, writes = m["weights"] if f.get("keep") else np.concatenate([m["operands"], m["weights"]]), m["write"]          # keep: the operands of the record before are still in the bank
            else:
                li = {}
                for rho in range(R):
                    for tau in range(q):
                        own = table[0, 0, rho]["len"] + tau if (0, 0, rho) in table else 0
                        li[rho * q + tau] = [int(u) for u in np.asarray(data["lists"][e["layer"]])[rho, tau] if u * 16 <= own]      # a unit behind the token's own one is not read
                m = foot.att(z, f, live, table, li)
                reads, writes = np.concatenate([m["query"], m["items"], m["entries"]]), m["write"]
            for w, mine in ((0, reads), (1, writes)):
                his = got.get((s, r, w), [])
                a = foot.lines(np.concatenate([np.full(k, n_) for n_, _, k in his]), np.concatenate([np.arange(u, u + k) for _, u, k in his])) if his else np.zeros((0, 2), I)
                b = foot.lines(mine[:, 0], mine[:, 1])
                if len(a) != len(b) or (a != b).any():
                    x, y = {tuple(v) for v in a.tolist()}, {tuple(v) for v in b.tolist()}
                    raise AssertionError((f"step {s}, record {r} ({e['kind']}, layer {e['layer']})", "writes" if w else "reads", "only in the reference", sorted(x - y)[:3], len(x - y), "only in my formulas", sorted(y - x)[:3], len(y - x)))
                n += len(b)
    return n


def marks(t):
    """who tells the engine "that was my last choice", and how many of them a layer waits for"""
    import rules
    choose = [i for i, e in enumerate(t.entries) if e["kind"] == "vec_run" and rules.unpack_args(e["f"])[0] == "choose"]
    return {i: 1 for i in choose}, {i: e["f"]["lasts"] for i, e in enumerate(t.entries) if e["kind"] == "eng_layer"}


def check(t, steps, log):
    """-> list of texts: what is wrong with the order of this table"""
    o = Order(t.entries, steps, t.end, (0, 3), marks(t))
    out = [f"{x}" for x in o.odd] + [f"waits for more than ever comes: step {s}, record {i}, counter {c}: at most {a}, needs {b}" for s, i, c, a, b in o.stuck]
    c = o.circle(places)
    if c: out.append(f"stands still: {c}")
    if not o.stuck:
        out += [f"record {i} may still be at work when step {s} is over" for s, i in o.late()[:5]]
        if log is not None: out += [f"{r}" for r in o.races(touches(log))]
    return out, o


def main(names):
    import mktable
    import soc_ref
    steps, bad = int(os.environ.get("STEPS", 3)), 0
    for name in names or ["demo_a", "demo_b"]:
        for w in [int(x) for x in os.environ.get("WAVES", "1,2").split(",")]:
            for reuse in [int(x) for x in os.environ.get("REUSE", "0,1").split(",")]:
                t0 = time.time()
                t = mktable.make(name, "demo", waves=w, reuse=bool(reuse))
                data = soc_ref.random_data(name, 1)
                log, tables = play(t, soc_ref, data, steps)
                n = tiles(t, log, tables, data)
                out, o = check(t, steps, log)
                print(f"{name}, {w} waves, places {'used again' if reuse else 'used once'}: {len(t.entries)} records, {steps} steps; {n} units of the tiles as in my formulas; {len(touches(log))} spans touched, {int(o.H.sum())} pairs of records in a certain order after {o.rounds} rounds;",
                      "every shared place has an order" if not out else f"{len(out)} FAULTS", f"{time.time() - t0:.0f} s", flush=True)
                for x in out[:6]: print("   ", x)
                bad += bool(out)
    return bad


if __name__ == "__main__":
    raise SystemExit(bool(main(sys.argv[1:])))
