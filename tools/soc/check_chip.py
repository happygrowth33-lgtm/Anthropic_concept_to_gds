#!/usr/bin/env python3
"""The checks of check_table.py for the tables of mkchip.py (product size): all records, every place of the working memory of both dies, every token.

  python tools/soc/check_chip.py minimax-m4 --context 114400 --waves 2 --layers 6

Beside the small die there are scans, attention over chosen units and windows, two dies, two halves. Programs of the vector tiles are lists of streams: what
they read and write is entered like everything else, but a stream has no name,
so here a wrong region is only noticed by its place, its line, its writer or by numbers that nobody reads. Old entries of the lists and weights have no writer
in a step: of them only the place is looked at (new entries: also who writes and who reads them)."""
import argparse
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rules as U                                                       # noqa: E402
from check_table import Access, Check                                   # noqa: E402
from rules import ceil, line_units                                      # noqa: E402

FLAG = U.STREAM_FLAG


class Chip(Check):
    big = True

    def __init__(s, t):
        super().__init__(t)
        z = s.z
        s.alive_slot = np.zeros(z.sets * z.slot_set + t.q, bool)
        for a, n in t.first: s.alive_slot[a * t.q:(a + n) * t.q] = True
        s.requests = {r for a, n in t.first for r in range(a, a + n)}
        s.list_no = {}                                                  # list (koff) or ring (foff) -> number
        for i in range(s.n):
            if s.kind[i] == "vec_run" and U.PROG_AT[s.f[i]["prog"]] not in ("embed", "sample"):
                for a in U.unpack_streams(t.par[s.par_at(i)])["streams"]:
                    if a["flags"] & (FLAG["list"] | FLAG["ring"]) and a["flags"] & FLAG["write"]: s.list_no.setdefault((a["flags"] & FLAG["ring"], a["base"]),
                            len(s.list_no))
        s.expert_layers = {l: i for i, l in enumerate(l for l, k in enumerate(t.kinds) if t.ops[k]["experts"])}

    def lives(s, v): return s.alive_slot[s.z.slot(v)]
    def with_experts(s, l): return s.expert_layers.get(l, -1)
    def lists(s): return max(1, len(s.list_no))
    def soonest(s, i):
        import table_time as T
        if not hasattr(s.t, "deps_of"): T.prepare(s.t)
        d = s.t.deps_of[i]
        return int(T.soonest(s.t, d) * 1e3) if d else 0

    def act_step(s): return ceil(s.t.D, 128) * (1 + s.t.consts["digits"])

    def asked(s):
        """attention and scans against the model file: size of a head and of an entry, which entries a token looks at, and whose entries and lists they are"""
        t, layer, lg, scale, made = s.t, s.t.model["layer"], lambda v: v.bit_length() - 1, {}, {}
        for i in range(s.n):                                            # who writes entries: {(ring or list, place): (layer, units of an entry)}
            if s.kind[i] == "vec_run" and U.PROG_AT[s.f[i]["prog"]] not in ("embed", "sample"):
                for a in U.unpack_streams(t.par[s.par_at(i)])["streams"]:
                    if a["flags"] & (FLAG["list"] | FLAG["ring"]) and a["flags"] & FLAG["write"]:
                        made.setdefault((a["flags"] & FLAG["ring"], a["base"]), set()).add((t.entries[i]["layer"], a["size"]))
        for i, f in enumerate(s.f):
            if s.kind[i] not in ("tile_att", "tile_scan"): continue
            l = t.entries[i]["layer"]
            a, x = layer[t.kinds[l]]["attention"], layer[t.kinds[l]].get("index")
            last = lambda ok: next((j for j in range(l, -1, -1) if ok(layer[t.kinds[j]])), None)      # the newest layer that does this, up to this one
            own = lambda j, ring, at: {k for k, _ in made.get((ring, at), ())} == {j}
            if s.kind[i] == "tile_att":
                r = {y["from"]: y for y in a["reads"]}
                w, c = r.get("window"), r.get("select")
                want = dict(hg1=a["heads"] - 1, q1=t.q - 1, beats1=a["key"] // 64 - 1, outs=a["value"], kesize=a["stored"] // 64,
                        voff=(a["stored"] - a["value"]) // 64,
                        causal=1, srcb=int(w is not None), srca=int(c is not None), chosen=int(c is not None))
                if w:
                    want.update(win=w["count"], wesize=a["stored"] // 64)
                    if 1 << f["wring"] < w["count"] + t.q: s.bad(i, "the ring does not hold the window and the tokens of a step")
                    if made.get((FLAG["ring"], f["foff"])) != {(l, f["wesize"])}: s.bad(i, "its window is not the ring of its own layer")
                    if any(f["foff"] < at < f["foff"] + max(1, (f["wesize"] << f["wring"]) // 64) for ring, at in made if ring): s.bad(i,
                            "its ring runs into the next one")
                if c:
                    packed = lambda m: "compress" in m["attention"]     # some layers make new, smaller entries, the others read those of the last one
                    j = last(packed) if any(packed(layer[k]) for k in t.kinds) else l
                    unit = c.get("unit", 1)
                    want.update(top=c["count"] // unit, unit=lg(unit), kevery=lg(layer[t.kinds[j]]["attention"].get("compress", 1)),
                            kconv=int(t.model["formats"]["kv"] == "fp4_16"))
                    if not own(j, 0, f["koff"]): s.bad(i, f"its entries are not those of layer {j}")
                    y = s.alive(i, f["list"])
                    if y is not None and (y["name"], y["layer"]) != ("lists", last(lambda m: "index" in m)): s.bad(i,
                            f"its list of entries is {y['name']} of layer {y['layer']}")
                if scale.setdefault((l, a["key"]), (f["c"], f["k"], f["rexp"])) != (f["c"], f["k"], f["rexp"]): s.bad(i,
                        "another scale than the records of its layer before")
            else:
                top, j = x["score"] == "max" if "score" in x else False, l if x.get("own",
                        True) else last(lambda m: m.get("index", {}).get("own", "index" in m))
                want = dict(hg1=x["heads"] - 1, q1=t.q - 1, beats1=x["dim"] // 64 - 1, k1=x["top"] - 1, max=int(top), first=int(top), win=2 if top else 1,
                        kevery=lg(x["every"]),
                        kconv=1 if x["fmt"] == "fp4_16" else 2, unit=lg(max(1, x["unit"] // x["every"])), limlg=lg(x["limit"] - 1) + 1 if x.get("limit") else 0)
                if not own(j, 0, f["koff"]): s.bad(i, f"its keys are not those of layer {j}")
            for n, v in want.items():
                if f[n] != v: s.bad(i, f"{n} is {f[n]}, the model file says {v}")

    # ------------------------------------------------------------------------------------------------------- reads and writes
    def vec_run(s, i, f):
        z, t = s.z, s.t
        prog, tok, flags, par, at = U.unpack_args(f)
        if prog in ("embed", "sample"): return super().vec_run(i, f)
        if tok[3] == 0 or tok[2] >= tok[3] or tok[0] + tok[1] > z.sets or not tok[1]: raise ValueError(f"no tokens: {tok}")
        if par not in t.par: raise ValueError(f"no parameter block at {par}")
        c, n = U.unpack_streams(t.par[par]), 1 << z.low
        single = flags & U.FLAG["single"]
        m, v, who = [], [], []
        for d in range(z.D):
            for x in range(z.vecs):
                g = U.groups_of(z, (tok[0], tok[1], 0, 1) if single else tok, d, x)
                hh, vv = np.repeat([h for h, _ in g], n), (np.array([a for _, a in g])[:, None] + np.arange(n)).ravel()
                if single: on = np.flatnonzero(s.lives(vv))[tok[2]::tok[3]]; hh, vv = hh[on], vv[on]
                m.append(d * z.H + hh); v.append(vv); who.append(np.full(len(vv), d * z.vecs + x))
        m, v, who = map(np.concatenate, (m, v, who))
        out, live = [], s.lives(v)
        out.append(Access("parameters", np.arange(z.D) * z.H, np.full(z.D, par), 4, None, None, None, names="par"))
        for a in c["streams"]:
            w = bool(a["flags"] & FLAG["write"])
            if a["flags"] & (FLAG["list"] | FLAG["ring"]):
                if w: out.append(Access("new entries", m[live], s.list_no[a["flags"] & FLAG["ring"], a["base"]] * z.lines + v[live], 1, None, who[live], "kv",
                        write=True))
                continue                                                # read before: the old content of the 256-byte words that change
            r = s.alive(i, a["base"] + int(v[0]) * a["tstep"]) if len(v) else None
            e4 = r is not None and r.get("fmt") == "e4m3"
            ok = slice(None) if w or single or prog != "norm" and not e4 else live      # results of the attention stand only in lines of living requests
            for dd in range(z.D) if w and a["flags"] & FLAG["both"] else [None]:
                for k in range(a["pieces"]):
                    out.append(Access("written" if w else "read", (m if dd is None else dd * z.H + m % z.H)[ok],
                            (a["base"] + v * a["tstep"] + k * a["lstep"])[ok], a["size"] if a["tstep"] < 4 else U.up(a["size"], 4), v[ok], who[ok], None,
                            write=w, whole=w and a["tstep"] >= 4))
        if c["act"]:
            A = s.act_step()
            if c["act"] != A: s.bad(i, f"{c['act']} words of activations per token, the engine reads {A}")
            T = z.token(m % z.H, v)
            if T.max() * A + A > z.act_words: raise ValueError(f"activations up to word {T.max() * A + A}, the store has {z.act_words}")
            out.append(Access("activations", 0, T * A, A, None, who, "act", write=True))
        return out

    def tile_mat(s, i, f):
        out = []
        for x in super().tile_mat(i, f):
            if x.what == "operands" and f["xshare"] == 0:               # all shares of a rectangle read the same: once per set and row is enough
                _, first = np.unique(x.m * (1 << 40) + x.a, return_index=True)
                x.a, x.m, x.v, x.who = x.a[first], x.m[first], x.v[first], x.who[first]
            out.append(x)
        return out

    def new_entries(s, i, ring, base, d, rho, tau):
        """entries of this step that the token tau of request rho may look at: its own and those before it"""
        if (ring, base) not in s.list_no: s.bad(i, f"no record of this step writes entries into the {'ring' if ring else 'list'} at {base}"); return []
        return [s.list_no[ring, base] * s.z.lines + int(s.z.line(d, rho * s.t.q + k)) for k in range(tau + 1)]

    def tile_att(s, i, f):
        z, t, out = s.z, s.t, []
        if not (f["srca"] or f["srcb"]): s.bad(i, "attention without entries"); return []
        kb, vb = line_units(f["beats1"] + 1), f["tstep"] // (f["hg1"] + 1)
        if vb * 64 < f["outs"]: s.bad(i, "results are longer than their place")
        for d, h in s.halves():
            qs, ls, ks = [], [], []
            for _, c, p, _, _ in [x for x in z.tile_nodes(d) if x[0] == h]:
                for ch in z.att_share(f, d, c, p, lambda n: n in s.requests):
                    on = ch["head"] >= 0
                    if not on.any(): continue
                    v, j, who, tau = ch["line"][on], ch["head"][on], (d * z.H + h) * z.tiles + p * z.cols + c, int(ch["tau"][on].max())
                    if f["chosen"] and len(set(v.tolist())) > 1: s.bad(i, "a chain with a list of its own serves several tokens")
                    qs.append((v, j, np.full(len(v), who)))
                    if f["srca"]: ls.append((f["list"] + v[0] * f["listep"], v[0], who))
                    for src, ring, base in (("srca", 0, f["koff"]), ("srcb", FLAG["ring"], f["foff"])):
                        if f[src]: ks += [(a, who) for a in s.new_entries(i, ring, base, d, ch["rho"], tau)]
            if not qs: continue
            v, j, who = map(np.concatenate, zip(*qs))
            m = d * z.H + h
            out.append(Access("queries", m, f["qbase"] + v * f["qstep"] + j * kb, f["beats1"] + 1, v, who, "e4m3", names="query"))
            for dd in range(z.D) if f["both"] else [d]:
                out.append(Access("results", dd * z.H + h, f["dest"] + v * f["tstep"] + j * vb, vb, v, who, "e4m3" if f["e4"] else "bf16", names="o",
                        write=True, whole=vb % 4 == 0))
            if ls:
                a, w, x = np.array(ls, np.int64).T
                out.append(Access("list", m, a, ceil(f["top"] * 8, 64), w, x, "items", names="lists"))
            a, x = np.array(ks, np.int64).T
            out.append(Access("entries", m, a, 1, None, x, "kv"))
        if not out: s.bad(i, "no chain has anything to do")
        return out

    def tile_scan(s, i, f):
        z, t, out = s.z, s.t, []
        q, P, Tg, H, beats = f["q1"] + 1, f["p1"] + 1, f["tg1"] + 1, f["hg1"] + 1, f["beats1"] + 1
        Tq, n1 = ceil(q, Tg), ceil((f["k1"] + 1) * 8, 64)
        if not f["merge"] and Tq * H * beats > 512: s.bad(i, "more queries than the tile holds")
        if (Tq << f["glg"]) * (f["k1"] + 1) > 16384: s.bad(i, "more items than the tile holds")
        if f["gx"] or f["gy"]: s.bad(i, "a scan has rectangles of one tile")
        for d, h in s.halves():
            row, ks, m = [], [], d * z.H + h
            for tile in range(z.tiles):
                n = f["nfirst"] + tile
                x, part = (n, 0) if f["merge"] else divmod(n, P)
                rho, g = divmod(x, Tg)
                if rho not in s.requests: continue
                for tau in range(g * Tq, min(q, g * Tq + Tq)): row.append((int(z.line(d, rho * q + tau)), part, m * z.tiles + tile))
                if not f["merge"]: ks += [(a, m * z.tiles + tile) for a in s.new_entries(i, 0, f["koff"], d, rho, min(q, g * Tq + Tq) - 1)]
            if not row: continue
            v, part, who = np.array(row, np.int64).T
            if f["merge"]:
                for k in range(P): out.append(Access("lists of the parts", m, f["qbase"] + v * f["qstep"] + k * f["sstep"], n1, v, who, "items",
                        names="lists_p"))
            else:
                out.append(Access("queries", m, f["qbase"] + v * f["qstep"], H * line_units(beats), v, who, "e4m3", names="query_i"))
                a, x = np.array(ks, np.int64).T
                out.append(Access("entries", m, a, 1, None, x, "kv"))
            out.append(Access("list", m, f["dest"] + v * f["tstep"] + part * f["lstep"], f["tstep"], v, who, "items", names="lists", write=True,
                    whole=f["tstep"] % 4 == 0))
        if not out: s.bad(i, "no tile has anything to do")
        return out


def main():
    import mkchip
    a = argparse.ArgumentParser()
    a.add_argument("model")
    a.add_argument("--context", type=int, default=114400)
    a.add_argument("--waves", type=int, default=1)
    a.add_argument("--layers", type=int)
    a.add_argument("--kinds", action="store_true", help="one layer of every kind of the model instead of the first ones")
    a.add_argument("--no-memory", action="store_true", help="records, order, counters and places of the plan only: for whole tables")
    a.add_argument("--low-end", action="store_true", help="with the proposed field for the first set of a wave")
    a = a.parse_args()
    t0 = time.time()
    t = mkchip.make(a.model, a.context, a.waves, "kinds" if a.kinds else a.layers, low_end=a.low_end)
    t1 = time.time()
    c = Chip(t)
    out = c.run(not a.no_memory)
    for x in out[:12]: print("  ", x)
    print(f"{a.model}, {a.context} tokens, {len(t.waves)} waves, {len(t.kinds)} layers{" (one of every kind: " + " ".join(t.kinds) + ")" if a.kinds else ""}{', field slow' if a.low_end else ''}: {len(t.entries)} records, {'accepted' if not out else f'REFUSED, {len(out)} faults'}{' (without the working memory)' if a.no_memory else ''}, largest sum of a counter per step {max(x[-1][1] for x in c.sums.values())}, farthest from a value {c.far} (made in {t1 - t0:.1f} s, checked in {time.time() - t1:.1f} s)")
    return bool(out)


if __name__ == "__main__": sys.exit(main())
