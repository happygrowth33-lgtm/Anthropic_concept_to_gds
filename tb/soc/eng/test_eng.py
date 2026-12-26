"""Scenarios for the engine adapter: what the network sends, what has to come out, and the judgement of a run (network side: ref_adapter.Judge; engine side: here).

With the stand-in of the engine the sums are drawn at random and only the adapter is tested. With the real engine (kind `engine`) weights, activations and choices come from tb/engine/net.py
and the sums have to be those of the matrices, bit for bit."""
import os
import random
import shutil
from pathlib import Path

import numpy as np
import ref_adapter as A
import records as R
import run

FIXED = dict(kinds=("beh", "rtl"), die="demo", d=0, h=0, nch=2, layers=4, tokens=24, k=4, groups=4, senders=1, whole=1, late={}, wait=False, plus={})
SCENARIOS = {
    "plain": dict(),                                                                    # demonstrator, model A: 2 channels, 4 choices
    "six": dict(k=6, tokens=20, groups=8),                                              # model B: 6 choices, one token per packet
    "clusters": dict(senders=2, tokens=40),                                             # two records per vector tile send choices: two marks each
    "chip0": dict(die="chip", d=0, h=0, nch=4, tokens=60, groups=6, layers=3),          # address rule of the product, engine (0, 4) of die 0, sums into both dies
    "chip3": dict(die="chip", d=1, h=1, nch=4, tokens=60, groups=6, layers=3, k=6),
    "wide": dict(die="chip", d=1, h=0, nch=16, tokens=48, groups=3, layers=3),          # all 16 channels
    "one": dict(die="chip", d=0, h=1, nch=4, tokens=1, layers=6),
    "nobody": dict(layers=5, tokens=10, here=(0.0, 0.7, 0.0, 0.0, 1.0)),                # layers without a choice for this stack still have to end
    "marks": dict(die="chip", d=0, h=0, nch=4, tokens=5, layers=4),                     # most vector tiles have no token and send a mark alone
    "late": dict(late={2: 20000}),                                                      # a record that comes 20 us late only waits
    "waits": dict(wait=True),                                                           # records start on a counter
    "jam": dict(plus=dict(obusy=300, ostall=30, igap=300)),                             # the network takes and gives slowly
    "slow_ack": dict(die="chip", d=1, h=1, nch=16, tokens=40, groups=6, layers=2, plus=dict(lat0=1000, lat1=3000, far0=2000, far1=3000)),      # places run out
    "links": dict(plus=dict(up_at=9000)),                                               # records that come before the links are up
    "all": dict(tokens=64, die="demo", groups=2, layers=3, here=(1.0,) * 3),            # every token of the demonstrator has a sum
}


def corner_sums(r, n, hid):
    """FP32 codes: values of every size, ties of the rounding, the largest numbers, zeros"""
    x = r.integers(0, 1 << 32, (n, hid), dtype=np.uint32)
    kind = r.integers(0, 8, (n, hid))
    x = np.where(kind < 4, x & 0x80FFFFFF | r.integers(0x30, 0x48, (n, hid)).astype(np.uint32) << 24, x)
    x = np.where(kind == 4, x & 0xFFFF0000 | 0x8000, x)
    x = np.where(kind == 5, x & 0xFFFF0000 | r.choice([0x7FFF, 0x8001, 0, 0xFFFF], (n, hid)).astype(np.uint32), x)
    x = np.where(kind == 6, r.choice([0, 0x7F7FFFFF, 0xFF7FFFFF, 0x7F7F8000, 0xFF7F7FFF, 0x00800000, 0x80800000, 0x00807FFF, 0x3F7FFFFF], (n, hid)).astype(np.uint32), x)
    x = np.where((x >> 23 & 255) == 255, x & 0xBFFFFFFF, x)
    return np.where((x >> 23 & 255) == 0, 0, x).astype(np.uint32)       # eng_fadd: zero is always +0, and there is nothing below the smallest normal number


class Case:
    def __init__(c, kind, name, seed, over):
        o = {**FIXED, **SCENARIOS[name], **over}
        c.o, c.kind, c.name, c.seed = o, kind, name, seed
        c.r, c.rr = np.random.default_rng([seed, sum(map(ord, name))]), random.Random(seed * 1000 + len(name))
        c.site = A.Site(o["die"], o["d"], o["h"], o["nch"])
        c.lines = []                                                    # (sender, place, counter, value, pause, word)
        c.plus = dict(seed=seed, ex=c.site.x, ey=c.site.y, die=c.site.d, half=c.site.h, **o["plus"])

    # ---- constants and layers
    def constants_random(c):
        """every field that the adapter only hands on is drawn at random: a wrong bit shows"""
        r, w = c.r, {n: w for n, _, w, _ in R.REC["eng_const"]}
        f = {n: int(r.integers(0, 1 << min(w[n], 62))) for n in ("s32", "units", "pad", "pages", "exp", "ring", "rwords", "rdown", "qmask", "smask", "lead", "sa")}
        f["qa"] = int(r.integers(0, 1 << 62)) | int(r.integers(0, 1 << 18)) << 62
        f["ring"] &= (1 << 14) - 1                                      # HA_W 13 in the bench
        nf, nr = (9, 3) if c.site.stacks > 1 else (24, 4)
        f.update(nf=nf, nr=nr, first=c.site.stack * (nf + nr) if c.site.stacks > 1 else 5, ktop=c.o["k"] - 1, grps=int(r.integers(0, 64)) | c.o["groups"] << 6)
        return f

    def make(c):
        o, z, r = c.o, c.site, c.r
        c.const = c.constants_random()
        n, first, k = c.const["nf"] + c.const["nr"], c.const["first"], o["k"]
        experts = max(first + n + 11, 48)
        hid = 32 * z.nch * o["groups"]
        c.hid_act = D = max(256, hid // 128 * 128) if hid % 128 == 0 else 256
        c.layers, c.want_eng = [], []
        base = 0
        for i in range(o["layers"]):
            T = np.sort(r.choice(z.tokens, min(o["tokens"], z.tokens), replace=False))
            share = o["here"][i] if "here" in o else 0.6
            picks = []
            for _ in T:                                                 # k different experts; with chance `share` some of them on this stack
                inside = r.permutation(np.arange(first, first + n))
                outside = r.permutation(np.r_[np.arange(0, first), np.arange(first + n, experts)])
                m = int(r.integers(1, k + 1)) if r.random() < share else 0
                picks.append(r.permutation(np.r_[inside[:m], outside[:k - m]]))
            picks = np.array(picks).reshape(len(T), k)
            gates = r.integers(0, 1 << 16, picks.shape)
            codes, scales = r.integers(0, 16, (len(T), D)), r.integers(0, 0x7F, (len(T), D // 16))
            inside = ((picks >= first) & (picks < first + n)).any(1)
            vals = corner_sums(r, len(T), hid)
            sums = {int(t): vals[j] for j, t in enumerate(T) if inside[j]}
            units = hid // 32
            f = dict(op=0, set=0, tag=i + 1, page=int(r.integers(0, 1 << 22)), res=int(r.integers(0, 1 << 24)), layer=i, step=7, sstep=int(A.R and max(units, 4) * z.stacks), kstep=max(units, 4), lasts=0)
            f["sbase"] = (int(r.integers(0, 1 << 20)) * 64) & ~3
            f.update(c.adds(i))
            c.layers.append(dict(T=T, picks=picks, gates=gates, codes=codes, scales=scales, sums=sums, f=f, inside=inside, order=[int(t) for t in r.permutation(sorted(sums))]))
        c.send()

    def adds(c, i):
        z = c.site
        return dict(add_cnt=1 + i % 3, add_val=1 + i, add_far=2 if z.die_lg else 0, add_xm=sum(1 << x + 1 for x in range(z.vecs)), add_ym=1 << z.vec_y, wait_cnt=9 if c.o["wait"] else 0, wait_val=i + 1 if c.o["wait"] else 0)

    # ---- what the network brings
    def send(c):
        o, z, rr = c.o, c.site, c.rr
        L = c.lines
        L.append((0, 4, 0, 0, 0, A.rec(z, "eng_const", 2, op=2, set=0, tag=99, **c.const)))
        total = {}
        gate = (0, 0)                                                   # counter and value that open the next layer
        for i, l in enumerate(c.layers):
            f, whole = l["f"], o["k"] if o["whole"] else 0
            tiles = [(d, x + 1) for d in range(1 << z.die_lg) for x in range(z.vecs)]
            f["lasts"] = len(tiles) * o["senders"]
            pause = o["late"].get(i, 0)
            L.append((0, 2, *(gate if pause else (0, 0)), pause, A.rec(z, "eng_layer", 0, **f)))
            if o["wait"]:                                               # the counter of the record grows some time after the layer before
                L.append((20, 0, *gate, int(c.r.integers(0, 3000)), A.add_word(z, 9, 1)))
            for d, x in tiles:
                mine = [j for j, t in enumerate(l["T"]) if z.tile_of(int(t))[:2] == (d, x)]
                rr.shuffle(mine)
                streams = []
                for s in range(o["senders"]):
                    part = mine[s::o["senders"]]
                    st = [("act", w) for j in part for w in A.act_words(z, 0, int(l["T"][j]), l["codes"][j], l["scales"][j])]
                    sent = [(int(l["T"][j]), q, int(l["picks"][j, q]), int(l["gates"][j, q])) for j in part for q in range(o["k"])]
                    some = (d << z.vt | x - 1) << z.low + z.half_lg
                    st += [("cho", w) for w in A.cho_words(z, sent, whole=whole, mark=some)]
                    streams.append(st)
                first = True
                while any(streams):
                    st = rr.choice([s for s in streams if s])
                    what, w = st.pop(0)
                    L.append((1 + 8 * d + x - 1, int(what == "cho"), *(gate if first else (0, 0)), int(c.r.integers(0, 200)) if first else 0, w))
                    first = False
            total[f["add_cnt"]] = total.get(f["add_cnt"], 0) + f["add_val"]
            gate = f["add_cnt"], total[f["add_cnt"]]
        c.plus["adds"] = sum(2 if l["f"]["add_far"] == 2 else 1 for l in c.layers if l["f"]["add_val"])

    def write(c, work):
        (work / "send.txt").write_text("".join(f"{s} {p} {n} {v} {w} {d:0159x}\n" for s, p, n, v, w, d in c.lines))
        with open(work / "sums.txt", "w") as f:
            for l in c.layers:
                f.write(f"{len(l['order'])} {c.o['groups']}\n")
                for t in l["order"]:
                    f.write(f"{t}\n" + "\n".join(row[::-1].astype(">u4").tobytes().hex() for row in l["sums"][t].reshape(-1, 8)) + "\n")

    # ---- judgement
    def judge(c, work, text):
        wrong = []
        if "END cycles" not in text: wrong.append("the run did not end: " + " | ".join(text.strip().splitlines()[-8:])[:900])
        for x in text.splitlines():
            if "%Error" in x or "Assertion failed" in x: wrong.append(x[:300]); break
        log = []
        for x in (work / "log.txt").read_text().splitlines():
            t, way, *d = x.split(" ", 2)
            if way == "V": wrong.append(x)
            else: log.append((int(t), way, int(d[0], 16)))
        want = [dict(f=l["f"], want=A.expect_layer(c.site, l["f"], l["sums"])) for l in c.layers]
        c.j = j = A.Judge(c.site, want)
        try: j.run(log, final="END cycles" in text)
        except AssertionError as e: wrong.append(f"judge: {e}")
        wrong += j.wrong
        wrong += c.engine_side(work, log)
        c.log = log
        return wrong

    def engine_side(c, work, log):
        wrong, z, k = [], c.site, c.o["k"]
        n, first = c.const["nf"] + c.const["nr"], c.const["first"]
        act, ly, now, cho, late_mark = {}, 0, 0, [], []
        marks = [t for t, way, d in log if way == "I" and A.split(d)[0] == "CHO" for i in range(8) if d >> 64 * i & 1 << 44]
        came = [t for t, way, d in log if way == "I" and A.split(d)[0] == "REC" and A.split(d)[2]["queue"] == 0]
        opened, s9 = [], 0
        for t, way, d in log:
            if way == "I" and A.split(d)[0] == "ADD" and A.split(d)[2]["counter"] == 9: opened.append(t)
        f = c.const
        cat = 0
        for name, w in (("nf", 8), ("nr", 8), ("first", 9), ("ktop", 3), ("s32", 1), ("grps", 12), ("units", 14), ("pad", 12), ("pages", 32), ("exp_", 18), ("ring", 21), ("rwords", 24), ("rdown", 24), ("qmask", 16), ("smask", 8), ("lead", 2), ("qa", 80), ("sa", 40)):
            v = (f["exp"] & 63) << 12 | (f["exp"] >> 6 & 63) << 6 | f["exp"] >> 12 & 63 if name == "exp_" else f[name]
            assert v < 1 << w, (name, v)
            cat = cat << w | v
        done = 0
        for x in (work / "eng.txt").read_text().splitlines():
            w, t, *v = x.split()
            t = int(t)
            if w == "L":
                if ly >= len(c.layers): wrong.append(f"{t}: engine: one layer too many"); continue
                g = c.layers[ly]["f"]
                if (int(v[0]), int(v[1])) != (g["page"], g["res"]): wrong.append(f"{t}: engine: layer {ly} starts at page {v[0]}, resident {v[1]} instead of {g['page']}, {g['res']}")
                if int(v[2], 16) != cat: wrong.append(f"{t}: engine: constants of layer {ly} differ in bits {int(v[2], 16) ^ cat:x}")
                if ly < len(came) and t <= came[ly]: wrong.append(f"{t}: engine: layer {ly} starts before its record has come")
                if c.o["wait"] and (ly >= len(opened) or t <= opened[ly]): wrong.append(f"{t}: engine: layer {ly} starts before its counter allows it")
                if t < c.plus.get("up_at", 0): wrong.append(f"{t}: engine: layer {ly} starts before the links are up")
                ly += 1
            elif w == "X": act[int(v[0])] = int(v[1], 16)
            elif w == "C":
                cho.append(tuple(map(int, v)))
                if not cho[-1][4]: continue
                if now >= len(c.layers): wrong.append(f"{t}: engine: choices of one layer too many"); cho = []; continue
                l = c.layers[now]
                senders = l["f"]["lasts"]
                if len(marks) < senders * (now + 1) or marks[senders * (now + 1) - 1] >= t: wrong.append(f"{t}: engine: the choices of layer {now} are closed before all {senders} marks have come")
                if now >= ly: wrong.append(f"{t}: engine: choices of layer {now} end before it has started")
                got, bad = {}, 0
                if len(cho) % k: wrong.append(f"{t}: engine: {len(cho)} choices in layer {now}, no multiple of {k}")
                for a in range(0, len(cho), k):
                    b = cho[a:a + k]
                    if len({q[0] for q in b}) != 1 or [q[1] for q in b] != list(range(len(b))): bad += 1
                    elif b[0][0] in got: wrong.append(f"{t}: engine: token {b[0][0]} comes twice in layer {now}")
                    else: got[b[0][0]] = [(q[2], q[3]) for q in b]
                if bad: wrong.append(f"{t}: engine: the choices of {bad} tokens of layer {now} do not stand together, slot 0 first")
                want = {int(T): [(int(e), int(g)) for e, g in zip(p, q)] for T, p, q in zip(l["T"], l["picks"], l["gates"])}
                need = {int(T) for T, i in zip(l["T"], l["inside"]) if i}
                for T, q in got.items():
                    if T in want and q == want[T]: continue
                    if T not in need and not any(first <= e < first + n for e, _ in q): continue        # a filler that closes the lists
                    wrong.append(f"{t}: engine: wrong choices of token {T} in layer {now}: {q} instead of {want.get(T)}")
                if need - set(got): wrong.append(f"{t}: engine: layer {now} misses the choices of tokens {sorted(need - set(got))[:6]}")
                for j, T in enumerate(l["T"]):
                    if not l["inside"][j]: continue
                    for i in range(c.hid_act // 128):                   # 128 numbers of 4 bits with eight scales
                        code, sc = l["codes"][j][128 * i:128 * i + 128].reshape(8, 16), l["scales"][j][8 * i:8 * i + 8]
                        want_x = sum((int(sc[q]) << 64 | sum(int(b) << 4 * m for m, b in enumerate(code[q]))) << 72 * q for q in range(8))
                        if act.get(int(T) * 64 + i) != want_x:
                            wrong.append(f"{t}: engine: activations of token {T}, packet {i} of layer {now} are " + ("missing" if int(T) * 64 + i not in act else "wrong"))
                            break
                cho, now = [], now + 1
            elif w == "D": done += 1
        if now != len(c.layers) or ly != now: wrong.append(f"-1: engine: {ly} layers started, {now} complete, {len(c.layers)} expected")
        return wrong[:30]


def play(kind, name, seed, over=None, quiet=False, exe=None):
    o = {**FIXED, **SCENARIOS[name], **(over or {})}
    if kind == "engine":
        import real_eng
        return real_eng.play(kind, name, seed, over or {}, quiet, exe)
    c = Case(kind, name, seed, over or {})
    c.make()
    exe = exe or cache(kind, o["die"], o["nch"])
    work = exe.parent / "runs" / f"{name}_{seed}_{os.getpid()}"
    work.mkdir(parents=True, exist_ok=True)
    c.write(work)
    if os.environ.get("FAULT"): c.plus["bad"] = os.environ["FAULT"]
    text = run.simulate(exe, work, c.plus)
    wrong = c.judge(work, text)
    c.wrong = wrong
    if not quiet:
        s = next((x for x in text.splitlines() if x.startswith("END")), "no end")
        print(f"{'ok  ' if not wrong else 'FAIL'} {kind} {name} seed {seed}: {len(c.layers)} layers, {c.j.quarters} pieces, {c.j.words} words of collectors, {s}", flush=True)
        for x in wrong[:6]: print("     ", x[:400])
        if wrong: print("      files:", work)
    if not wrong and not os.environ.get("KEEP"): shutil.rmtree(work)
    c.text = text
    return c if quiet else not wrong


EXE = {}


def cache(kind, die, nch):
    if (kind, die, nch) not in EXE: EXE[kind, die, nch] = run.build(kind, die, NCH=nch)
    return EXE[kind, die, nch]


# faults of the stand-in (adapter_beh.sv, +bad=n): they test the bench. Every one has to be found by at least one scenario
BAD = {1: "sums are cut, not rounded", 2: "address rule with another polynomial", 3: "places are used again without their ACK", 4: "ADD before the last ACK", 5: "ADD only into the own die", 6: "quarters swapped", 7: "layer closed by the first mark",
       9: "halves of an activation packet swapped", 11: "one constant from a wrong bit", 12: "records do not wait for their counter", 13: "places of choices get lost", 14: "a record is acknowledged twice", 15: "tokens without a choice here are counted", 16: "kstep is ignored",
       18: "a word goes away before it was taken", 19: "layers start before the links are up"}


def planted(kind="beh", names=None):
    left = {}
    for n, what in BAD.items():
        os.environ["FAULT"] = str(n)
        for name in names or ("plain", "chip0", "waits", "jam", "links", "slow_ack", "marks", "nobody", "clusters"):
            c = play(kind, name, 1, {}, quiet=True)
            if c.wrong:
                print(f"fault {n:2d} ({what}): seen by {name}: {c.wrong[0][:150]}", flush=True)
                break
        else:
            print(f"fault {n:2d} ({what}): NOT SEEN", flush=True); left[n] = what
    os.environ.pop("FAULT")
    return left
