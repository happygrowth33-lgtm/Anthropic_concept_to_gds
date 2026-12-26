"""The words of 256 bytes that every attention tile asks for and writes in one record at product size, in the order in which a tile needs them: stimulus for the mesh and for the memory ports.

  python tb/soc/ref/stimulus.py minimax-m4 att out.npz          the attention record that reads the most;  mat: the matrix record that reads the most;  a number: that record of the table
  env WAVES (2), CONTEXT (114400), SEED (1: chosen units are drawn, equally likely, without repetition, in rising order)

Written from section 7 of soc.md and the fields of the record alone (shares.py). Arrays of one length for the reads: die, x, y (the tile), seq (order in the tile), kind (0 weights, 1 operands, 2 queries, 3 lists, 4 entries),
half, port, word (address in the port), px, py (node of the port), group (as many tiles ask for this word at the same time: one read of the port, one packet for all);  for the writes: w_die, w_x, w_y (the tile), w_to (die),
w_half, w_port, w_word, w_px, w_py. cycles: the least time of the record in the tile at 1 GHz without the first load. Tiles without work have no lines."""
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]
import shares as S  # noqa: E402
from cover import fields  # noqa: E402
from shares import CHIP, I  # noqa: E402

PORT_Y = ((5, 0), (7, 12))                                              # rows of the ports of a half: 0 to 7, 8 to 15
KINDS = ("weights", "operands", "queries", "lists", "entries")


def words(at):
    """places of 64 bytes, in order -> words of 256 bytes, each once, in the order of their first use: (die, half, port, word)"""
    u = np.asarray(at, I) >> 2
    _, first = np.unique(u, return_index=True)
    u = u[np.sort(first)]
    b = (u & (1 << 29) - 1) >> 4
    return np.stack([u >> 30, u >> 29 & 1, S.port(CHIP, b), S.place(CHIP, b) << 4 | u & 15], 1)


def kv(t, context):
    """what the request table says: first block of a request, blocks of 1,024 entries, first block of its windows"""
    r = next(r for r in t.plan if r["name"] == "kv")
    cap = -(-(context + 64) // 1024)
    size = r["units"] // 64 // 32
    rings = {e["f"]["foff"]: max(1, (e["f"]["wesize"] << e["f"]["wring"]) // 64) for e in t.entries if e["kind"] == "tile_att" and e["f"].get("srcb")}
    fixed = max((a + n for a, n in rings.items()), default=0)
    assert (size - fixed) % cap == 0, ("the lists of a request", size, fixed, cap)
    return lambda rho: (r["base"] // 64 + rho * size, cap, r["base"] // 64 + rho * size + size - fixed)


def entry(f, first, e):
    """places of 64 bytes of the entries e of a list, in order. conv 0: E4M3 as it is; conv 1: two words of scales, then 14 words of codes, two beats in a unit of 64 bytes"""
    n = f["kesize"]
    if f["kconv"] == 0: return (first * 64 + e[:, None] * n + np.arange(n)).ravel()
    assert f["kconv"] == 1 and 112 % n == 0
    b, i = (first + e // (112 // n)) * 64, e % (112 // n)
    code = b[:, None] + 8 + (i[:, None] * n + np.arange(n)) // 2
    scale = b + i * n * 4 // 64                                         # 4 bytes of scales for 64 numbers
    return np.concatenate([scale[:, None], code], 1).ravel()


def attention(z, f, live, table, length, r):
    """tile -> [(kind, places)], places written with their tile"""
    a = S.att(z, f, live)
    _, _, v = S.home(z, a["T"])
    step = S.step4(f["beats1"] + 1)
    out, (put, who) = {}, S.att_out(z, f, a)
    if f["both"]: put, who = np.concatenate([put, put ^ 1 << 32]), np.concatenate([who, who])
    for t in np.unique(a["tile"]):
        k = np.flatnonzero(a["tile"] == t)
        d, h = int(a["d"][k[0]]), int(a["h"][k[0]])
        got = [(2, S.whole(d, h, ((f["qbase"] + v[k] * f["qstep"] + a["j"][k] * step)[:, None] + np.arange(f["beats1"] + 1)).ravel()))]
        for T in np.unique(a["T"][k]):                                  # chosen units: a list of its own for every token
            j = k[a["T"][k] == T][0]
            rho, tau = int(a["rho"][j]), int(a["tau"][j])
            base, cap, fbase = table(rho)
            last = length + tau
            for g in np.unique(a["g"][k][a["T"][k] == T]):
                first = base + (f["koff"] + int(g) * f["kstep"]) * cap
                if f["chosen"]:
                    got.append((3, S.whole(d, h, f["list"] + int(v[j]) * f["listep"] + 4 * int(g) * f["lgstep"] + np.arange(-(-f["top"] // 8)))))
                    units = np.sort(r.choice((last + 1 >> f["kevery"]) >> f["unit"], f["top"], replace=False))
                    e = ((units[:, None] << f["unit"]) + np.arange(1 << f["unit"])).ravel()
                    got.append((4, S.whole(d, h, entry(f, first, e))))
                elif f["srca"]: got.append((4, S.whole(d, h, entry(f, first, np.arange(last + 1 >> f["kevery"])))))
                if f["srcb"]:
                    e = np.arange(last - f["win"] + 1, last + 1) & (1 << f["wring"]) - 1
                    ring = fbase + f["foff"] + int(g) * max(1, (f["wesize"] << f["wring"]) // 64)
                    got.append((4, S.whole(d, h, entry(dict(kesize=f["wesize"], kconv=0), ring, e))))
        out[int(t)] = got
    n = (f["top"] << f["unit"] if f["chosen"] else length + 1 >> f["kevery"]) * f["srca"] + f.get("win", 0) * f["srcb"]
    return out, put, who, max(n * (f["beats1"] + 1 + -(-f["outs"] // 64)), 128 * f["outs"] // 8) + 200


def matrix(z, f, T):
    m = S.mat(z, f)
    keep = np.flatnonzero(np.isin(m["T"], T))
    x = S.mat_in(z, f, m, keep)
    first, n = S.mat_weights(z, f)
    size = f["outs"] * (f["beats1"] + 1)
    out = {}
    for t in np.unique(m["tile"][keep]):
        k = np.flatnonzero(m["tile"][keep] == t)
        j = keep[k[0]]
        load = [] if f.get("keep") else [(1, x[k].ravel())]
        out[int(t)] = load + [(0, S.whole(m["d"][j], m["h"][j], first[m["mi"][j]] * 64 + np.arange(size)))]
    put = S.mat_out(z, f, m, keep)
    return out, put[0], put[1], size


def record(t, i, context, seed=1):
    z, e = CHIP, t.entries[i]
    f = fields(e)
    for k in ("top", "srca", "srcb", "win", "foff", "wring", "wesize", "both", "e4", "keep"): f[k] = e["f"].get(k, 0)
    a, n = t.first[max(0, e["wave"])]
    live = {(d, h): set(range(a, a + n)) for d in range(z.dies) for h in range(z.halves)}
    d, h, c, p = S.grid(z)
    x, y = c + 1, np.where(h == 0, p + 1, p + 8)
    if e["kind"] == "tile_att": asks, put, who, cycles = attention(z, f, live, kv(t, context), context, np.random.default_rng(seed))
    else: asks, put, who, cycles = matrix(z, f, np.concatenate([S.token(z, D, H, np.add.outer(np.arange(a, a + n) * t.q, np.arange(t.q)).ravel()) for D in range(z.dies) for H in range(z.halves)]))
    rows = []
    for q, parts in asks.items():
        s = 0
        for kind, at in parts:
            w = words(at)
            rows.append(np.concatenate([np.full((len(w), 1), q), np.arange(s, s + len(w))[:, None], np.full((len(w), 1), kind), w], 1))
            s += len(w)
    R = np.concatenate(rows)
    assert (R[:, 3] == d[R[:, 0]]).all() and ((R[:, 4] == h[R[:, 0]]) | (R[:, 2] == 1)).all(), "a tile reads from its own half, operands of a matrix from both halves of its die"
    key = R[:, 3] << 40 | R[:, 4] << 36 | R[:, 5] << 32 | R[:, 6]
    _, back, n = np.unique(key, return_inverse=True, return_counts=True)
    group = np.where(e["kind"] == "tile_mat", n[back], 1)               # tokens that happen to choose the same unit ask for it one by one
    py = np.array(PORT_Y)
    pair = np.unique((put >> 2) << 9 | who)
    to, tile = pair >> 9, pair & 511
    b = (to & (1 << 29) - 1) >> 4
    wp, wh = S.port(z, b), to >> 29 & 1
    assert len(np.unique(to)) == len(to), "a word with parts of two tiles"
    return dict(die=R[:, 3], x=x[R[:, 0]], y=y[R[:, 0]], seq=R[:, 1], kind=R[:, 2], half=R[:, 4], port=R[:, 5], word=R[:, 6], px=R[:, 5] % 8 + 1, py=py[R[:, 4], R[:, 5] // 8], group=group,
                w_die=d[tile], w_x=x[tile], w_y=y[tile], w_to=to >> 30, w_half=wh, w_port=wp, w_word=S.place(z, b) << 4 | to & 15, w_px=wp % 8 + 1, w_py=py[wh, wp // 8], cycles=np.int64(cycles))


def size(e, f):
    """bytes that a tile reads, roughly: to find the record that reads the most"""
    if e["kind"] == "tile_mat": return f["outs"] * (f["beats1"] + 1) * 64
    return ((f["top"] << f["unit"]) * f["kesize"] * (0.5625 if f["kconv"] else 1) + f.get("win", 0) * f.get("wesize", 0)) * 64 * (1 << f["chains"])


def pick(t, what):
    if what.isdigit(): return int(what)
    kind = dict(att="tile_att", mat="tile_mat")[what]
    c = [(size(e, dict(fields(e), top=e["f"].get("top", 0), win=e["f"].get("win", 0) * e["f"].get("srcb", 0), wesize=e["f"].get("wesize", 0))), -i) for i, e in enumerate(t.entries) if e["kind"] == kind and e["layer"] < len(t.kinds)]
    return -max(c)[1]


def main(model, what, out=None):
    import mkchip
    context = int(os.environ.get("CONTEXT", 114400))
    t = mkchip.make(model, context, int(os.environ.get("WAVES", 2)), 24)
    i = pick(t, what)
    e, s = t.entries[i], record(t, i, context, int(os.environ.get("SEED", 1)))
    tiles = np.unique(s["die"] << 9 | s["y"] << 4 | s["x"])
    reads = np.unique(np.stack([s["die"], s["half"], s["port"], s["word"]]), axis=1)
    load = np.bincount(reads[0] << 5 | reads[1] << 4 | reads[2], minlength=64)
    print(f"{model}, record {i}: {e['kind']}, layer {e['layer']} ({t.kinds[e['layer']]}), wave {e['wave']}; {len(tiles)} of 128 tiles at work; {int(s['cycles'])} cycles in a tile")
    for k, name in enumerate(KINDS):
        on = s["kind"] == k
        if on.any(): print(f"   {name:9s} {int(on.sum()) // len(tiles)} words into a tile, {len(np.unique(np.stack([s['die'][on], s['half'][on], s['port'][on], s['word'][on]]), axis=1).T)} out of the ports of the package, {int(s['group'][on].max())} tiles ask together at most")
    w = np.bincount(s["w_to"] << 5 | s["w_half"] << 4 | s["w_port"], minlength=64)
    print(f"   a port gives {256 * load[load > 0].mean():.0f} B on average, the busiest {256 * load.max()} B: {256 * load.max() / s['cycles']:.0f} GB/s at the pace of the tiles; it takes {256 * w.mean():.0f} B of results, {float((s['w_to'] != s['w_die']).mean()):.0%} of them from the other die")
    if out: np.savez_compressed(out, **{k: np.asarray(v, np.int32 if k != "cycles" else np.int64) for k, v in s.items()}); print("   written:", len(s["die"]), "reads,", len(s["w_die"]), "writes")


if __name__ == "__main__": main(*sys.argv[1:])
