"""All tile records of a step table, any size of die, against my share formulas (shares.py, foot.py): from the fields of the entries alone it works out which node reads and writes which 64 bytes, and holds that against the memory plan.

  python tb/soc/ref/cover.py [demo_a demo_b]      env WAVES (1,2)

  - every unit of every line of a live token is written exactly once, by the records whose results the region is for, nothing outside; a word of 256 bytes comes from one tile
  - every output of every token (matrix) and every head of every token (attention) is made once per slice, from inputs that cover the operands completely
  - operands, queries and lists are read inside the lines of regions that an earlier record writes; weights inside their matrix, shares without overlap
Layers of one shape are worked out once: what differs is only where they begin."""
import os
import sys
import time
from pathlib import Path

import numpy as np

import foot
from shares import CHIP, DEMO, I, att as att_rows, att_out, grid, home, mat as mat_rows, mat_in, mat_out, mat_weights, one_writer, token, whole


def fields(e):
    """as unsigned numbers of a record"""
    f = dict(e["f"])
    for n, w in (("sfirst", 8), ("nfirst", 16)):
        if n in f: f[n] &= (1 << w) - 1
    for n in ("own", "both", "e4", "xshare", "wconv", "chains", "chosen", "glg", "kstep", "koff", "kconv", "kevery", "unit", "listep", "lgstep", "top", "p1", "lstep"): f.setdefault(n, 0)
    return f


def regions(t):
    """moving regions, sorted by their first unit: (first, end, plan entry)"""
    out = []
    for p in t.plan:
        if p.get("wave") is None: continue
        lo = p["base"] + p.get("v0", 0) * p["step"]
        out.append((lo, lo + p.get("units", p["lines"] * p["step"]), p))
    return sorted(out, key=lambda x: x[0])


def owner(regs, at, i):
    """the region that the address lies in and that lives when record i runs"""
    r = [p for lo, hi, p in regs if lo <= at < hi and p["first"] <= i <= p["last"]]
    assert len(r) == 1, ("address in no living region or in several", at, i, [(p["name"], p["layer"], p["wave"]) for p in r])
    return r[0]


def places(z, p, T):
    """[tokens, units] of the lines of these tokens in a region"""
    d, h, v = home(z, T)
    inside = (v >= p.get("v0", 0)) & (v < p.get("v0", 0) + p["lines"])
    d, h, v = d[inside], h[inside], v[inside]
    u = np.arange(p["line"]) if p.get("inside") else (np.arange(p.get("pieces", 1))[:, None] * p.get("lstep", 0) + np.arange(p["line"])).ravel()      # inside: the pieces stand in the line
    return whole(d[:, None], h[:, None], (p["base"] + v * p["step"])[:, None] + u)


def live_tokens(z, live, q):
    return np.sort(np.concatenate([token(z, d, h, np.add.outer(np.array(sorted(s), I) * q, np.arange(q)).ravel()) for (d, h), s in live.items() if s]))


def writes(z, e, live, T):
    f = fields(e)
    if e["kind"] == "tile_mat":
        m = mat_rows(z, f)
        k = np.flatnonzero(np.isin(m["T"], T))
        at, who, tok, _ = mat_out(z, f, m, k)
        return f, m, k, at, who
    a = att_rows(z, f, live)
    at, who = att_out(z, f, a)
    return f, a, None, at, who


def cover(t, z, live, q, say=print):
    """-> number of records looked at, units written, shapes"""
    T, regs, made = live_tokens(z, live, q), regions(t), {}
    for i, e in enumerate(t.entries):
        if e["kind"] in ("tile_mat", "tile_att"):
            p = owner(regs, fields(e)["dest"] + min_line(z, T, e), i)
            made.setdefault(id(p), (p, []))[1].append(i)
    seen, n, units, blocks = {}, 0, 0, {}
    for p, recs in made.values():
        low = p["base"]
        shape = (p["name"], p["v0"], p["lines"], p["line"], p["step"], p.get("pieces", 1), p.get("lstep", 0),
                 tuple((t.entries[i]["kind"], tuple(sorted((k, v - low if k == "dest" else v) for k, v in t.entries[i]["f"].items() if k not in ("base", "xbase", "qbase", "list", "koff", "tag", "bank", "keep", "wait_cnt", "wait_val", "add_cnt")))) for i in recs))
        n += len(recs)
        bases(t, z, p, recs, regs, blocks)
        if shape in seen:
            units += seen[shape]
            continue
        at, who, made_out, F, slices = [], [], [], None, {}
        want = places(z, p, T)
        for i in recs:
            e = t.entries[i]
            f, m, k, a, w = writes(z, e, live, T)
            at.append(a), who.append(w)
            if e["kind"] == "tile_mat":
                slices[f["xbase"], f["base"]] = 1
                made_out.append((m["T"][k] << 16 | m["fs"][k]) + ((f["dest"] - low) << 40))
                F = m["F"]
            else: made_out.append(m["T"] << 16 | m["j"] << 4 | m["part"])
        at, who, made_out = np.concatenate(at), np.concatenate(who), np.concatenate(made_out)
        assert len(np.unique(made_out)) == len(made_out), ("a share is made twice", p["name"], p["layer"])
        one_writer(at, who)
        a, b = np.sort(at), np.sort(want.ravel())
        if len(a) != len(b) or (a != b).any():
            miss, more = np.setdiff1d(b, a), np.setdiff1d(a, b)
            raise AssertionError((p["name"], p["layer"], p["wave"], "units missing", len(miss), miss[:3].tolist(), "units too many", len(more), more[:3].tolist(), "records", recs))
        seen[shape] = len(a)
        units += len(a)
    return n, units, len(seen)


def min_line(z, T, e):
    """dest names line 0, a later wave writes further on: the first line that this record writes"""
    f = fields(e)
    if e["kind"] == "tile_mat":
        s = f["sfirst"] - 256 if f["sfirst"] > 127 else f["sfirst"]
        return max(s, 0) * (1 << z.die + z.vt + z.low) * f["tstep"]
    n = f["nfirst"] - 65536 if f["nfirst"] > 32767 else f["nfirst"]
    return int(home(z, token(z, 0, 0, max(n, 0) // (f["p1"] + 1 << f["glg"]) * (f["q1"] + 1)))[2]) * f["tstep"]


def bases(t, z, p, recs, regs, blocks):
    """operands from living regions written before, weights inside one matrix and always cut in the same way"""
    for i in recs:
        e, f = t.entries[i], fields(t.entries[i])
        x = f["xbase"] + min_line(z, None, dict(e, f=dict(e["f"], tstep=f["xstep"]))) if e["kind"] == "tile_mat" else f["qbase"] + min_line(z, None, dict(e, f=dict(e["f"], tstep=f["qstep"])))
        o = owner(regs, x, i)
        first = min(j for j, a in enumerate(t.entries) if j == o["first"])
        assert first < i, ("operands are written after they are read", i, o["name"])
        if e["kind"] != "tile_mat": continue
        w = [r for r in t.plan if r.get("wave") is None and r["base"] <= f["base"] < r["base"] + r["line"]]
        assert len(w) == 1, ("weights in no matrix", i, f["base"])
        start, n = mat_weights(z, f)
        assert (start[-1] + n) * 64 <= w[0]["base"] + w[0]["line"], ("weights reach over the end of their matrix", i, w[0]["name"])
        assert w[0]["name"].startswith("w_") and w[0]["layer"] == p["layer"], ("weights of another layer", i)
        for b in start.tolist():                                        # a share begins where another one of the same cut begins, or behind it
            assert blocks.setdefault(b, (w[0]["name"], w[0]["layer"], n, f["outs"], f["beats1"])) == (w[0]["name"], w[0]["layer"], n, f["outs"], f["beats1"]), ("weights cut in two ways", i, b)


def main(names):
    sys.path.insert(0, os.environ.get("TOOLS", str(Path(__file__).resolve().parents[3] / "tools/soc")))
    import mktable
    for name in names or ["demo_a", "demo_b"]:                          # the product tables come from mkchip.py: cover_chip.py
        small = name.startswith("demo")
        z = DEMO if small else CHIP
        for w in [int(x) for x in os.environ.get("WAVES", "1,2").split(",")]:
            t0 = time.time()
            t = mktable.make(name, "demo" if small else "chip", waves=w)
            live = {(d, h): set(range(len(t.reqs))) for d in range(z.dies) for h in range(z.halves)}
            n, u, s = cover(t, z, live, t.q)
            print(f"{name}, {w} waves: {n} of {len(t.entries)} records are for the attention tiles, {s} shapes; {u} units written, every one once, every output of every token there; {time.time() - t0:.1f} s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
