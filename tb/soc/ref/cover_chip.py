"""Step tables at product size (tools/soc/mkchip.py) against my share formulas (shares.py) and against the matrices of the model file: every output of every token and head once, one writer per 256-byte word, all inputs, all weights.

  python tb/soc/ref/cover_chip.py [minimax-m4 deepseek-v4.1-flash]      env WAVES (2), CONTEXT (114400), SLOW (0: records as they are; 1: with the proposed field `slow`), LAYERS

What is looked at, from the fields of the entries and the parameter blocks alone:
  matrix     every share of outputs of every living token once per slice; the slices cover the inputs, the shares the outputs that the model file asks for; every operand was written before, on the die that reads it
  weights    a block of 4 KiB in a half always means the same outputs and inputs, in all records and all waves (the weights stand in memory once); all outputs x inputs are there
  attention  every head of every living token once, all heads, queries and lists written before; no record reaches a request of another wave
  scan       every token once per part, the merge reads all parts
  vectors    every living token of a wave once per program; what a program reads was written before, what it writes stands in a region of its wave
  regions    every unit of every line of a living token written exactly once, a word of 256 bytes by one tile; no two regions that live at the same time share a place, no name twice
A layer is worked out if no layer before it has the same records apart from its places; else it is compared with that one, field by field."""
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]
import shares as S  # noqa: E402
from cover import fields  # noqa: E402
from shares import CHIP, I  # noqa: E402

WRITE, BOTH, PART, LIST, RING = 1, 2, 4, 8, 16


def wanted(m, kind):
    """{name: (inputs, outputs, groups)} of the matrices that work for a token in a layer of this kind, from the model file"""
    D, layer, out = m["model"]["hidden"], m["layer"].get(kind, {}), {}
    if m.get("residual", {}).get("kind") == "hyper": n = m["residual"]["streams"]; out["mix_fn"] = (n * D, n * (n + 2), 1)
    if kind == "head": return {**out, "head": (D, m["model"]["vocab"], 1)}
    a, e, x = layer["attention"], m["moe"], layer.get("index")
    H, r = a["heads"], a.get("q_rank")
    out["kv"] = (D, a["stored"], 1)
    if r: out["q_a"], out["q_b"] = (D, r, 1), (r, H * a["key"], 1)
    else: out["q"] = (D, H * a["key"], 1)
    if a.get("out_rank"): out["o_a"], out["o_b"] = (H * a["value"], a["out_groups"] * a["out_rank"], a["out_groups"]), (a["out_groups"] * a["out_rank"], D, 1)
    else: out["o"] = (H * a["value"], D, 1)
    if x: out["index_q"] = (r or D, x["heads"] * x["dim"], 1)
    if layer.get("ffn"): out["ffn"], out["ffn_d"] = (D, 2 * layer["ffn"], 1), (layer["ffn"], D, 1)
    if layer.get("experts"): out["router"], out["shared"], out["shared_d"] = (D, e["experts"], 1), (D, 2 * e["shared"], 1), (e["shared"], D, 1)
    return out


class Fault(AssertionError): pass


class Cover:
    def __init__(s, t, m, z=CHIP):
        s.t, s.m, s.z, s.q = t, m, z, t.q
        s.moving = sorted((r["base"] + r["v0"] * r["step"], n) for n, r in enumerate(t.plan) if r.get("wave") is not None)
        s.start = np.array([a for a, _ in s.moving], I)
        s.fixed = [r for r in t.plan if r.get("wave") is None]
        s.by = {n: None if r["by"] is None else set(r["by"]) for n, r in enumerate(t.plan)}
        s.longest = max(r["units"] for r in t.plan if r.get("wave") is not None)
        s.live = [{(d, h): set(range(a, a + n)) for d in range(z.dies) for h in range(z.halves)} for a, n in t.first]
        s.T = [np.sort(np.concatenate([S.token(z, d, h, np.add.outer(np.arange(a, a + n) * t.q, np.arange(t.q)).ravel()) for d in range(z.dies) for h in range(z.halves)])) for a, n in t.first]
        s.alive = [np.isin(np.arange(z.sets << z.lg), T) for T in s.T]
        s.faults, s.cuts, s.over = [], {}, {}

    def region(s, at, i, step=None):
        """number of the region with this first unit that belongs to record i; step: of its lines, decides if two regions share the place (a fault, reported by apart())"""
        lo, hi = np.searchsorted(s.start, at - s.longest), np.searchsorted(s.start, at, "right")
        r = [n for a, n in s.moving[lo:hi] if at < a + s.t.plan[n]["units"] and (s.by[n] is None or i in s.by[n])]
        if len(r) > 1 and step is not None: r = [n for n in r if s.t.plan[n]["step"] == step]
        if len(r) != 1: raise Fault(f"record {i}: unit {at} lies in {len(r)} regions of this record")
        return r[0]

    def apart(s):
        """regions that live at the same time never share a place. The sums of the experts do it on purpose: those of a layer are read before the choices of the next one are sent."""
        rs = sorted((a, a + s.t.plan[n]["units"], min(s.by[n]), max(s.by[n]), s.t.plan[n]["key"]) for a, n in s.moving if s.by[n] and s.t.plan[n]["name"] != "sums")
        bad, open_ = [], []
        for x in rs:
            open_ = [y for y in open_ if y[1] > x[0]]
            bad += [(y, x) for y in open_ if y[2] <= x[3] and x[2] <= y[3]]
            open_.append(x)
        if bad:
            (a, b, i, j, k), (c, d, m, n, o) = bad[0]
            s.note(f"{len(bad)} pairs of regions live at the same time in the same place, first: {k} (units {a} to {b - 1}, records {i} to {j}) and {o} (units {c} to {d - 1}, records {m} to {n})")
        keys = [r["key"] for r in s.t.plan]
        if len(set(keys)) != len(keys): s.note(f"{len(keys) - len(set(keys))} names of regions are used twice, first: {next(k for k in keys if keys.count(k) > 1)}")

    def weights(s, base):
        r = [r for r in s.fixed if r["base"] <= base < r["base"] + r["units"] and r["name"].startswith("w_")]
        if len(r) != 1: raise Fault(f"weights at unit {base} lie in no matrix")
        return r[0]

    # ---------------------------------------------------------------------------------------------------- what a layer writes and reads
    def begin(s): s.maps, s.writer, s.means, s.made, s.progs, s.read_from, s.bytes = {}, {}, {}, {}, {}, {}, {}

    def flat(s, n, at):
        """places (die, half, unit) -> index into the map of region n"""
        r = s.t.plan[n]
        x = (at & (1 << 31) - 1) - (r["base"] + r["v0"] * r["step"])
        if len(x) and (x.min() < 0 or x.max() >= r["units"]): raise Fault(f"{r['key']}: {int(((x < 0) | (x >= r['units'])).sum())} units outside the region")
        return (at >> 31) * r["units"] + x

    def write(s, i, n, at, who):
        r = s.t.plan[n]
        if n not in s.maps: s.maps[n], s.writer[n] = np.zeros(4 * r["units"], np.uint8), np.full(r["units"] + 3, -1, np.int32)
        x, m, w = s.flat(n, at), s.maps[n], s.writer[n]
        k = np.bincount(x, minlength=len(m))
        if k.max() > 1: raise Fault(f"record {i}: {int((k > 1).sum())} units of {r['key']} written twice by one record")
        if (m[x] != 0).any(): raise Fault(f"record {i}: {int((m[x] != 0).sum())} units of {r['key']} were written before")
        m[x] = 1
        if r["step"] % 4 and r["line"] % 4: words = ((at & (1 << 31) - 1) >> 2) - (r["base"] + r["v0"] * r["step"] >> 2) + (at >> 31) * (r["units"] + 3 >> 2)
        else: words = x >> 2
        w[words] = who
        if (w[words] != who).any(): raise Fault(f"record {i}: a word of {r['key']} is written by two tiles")

    def read(s, i, n, at, alive):
        """lines of living tokens must have been written on this die"""
        r = s.t.plan[n]
        x = s.flat(n, at)
        s.read_from.setdefault(n, np.zeros(4 * r["units"], bool))[x] = True
        if n not in s.maps:
            if r["layer"] == s.layer: raise Fault(f"record {i} reads {r['key']} before anybody writes it")
            return                                                      # of the layer before: that it was written is looked at there
        bad = alive & (s.maps[n][x] == 0)
        if bad.any(): raise Fault(f"record {i} reads {int(bad.sum())} units of {r['key']} that nobody has written")

    # ---------------------------------------------------------------------------------------------------- records
    def tile_mat(s, i, e, w):
        z, f = s.z, fields(e)
        f["slow"] = e["f"].get("slow", 0)
        m = S.mat(z, f)
        mat, first = s.weights(f["base"]), int(S.home(z, m["T"]).__getitem__(2).min())
        name = mat["name"][2:]
        y, x = s.region(f["dest"] + first * f["tstep"], i, f["tstep"]), s.region(f["xbase"] + first * f["xstep"], i, f["xstep"])
        ry, rx = s.t.plan[y], s.t.plan[x]
        if mat["layer"] != s.layer: raise Fault(f"record {i}: weights of layer {mat['layer']}")
        at, who, T, out = S.mat_out(z, f, m)
        s.write(i, y, at, who)
        a = S.mat_in(z, f, m)
        # which inputs: place of the first operand in the line, counted in 64 numbers
        beats, F = f["beats1"] + 1, m["F"]
        col = (f["xbase"] - rx["base"]) % (rx["step"] if not f["xshare"] else f["xshare"])
        inside = beats if f["xshare"] else min(beats, rx["step"] - col)  # the last slice may read into the next line: these operands meet weights of zero
        if inside < beats: s.over[name] = max(s.over.get(name, 0), beats - inside)
        a = a[:, :inside]
        s.read(i, x, a.ravel(), np.repeat(s.alive[w][m["T"]], a.shape[1]))
        turn = (f["xbase"] - rx["base"]) // (f["xshare"] * F) if f["xshare"] else 0
        # weights: block -> meaning
        b, n = S.mat_weights(z, f)
        N = 1 << f["gx"] + f["gy"]
        for d in range(z.dies):
            for h in range(z.halves):
                for mi in range(N):
                    fs = (h if f["own"] else z.halves * d + h) * N + mi
                    mean = (name, (turn * F + fs) * f["outs"], f["outs"], col, beats)
                    old = s.means.setdefault((d, h, int(b[mi])), (mean, n, i, f["own"]))
                    if old[0] != mean:
                        s.cuts.setdefault(name, [0, set(), f"block {int(b[mi])} of die {d}, half {h} holds (first output, outputs, first operand beat, beats) = {old[0][1:]} for record {old[2]} and {mean[1:]} for record {i}"])
                        s.cuts[name][0] += 1
                        s.cuts[name][1].add(s.layer)
        k = s.made.setdefault((name, w), dict(F=F, outs=f["outs"], col={}, y=y, x=x, own=f["own"], share=f["xshare"], beats=beats, mat=mat, recs=[]))
        if (k["F"], k["outs"], k["y"], k["beats"]) != (F, f["outs"], y, beats): raise Fault(f"record {i}: a matrix cut in two ways within a wave")
        c = k["col"].setdefault((turn, col), np.zeros((z.sets << z.lg, F), np.uint8))
        np.add.at(c, (m["T"], m["fs"]), 1)
        k["recs"].append(i)
        s.bytes[i] = z.dies * z.halves * N * n * 4096

    def note(s, text):
        if text not in s.faults: s.faults.append(text)

    def matrix_done(s, name, w, k):
        """all shares of a matrix of a wave are there"""
        z, want = s.z, s.need.get("mix_fn" if name.startswith("mix") else name)
        inputs, outputs, groups = want or (k["mat"]["inputs"], k["mat"]["outputs"], k["mat"]["groups"])
        turns = sorted({t for t, _ in k["col"]})
        cols = sorted({c for _, c in k["col"]})
        for c in k["col"].values():
            n = c[s.T[w]]
            if (n != 1).any(): raise Fault(f"{name}, wave {w}: {int((n == 0).sum())} shares missing, {int((n > 1).sum())} made twice")
        if cols != [j * k["beats"] for j in range(len(cols))]: raise Fault(f"{name}: slices begin at {cols}, {k['beats']} beats each")
        room, have = len(cols) * k["beats"] * 64, len(turns) * k["F"] * k["outs"]
        rx, run = s.t.plan[k["x"]], k["mat"].get("run")
        per_group = inputs // groups
        if run: per_group = per_group // run[0] * run[1]
        if room < per_group or room - per_group >= k["beats"] * 64: raise Fault(f"{name}: {room} operands per output, the model asks for {per_group}")
        if have < outputs: raise Fault(f"{name}: {have} outputs, the model asks for {outputs}")
        if k["share"] and len(turns) * k["F"] != groups: raise Fault(f"{name}: {len(turns) * k['F']} shares with operands of their own, {groups} groups")
        line = rx["line"] * rx.get("pieces", 1) if not k["share"] else k["share"]
        if room // 64 - line >= k["beats"]: raise Fault(f"{name}: slices reach over the line of the operands ({room // 64} beats, {line} units)")
        return dict(name=name, wave=w, inputs=inputs, outputs=outputs, groups=groups, F=k["F"], outs=k["outs"], slices=len(cols) if s.t.plan[k["y"]].get("slices", 1) == len(cols) else f"{len(cols)}, the plan says {s.t.plan[k['y']].get('slices', 1)}", beats=k["beats"], turns=len(turns), own=k["own"], records=len(k["recs"]), padding=have * room / (outputs * per_group))

    def slices_read(s, n, x):
        """the results of all slices of a matrix must be added: whoever reads a line reads the same outputs of every slice"""
        r = s.t.plan[n]
        k = r.get("slices", 1)
        if k < 2: return
        m = x.reshape(4, -1)
        lines = (np.arange(r["lines"]) * r["step"])[:, None] + np.arange(r["line"])
        got = np.stack([m[:, p * r["lstep"] + lines].any((0, 1)) for p in range(r["pieces"])]).reshape(k, -1)      # slice, units of a line in all its pieces
        if (got != got[0]).any(): raise Fault(f"{r['key']}: {k} slices, but only the results of slices {[j for j in range(k) if got[j].any()]} are read: nobody adds them")

    def tile_att(s, i, e, w):
        z, f = s.z, fields(e)
        a = S.att(z, f, {k: set(range(z.sets << z.lg - z.die - z.half)) for k in s.live[w]})         # as if all requests lived: what it reaches
        reach = {int(x) for x in np.unique(a["rho"])}
        mine = s.live[w][0, 0]
        others = {r for j, l in enumerate(s.live) if j != w for r in l[0, 0]}
        if reach & others: raise Fault(f"record {i}: attention of wave {w} reaches requests {sorted(reach & others)[:4]} of another wave")
        a = S.att(z, f, s.live[w])
        first = int(S.home(z, a["T"])[2].min())
        y, x = s.region(f["dest"] + first * f["tstep"], i), s.region(f["qbase"] + first * f["qstep"], i)
        at, who = S.att_out(z, f, a)
        if f["both"]: at, who = np.concatenate([at, at ^ 1 << 32]), np.concatenate([who, who])
        s.write(i, y, at, who)
        s.read(i, x, S.att_in(z, f, a).ravel(), True)
        if f["chosen"]:
            l = s.region(f["list"] + first * f["listep"], i)
            _, _, v = S.home(z, a["T"])
            n = -(-f["top"] * 8 // 64)
            s.read(i, l, S.whole(a["d"][:, None], a["h"][:, None], (f["list"] + v * f["listep"])[:, None] + np.arange(n)).ravel(), True)
        k = s.made.setdefault(("attention", w), dict(T=[], f=f, recs=[], y=y))
        k["T"].append((a["T"] << 8 | a["j"]) * a["P"] + a["part"]), k["recs"].append(i)

    def attention_done(s, w, k):
        a = s.m["layer"][s.kind]["attention"]
        have = np.sort(np.concatenate(k["T"]))
        want = np.sort(np.add.outer(s.T[w] << 8, np.arange(a["heads"])).ravel())
        if len(have) != len(want) or (have != want).any(): raise Fault(f"attention, wave {w}: {len(np.setdiff1d(want, have))} heads missing, {len(have) - len(np.unique(have))} made twice")
        f = k["f"]
        reads = {r["from"]: r for r in a["reads"]}
        if bool(f["chosen"]) != ("select" in reads) or bool(f["srcb"]) != ("window" in reads): raise Fault("the attention reads other sources than the model says")
        if f["chosen"] and f["top"] << f["unit"] != reads["select"]["count"]: raise Fault(f"{f['top'] << f['unit']} chosen entries, the model reads {reads['select']['count']}")
        if f["srcb"] and f["win"] != reads["window"]["count"]: raise Fault("another window than the model says")
        if (f["beats1"] + 1) * 64 != a["key"] or f["outs"] != a["value"]: raise Fault("another key or value than the model says")
        return dict(name="attention", wave=w, heads=a["heads"], records=len(k["recs"]), tokens=len(s.T[w]))

    def tile_scan(s, i, e, w):
        z, f = s.z, dict(fields(e), merge=e["f"].get("merge", 0))
        everybody = S.scan(z, f, {k: set(range(z.sets << z.lg - z.die - z.half)) for k in s.live[w]})
        others = {r for j, l in enumerate(s.live) if j != w for r in l[0, 0]}
        if set(np.unique(everybody["rho"]).tolist()) & others: raise Fault(f"record {i}: scan of wave {w} reaches requests of another wave")
        a = S.scan(z, f, s.live[w])
        _, _, v = S.home(z, a["T"])
        n = -(-(f["k1"] + 1) * 8 // 64)
        y, x = s.region(f["dest"] + int(v.min()) * f["tstep"], i), s.region(f["qbase"] + int(v.min()) * f["qstep"], i)
        s.write(i, y, S.whole(a["d"][:, None], a["h"][:, None], (f["dest"] + v * f["tstep"] + a["part"] * f["lstep"])[:, None] + np.arange(f["tstep"])).ravel(), np.repeat(a["tile"], f["tstep"]))
        for part in range(a["P"] if f["merge"] else 1):
            u = n if f["merge"] else (f["hg1"] + 1) * S.step4(f["beats1"] + 1)
            s.read(i, x, S.whole(a["d"][:, None], a["h"][:, None], (f["qbase"] + v * f["qstep"] + part * f["sstep"] * f["merge"])[:, None] + np.arange(u)).ravel(), True)
        k = s.made.setdefault(("merge" if f["merge"] else "scan", w), dict(T=[], P=a["P"], f=f, recs=[], y=y))
        k["T"].append(a["T"] * a["P"] + a["part"]), k["recs"].append(i)

    def scan_done(s, what, w, k):
        P = 1 if what == "merge" else k["P"]
        have, want = np.sort(np.concatenate(k["T"])) // (k["P"] if what == "merge" else 1), np.sort(np.add.outer(s.T[w] * P, np.arange(P)).ravel())
        if len(have) != len(want) or (have != want).any(): raise Fault(f"{what}, wave {w}: tokens missing or twice")
        x, f = s.m["layer"][s.kind]["index"], k["f"]
        if (f["hg1"] + 1, (f["beats1"] + 1) * 64, 1 << f["kevery"], (f["k1"] + 1) << f["unit"], bool(f["max"])) != (x["heads"], x["dim"], x["every"], x["top"] * max(1, x["unit"] // x["every"]), x.get("score") == "max"): raise Fault(f"{what}: another index than the model says")
        if P * k["P"] > 1 and what == "scan" and ("merge", w) not in s.made: raise Fault("parts that nobody merges")
        return dict(name=what, wave=w, parts=k["P"], records=len(k["recs"]), tokens=len(s.T[w]))

    def vec_run(s, i, e, w):
        """programs: which vector tile and cluster works for which token; streams from the parameter block"""
        z, a = s.z, e["f"]["args"]
        g = lambda at, n: a >> at & (1 << n) - 1
        first, sets, part, parts, flags, par, prog = g(0, 8), g(8, 8), g(16, 4), g(20, 4), g(24, 8), g(32, 32), e["f"]["prog"]
        T = np.arange(first << z.lg, first + sets << z.lg)
        order = (T >> z.lg) - first << z.half | T >> z.low & (1 << z.half) - 1                       # groups of four tokens of a vector tile, set by set, half by half
        if flags & 4:                                                   # living tokens of a vector tile one by one
            node = T >> z.low + z.half & (1 << z.vt + z.die) - 1
            mine = np.zeros(len(T), bool)
            for x in range(1 << z.vt + z.die):
                on = np.flatnonzero((node == x) & s.alive[w][T])
                on = on[np.lexsort((T[on] & 3, order[on]))]
                mine[on[part::parts]] = True
        else: mine = order % parts == part
        T = T[mine]
        d, h, v = S.home(z, T)
        who = (T >> z.low + z.half & (1 << z.vt + z.die) - 1) * 16 + part
        k = s.progs.setdefault((prog, w, par), dict(n=np.zeros(z.sets << z.lg, np.uint8), parts=parts, recs=[]))
        k["n"][T] += 1
        k["recs"].append(i)
        if prog in s.known: return s.known[prog](i, e, w, T, who)
        x = int.from_bytes(s.t.par[par], "little")
        cut = lambda at, n: x >> at & (1 << n) - 1
        for j in range(cut(96, 8)):
            at = 128 * (j + 1)
            base, tstep, size, pieces, fl, lstep = cut(at, 31), cut(at + 32, 16), cut(at + 48, 16), cut(at + 64, 16), cut(at + 80, 8), cut(at + 96, 31)
            if fl & (LIST | RING) or not len(T): continue
            n = s.region(base + int(v.min()) * tstep, i, tstep)
            u = np.add.outer(np.arange(pieces) * lstep, np.arange(size if tstep < 4 else -(-size // 4) * 4)).ravel()
            for dd in (range(z.dies) if fl & BOTH else [None]):
                p = S.whole((d if dd is None else np.full(len(T), dd))[:, None], h[:, None], (base + v * tstep)[:, None] + u).ravel()
                if fl & WRITE: s.write(i, n, p, np.repeat(who, len(u)))
                else: s.read(i, n, p, np.repeat(s.alive[w][T], len(u)))

    def progs_done(s):
        for (prog, w, par), k in s.progs.items():
            n = k["n"][s.T[w]]
            if (n != 1).any() or len(k["recs"]) != k["parts"]: raise Fault(f"program {prog:x}, wave {w}: {int((n != 1).sum())} living tokens not exactly once, {len(k['recs'])} records of {k['parts']} parts")

    def embed(s, i, e, w, T, who):
        a = e["f"]["args"]
        out = [a >> 64 + 32 * j & 0xFFFFFFFF for j in range(3)][2]
        words = np.frombuffer(s.t.par[a >> 32 & 0xFFFFFFFF][:12], "<i4")
        d, h, v = S.home(s.z, T)
        s.write(i, s.region(out + int(v.min()) * words[2], i), S.whole(d[:, None], h[:, None], (out + v * words[2])[:, None] + np.arange(words[2])).ravel(), np.repeat(who, words[2]))

    def sample(s, i, e, w, T, who): pass                                # reads the logits: looked at in head()

    def eng_layer(s, i, e, w):
        """sums of the experts: a line per token, a piece per stack"""
        f = e["f"]
        n = s.region(f["sbase"], i)
        r, T = s.t.plan[n], np.concatenate(s.T)
        d, h, v = S.home(s.z, np.arange(r["lines"] * s.z.dies * s.z.halves // s.z.dies))
        if r["step"] != f["sstep"] or r["lstep"] != f["kstep"] or r["pieces"] != s.z.dies * s.z.halves: raise Fault("the sums of the stacks do not stand where the plan says")
        T = np.arange((r["v0"] + r["lines"]) << s.z.half)
        d, h, v = S.home(s.z, T)
        for k in range(r["pieces"]): s.write(i, n, S.whole(d[:, None], h[:, None], (f["sbase"] + v * f["sstep"] + k * f["kstep"])[:, None] + np.arange(f["kstep"])).ravel(), np.full(len(T) * f["kstep"], 1000 + k))
        senders = sum(bin(x["xm"]).count("1") * bin(x["ym"]).count("1") * s.z.dies for x in s.recs if x["kind"] == "vec_run" and x["f"]["prog"] == s.route)
        if senders != f["lasts"]: raise Fault(f"record {i}: waits for {f['lasts']} marks, {senders} senders")

    # ---------------------------------------------------------------------------------------------------- all layers
    def shape(s, l, recs):
        """records of a layer without their places: equal for two layers that do the same"""
        out, names = [], {}
        def rel(at, i, v=0, step=None):
            n = s.region(at, i, step)
            r = s.t.plan[n]
            return r["name"], None if r["layer"] is None else r["layer"] - l, r["wave"], at - r["base"], r["step"], r["v0"], r["lines"], r["line"], r.get("pieces", 1), r.get("lstep", 0)
        for i, e in recs:
            f = {k: v for k, v in e["f"].items() if k not in ("tag", "bank", "wait_cnt", "wait_val", "wait2_cnt", "wait2_val", "add_cnt", "page", "layer", "koff", "foff", "signs", "args", "keep")}
            if e["kind"] == "tile_mat":
                g = dict(fields(e), slow=e["f"].get("slow", 0))
                v = max(g["slow"], S.signed(g["sfirst"], 8), 0) << (6 if not g["own"] else 7)
                w = s.weights(f["base"])
                f.update(dest=rel(f["dest"] + v * f["tstep"], i, 0, f["tstep"]), xbase=rel(f["xbase"] + v * f["xstep"], i, 0, f["xstep"]), base=(w["name"], w["layer"] - l, f["base"] - w["base"], w["units"]))
            elif e["kind"] in ("tile_att", "tile_scan"):
                g = fields(e)
                n = S.signed(g["nfirst"], 16) // ((g["p1"] + 1 if not f.get("merge") else 1) * (g["tg1"] + 1 if e["kind"] == "tile_scan" else 1))
                v = int(S.home(s.z, S.token(s.z, 0, 0, n * s.q))[2])
                for k, st in (("dest", "tstep"), ("qbase", "qstep")) + ((("list", "listep"),) if f.get("chosen") else ()): f[k] = rel(f[k] + v * f[st], i, 0, f[st])
            elif e["kind"] == "eng_layer": f.update(sbase=rel(f["sbase"], i), res=0)
            elif e["kind"] == "vec_run":
                a = e["f"]["args"]
                v = (a & 255) << 6
                f["tok"], par = a & 0xFFFFFFFF, a >> 32 & 0xFFFFFFFF
                if e["f"]["prog"] in s.known: f["rest"] = a >> 64
                else:
                    x = int.from_bytes(s.t.par[par], "little")
                    f["nums"] = x & (1 << 128) - 1
                    for j in range(x >> 96 & 255):
                        y = x >> 128 * (j + 1) & (1 << 128) - 1
                        f[f"s{j}"] = (y >> 32, None if y >> 80 & (LIST | RING) else rel((y & (1 << 31) - 1) + v * (y >> 32 & 0xFFFF), i, 0, y >> 32 & 0xFFFF))
            out.append((e["kind"], e["wave"], e["xm"], e["ym"], tuple(sorted(f.items(), key=lambda x: x[0]))))
        return tuple(out)

    def run(s, say=print):
        import rules
        s.known = {rules.ENTRY_POINT["embed"]: s.embed, rules.ENTRY_POINT["sample"]: s.sample}      # numbers of the programs: names of the designer, nothing else
        s.route = rules.ENTRY_POINT["route"]
        layers = {}
        for i, e in enumerate(s.t.entries): layers.setdefault(e["layer"], []).append((i, e))
        seen, rows, done, units = {}, [], 0, 0
        s.apart()
        for l, recs in sorted(layers.items(), key=lambda x: x[0]):
            s.kind = s.t.kinds[l] if l < len(s.t.kinds) else "head"
            key = s.kind, s.shape(l, recs)
            if key in seen: done += len(recs); continue
            s.layer, s.recs, s.need = l, [e for _, e in recs], wanted(s.m, s.kind)
            seen[key] = l
            s.begin()
            before = len(s.faults)
            try:
                for i, e in recs: getattr(s, e["kind"])(i, e, max(0, e["wave"]))
                for (name, w), k in s.made.items():
                    rows.append((l, s.kind, s.attention_done(w, k) if name == "attention" else s.scan_done(name, w, k) if name in ("scan", "merge") else s.matrix_done(name, w, k)))
                s.progs_done()
                mixes = {n for n, _ in s.made if n.startswith("mix")}   # a matrix for every sublayer, with weights of its own; one before the output matrix
                missing = [n for n in s.need if n != "mix_fn" and not any((n, w) in s.made for w in range(len(s.live)))]
                if missing: raise Fault(f"matrices of the model without a record: {missing}")
                if "mix_fn" in s.need and len(mixes) != (1 if s.kind == "head" else 2): s.note(f"{len(mixes)} matrix {sorted(mixes)} mixes the streams in a layer {s.kind}, the model has one for each sublayer")
                for n, m in s.maps.items():                             # every line of a living token is complete
                    r = s.t.plan[n]
                    T = s.T[r["wave"]] if r["wave"] >= 0 else np.concatenate(s.T)
                    d, h, v = S.home(s.z, T)
                    inside = r.get("pieces", 1) == 1 or r["lstep"] < r["line"]      # pieces beside each other in the line (sums of the stacks) or one region behind the other
                    u = np.arange(r["line"]) if inside else np.add.outer(np.arange(r["pieces"]) * r["lstep"], np.arange(r["line"])).ravel()
                    m4 = m.reshape(4, -1)
                    both = [dd for dd in range(2) if m4[2 * dd:2 * dd + 2].any()]
                    x = ((v - r["v0"]) * r["step"])[:, None] + u
                    a, b = m4[(2 * d + h)[:, None], x], m4[(2 * (1 - d) + h)[:, None], x]
                    units += int(m.sum())
                    if not a.all(): raise Fault(f"{r['key']}: {int((a == 0).sum())} units of living tokens never written")
                    if b.any() and not b.all(): raise Fault(f"{r['key']}: the copy on the other die is not complete")
                for n, x in s.read_from.items():
                    r = s.t.plan[n]
                    s.slices_read(n, x)
                    if n not in s.maps: continue
                    idle = s.maps[n].astype(bool) & ~x
                    if idle.any(): s.idle.setdefault(r["name"], 0); s.idle[r["name"]] = max(s.idle[r["name"]], int(idle.sum()))
            except Fault as x: s.note(f"layer {l} ({s.kind}): {x}")
            say(f"   layer {l:2d} ({s.kind}): {len(recs)} records worked out{'' if len(s.faults) == before else ', FAULTS: ' + str(len(s.faults) - before)}", flush=True)
            done += len(recs)
        for name, (n, ls, text) in s.cuts.items(): s.note(f"the weights of `{name}` stand in memory once but the waves read them in two cuts ({n} blocks in layers {sorted(ls)} and all layers like them): {text}")
        return rows, done, units, seen


def main(names):
    import tomllib
    import mkchip
    context, slow, layers = int(os.environ.get("CONTEXT", 114400)), bool(int(os.environ.get("SLOW", 0))), int(os.environ.get("LAYERS", 0)) or None
    bad = 0
    for name in names or ["minimax-m4", "deepseek-v4.1-flash"]:
        m = tomllib.loads((mkchip.MODELS / f"{name}.toml").read_text())
        for w in [int(x) for x in os.environ.get("WAVES", "2").split(",")]:
            t0 = time.process_time()
            t = mkchip.make(name, context, w, layers, low_end=slow)
            c = Cover(t, m)
            c.idle = {}
            print(f"{name}, {context} tokens, {len(t.waves)} waves {t.waves}{', with the field slow' if slow else ''}: {len(t.entries)} records, {len(t.kinds)} layers")
            rows, n, units, seen = c.run()
            for l, k, r in rows: print(f"      layer {l:2d} {k:7s} " + "  ".join(f"{a} {b:.2f}" if isinstance(b, float) else f"{a} {b}" for a, b in r.items()))
            for x in c.faults: print("   FAULT", x)
            bad += len(c.faults)
            print(f"   {n} of {len(t.entries)} records in {len(seen)} different layers; {units} units of 64 bytes written, every one once, a word by one tile; {len(c.faults)} faults; {time.process_time() - t0:.1f} s of processor time", flush=True)
            if c.over: print(f"   units that the last slice reads behind its line, only for weights of zero: {c.over}")
            if c.idle: print(f"   written and not read in the layer itself (units in the package): {c.idle}")
    return bad


if __name__ == "__main__": raise SystemExit(bool(main(sys.argv[1:])))
