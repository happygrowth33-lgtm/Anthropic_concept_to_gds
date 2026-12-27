"""The adapter with the real expert engine: weights in flash and HBM, activations and choices from tb/engine/net.py, sums from the matrices. The inputs of a layer follow from the sums of the layer
before, as the definition gives them; so a wrong sum shows at its layer and everything behind it stays comparable."""
import os
import shutil

import numpy as np
import ref_adapter as A
import run
import test_eng as T
from net import Net, Shape

FIXED = dict(die="demo", d=0, h=0, nch=2, layers=3, tokens=24, k=4, senders=1, whole=1, late={}, wait=False, plus={}, hid=256, inter=128, per=16, nf=6, nr=2, experts=12, first=2, live=(1, 3), back=(1, 1), lead=1, ring=3, lost=None)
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
    "lost_down": dict(**B_, layers=2, tokens=20, lost=(0, 3, 1, 0, 2)),
}


def spaces(g, i, live, back):
    """split of the activation RAM beside a tile, in lines of 64 inputs: first the places of gate and up (g lines each), then those of down (i lines each); masks: live ones low, background ones behind them"""
    a, q = live[0] + back[0], live[1] + back[1]
    sa = sum(n * g << 10 * n for n in range(a))
    qa = sum(a * g + n * i << 10 * n for n in range(q))
    return dict(sa=sa, qa=qa, smask=(1 << live[0]) - 1 | ((1 << back[0]) - 1) << live[0] + 4, qmask=(1 << live[1]) - 1 | ((1 << back[1]) - 1) << live[1] + 8)


class RealCase(T.Case):
    MEM_LG, HA_W = 20, 13

    def __init__(c, name, seed, over):
        o = {**FIXED, **SCENARIOS[name], **over}
        T.SCENARIOS.setdefault(name, {})
        super().__init__("engine", name, seed, o)

    def make(c):
        o, z, r = c.o, c.site, c.r
        s = c.shape = Shape(z.nch, o["hid"], o["inter"], o["per"])
        first = o["first"]
        c.net = net = Net(r, s, o["layers"], o["experts"], o["nf"], o["nr"], first, o["tokens"], o["k"])
        words, x6 = sum(s.beats), lambda v: v & 63
        c.const = dict(nf=o["nf"], nr=o["nr"], first=first, ktop=o["k"] - 1, s32=int(o["per"] == 32), grps=s.grps[0] | s.grps[1] << 6, units=s.units[0] | s.units[1] << 7, pad=s.pad[0] | s.pad[1] << 6, pages=s.pages[0] | s.pages[1] << 16,
                       exp=x6(net.exp_i) | x6(net.exp_o) << 6 | x6(net.exp_d) << 12, ring=o["ring"] * words, rwords=words, rdown=s.beats[0], lead=o["lead"], **spaces(*s.lines, o["live"], o["back"]))
        c.o["groups"] = s.grps[1]
        c.hid_act = o["hid"]
        num = np.sort(r.choice(z.tokens, o["tokens"], replace=False))   # numbers of the tokens
        c.layers = []
        units = o["hid"] // 32
        for i in range(o["layers"]):
            codes, scales, picks, gates = net.inputs(i)
            want = net.sums(i, codes, scales, picks, gates)
            net.step(want)
            f = dict(op=0, set=0, tag=i + 1, page=i * o["nf"] * sum(s.pages), res=(1 << c.HA_W) + i * o["nr"] * words, layer=i, step=7, sbase=(4096 * 64 + i * 64 * 1024) & ~3, sstep=units * z.stacks, kstep=units, lasts=0)
            f.update(c.adds(i))
            c.layers.append(dict(T=num, picks=picks, gates=gates, codes=codes, scales=scales, sums={int(num[t]): v for t, v in want.items()}, f=f,
                                 inside=((picks >= first) & (picks < first + o["nf"] + o["nr"])).any(1), order=[]))
        if o["lost"]:
            la, e, part, ch, lane = o["lost"]
            page = (la * o["nf"] + e) * sum(s.pages) + (s.pages[0] if part else 0)
            c.lost = dict(layer=la, channel=ch, lane=lane, page=page)
            c.plus["bad_page"] = page * 4 + lane + ch * ((1 << c.MEM_LG) // z.nch // 64)
            hit = {int(num[t]) for t in np.flatnonzero((c.layers[la]["picks"] == first + e).any(1))}
            assert hit, "nobody wants this expert"
            c.layers[la]["loose"] = {(z.die_of(t), z.half_of(t), z.unit_of(t, c.layers[la]["f"], g, q)) for t in hit for g in range(s.grps[1]) for q in range(z.nch) if part == 0 or q == ch}
        c.send()

    def write(c, work):
        super().write(work)
        c.net.write_flash(work / "flash.hex", c.MEM_LG)
        for i in range(c.site.nch): c.net.write_hbm(work / f"hbm{i}.hex", i, 1 << c.HA_W)


def play(kind, name, seed, over, quiet=False, exe=None):
    c = RealCase(name, seed, over)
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
