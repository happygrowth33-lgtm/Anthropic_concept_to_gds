"""The adapter with the real expert engine: weights in flash and HBM, activations and choices from tb/engine/net.py, sums from the matrices. The inputs of a layer follow from the sums of the layer
before, as the definition gives them; so a wrong sum shows at its layer and everything behind it stays comparable."""
import os
import shutil

import numpy as np
import ref_adapter as A
import run
import test_eng as T
from net import Net, Shape

FIXED = dict(die="demo", d=0, h=0, nch=2, layers=3, tokens=24, k=4, senders=1, whole=1, late={}, wait=False, plus={}, hid=256, inter=128, per=16, nf=6, nr=2, experts=12, first=2, live=(1, 3), back=(1, 1), lead=1, ring=3, lost=None, waves=1)
A_, B_ = dict(hid=256, inter=128, per=16, k=4), dict(hid=512, inter=256, per=32, k=6, live=(2, 2), back=(1, 2))
SCENARIOS = {
    "model_a": dict(**A_),
    "model_b": dict(**B_, tokens=20),
    "one_layer": dict(**A_, layers=1, tokens=12, nf=3, nr=1, experts=6, first=1),
    "both_dies_a": dict(**A_, die="chip", d=0, h=1, tokens=40),
    "both_dies_b": dict(**B_, die="chip", d=1, h=0, tokens=32),
    "late_record": dict(**A_, layers=4, late={2: 20000}),
    "jammed": dict(**A_, plus=dict(obusy=300, ostall=40, igap=400, rest=80, stall=100, hstop=30)),
    "slow_acks": dict(**A_, plus=dict(lat0=900, lat1=2500)),
    "before_links": dict(**A_, plus=dict(up_at=12000)),
    "waits_for_counter": dict(**A_, wait=True),
    "lost_page": dict(**A_, layers=2, lost=(0, 2, 0, 1, 1)),            # layer, expert, part (0 gate and up, 1 down), channel, lane; page 0 of the part
    "two_waves": dict(**A_, layers=6, tokens=32, waves=2),               # every layer of the model in two records with the same experts and other tokens; they overlap
    "two_waves_b": dict(**B_, layers=4, tokens=28, waves=2),
    "copies": dict(**A_, copies=10, plus=dict(up_at=2000)),
    "lost_down": dict(**B_, layers=2, tokens=20, lost=(0, 3, 1, 0, 2)),
    "all_at_once": dict(**A_, layers=6, tokens=32, waves=2, copies=8, own=6, plus=dict(up_at=1500, hstop=8, hwstop=8, stall=60, link=40, obusy=100, ostall=60)),      # two waves, copies of both sides, memories and network that stand now and then
}
STORE_AT, COPIES_AT = 1 << 16, 1 << 17                                  # words of 256 bytes in the port of a channel: ring and resident experts, down results, copies


def spaces(g, i, live, back):
    """split of the activation RAM beside a tile, in lines of 64 inputs: first the places of gate and up (g lines each), then those of down (i lines each); masks: live ones low, background ones behind them"""
    a, q = live[0] + back[0], live[1] + back[1]
    sa = sum(n * g << 10 * n for n in range(a))
    qa = sum(a * g + n * i << 10 * n for n in range(q))
    return dict(sa=sa, qa=qa, smask=(1 << live[0]) - 1 | ((1 << back[0]) - 1) << live[0] + 4, qmask=(1 << live[1]) - 1 | ((1 << back[1]) - 1) << live[1] + 8)


class RealCase(T.Case):
    MEM_LG, HA_W = 20, 13

    def __init__(c, name, seed, over, kind="engine"):
        o = {**FIXED, **SCENARIOS[name], **over}
        T.SCENARIOS.setdefault(name, {})
        super().__init__(kind, name, seed, o)

    def make(c):
        o, z, r = c.o, c.site, c.r
        s = c.shape = Shape(z.nch, o["hid"], o["inter"], o["per"])
        first = o["first"]
        assert o["layers"] % o["waves"] == 0
        c.net = net = Net(r, s, o["layers"] // o["waves"], o["experts"], o["nf"], o["nr"], first, o["tokens"], o["k"])
        words, x6 = sum(s.beats), lambda v: v & 63
        c.const = dict(nf=o["nf"], nr=o["nr"], first=first, ktop=o["k"] - 1, s32=int(o["per"] == 32), grps=s.grps[0] | s.grps[1] << 6, units=s.units[0] | s.units[1] << 7, pad=s.pad[0] | s.pad[1] << 6, pages=s.pages[0] | s.pages[1] << 16,
                       exp=x6(net.exp_i) | x6(net.exp_o) << 6 | x6(net.exp_d) << 12, ring=o["ring"] * words, rwords=words, rdown=s.beats[0], lead=o["lead"], **spaces(*s.lines, o["live"], o["back"]))
        c.consts = [c.const]
        c.o["groups"] = s.grps[1]
        c.hid_act = o["hid"]
        num = np.sort(r.choice(z.tokens, o["tokens"], replace=False))   # numbers of the tokens
        c.layers = []
        units = o["hid"] // 32
        for i in range(o["layers"]):
            if i % o["waves"] == 0:                                     # a layer of the model: all tokens at once, then cut into waves
                m = i // o["waves"]
                codes, scales, picks, gates = net.inputs(m)
                want = net.sums(m, codes, scales, picks, gates)
                net.step(want)
                parts = np.array_split(r.permutation(o["tokens"]), o["waves"])
            rows = np.sort(parts[i % o["waves"]])
            f = dict(op=0, set=0, tag=i + 1, page=m * o["nf"] * sum(s.pages), res=(1 << c.HA_W) + m * o["nr"] * words, layer=m, step=7, sbase=(4096 * 64 + i * 64 * 1024) & ~3, sstep=units * z.stacks, kstep=units, lasts=0)
            f.update(c.adds(i))
            c.layers.append(dict(T=num[rows], picks=picks[rows], gates=gates[rows], codes=codes[rows], scales=scales[rows], sums={int(num[t]): want[t] for t in rows if t in want}, f=f,
                                 inside=((picks[rows] >= first) & (picks[rows] < first + o["nf"] + o["nr"])).any(1), order=[]))
        if o["lost"]:
            la, e, part, ch, lane = o["lost"]
            page = (la * o["nf"] + e) * sum(s.pages) + (s.pages[0] if part else 0)
            c.lost = dict(layer=la, channel=ch, lane=lane, page=page)
            c.plus["bad_page"] = page * 4 + lane + ch * ((1 << c.MEM_LG) // z.nch // 64)
            hit = {int(num[t]) for t in np.flatnonzero((c.layers[la]["picks"] == first + e).any(1))}
            assert hit and o["waves"] == 1, "nobody wants this expert"
            c.layers[la]["loose"] = {(z.die_of(t), z.half_of(t), z.unit_of(t, c.layers[la]["f"], g, q)) for t in hit for g in range(s.grps[1]) for q in range(z.nch) if part == 0 or q == ch}
        c.more()
        c.send()

    def more(c):
        """eng_stack: copies of the adapter (records) and of the program (at the port of the stack), every one with places of its own in flash and HBM"""
        if c.kind != "stack": return super().more()
        o, z, r = c.o, c.site, c.r
        c.copies, c.events, c.prog, c.gone = [], [], [], []
        if c.o["lost"]: c.gone.append((c.lost["channel"], c.lost["page"] * 4 + c.lost["lane"]))
        for i in range(o["copies"] + o.get("own", 0)):
            mine, write, ch = i < o["copies"], int(r.integers(0, 2)), int(r.integers(0, z.nch))
            count = int(r.integers(1, 25))
            pg = (64 + i) << 10                                         # behind the weights; a block that nobody else touches
            pg += int(r.integers(0, 129 - count)) if write else int(r.integers(0, 900))        # pages of a block are written one after the other, so a write begins with the first ones
            word = COPIES_AT + i * 4096 + int(r.integers(0, 3000))
            refused = mine and i == 4
            if refused: word = 100                                      # in the ring: not allowed
            f = dict(op=1, tag=100 + i, write=write, list=0, win=int(r.integers(0, 2)), page=pg >> 2, lane=pg & 3, channel=ch, word=word, count=count, items=0, add_cnt=20, add_val=1, add_far=0, add_xm=1 << 3, add_ym=1 << 2, wait_cnt=0, wait_val=0)
            if not write and not refused and i % 3 == 1:
                c.gone.append((ch, pg + int(r.integers(0, count))))
                if mine: o["err"] |= 1 << 6
            if refused: o["err"] |= 1 << 5
            if mine:
                if i % 5 == 3: f.update(wait_cnt=9, wait_val=1)
                c.copies.append(f)
            else: c.prog.append((int(r.integers(100, 6000)), ch, i << 68 | f["win"] << 67 | write << 65 | f["page"] << 43 | f["lane"] << 41 | word << 16 | count))
        c.prog.sort()
        if c.copies: c.end_gate = (20, len(c.copies)), 500

    def write(c, work):
        super().write(work)
        c.net.write_flash(work / "flash.hex", c.MEM_LG)
        for i in range(c.site.nch): c.net.write_hbm(work / f"hbm{i}.hex", i, 1 << c.HA_W)
        if c.kind == "stack":
            (work / "prog.txt").write_text("".join("%d %d %x\n" % x for x in c.prog))
            (work / "lost.lst").write_text("".join("%d %d\n" % x for x in c.gone))
            s, n = c.shape, c.net
            c.plus.update(n_img=n.layers * n.nf * sum(s.pages) * 4 * 64, n_pin=n.layers * n.nr * sum(s.beats))


def play(kind, name, seed, over, quiet=False, exe=None):
    c = RealCase(name, seed, over, kind)
    c.make()
    exe = exe or T.cache(kind, c.o["die"], c.o["nch"])
    work = exe.parent / "runs" / f"{name}_{seed}_{os.getpid()}"
    work.mkdir(parents=True, exist_ok=True)
    c.write(work)
    text = run.simulate(exe, work, c.plus, timeout=1800)
    wrong = c.wrong = c.judge(work, text)
    c.text = text
    if not quiet:
        s = next((x for x in text.splitlines() if x.startswith("END")), "no end")
        print(f"{'ok  ' if not wrong else 'FAIL'} {kind} {name} seed {seed}: {len(c.layers)} layers of {c.o['hid']}/{c.o['inter']}, {c.o['k']} choices, scale per {c.o['per']}, {c.j.quarters} pieces of sums right and in place, {s}", flush=True)
        for x in wrong[:8]: print("     ", x[:500])
        if wrong: print("      files:", work)
    if not wrong and not os.environ.get("KEEP"): shutil.rmtree(work)
    return c if quiet else not wrong
