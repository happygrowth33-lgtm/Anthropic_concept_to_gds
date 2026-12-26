"""Which places in memory a record of a tile or of the expert engine reads and writes: my share formulas (shares.py) for whole records, as sorted lists that can be compared with those of tools/soc/soc_ref.py and played against the counters (order.py).

A list is an array [n, 2] of (node, place): node = die << 9 | y << 4 | x, place = unit of 64 bytes | half << 31 | die << 32. Every line stands for one unit that one node reads or writes, whatever number of its rows want it.
  mat(z, f, live)              one tile_mat: dict(read operands, weights, write)        live: token numbers of the step
  att(z, f, live, table, lists)  one tile_att: dict(query, items, entries, write)       live: (die, half) -> requests; table: (die, half, request) -> dict(base, cap, len); lists: token number -> units
  layer(z, f, picks)           one eng_layer: sums that one adapter writes              picks: token number -> stacks with a choice
Tokens that are not alive: a matrix works on whole sets, so a tile writes lines of dead tokens too; `live` = None means all tokens of the sets."""
import numpy as np

from shares import CHIP, DEMO, I, att as att_rows, att_out, grid, home, mat as mat_rows, mat_in, mat_out, mat_weights, signed, step4, token, whole


def nodes(z):
    """tile number of shares.grid -> node"""
    d, h, c, p = grid(z)
    return d << 9 | (p + 1 + 7 * h) << 4 | c + 1


def lines(node, at):
    """pairs once each, sorted"""
    node, at = np.broadcast_arrays(np.asarray(node, I), np.asarray(at, I))
    k = np.unique(node.ravel() << 40 | at.ravel())
    return np.stack([k >> 40, k & (1 << 40) - 1], 1)


def mat(z, f, live=None):
    f = dict(own=0, both=0, e4=0, xshare=0, wconv=0, rexp=0, **{k: v for k, v in f.items()}) if "own" not in f else f
    m, who = mat_rows(z, f), nodes(z)
    keep = slice(None) if live is None else np.flatnonzero(np.isin(m["T"], np.asarray(sorted(live), I)))
    x = mat_in(z, f, m, keep)
    out = mat_out(z, f, m, keep)
    first, n = mat_weights(z, f)
    t, i = np.unique(m["tile"], return_index=True)                      # weights: own half, blocks of the place in the rectangle
    d, h, mi = m["d"][i], m["h"][i], m["mi"][i]
    size = f["outs"] * (f["beats1"] + 1) if f["wconv"] == 0 else n * 64
    w = whole(d[:, None], h[:, None], first[mi][:, None] * 64 + np.arange(size))
    return dict(operands=lines(who[m["tile"][keep]][:, None], x), weights=lines(who[t][:, None], w), write=lines(who[out[1]], out[0]), blocks=n)


def att(z, f, live, table, lists, top=None):
    """Forms of the tile of today: C chains, entries of kesize units, source A as a whole list or as chosen units of 2**unit entries."""
    a, who = att_rows(z, f, live), nodes(z)
    kb = step4(f["beats1"] + 1)
    _, _, v = home(z, a["T"])
    q = whole(a["d"][:, None], a["h"][:, None], (f["qbase"] + v * f["qstep"] + a["j"] * kb)[:, None] + np.arange(f["beats1"] + 1))
    out = att_out(z, f, a)
    items, ents = [], []
    key = np.unique(a["tile"] << 32 | a["T"] << 8 | a["g"]) if f["chosen"] else np.unique(a["tile"] << 32 | a["rho"] << 8 | a["g"])
    d, h, _, _ = grid(z)
    for k in key:
        t, g = int(k >> 32), int(k & 255)
        D, H = int(d[t]), int(h[t])
        if f["chosen"]:
            T = int(k >> 8 & 0xFFFFFF)
            rho = int(a["rho"][np.flatnonzero((a["T"] == T) & (a["tile"] == t))[0]])
            at = f["list"] + int(home(z, T)[2]) * f["listep"] + 4 * g * f["lgstep"]
            n = f["top"]
            items.append((np.full(-(-n // 8), who[t]), whole(D, H, at + np.arange(-(-n // 8)))))
            units = np.asarray(lists[T][:n], I)
            e = (units[:, None] << f["unit"]) + np.arange(1 << f["unit"])
        else:
            rho = int(k >> 8 & 0xFFFFFF)
            r = table[D, H, rho]
            e = np.arange((r["len"] + f["q1"] + 1) >> f["kevery"])
        r = table[D, H, rho]
        b = r["base"] + (f["koff"] + g * f["kstep"]) * r["cap"]
        assert f["kconv"] == 0, "entries without conversion only"
        u = b * 64 + e.ravel()[:, None] * f["kesize"] + np.arange(f["kesize"])
        ents.append((np.full(u.size, who[t]), whole(D, H, u).ravel()))
    cat = lambda p: lines(np.concatenate([x for x, _ in p]), np.concatenate([y for _, y in p])) if p else np.zeros((0, 2), I)
    return dict(query=lines(who[a["tile"]][:, None], q), items=cat(items), entries=cat(ents), write=lines(who[out[1]], out[0]))


def layer(z, f, picks, die, stack, groups, node):
    """Sums of one adapter: 32 numbers BF16 = one unit per token with a choice on this stack, group and channel."""
    T = np.array([t for t, s in picks.items() if stack in s], I)
    d, h, v = home(z, T)
    at = f["sbase"] + v * f["sstep"] + stack * f["kstep"]
    u = at[:, None] + np.arange(groups * z.nch)
    return dict(write=lines(node, whole(d[:, None], h[:, None], u)))


def main():
    """Lists of whole matrices and attentions add up to their sizes."""
    from shares import atts, full, mats, tokens
    for z, name, O, inputs, gx, gy, sets in ((CHIP, "W_KV of M4", 256, 7168, 1, 1, 8), (DEMO, "W_Q of A", 2048, 256, 2, 2, 2)):
        T = tokens(z, 32, 8) if z is CHIP else tokens(z, 4, 4)
        w, x, b = 0, 0, 0
        for R in mats(z, O, inputs, gx, gy, sets):
            f = mat(z, R, T)
            w, x, b = w + len(f["write"]), x + len(f["operands"]), b + len(f["weights"]) // 64
        want = len(T) * O * 2 // 64
        assert w == want, (w, want)
        print(f"{name}: {w} units written = {len(T)} tokens x {O} numbers; operands {x} units into the tiles, {b} blocks of weights into the tiles")
    z, q = DEMO, 4
    live = full(z, 4, q)
    table = {(0, 0, r): dict(base=1000 + 64 * r, cap=1, len=33 + r) for r in range(4)}
    lists = {t: [0, 1, 2] for t in range(16)}
    for R in atts(z, 8, 1, q, 4, 1, 2, 2, chosen=1):
        f = dict(R, list=5000, listep=4, lgstep=0, top=3, unit=4, koff=0, kstep=0, kconv=0, kesize=4, kevery=0)
        a = att(z, f, live, table, lists)
        print("attention of A, units:", {k: len(v) for k, v in a.items()})


if __name__ == "__main__":
    main()
