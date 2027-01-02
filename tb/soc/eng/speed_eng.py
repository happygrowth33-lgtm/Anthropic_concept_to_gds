"""How fast the whole stack is with the timing of the product: eng_stack with NCH channels of 32 rows, experts of real size, 192 GB/s of flash and 205 GB/s of HBM for each channel, the down results in HBM, a ring
link of 21 stations, the network with the times of soc.md 5.5. The same work as in tb/engine/test_speed.py (choices, pause, ring), which has none of these blocks, so the numbers stand beside results/engine_speed.json:
what is missing there costs the adapter, the store of the down results or the way to HBM. As there the tiles have the timing of the product and no arithmetic (tb/engine/fast_models.sv): what the sums hold is not
looked at, but each has to come once and to its place, and every layer has to end after its last ACK.

  python tb/soc/eng/run.py speed m4 v41f [NCH=4] [EXPERTS=24] [LAYERS=4] [SKIP=2] [PART=1] [COPIES=1 share=1]
PART=2 (as it is without a word): half of the tokens draw among half of the experts, so an expert has as many tokens as in the full run and the layers can be shorter.
COPIES=1: beside the layers every channel copies pages from flash to HBM and others from HBM to flash, with share/256 of the wires; every copy is compared word by word (tb_stack.sv)."""
import json
import os
import shutil
import time

import numpy as np
import ref_adapter as A
import run
import test_eng as T
from net import Shape

ROWS, STACKS, SHARE, ATT, RING = 32, 4, 96, 0.235, 0.5
EXPERTS = {"m4": 8, "v41f": 16}                                         # of the stack; the pause between two layers must hold the activations of all tokens, and that is so with these numbers and PART=2
MODELS = {"m4": dict(hid=7168, inter=5120, per=16, k=4, tokens=1024, live=(1, 3), back=(1, 1), lead=1), "v41f": dict(hid=5120, inter=2304, per=32, k=6, tokens=768, live=(2, 3), back=(2, 3), lead=2)}


class All:
    def __contains__(s, x): return True


class SpeedCase(T.Case):
    def __init__(c, name, over):
        c.par = dict(EXPERTS=EXPERTS[name], LAYERS=3, SKIP=1, PART=2, COPIES=0, PAGES=200, ZIPF=0, NCH=2, seed=1, STORE=1 << 20) | over
        T.SCENARIOS.setdefault(name, {})
        super().__init__("speed", name, c.par["seed"], {**T.FIXED, "die": "chip", "nch": c.par["NCH"], "layers": c.par["LAYERS"], **MODELS[name]})

    def make(c):
        from real_eng import spaces
        m, z, p, r = MODELS[c.name], c.site, c.par, c.r
        s = c.shape = Shape(16, m["hid"], m["inter"], m["per"])         # each channel has the groups that it has beside fifteen others
        nf, k, tokens, NCH = p["EXPERTS"], m["k"], m["tokens"] // p["PART"], p["NCH"]
        assert ATT * nf * sum(s.pages) * 4 * 4096 / 192 > tokens * (s.lines[0] // 2), "the pause does not hold the activations: more experts or a larger PART"
        words, each = sum(s.beats), sum(s.pages) * 4 * 4096 / 192       # of an expert on a channel: words of 256 bytes, cycles of the wires
        c.words, c.layer = words, nf * each
        x = lambda v: v[0] | v[1] << 6
        f = c.const = dict(nf=nf, nr=0, first=0, ktop=k - 1, s32=int(m["per"] == 32), grps=x(s.grps), units=s.units[0] | s.units[1] << 7, pad=x(s.pad), pages=s.pages[0] | s.pages[1] << 16, exp=0, ring=min(round(RING * nf * words), 1 << 20),
                           rwords=words, rdown=s.beats[0], lead=m["lead"], **spaces(*s.lines, m["live"], m["back"]))
        c.consts, c.copies, c.events, c.others, c.waited, c.held, c.answers = [f], [], [], [], [], 0, []
        L, pause = c.lines, round(ATT * nf * each)
        L.append((0, 0, 0, 0, 0, A.reg_word(z, 0x208, 1, 31, data=p["STORE"], x=z.ctl[0], y=z.ctl[1])))
        L.append((0, 4, 0, 0, 0, A.rec(z, "eng_const", 2, op=2, set=0, tag=99, **f)))
        units, c.layers, gate, total = NCH * s.grps[1], [], (0, 0), 0
        act = {t: A.act_words(z, 0, t, np.zeros((s.lines[0] // 2, 128), int), np.zeros((s.lines[0] // 2, 8), int)) for t in range(tokens)}
        c.packets = tokens * (s.lines[0] // 2)
        for i in range(p["LAYERS"]):
            n = STACKS * SHARE // p["PART"]
            slope = p["ZIPF"] / 100 * np.log(r.permutation(n) + 1.0)                    # ZIPF=100: weight 1 / rank; 0: every expert is equally likely; no repetition for a token
            T_, picks = np.arange(tokens), np.argsort(slope - r.gumbel(size=(tokens, n)), 1)[:, :k]
            inside = (picks < nf).any(1)
            total += 1
            g = dict(op=0, set=0, tag=i + 1, page=i * nf * sum(s.pages), res=0, layer=i, step=7, sbase=(4096 + i * 1024) * 64, sstep=units * z.stacks, kstep=units, lasts=16, add_cnt=1, add_val=1, add_far=2, add_xm=0x1FE, add_ym=1 << z.vec_y, wait_cnt=0, wait_val=0)
            c.layers.append(dict(f=g, sums={int(t): np.zeros(units * 32, np.uint32) for t in T_[inside]}, inside=inside, loose=All(), picks=picks, T=T_, order=[]))
            L.append((0, 2, 0, 0, 0, A.rec(z, "eng_layer", 0, **g)))
            for d in range(2):
                for x_ in range(1, 9):
                    mine = [int(t) for t in T_ if z.tile_of(int(t))[:2] == (d, x_)]
                    st = [(0, w) for t in mine for w in act[t]] + [(1, w) for w in A.cho_words(z, [(t, q, int(picks[t, q]), 16256) for t in mine for q in range(k)], whole=k)]
                    for n, (place, w) in enumerate(st): L.append((8 * d + x_, place, *(gate if n == 0 else (0, 0)), max(1, pause - c.packets) if n == 0 and i else 0, w))
            gate = (1, total)
        c.plus.update(adds=2 * p["LAYERS"], brief=1, part0=s.lines[0], part1=s.lines[1] * NCH // 16, lo=1 << 21, hi=1 << 22, tr=2000, rate=192, hrate=205, hlat=150, limit=60000 + 2 * pause)

    def write(c, work):
        super().write(work)
        p = c.par
        cmd = lambda tag, write, pg, word, n: tag << 68 | write << 65 | pg >> 2 << 43 | (pg & 3) << 41 | word << 16 | n
        n, NCH = p["PAGES"], p["NCH"]
        with open(work / "prog.txt", "w") as f:
            for i in range(p["LAYERS"] * p["COPIES"]):                  # one each way for every layer
                for ch in range(NCH):
                    f.write("%d %d %x\n" % (2000 + round(i * c.layer), ch, cmd(4 * i + 1, 0, (32 + i) << 17, (1 << 21) + 2 * i * 16 * n, n)))
                    f.write("%d %d %x\n" % (2000 + round(i * c.layer), ch, cmd(4 * i + 2, 1, (48 + i) << 17, (1 << 21) + (2 * i + 1) * 16 * n, min(n, 128))))

    def judge_speed(c, work, text):
        """-> (what is wrong, line of numbers)"""
        NCH = c.par["NCH"]
        c.o["loose"] = False
        wrong = [] if "END cycles" in text else ["the run did not end: " + " | ".join(text.strip().splitlines()[-8:])[:900]]
        wrong += [x[:300] for x in text.splitlines() if "%Error" in x or "Assertion failed" in x][:1]
        log = []
        with open(work / "log.txt") as f:
            for x in f:
                t, way, d = x.split(" ", 2)
                if way == "V": wrong.append(x)
                else: log.append((int(t), way, int(d, 16)))
        c.j = j = A.Judge(c.site, [dict(f=l["f"], want=A.expect_layer(c.site, l["f"], l["sums"]), loose=l["loose"]) for l in c.layers])
        j.run(log, final="END cycles" in text)
        wrong += j.wrong
        ends = [tuple(map(int, x.split()[1:3])) for x in (work / "eng.txt").read_text().splitlines() if x[0] == "D"]
        if len(ends) != len(c.layers): return wrong + [f"{len(ends)} layers have ended"], {}
        a, b, n = ends[c.par["SKIP"] - 1], ends[-1], c.par["LAYERS"] - c.par["SKIP"]
        span = b[0] - a[0]
        return wrong, dict(model=c.name, channels=NCH, zipf=c.par["ZIPF"] / 100, copies=c.par["COPIES"], experts=c.par["EXPERTS"], longest_list=max(int(np.bincount(l["picks"].ravel(), minlength=c.par["EXPERTS"])[:c.par["EXPERTS"]].max()) for l in c.layers), layers=c.par["LAYERS"], tokens=len(c.layers[0]["T"]), layer_us=round(c.layer / 1000, 1), measured_layer_us=round(span / n / 1000, 1), useful_gbs=round(n * c.const["nf"] * c.words * 256 / span, 1),
                           link_gbs=round((b[1] - a[1]) * 64 / NCH / span, 1), layer_times_us=[round((y[0] - x[0]) / 1000, 1) for x, y in zip(ends, ends[1:])], sums_here=[int(l["inside"].sum()) for l in c.layers], pieces=j.quarters)


def play(name, over, exe):
    c = SpeedCase(name, over)
    c.make()
    work = exe.parent / "runs" / f"speed_{name}_{os.getpid()}"
    work.mkdir(parents=True, exist_ok=True)
    c.write(work)
    c.plus.update({k: v for k, v in over.items() if k not in c.par})
    t = time.time()
    text = run.simulate(exe, work, c.plus, timeout=5400)
    wrong, d = c.judge_speed(work, text)
    rate = next((x for x in text.splitlines() if x.startswith("RATE")), "")
    print(f"{'FAIL' if wrong else 'ok  '} speed {name}: {json.dumps(d)} | {rate} | {time.time() - t:.0f} s of simulation", flush=True)
    for x in wrong[:8]: print("     ", x[:500])
    if not wrong and not os.environ.get("KEEP"): shutil.rmtree(work)
    return not wrong
