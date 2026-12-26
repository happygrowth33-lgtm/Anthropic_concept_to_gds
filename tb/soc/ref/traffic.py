"""The traffic that soc_ref.py gives for every node, added up against my share formulas and against the sizes of the matrices: is it complete, and does it hit the right ports?

  python tb/soc/ref/traffic.py [demo_a demo_b]      env WAVES (1,2), LAYERS (3)

  - every tile asks for exactly the words of 256 bytes that my formulas give it (weights, operands, queries, lists, entries) and writes exactly its results; ports and places by my address rule
  - group reads: as many tiles ask for a word as the field says, so the port sends it once
  - bytes per port = sum over all records; per matrix = its size; per token = the sizes of its vectors; pages from flash and residents from HBM = the size of the experts
What the reference leaves out is printed, not hidden."""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]
import numpy as np  # noqa: E402

import foot  # noqa: E402
import shares  # noqa: E402
from cover import fields  # noqa: E402
from shares import DEMO, I  # noqa: E402


def words(z, node, at):
    """(node, place of 64 bytes) -> sorted different (node, half, port, word) as one number"""
    u = at & (1 << 31) - 1
    b = u >> 6
    return np.unique(node << 44 | (at >> 31) << 40 | shares.port(z, b) << 32 | shares.place(z, b) << 4 | u >> 2 & 15)


def told(z, fs, node):
    """fields of the reference -> the same numbers, one per word"""
    out = [node << 44 | (z.halves * f.port[0] + f.port[1]) << 40 | f.port[2] << 32 | f.word + np.arange(getattr(f, "words", 1)) for f in fs]
    return np.sort(np.concatenate(out)) if out else np.zeros(0, I)


def nid(n): return n[0] << 9 | n[2] << 4 | n[1]


def tile_records(t, z, tables, data):
    """what my formulas say: (step, record, part, sorted words, 1 = every tile for itself)"""
    R, q = np.asarray(data["num"]).shape
    for s, table in enumerate(tables):
        live = {(d, h): {r for a, b, r in table if (a, b) == (d, h)} for d in range(z.dies) for h in range(z.halves)}
        for r, e in enumerate(t.entries):
            if not e["kind"].startswith("tile"): continue
            f = fields(e)
            f.update(top=e["f"].get("top", 0))
            if e["kind"] == "tile_mat":
                m = foot.mat(z, f)
                yield s, r, "weights", words(z, *m["weights"].T), 0
                if not f.get("keep"): yield s, r, "operands", words(z, *m["operands"].T), int(f["xshare"] > 0)
            else:
                li = {rho * q + tau: [int(u) for u in np.asarray(data["lists"][e["layer"]])[rho, tau] if u * 16 <= table[0, 0, rho]["len"] + tau] for rho in range(R) for tau in range(q)}
                m = foot.att(z, f, live, table, li)
                for k in ("query", "items", "entries"): yield s, r, k, words(z, *m[k].T), 1
            yield s, r, "write", words(z, *m["write"].T), 1


def main(names):
    import mktable
    import soc_ref
    import test_order
    z, layers = DEMO, int(os.environ.get("LAYERS", 3))
    for name in names or ["demo_a", "demo_b"]:
        for w in [int(x) for x in os.environ.get("WAVES", "1,2").split(",")]:
            t0 = time.time()
            t = mktable.make(name, "demo", waves=w, layers=layers)
            data = soc_ref.random_data(name, 1)
            mem = soc_ref.load(t, data)
            tables = [{(d, h, r): dict(base=e.base, cap=e.cap, len=e.len) for (d, h), es in mem.table.items() for r, e in enumerate(es) if e is not None and e.live}]
            log = soc_ref.run(t, mem, 1, trace=True)
            by = {}
            for x in log.traffic: by.setdefault(x.no, []).append(x)
            port = np.zeros((2, z.dies * z.halves << z.plg), I)         # bytes read, written
            add = lambda k, v, n: np.add.at(port[k], (v >> 40 & 15) << z.plg | v >> 32 & 15, n)
            sizes, total, tile_in, most = {}, {}, {}, 0
            for s, r, part, mine, single in tile_records(t, z, tables, data):
                asks = [(nid(x.node), x.hwr if part == "write" else x.ask) for x in by[r]]
                kinds = dict(weights=("BLK",), operands=("OPR",), query=("OPR",), items=("LIST",), entries=("KV",), write=None)[part]
                total.setdefault((r, part), 0)
                total[r, part] = mine
                have = np.concatenate([told(z, fs, n) for n, fs in asks])
                sizes.setdefault(r, []).append((part, mine, single, len(have)))
            for r, parts in sizes.items():                              # reads of a record together, writes together: the names of the fields are his choice
                for what in ("read", "write"):
                    mine = [m for p, m, _, _ in parts if (p == "write") == (what == "write")]
                    mine = np.sort(np.concatenate(mine)) if mine else np.zeros(0, I)
                    his = np.sort(np.concatenate([told(z, x.hwr if what == "write" else x.ask, nid(x.node)) for x in by[r]]))
                    if len(mine) != len(his) or (mine != his).any():
                        a, b = np.setdiff1d(mine, his), np.setdiff1d(his, mine)
                        raise AssertionError((f"{name}, {w} waves, record {r} ({t.entries[r]['kind']})", what, "missing", len(a), [hex(v) for v in a[:3]], "too many", len(b), [hex(v) for v in b[:3]], len(mine), len(his)))
                for p, m, single, _ in parts:
                    if p == "write": add(1, m, 256); continue
                    if single: add(0, m, 256)
                    else:
                        v, n = np.unique(m & (1 << 44) - 1, return_counts=True)
                        add(0, v, 256)
                        want = {f.members for x in by[r] for f in x.ask if f.members and f.kind == ("BLK" if p == "weights" else "OPR")}
                        assert set(n.tolist()) == want, (r, p, "askers of a word", set(n.tolist()), "members", want)
                        most = max(most, int(n.max()))
                for n in np.unique(np.concatenate([m >> 44 for _, m, _, _ in parts])): tile_in[int(n)] = tile_in.get(int(n), 0) + 256 * sum(int((m >> 44 == n).sum()) for p, m, _, _ in parts if p != "write")
            # vector tiles and engines: what they read and wrote in the play, words by my address rule
            for x in log.reads:
                if x[2][2] != t.die.vec_y: continue
                add(0, words(z, np.zeros(x[6], I), (x[3] * z.halves + x[4]) << 31 | np.arange(x[5], x[5] + x[6])), 256)
            quarters = 0
            for x in log.writes:
                k = t.entries[x[1]]["kind"]
                if k.startswith("tile"): continue
                u = np.arange(x[5], x[5] + len(x[6]) // 64)
                at = (x[3] * z.halves + x[4]) << 31 | u
                if k == "eng_layer":
                    quarters += len(u)
                    v = (at >> 31) << 40 | shares.port(z, u >> 6) << 32
                    add(1, v, 64)
                else: add(1, words(z, np.zeros(len(u), I), at), 256)
            kinds, ports = soc_ref.totals(t, log, 0)
            his = np.array([[ports[d, h, p][k] for d in range(z.dies) for h in range(z.halves) for p in range(1 << z.plg)] for k in (0, 1)])
            assert (his == port).all(), ("bytes per port", his.tolist(), port.tolist())
            print(f"{name}, {w} waves, {len(t.kinds)} layers, one step: every tile asks for the words that my formulas give it and writes its own; a group read serves up to {most} tiles; {time.time() - t0:.0f} s")
            print(f"   read / written per port, MB: {', '.join(f'{a / 1e6:.3f} / {b / 1e6:.3f}' for a, b in port.T)};  into the tiles: {', '.join(f'{v / 1e6:.3f}' for v in tile_in.values())} MB")
            matrices(t, z, sizes, tables[0])
            experts(t, z, log, quarters)


def matrices(t, z, sizes, table):
    """bytes against the sizes in the model file"""
    q, lives = t.q, len(table)
    out = {}
    for r, parts in sizes.items():
        e = t.entries[r]
        f = fields(e)
        if e["kind"] == "tile_mat":
            p = next(p for p in t.plan if p["name"].startswith("w_") and p["base"] <= f["base"] < p["base"] + p["units"])
            o = out.setdefault((p["name"], p["layer"]), dict(p=p, weights=set(), read=0, operands=0, write=0, sets=0))
            for what, m, single, _ in parts:
                if what == "weights":
                    v = np.unique(m & (1 << 44) - 1)
                    o["weights"] |= set(v.tolist())
                    o["read"] += 256 * len(v)
                elif what == "operands": o["operands"] += 256 * (len(m) if single else len(np.unique(m & (1 << 44) - 1)))
                else: o["write"] += 256 * len(m)
        else:
            o = out.setdefault(("attention", e["layer"]), dict(p=None, query=0, items=0, entries=0, write=0))
            for what, m, single, _ in parts: o[what] += 256 * len(m)
    lines = z.sets << z.die + z.vt + z.low
    first = sorted({l for _, l in out if l is not None})[0]
    for (name, l), o in out.items():
        if l not in (first, max(x for _, x in out)) or l != first and name != "w_head": continue
        p = o["p"]
        if p:
            I_, O_ = p["inputs"], p["outputs"]
            net = O_ * I_ // p["groups"]
            assert 256 * len(o["weights"]) >= net and 256 * len(o["weights"]) == p["F"] * p["turns"] * p["slices"] * p["outs"] * p["beats"] * 64, (name, "weights", 256 * len(o["weights"]), net)
            print(f"   {name:9s} {O_} x {I_}: weights {net} B, {256 * len(o['weights'])} B with their padding, read {o['read'] / (256 * len(o['weights'])):.0f} time(s) in a step; operands {o['operands']} B, results {o['write']} B (= {o['write'] / (2 * O_):.1f} tokens x {O_} x 2 B)")
        else:
            a = t.model["layer"][t.kinds[l]]["attention"]
            H, live = a["heads"], lives * q
            assert o["query"] == live * H * 256, ("queries", o["query"], live * H * 256)
            assert o["entries"] % 256 == 0 and o["entries"] <= live * a["reads"][0]["count"] * a["stored"]
            print(f"   attention: queries {o['query']} B = {live} tokens x {H} heads x 256, chosen units {o['items']} B, entries {o['entries']} B = {o['entries'] / live / a['stored']:.1f} per token of at most {a['reads'][0]['count']}, results {o['write']} B")


def experts(t, z, log, quarters):
    c, s, m = t.shape_e, t.consts, t.model["moe"]
    net = 3 * m["input"] * m["width"] // 2 + 3 * m["input"] * m["width"] // c["per"]           # 4 bits per number and a scale of 8 bits for 16 or 32 of them
    pages = {}
    for _, r, st, ch, lane, first, n in log.flash: pages[r] = pages.get(r, 0) + n
    stacks = z.dies * z.halves
    for r, n in list(pages.items())[:1]:
        want = s["nf"] * stacks * z.nch * 4 * sum(c["pages"])
        data = s["nf"] * stacks * z.nch * sum(c["beats"]) * 256
        assert n == want and data >= s["nf"] * stacks * net, (n, want, data, s["nf"] * net)
        print(f"   experts of a layer: {s['nf']} from flash per stack, {n} pages = {n * 4096} B for {s['nf'] * stacks * net} B of numbers (a page is filled to {100 * data / n / 4096:.0f} %)")
    in_trace = sum(len(x.ask) for x in log.traffic if x.kind == "eng_layer")
    res = s["nr"] * stacks * z.nch * sum(c["beats"]) * 256
    if s["nr"] and not in_trace: print(f"   NOT IN THE TRAFFIC: {s['nr']} experts that stay in HBM, {res} B per layer that the engine reads from the ports ({res // (stacks << z.plg)} B from each), and the ring: {s['nf'] * stacks * z.nch * sum(c['beats']) * 256} B per layer written by the links and read by the engine")
    n = sum(len(x.hwq) for x in log.traffic)
    assert n == quarters, ("sums", n, quarters)
    print(f"   sums: {n} quarters of 64 B in the step, {n / len(t.kinds) / (t.D // 32):.1f} pairs of token and stack per layer")


if __name__ == "__main__":
    main(sys.argv[1:])
