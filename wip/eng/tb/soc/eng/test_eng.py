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

FIXED = dict(kinds=("beh", "rtl"), die="demo", d=0, h=0, nch=2, layers=4, tokens=24, k=4, groups=4, senders=1, whole=1, late={}, wait=False, waves=1, events=0, copies=0, regs=False, err=0, loose=False, sets=1, wrap=False, odd=False, rate=0, plus={})
FAST = dict(ogap=0, ohold=0, tlat=0, cgap=0, dgap=0, ostall=0)          # the stand-in always has a sum ready, the network always takes; ACKs after 160 to 380 cycles as ever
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
    "waves": dict(waves=2, layers=8, tokens=16),                                        # two waves: choices and inputs of a layer come while the one before is in work
    "waves_chip": dict(waves=2, layers=6, tokens=48, die="chip", d=0, h=1, nch=4, k=6, senders=2),
    "waves_jam": dict(waves=4, layers=12, tokens=8, plus=dict(obusy=200, ostall=60, igap=200, lat1=1500)),
    "events": dict(events=40, layers=5),                                                # lost pages and wishes for a refresh, some in the same cycle: each is told once, at most four are under way
    "copies": dict(copies=14, layers=4, events=6, plus=dict(up_at=3000)),                                      # copies between flash and HBM beside the layers: command, answer, ADD; some pages are lost
    "regs": dict(regs=True, layers=3, plus=dict(up_at=9000)),                           # registers: counters, hold, a link that is awaited for too long, its event; an error goes to a counter
    "cut": dict(whole=0, k=6, layers=2, tokens=20, err=1 << 11, loose=True),            # tokens cut in two by the senders: not allowed, and an error bit says so
    "x_stands": dict(plus=dict(xgap=700)),                                              # the activation store takes a word now and then
    "two_sets": dict(sets=2, layers=8, tokens=12),                                      # constants change from layer to layer, and new ones come while a layer works with the other set
    "wraps": dict(wait=True, wrap=True, layers=5),                                      # the counter that records wait for runs over its end
    "odd_base": dict(die="chip", d=0, h=1, nch=4, tokens=40, groups=3, layers=3, odd=True),      # places of the sums that are no multiples of four: single quarters, still right
    "slow4": dict(die="chip", d=1, h=1, nch=4, tokens=128, groups=12, layers=2, here=(1.0, 1.0), plus=dict(lat0=4000, lat1=8000, far0=4000, far1=8000)),       # the words of the collectors run out
    "rate14": dict(die="chip", d=0, h=0, nch=16, tokens=128, groups=14, layers=2, here=(1.0, 1.0), rate=28, plus=FAST),      # R13: 28 GB/s of sums from a stack, half of them into the other die; M4
    "rate10": dict(die="chip", d=1, h=0, nch=16, tokens=160, groups=10, layers=2, here=(1.0, 1.0), k=6, rate=28, plus=FAST),       # V4.1-Flash
    "rate4": dict(die="chip", d=0, h=1, nch=16, tokens=320, groups=4, layers=2, here=(1.0, 1.0), rate=28, plus=FAST),
    "two_sets4": dict(die="chip", d=0, h=1, nch=4, sets=2, layers=8, tokens=40),
    "links4": dict(die="chip", d=0, h=1, nch=4, plus=dict(up_at=9000)),                 # the scenarios of the demonstrator at the size at which mutate.py plants its faults
    "wraps4": dict(die="chip", d=1, h=0, nch=4, wait=True, wrap=True, layers=5),
    "copies4": dict(die="chip", d=0, h=0, nch=4, copies=14, layers=4, events=6),
    "events4": dict(die="chip", d=1, h=1, nch=4, events=60, layers=5),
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
        c.consts = [c.const] + [c.constants_random() for _ in range(o["layers"] - 1 if o["sets"] > 1 else 0)]       # two sets: every layer has its own
        n, first, k = c.const["nf"] + c.const["nr"], c.const["first"], o["k"]
        experts = max(first + n + 11, 48)
        hid = 32 * z.nch * o["groups"]
        c.hid_act = D = max(256, hid // 128 * 128) if hid % 128 == 0 else 256
        c.layers, c.want_eng = [], []
        waves = np.array_split(r.permutation(z.tokens), o["waves"])     # tokens of a wave: no other one has them
        for i in range(o["layers"]):
            mine = waves[i % o["waves"]]
            T = np.sort(r.choice(mine, min(o["tokens"], len(mine)), replace=False))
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
            if o["odd"]: f.update(sbase=f["sbase"] + 1 + i % 3, kstep=units + 1, sstep=(units + 1) * z.stacks + 2)
            f["set"] = i % o["sets"]
            f.update(c.adds(i))
            c.layers.append(dict(T=T, picks=picks, gates=gates, codes=codes, scales=scales, sums=sums, f=f, inside=inside, order=[int(t) for t in r.permutation(sorted(sums))]))
        c.more()
        c.send()

    def more(c):
        """events and copies"""
        o, z, r = c.o, c.site, c.r
        c.copies, c.events = [], []
        t = 300
        last = {}
        while len(c.events) < o["events"]:                              # (cycle, channel, lane, {lost, code, page}); the same lane again only after a while
            t += int(r.choice([0, 0, 1, 2, 50, 600]))
            at = int(r.integers(0, z.nch)), int(r.integers(0, 4))
            if t - last.get(at, -10**6) < 6000: t += 40; continue
            last[at] = t
            c.events.append((t, *at, int(r.integers(0, 1 << 27))))
        for i in range(o["copies"]):
            page = int(r.integers(0, 1 << 22))
            lost = r.random() < 0.3
            page = page & ~7 | 7 if lost else page & ~4                 # copy_beh loses pages that end in 7
            f = dict(op=1, tag=100 + i, write=int(r.integers(0, 2)), list=int(r.integers(0, 2)), win=int(r.integers(0, 2)), page=page, lane=int(r.integers(0, 4)), channel=int(r.integers(0, z.nch)), word=int(r.integers(0, 1 << 25)),
                     count=0 if r.random() < 0.15 else int(r.integers(1, 1 << 16)), items=int(r.integers(0, 1 << 25)), add_cnt=20 + i % 7, add_val=0 if i == 5 else 30 + i, add_far=int(r.integers(0, 2)) if z.die_lg else 0, add_xm=1 << int(r.integers(0, 10)), add_ym=1 << int(r.integers(0, 17)),
                     wait_cnt=0, wait_val=0)
            if i % 5 == 3: f.update(wait_cnt=9, wait_val=1)             # waits for the ADD that `send` puts behind the first layer
            c.copies.append(f)
            if f["count"] == 0: o["err"] |= 1 << 5
            elif page & 7 == 7: o["err"] |= 1 << 6

    def adds(c, i):
        z = c.site
        return dict(add_cnt=1 + i % 3, add_val=1 + i, add_far=2 if z.die_lg else 0, add_xm=sum(1 << x + 1 for x in range(z.vecs)), add_ym=1 << z.vec_y, wait_cnt=9 if c.o["wait"] else 0, wait_val=(0xFFFD * c.o["wrap"] + i + 1) % 65536 if c.o["wait"] else 0)

    # ---- what the network brings
    def send(c):
        o, z, rr = c.o, c.site, c.rr
        L = c.lines
        if c.kind == "stack": L.append((0, 0, 0, 0, 0, A.reg_word(z, 0x208, 1, 31, data=1 << 16, x=z.ctl[0], y=z.ctl[1])))     # where the down results lie: written once by the start program
        if o["wrap"]: L.append((0, 0, 0, 0, 0, A.reg_word(z, 4 * 9, 1, 31, data=0xFFFD, x=z.ctl[0], y=z.ctl[1])))
        new = lambda i, *gate: L.append((0, 4, *(gate or (0, 0)), 0, A.rec(z, "eng_const", 2, op=2, set=i % o["sets"], tag=99, **c.consts[i])))
        for i in range(o["sets"]): new(i)
        total, ends, marks = {}, [], 0
        gate = (0, 0)                                                   # counter and value that open the next layer
        for i, l in enumerate(c.layers):
            f, whole = l["f"], o["k"] if o["whole"] else 0
            tiles = [(d, x + 1) for d in range(1 << z.die_lg) for x in range(z.vecs)]
            f["lasts"] = len(tiles) * o["senders"]
            pause = o["late"].get(i, 0)
            if o["sets"] > 1 and i >= o["sets"]: new(i, *ends[i - o["sets"]])       # as soon as the last layer with this set is over; the one behind it may be in work with the other set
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
            ends.append((f["add_cnt"], total[f["add_cnt"]]))
            marks += f["lasts"]
            gate = ends[-1]
            if o["waves"] > 1:                                          # all choices of this layer are in the adapter; the sums of the layer before the next one in its wave are stored
                c2, v2 = ends[i + 1 - o["waves"]] if i + 1 >= o["waves"] else (0, 0)
                gate = 62 + 64 * c2, marks + 65536 * v2
        for i, f in enumerate(c.copies): L.append((0, 3, 0, 0, int(c.r.integers(0, 400)), A.rec(z, "eng_copy", 1, **f)))
        if any(f["wait_cnt"] for f in c.copies): L.append((20, 0, *ends[0], 700, A.add_word(z, 9, 1)))
        # registers: (what, answer) in the order of the questions; the controller asks from its own place
        c.answers = []
        def ask(off, want, gate=(0, 0), pause=0):                       # one question at a time: it waits for the answers of all the others
            n = len(c.answers)
            L.append((21, 0, 61 + 64 * gate[0] if n else gate[0], n + 65536 * gate[1] if n else gate[1], pause, A.reg_word(z, off, 0, n % 32, x=z.ctl[0], y=z.ctl[1])))
            c.answers.append((off, want))
        tell = lambda off, v, gate=(0, 0), pause=0, strobe=15: L.append((21, 0, *gate, pause, A.reg_word(z, off, 1, 31, data=v, x=z.ctl[0], y=z.ctl[1], strobe=strobe)))
        cnt = lambda n: 4 * n                                           # register of a counter
        c.others, c.waited, c.held = [], [], 0
        if o["regs"]:
            tell(0x108, 1)                                              # hold the layers
            ask(0x108, 1)
            ask(0x100, ("kind", 2))
            tell(cnt(40), 0x1234); ask(cnt(40), 0x1234)
            L.append((21, 0, 0, 0, 0, A.add_word(z, 40, 5))); ask(cnt(40), 0x1239)
            tell(cnt(40), 0xFFFF); L.append((21, 0, 0, 0, 0, A.add_word(z, 40, 3))); ask(cnt(40), 2)      # wraps
            tell(cnt(0), 77); ask(cnt(0), 0)
            tell(cnt(41), 0x5555); tell(cnt(41), 0xAA, strobe=1); ask(cnt(41), ("one of", 0x55AA, 0x5555))      # one byte: only this one changes, or nothing
            tell(0x204, 2); ask(0x204, 2)                               # two times 1,024 cycles until a waiting record is told
            tell(0x208, 0x155AA33); ask(0x208, 0x155AA33)
            tell(0x10C, 1 << 12 | 3 << 8 | 50); ask(0x10C, 1 << 12 | 3 << 8 | 50)      # errors: ADD of 1 to counter 50 of node (3, 1)
            tell(0x108, 0, pause=4000)                                  # go
            c.held = 4000
            L.append((21, 0, *ends[-1], 2000, A.word("HWQ", 1 << z.x, 1 << z.y, word=5)))     # a kind that has no business here: an error
            c.others.append((1 << 3, 1 << 1, 0, 50, 1))
            ask(0x104, 1, pause=300)
            tell(0x104, 0xFFF); ask(0x104, 0)
            f = c.layers[0]["f"]
            c.waited.append(dict(type=3, code=0, tag=f["tag"], layer=f["layer"], step=f["step"], channel=0))
        elif o["loose"]: ask(0x104, ("bits", o["err"]), pause=30000)
        else: ask(0x104, o["err"], *getattr(c, "end_gate", (ends[-1], 5000 * bool(o["copies"]) + (c.events[-1][0] if c.events else 0))))      # no error bit after a good run
        c.plus["adds"] = sum(2 if l["f"]["add_far"] == 2 else 1 for l in c.layers if l["f"]["add_val"]) + sum(1 for f in c.copies if f["add_val"]) + len(c.others)

    def write(c, work):
        (work / "send.txt").write_text("".join(f"{s} {p} {n} {v} {w} {d:0159x}\n" for s, p, n, v, w, d in c.lines))
        (work / "events.txt").write_text("".join("%d %d %d %d\n" % e for e in c.events))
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
        c.j = j = A.Judge(c.site, want, singles=c.o["odd"], copies=c.copies, others=c.others)
        try: j.run(log, final="END cycles" in text)
        except AssertionError as e: wrong.append(f"judge: {e}")
        if c.o["loose"]:                                                # senders that break the rules: nobody promises sums, but an error bit must say it and registers must answer
            c.log = log
            return [x for x in wrong if "did not end" not in x and "%Error" not in x] + c.small_side(work, log)
        wrong += j.wrong
        n = {}
        for l, w in enumerate(want): n[l] = len(w["want"])
        c.gbs = [64 * n[l] / (j.t_last[l] - j.t_first[l]) for l in sorted(j.t_first) if j.t_last[l] > j.t_first[l]]
        if c.o["rate"] and min(c.gbs, default=0) < c.o["rate"]: wrong.append(f"-1: rate: {min(c.gbs, default=0):.1f} GB/s of sums, wanted {c.o['rate']}")
        wrong += c.engine_side(work, log)
        wrong += c.small_side(work, log)
        c.log = log
        return wrong

    def small_side(c, work, log):
        """events, copies, registers"""
        wrong, z = [], c.site
        # ---- registers: answers in the order of the questions
        if len(c.j.answers) != len(c.answers): wrong.append(f"-1: registers: {len(c.j.answers)} answers to {len(c.answers)} questions")
        for i, ((t, h, a, x, d), (off, want)) in enumerate(zip(c.j.answers, c.answers)):
            v = d & 0xFFFFFFFF
            if (h["xm"], h["ym"], h["far"], a["op"], a["tag"], a["offset"]) != (1 << z.ctl[0], 1 << z.ctl[1], 0, 2, i % 32, off >> 2): wrong.append(f"{t}: registers: answer {i} is {h}, {a}")
            ok = v == want if not isinstance(want, tuple) else v & 15 == want[1] if want[0] == "kind" else v & want[1] == want[1] if want[0] == "bits" else v in want[1:]
            if not ok or d >> 32: wrong.append(f"{t}: registers: 0x{off:x} gives 0x{d:x} instead of {want if isinstance(want, tuple) else hex(want)}")
        # ---- events: pages that the engine or a copy has lost, wishes, records that wait for a link
        lines = [x.split() for x in (work / "eng.txt").read_text().splitlines()]
        said = [(int(x[1]), int(x[2]), int(x[3]), int(x[4])) for x in lines if x[0] == "E"]
        if c.events and len(said) < len(c.events): wrong.append(f"-1: events: the bench has given only {len(said)} of {len(c.events)}")
        got = [(t, e) for t, e in c.j.events]
        for t, e in got:
            if (e["x"], e["y"], e["die"]) != (z.x, z.y, z.d): wrong.append(f"{t}: event: from ({e['x']}, {e['y']}), die {e['die']}")
        left = [dict(type=1 if v >> 26 else 5, channel=ch, lane=la, code=v >> 22 & 15, page=v & (1 << 22) - 1, t=t) for t, ch, la, v in said] + [dict(w) for w in c.waited]
        for t, e in got:
            i = next((i for i, w in enumerate(left) if all(e[k] == v for k, v in w.items() if k != "t") and w.get("t", 0) < t), None)
            if i is None: wrong.append(f"{t}: event: nobody expects {e}")
            else: left.pop(i)
        if left: wrong.append(f"-1: events: {len(left)} were never told: {left[:3]}")
        # ---- copies: commands in the order of the records, one ADD for each after its answer
        cmd = [(int(x[1]), int(x[2]), int(x[3], 16)) for x in lines if x[0] == "P"]
        end = [(int(x[1]), int(x[2]), int(x[3]), int(x[4])) for x in lines if x[0] == "N"]
        if len(cmd) != len(c.copies): wrong.append(f"-1: copies: {len(cmd)} commands for {len(c.copies)} records")
        opened, run = [t for t, way, d in log if way == "I" and A.split(d)[0] == "ADD" and A.split(d)[2]["counter"] == 9], {}
        for i, ((t, ch, d), f) in enumerate(zip(cmd, c.copies)):
            want = f["win"] << 67 | f["list"] << 66 | f["write"] << 65 | f["page"] << 43 | f["lane"] << 41 | (f["items"] if f["list"] else f["word"]) << 16 | f["count"]
            tag = d >> 68
            if ch != f["channel"] or d & (1 << 68) - 1 != want: wrong.append(f"{t}: copies: command {i} at channel {ch} is {d:x}, wanted {want:x} at channel {f['channel']}")
            if tag >> 4 != 14: wrong.append(f"{t}: copies: tag {tag:x}")
            if t < c.plus.get("up_at", 0): wrong.append(f"{t}: copies: command {i} before the links are up")
            if f["wait_cnt"] and (not opened or t <= opened[0]): wrong.append(f"{t}: copies: command {i} does not wait for its counter")
            if any(u == tag and k > t and s < t for (cc, u), (s, k) in run.items()): wrong.append(f"{t}: copies: tag {tag:x} is still in use")
            e = next((n for n in end if n[1] == ch and n[2] == tag and n[0] > t), None)
            add = c.j.copies[i].get("t_add")
            if e is None: wrong.append(f"{t}: copies: command {i} got no answer"); continue
            run[i, tag] = (t, e[0])
            if add is not None and add <= e[0]: wrong.append(f"{add}: copies: ADD of copy {i} before its answer at {e[0]}")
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
        def packed(f):
            cat = 0
            for name, w in (("nf", 8), ("nr", 8), ("first", 9), ("ktop", 3), ("s32", 1), ("grps", 12), ("units", 14), ("pad", 12), ("pages", 32), ("exp_", 18), ("ring", 21), ("rwords", 24), ("rdown", 24), ("qmask", 16), ("smask", 8), ("lead", 2), ("qa", 80), ("sa", 40)):
                v = (f["exp"] & 63) << 12 | (f["exp"] >> 6 & 63) << 6 | f["exp"] >> 12 & 63 if name == "exp_" else f[name]
                assert v < 1 << w, (name, v)
                cat = cat << w | v
            return cat
        done = 0
        for x in (work / "eng.txt").read_text().splitlines():
            w, t, *v = x.split()
            t = int(t)
            if w == "L":
                if ly >= len(c.layers): wrong.append(f"{t}: engine: one layer too many"); continue
                g = c.layers[ly]["f"]
                if (int(v[0]), int(v[1])) != (g["page"], g["res"]): wrong.append(f"{t}: engine: layer {ly} starts at page {v[0]}, resident {v[1]} instead of {g['page']}, {g['res']}")
                cat = packed(getattr(c, "consts", [c.const])[ly if c.o["sets"] > 1 else 0])
                if int(v[2], 16) != cat: wrong.append(f"{t}: engine: constants of layer {ly} differ in bits {int(v[2], 16) ^ cat:x}")
                if ly < len(came) and t <= came[ly]: wrong.append(f"{t}: engine: layer {ly} starts before its record has come")
                if c.o["wait"] and (ly >= len(opened) or t <= opened[ly]): wrong.append(f"{t}: engine: layer {ly} starts before its counter allows it")
                if t < c.plus.get("up_at", 0): wrong.append(f"{t}: engine: layer {ly} starts before the links are up")
                if t < c.held: wrong.append(f"{t}: engine: layer {ly} starts while its queue is held")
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
    if kind in ("engine", "stack"):
        import real_eng
        return real_eng.play(kind, name, seed, over or {}, quiet, exe)
    o = {**FIXED, **SCENARIOS[name], **(over or {})}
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
        print(f"{'ok  ' if not wrong else 'FAIL'} {kind} {name} seed {seed}: {len(c.layers)} layers, {c.j.quarters} pieces, {c.j.words} words of collectors, {s}" + (f", sums of the layers at {', '.join(f'{x:.1f}' for x in c.gbs)} GB/s" if c.o["rate"] else ""), flush=True)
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
