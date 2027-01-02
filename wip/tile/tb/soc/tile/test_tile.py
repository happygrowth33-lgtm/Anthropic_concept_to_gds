"""One attention tile in the simulator: world.py around the RTL. What to run comes in the environment, see run.py."""
import json
import os
import time

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

import cases as C
import tile_ref as T
import world as W

E = os.environ
SHAPE, WHAT = E.get("SHAPE", "chip16"), E.get("WHAT", "mixed")
SEEDS = [int(s) for a in E.get("SEEDS", "1").split(",") for s in (range(int(a.split("-")[0]), int(a.split("-")[-1]) + 1))]


class Rig:
    def __init__(s, dut):
        s.dut, s.running = dut, False

    async def reset(s, me, g):
        d, z = s.dut, T.SHAPES[SHAPE]
        x, y = me.xy(z)
        d.x.value, d.y.value, d.die.value, d.in_ctl.value = x, y, me.die, 0
        d.rst_n.value = 0
        if not s.running:
            cocotb.start_soon(Clock(d.clk, 2, "ns").start())
            s.running = True
        for _ in range(int(g.integers(3, 12))):
            await RisingEdge(d.clk)
        await FallingEdge(d.clk)
        d.rst_n.value = 1

    async def play(s, w, most=10_000_000):
        """until everything has ended, then a while longer: nothing may come"""
        d = s.dut
        got, ctl, in_mo, in_so, mi_q, si_q, clk = d.got, d.in_ctl, d.in_mo, d.in_so, d.mi_q, d.si_q, d.clk
        edge, old, rest = FallingEdge(clk), None, 200
        try:
            while rest:
                await edge
                v = int(got.value)
                mo, so, a, b = w.cycle(int(mi_q.value) if v & 2 else None, int(si_q.value) if v & 1 else None)
                new = (mo is not None) << 3 | (so is not None) << 2 | a << 1 | b
                if new != old:
                    ctl.value = old = new
                if mo is not None: in_mo.value = mo
                if so is not None: in_so.value = so
                if w.finished: rest -= 1
                if w.now >= most: raise W.Fault("too many cycles", w.state())
            w.end_check()
        except W.Fault as e:
            raise AssertionError(f"cycle {w.now}: {' | '.join(str(a) for a in e.args)}\n  {w.state()}") from None

    def counters(s): return {n: int(getattr(s.dut, n).value) for n in ("cycles", "beats", "first_beat", "last_beat", "pauses", "both_busy", "out_wait", "err")}


def report(**k): print("RESULT " + json.dumps(k), flush=True)


async def one(rig, m, seed, how, name, before=None, after=None):
    g = np.random.default_rng([seed, 3])
    await rig.reset(m.me, g)
    w = C.world(m, seed, **how)
    if before: before(w)
    t = time.time()
    await rig.play(w)
    n = rig.counters()
    want = sum(e.job.beats for e in m.entries if not e.job.idle)
    W.need(n["beats"] == want, "beats in the rows", n["beats"], want)
    W.need(name.startswith("regs") or bool(n["err"]) == any(e.job.error for e in m.entries), "error output", n["err"])
    if after: after(w, n)
    span = n["last_beat"] - n["first_beat"] + 1 if want else 0
    report(name=name, shape=SHAPE, seed=seed, tile=str(m.me), records=len(m.entries), idle=sum(e.job.idle for e in m.entries), cycles=w.now, beats=want, span=span, busy=round(want / span, 4) if span else 0, **w.stat, per_packet=round(w.stat["fields"] / max(1, w.stat["req"]), 2), seconds=round(time.time() - t, 1))
    return w, n


# ---------------------------------------------------------------------------------------------------- registers, hold, errors
def play_script(w, steps):
    """steps: a generator that yields what it waits for: a number of cycles, or a function that becomes true"""
    todo = [0]

    def tick(w):
        c = todo[0]
        if w.now >= c if isinstance(c, int) else c():
            try:
                c = next(steps)
                todo[0] = w.now + c if isinstance(c, int) else c
            except StopIteration:
                w.tick = None
    w.tick = tick


def registers(w, d, n_errors):
    """What the controller may do with the registers of a tile; the records of the world run in between."""
    R = T.R.REGS
    z, got = w.z, {}

    def read(offset, want, what):
        got.clear()
        w.reg_read(offset, lambda v: got.update(v=v))
        yield lambda: "v" in got
        W.need(want is None or got["v"] == want, "register", what, hex(got["v"]), want if want is None else hex(want))

    def write(offset, value, **k):
        w._ctl(0, w.reg_write(offset, value, **k))
        yield 60

    yield 400
    yield from read(R["ID"], 0x54490001, "kind and version")
    yield from read(R["ERRORS"], 0, "errors after the start")
    yield from read(0, 0, "counter 0 is always 0")
    for c in (1, 31, 32, 63):
        yield from read(4 * c, w.cnt[c], f"counter {c}")
    yield from read(R["REQTAB"], 0, "the table cannot be read")
    # hold: four records come, none may start
    yield from write(R["HOLD"], 1)
    yield from read(R["HOLD"], 1, "hold")
    w.held = True
    w.recs_at = 0
    yield 2500
    W.need(w.stat["req"] == w.stat["add"] == w.stat["ack"] == 0, "a record starts although the tile is on hold")
    # an error is told to a counter of another node, once
    counter, x, y = 9, int(w.g.integers(10)), int(w.g.integers(17))
    yield from write(R["ERR_ADD"], counter | x << 8 | y << 12)
    yield from read(R["ERR_ADD"], counter | x << 8 | y << 12, "target of errors")
    if n_errors:
        w.more_adds.append((counter, 1, 1 << x, 1 << y, 0))
    w.held = False
    yield from write(R["HOLD"], 0)
    yield lambda: w.done == len(w.entries)
    yield 100
    W.need(not w.more_adds, "nobody was told of the error")
    yield from read(R["ERRORS"], int(n_errors > 0), "errors: a form that the tile does not know")
    W.need(int(d.err.value) == int(n_errors > 0), "error output")
    # writes that are no whole words change nothing
    w.more_adds.append((counter, 1, 1 << x, 1 << y, 0))
    yield from write(4 * 5, w.cnt[5] ^ 0xFFFF, strobe=3)
    yield from read(4 * 5, w.cnt[5], "a counter after a write of half a word")
    yield from read(R["ERRORS"], int(n_errors > 0) | 16, "errors: half a word")
    yield from write(R["ERRORS"], 1)
    yield from read(R["ERRORS"], 16, "errors: bit 0 deleted")
    yield from write(R["ERR_ADD"], 0)
    # packets of kinds that a tile does not know
    h = W.head("VEC", 0, 1 << w.xy[0], 1 << w.xy[1], 0)
    w._mo(w.now, h << 2048 | 5)
    w._so(0, W.sec("REQ", 1 << w.xy[0], 1 << w.xy[1], 0, 0, 0))
    yield 100
    yield from read(R["ERRORS"], 16 | 4 | 8, "errors: kinds that nobody knows")
    yield from write(R["ERRORS"], 0xFFFFFFFF)
    yield from read(R["ERRORS"], 0, "errors: all deleted")
    W.need(int(d.err.value) == 0, "error output")
    for c in range(64):
        yield from read(4 * c, w.cnt[c], f"counter {c} at the end")
    for i, (what, want) in enumerate((("beats", int(d.beats.value)), ("no beat", None), ("wait", None), ("requests", w.stat["req"]), ("fields", w.stat["fields"]), ("words", w.stat["hwr"]), ("no place", None), ("records", len(w.entries)))):
        yield from read(R["PERF"] + 4 * i, want, f"speed counter {i}: {what}")


# ---------------------------------------------------------------------------------------------------- several tiles must ask for the same
async def agree(rig, seed, how):
    """The fields of a group are the same in every tile that asks (6.4): operands in the whole rectangle and in both halves, weights at the same place of all rectangles."""
    z, g = T.SHAPES[SHAPE], np.random.default_rng([seed, 1])
    a = C.tile(SHAPE, g)
    m = C.shared(SHAPE, a, seed, n=int(E.get("RECORDS", "8")), most=int(E.get("MOST", "600")))
    tiles = [a] + ([T.Tile(a.die, 1 - a.half, a.c, a.p)] if z.half else []) + [T.Tile(a.die, a.half, a.c ^ 1, a.p), T.Tile(a.die, a.half, a.c ^ z.cols // 2, a.p ^ 1)]
    logs = []
    for i, t in enumerate(tiles):
        o = m if t == a else C.again(m, t, seed)
        w, _ = await one(rig, o, seed + 100 * i, C.HOW[how], f"agree {how}")
        logs.append((t, o, w.group_log, w.group_time))
    same = dict(OPR=0, BLK=0)
    for i, (t, o, l, tl) in enumerate(logs):
        for u, q, k, tk in logs[:i]:
            # common groups at one row of ports leave in the same order, or two tiles could wait for each other
            rows = {}
            for key in tl.keys() & tk.keys():
                rows.setdefault((key[1], T.port_node(z, key[2], key[3])[1]), []).append((tl[key], tk[key], key))
            for row, x in rows.items():
                most = before = (-1, None)
                now = None
                for a1, a2, key in sorted(x):
                    if a1 != now: now, before = a1, most
                    W.need(a2 >= before[0], "two tiles ask for common groups in a different order", str(t), str(u), row, key, before[1])
                    most = max(most, (a2, key))
            for e, f in zip(o.entries, q.entries):
                if e.job.idle or f.job.idle: continue
                (_, mi, gn, _), (_, mj, gm, _) = T.rectangle(z, t, e.rec), T.rectangle(z, u, e.rec)
                for kind, ok in (("OPR", gn == gm), ("BLK", mi == mj and t.half == u.half)):
                    if ok:
                        x, y = ({key: v for key, v in s.items() if key[0] == e.n and key[1] == kind} for s in (l, k))
                        W.need(x == y, "two tiles of a group ask for different fields", kind, f"record {e.n}", str(t), str(u), sorted(set(x.items()) ^ set(y.items()), key=str)[:4])
                        same[kind] += len(x)
    W.need(same["OPR"] and same["BLK"], "nothing was compared", same)
    report(name="agree", shape=SHAPE, seed=seed, tiles=[str(t) for t in tiles], same=same)


async def meet(rig, seed, how):
    """Matrices in slices, played by tiles of different rectangles: groups of two records that are open together must have different numbers at every port, because a port only counts (6.4)."""
    z, g = T.SHAPES[SHAPE], np.random.default_rng([seed, 1])
    a = C.tile(SHAPE, g)
    m = C.slices(SHAPE, a, seed, n=int(E.get("RECORDS", "8")), wait="none")
    tiles = [a] + [t for t in (T.Tile(a.die, a.half, a.c ^ z.cols // 2, a.p), T.Tile(a.die, a.half, a.c, a.p ^ len(z.tile_y[0]) // 2), T.Tile(a.die, a.half, a.c ^ z.cols // 2, a.p ^ len(z.tile_y[0]) // 2)) if t != a]
    at, n = {}, 0
    for i, t in enumerate(tiles):
        o = m if t == a else C.again(m, t, seed)
        w, _ = await one(rig, o, seed + 100 * i, C.HOW[how], f"meet {how}")
        for (rec, kind, half, port, gidx, word), v in w.group_log.items():
            n += 1
            for (rec2, kind2, word2), u in at.setdefault((half, port, gidx), set()):
                one_place = all(T.rectangle(z, t, m.entries[r].rec)[2] == T.rectangle(z, u, m.entries[r].rec)[2] for r in (rec, rec2))      # tiles of one rectangle come one after another
                W.need(one_place or abs(rec2 - rec) > 3 or (rec2, kind2, word2) == (rec, kind, word) or kind == kind2 == "BLK" and rec == rec2,       # weights of one record: block n + 32 is asked for only after block n has come
                       "two groups with the same number at one port, and their records may be open together", f"half {half} port {port} gidx {gidx:#x}: record {rec} word {word:#x} ({t}) and record {rec2} word {word2:#x} ({u})")
            at[half, port, gidx].add(((rec, kind, word), t))
    report(name="meet", shape=SHAPE, seed=seed, tiles=[str(t) for t in tiles], groups=n, numbers=len(at))


@cocotb.test()
async def tile(dut):
    rig = Rig(dut)
    for what, seed in ((k, n) for k in WHAT.split(",") for n in SEEDS):
        g = np.random.default_rng([seed, 1])
        me = C.tile(SHAPE, g)
        how = E.get("HOW") or C.MANNERS[seed % 6]
        n, most, blocks = int(E.get("RECORDS", "12")), int(E.get("MOST", "1200")), int(E.get("BLOCKS", "8"))
        dut._log.info(f"{what} seed {seed}: {me}, {how}")
        before = None
        if what == "first":                                             # one matrix, nothing else
            m = C.Maker(SHAPE, me, seed)
            m.matrix(most=600, wait="none", kinds=("codes", "codes"))
        elif what == "agree":
            await agree(rig, seed, how)
            continue
        elif what == "meet":
            await meet(rig, seed, how)
            continue
        elif what == "regs":
            m = C.mixed(SHAPE, me, seed, n=6, most=300, blocks=3, errors=False)
            errors = seed % 3
            for _ in range(errors): m.error()

            def before(w, errors=errors):
                w.recs_at = 1 << 60                                     # no record before the script lets them go
                play_script(w, registers(w, dut, errors))
        elif what == "slices":                                          # weights that nobody asked for, tags that come back after four records
            m = C.slices(SHAPE, me, seed, n=max(n, 16))
        elif what.startswith("rate"):                                   # rate_mat, rate_att: how busy are the rows?
            m = C.rate(SHAPE, me, seed, what[5:], n=int(E.get("RECORDS", "5")), beats=int(E.get("BEATS", "112")), outs=int(E.get("OUTS", "256")), blocks=int(E.get("BLOCKS", "64")))
        elif what in ("m4", "v41"):                                     # records of the product tables
            import real
            m = real.fill(C.Maker(SHAPE, me, seed), what, int(E.get("FIRST", "0")), n, beats=int(E.get("MOST", "20000")), blocks=int(E.get("BLOCKS", "16")))
        else:
            m = C.mixed(SHAPE, me, seed, n=n, most=most, blocks=blocks, only=what if what in ("mat", "att") else None)
        await one(rig, m, seed, C.HOW[how], f"{what} {how}", before=before)
