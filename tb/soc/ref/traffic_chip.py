"""Bytes at every memory port and the least time of every record of one layer at product size, worked out tile by tile and word by word from the fields of the records (shares.py, stimulus.py).

  python tb/soc/ref/traffic_chip.py MODEL LAYER [out.json]        env WAVES (1), CONTEXT (114400), RING (part of the layer's flash bytes that waits in HBM, from the package simulation), SEED

Words of 256 bytes count once if several tiles take them from one read (weights, operands of a matrix) and once per tile else. The way from the flash through the ring, the results of the experts between their
two parts and their sums are worked out from the model file, spread evenly over the ports. The controller reads 128 bytes per record."""
import json
import os
import sys
import tomllib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]
import shares as S  # noqa: E402
import stimulus as M  # noqa: E402
from cover import fields  # noqa: E402

Z, PORTS = S.CHIP, 64
BPS = {"fp4": .5 + 1 / 8, "bf16": 2, "fp8": 1}


def port(u):
    """places of 64 bytes -> port of the package"""
    u = np.asarray(u, S.I) >> 2
    return (u >> 29 & 3) * 16 + S.port(Z, (u & (1 << 29) - 1) >> 4)


def vector(t, i, alive, choice):
    """a program of the vector tiles -> {stream: bytes per port}, tokens of the busiest cluster, FP32 steps and numbers through the norm unit per token, activations of the package"""
    a, x = t.entries[i]["f"]["args"], None
    g = lambda at, n: a >> at & (1 << n) - 1
    first, sets, part, parts, flags, par = g(0, 8), g(8, 8), g(16, 4), g(20, 4), g(24, 8), g(32, 32)
    T = np.arange(first << Z.lg, first + sets << Z.lg)
    order = (T >> Z.lg) - first << Z.half | T >> Z.low & (1 << Z.half) - 1
    node = T >> Z.low + Z.half & (1 << Z.vt + Z.die) - 1
    if flags & 4:
        mine = np.zeros(len(T), bool)
        for n in range(1 << Z.vt + Z.die):
            on = np.flatnonzero((node == n) & alive[T])
            mine[on[np.lexsort((T[on] & 3, order[on]))][part::parts]] = True
    else: mine = (order % parts == part) & alive[T]
    T, node = T[mine], node[mine]
    d, h, v = S.home(Z, T)
    x = int.from_bytes(t.par[par], "little")
    cut = lambda at, n: x >> at & (1 << n) - 1
    out, crossing = {}, 0.0
    for j in range(cut(96, 8)):
        at = 128 * (j + 1)
        base, tstep, size, pieces, fl, lstep = cut(at, 31), cut(at + 32, 16), cut(at + 48, 16), cut(at + 64, 16), cut(at + 80, 8), cut(at + 96, 31)
        name, much = ("write" if fl & 1 else "read"), 1.0
        if fl & 24:                                                     # an entry of the list of a request: at another place for every request, counted evenly
            out.setdefault("new entries", np.zeros(PORTS)); out["new entries"] += len(T) * size * pieces * 64 / PORTS
            continue
        if fl & 4: name, much = "sums", choice                          # a token has pieces only from the stacks that it chose
        u = np.add.outer(np.arange(pieces) * lstep, np.arange(size)).ravel()
        for dd in ((0, 1) if fl & 2 else (None,)):
            p = port(S.whole((d if dd is None else np.full(len(T), dd))[:, None], h[:, None], (base + v * tstep)[:, None] + u).ravel())
            out.setdefault(name, np.zeros(PORTS)); out[name] += np.bincount(p, minlength=PORTS) * 64 * much
        if fl & 2: crossing += len(T) * size * pieces * 64 / 2
    return out, int(np.bincount(node, minlength=16).max()), cut(32, 32), cut(0, 32), len(T) * cut(64, 16), crossing


def layer(model, l, waves, context, ring, say=print):
    import mkchip
    m = tomllib.loads((mkchip.MODELS / f"{model}.toml").read_text())
    t = mkchip.make(model, context, waves, l + 1)
    names = sorted((r["base"], r["base"] + r["units"], r["name"]) for r in t.plan if r["name"].startswith("w_"))
    alive = np.zeros(Z.sets << Z.lg if hasattr(Z, "sets") else 2048, bool)
    for a, n in t.first:
        for d in range(Z.dies):
            for h in range(Z.halves): alive[S.token(Z, d, h, np.arange(a * t.q, (a + n) * t.q))] = True
    e = m["moe"]
    choice = 1 - .75 ** e["choices"] if "moe" in m else 1
    rows, total = [], {}
    def add(what, by): total[what] = total.get(what, 0) + np.broadcast_to(np.asarray(by, float), (PORTS,))
    for i, r in enumerate(t.entries):
        if r["layer"] != l: continue
        k, f = r["kind"], r["f"]
        add("read: records (controller)", np.eye(PORTS)[0] * 0 + 128 / 4 / 16)
        row = dict(i=i, kind=k, wave=r["wave"])
        if k in ("tile_mat", "tile_att"):
            row["name"] = next(n for a, b, n in names if a <= f["base"] < b) if k == "tile_mat" else "attention"
            s = M.record(t, i, context)
            p = s["die"] * 32 + s["half"] * 16 + s["port"]
            by = {}
            for c, kind in enumerate(M.KINDS):
                on = s["kind"] == c
                if not on.any(): continue
                w = np.stack([p[on], s["word"][on]])
                if k == "tile_mat": w = np.unique(w, axis=1)
                by[kind] = np.bincount(w[0], minlength=PORTS) * 256.0
                add(f"read: {kind}", by[kind])
            wp = np.bincount(s["w_to"] * 32 + s["w_half"] * 16 + s["w_port"], minlength=PORTS) * 256.0
            add("write: results of the tiles", wp)
            tiles = np.unique(s["die"] * 512 + s["y"] * 16 + s["x"])
            row |= dict(tiles=[int(x) for x in tiles], cycles=int(s["cycles"]), load=0 if f.get("keep") else 128 * (f["beats1"] + 1), read=float(sum(x.sum() for x in by.values())), write=float(wp.sum()),
                        cross=float((s["w_to"] != s["w_die"]).sum() * 128.0), busiest=float(max(sum(by.values()) + 0 * wp)))
        elif k == "tile_scan":
            row["name"] = "scan"
            a = S.scan(Z, dict(fields(r), **{x: f.get(x, 0) for x in ("merge", "p1", "tg1", "q1", "nfirst", "hg1")}), {(d, h): set(range(t.first[r["wave"]][0], sum(t.first[r["wave"]]))) for d in range(2) for h in range(2)})
            Hd, beats, P, bank = f.get("hg1", 0) + 1, f["beats1"] + 1, a["P"], {0: 128, 1: 112, 2: 120}[f.get("kconv", 0)]
            keys = -(-context // (1 << f["kevery"]))
            if f.get("merge"): got, put, cyc = len(a["T"]) * P * (f["k1"] + 1) * 8, len(a["T"]) * (f["k1"] + 1) * 8, a["Tq"] * P * (f["k1"] + 1)
            else:
                blocks = -(-keys // bank) * beats * (1 << 12 if bank != 128 else 1 << 13)                  # keys of a request in whole blocks of 4 KiB per beat
                once = len({(int(x), int(y), int(q)) for x, y, q in zip(a["tile"], a["rho"], a["part"])}) / P
                got, put = once * blocks + len(a["T"]) * Hd * beats * 64, len(a["T"]) * (f["k1"] + 1) * 8
                cyc = -(-keys // (P * bank)) * max(a["Tq"] * Hd * beats, 128 * beats)
            add("read: index lists", got / PORTS); add("write: lists of the scan", put / PORTS)
            tl = np.unique(a["tile"])
            row |= dict(tiles=[int(x) for x in tl], cycles=int(cyc), load=128 * beats, read=float(got), write=float(put), cross=0.0)
        elif k == "vec_run":
            by, most, steps, nums, act, cross = vector(t, i, alive & np.isin(np.arange(len(alive)), np.concatenate([S.token(Z, d, h, np.arange(t.first[r["wave"]][0] * t.q, sum(t.first[r["wave"]]) * t.q)) for d in range(2) for h in range(2)])), choice)
            for n, b in by.items(): add({"read": "read: vector tiles", "write": "write: vector tiles", "sums": "read: sums of the experts", "new entries": "write: new entries of the lists"}[n], b)
            rd, wt = (float(sum(b.sum() for n, b in by.items() if n in x)) for x in (("read", "sums"), ("write", "new entries")))
            row |= dict(name="program", unit=f["unit"], most=most, steps=steps, nums=nums, act=act, read=rd, write=wt, cross=cross)
        rows.append(row)
    if e and t.kinds[l] not in ("dense",):
        T = int(alive.sum())
        flash = {"minimax-m4": 96 * (158 + 79), "deepseek-v4.1-flash": 96 * (48 + 24)}[model] * 16384.0    # bytes of a channel per layer: 96 experts, their pages of 4 lanes (docs/design/hbf_channel.md)
        add("write: ring, by the links", flash * ring); add("read: ring, by the engine", flash * ring)
        down = T * e["choices"] * e["input"] * 2 / PORTS                # BF16 results of the second part per token and choice, kept until all choices of a token have come
        add("write: results of the experts", down); add("read: results of the experts", down)
        add("write: sums of the experts", T * 4 * choice * e["input"] * 2 / PORTS)
    return t, rows, total


def main(model, l, out=None):
    waves, context = int(os.environ.get("WAVES", 1)), int(os.environ.get("CONTEXT", 114400))
    ring = float(os.environ.get("RING", {"minimax-m4": .419, "deepseek-v4.1-flash": .404}[model]))
    t, rows, total = layer(model, int(l), waves, context, ring)
    print(f"{model}, layer {l} ({t.kinds[int(l)]}), {context} tokens, {waves} waves, {len(rows)} records, ring {ring}: MB per memory port: mean, smallest, largest; GB of the package")
    for k in sorted(total): print(f"   {k:34s} {total[k].mean() / 1e6:10.4f} {total[k].min() / 1e6:10.4f} {total[k].max() / 1e6:10.4f}   {total[k].sum() / 1e9:8.3f}")
    for w in ("read", "write"):
        a = sum(v for k, v in total.items() if k.startswith(w)); b = sum(v for k, v in total.items() if k.startswith(w) and "ring" not in k)
        print(f"   {w:5s} all together {a.mean() / 1e6:10.3f} {a.min() / 1e6:10.3f} {a.max() / 1e6:10.3f}   {a.sum() / 1e9:8.3f};  without the ring {b.mean() / 1e6:.3f} {b.min() / 1e6:.3f} {b.max() / 1e6:.3f}")
    if out: Path(out).write_text(json.dumps(dict(rows=rows, total={k: list(map(float, v)) for k, v in total.items()})))


if __name__ == "__main__": main(*sys.argv[1:])
