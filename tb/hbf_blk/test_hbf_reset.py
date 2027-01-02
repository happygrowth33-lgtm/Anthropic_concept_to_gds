"""A reset in every step of the engine, and a second one in every step of the walk that repairs the tables after the first.

  python tb/hbf_blk/run.py reset PL_LG=4"""
import cocotb

import test_hbf_blk as base
from bench import BAD, CLEAR, ERASE, FREE, NB, NONE, NP, NX, PAGES, STEPS, SWAP, USED, ZONES, Bench, Entry, Phy, need

WALK = [s for s in STEPS if s[:2] == "W_"]


def at(t, step):
    return STEPS[t.out("st")] == step


async def cut_walk(t, step):
    """A walk that ends in this step, by a reset. The model does the whole walk: what the next one finds must make no difference."""
    t.m.walk(t.now.lost_limit)
    await t.cycle(8)
    t.inp["walk"] = 1
    await t.cycle(t.rng.randrange(1, NP * 30))
    await t.until(lambda: at(t, step), step)
    t.m.did("reset in state " + step)
    t.d.rst_n.value = 0
    t.forget()
    t.inp["own"] = 1
    t.drive()
    t.last |= dict(st="IDLE", kind="K_TB", er_valid=0)
    await t.cycle(t.rng.randrange(2, 6))
    t.d.rst_n.value = 1
    await t.cycle(2)


def any_contents(m, r):
    """Tables as no traffic would leave them: blocks that two entries name, numbers that do not exist, rewrites, pages under way."""
    for p in range(NP):
        for n in range(NX):
            m.f[p][n] = Phy(r.choice((FREE, USED, USED, BAD)), r.randrange(4), r.randrange(20), r.getrandbits(20))
        for b in range(NB):
            pick = (lambda: b) if r.random() < 0.6 else (lambda: r.choice((r.randrange(NX), r.randrange(128), NONE)))
            m.e[b, p] = Entry(pick(), old=r.choice((r.randrange(NX), r.randrange(128))), next=r.randrange(PAGES + 1), over=r.randrange(2),
                              **{k: int(r.random() < 0.2) for k in ("blank", "failed", "retired", "busy")}, keep=r.randrange(2))


@cocotb.test()
async def walk_cut_short(dut):
    """Any contents of the tables, one to three walks that a reset ends, three times in each step, then a whole one. What it leaves is what
    a single walk would have made: nothing that a cut one has repaired already makes a difference."""
    t = Bench(dut)
    m, r = t.m, t.rng
    await t.start()
    todo, rewrites = 3 * WALK, 0
    r.shuffle(todo)
    while todo:
        any_contents(m, r)
        t.settings(**base.anything(r))
        t.inp["own"] = 1
        await t.cycle(3)
        t.load()
        await t.until(lambda: not t.tb, "writes of the tables")
        for _ in range(min(len(todo), r.randrange(1, 4))):
            await cut_walk(t, todo.pop())
        await t.walk()
        rewrites += sum(e.keep and m.f[p][e.old].state == USED for (_, p), e in m.e.items())
        await t.cycle(50)
    need(rewrites > 50 and m.count["walk: block without a physical one"] > 50, "too little that a cut walk could have spoilt")
    base.said(t)


@cocotb.test()
async def resets_one_after_the_other(dut):
    """Reset in the middle of the traffic, one to three more in the walks that follow, then a whole one, and life goes on. Half of the
    first ones come between the two entries of a swap: both name the same block then."""
    t = Bench(dut)
    base.tables(t, bad=0.1)
    t.settings(**base.anything(t.rng))
    await t.start()
    f = base.Traffic(t, write=0.15, jobs=0.0002, fail=0.05, erfail=0.15)      # a swap empties whole zones: few of them
    await f.run(6000)
    whole, cuts = t.walk, []

    async def walk():
        while cuts:
            await cut_walk(t, cuts.pop())
        await whole()

    t.walk = walk
    todo = 3 * WALK
    t.rng.shuffle(todo)
    while todo:
        t.settings(**base.anything(t.rng) | dict(keep=int(t.rng.random() < 0.8)))
        await f.run(t.rng.randrange(400, 1200))
        if t.rng.random() < 0.5:
            await f.run(4000, until=lambda: t.job is None and not t.m.job_s)
            t.job = (SWAP, *t.rng.sample(range(ZONES), 2), 0)
            await f.run(4000, until=lambda: at(t, "SWP"))
        cuts += [todo.pop() for _ in range(min(len(todo), t.rng.randrange(1, 4)))]
        await t.reset()
        f.clear()
        await t.read_all()
    need(t.m.count.get("walk: block without a physical one"), "no swap cut in two")
    await f.run(2000)
    await f.rest()
    base.said(t)


async def both_blocks_cleared(t):
    """The step that random traffic hardly ever brings about: lost pages are forgotten in both blocks of a rewrite with KEEP. A reset
    that comes now leaves the count of the old block as it was."""
    m = t.m
    t.settings(wls=1, keep=1, lost_limit=3, rd_limit=1 << 19)
    await t.cycle(4)
    b, p = next((b, p) for p in range(NP) for b in range(NB) if m.spare(p) > 0 and not m.e[b, p].retired)
    await t.fill(b, p)
    need(await t.write(b, p, 0) == 0 and m.e[b, p].keep, "a rewrite with KEEP is under way")
    base.lose(t, b, p, 0)
    base.lose(t, b, p, 1)                                   # page 1 is still read from the old block
    await t.rest()
    need(m.f[p][m.e[b, p].phys].lost and m.f[p][m.e[b, p].old].lost, "lost pages in both blocks")
    t.job = (CLEAR, 0, 0, (1 << ZONES) - 1)
    await t.until(lambda: at(t, "ACT2"), "ACT2")


@cocotb.test()
async def reset_in_every_step(dut):
    """Each step of the engine once, in any order: a reset, a walk, everything compared. TBW: hbf_boot writes the tables, and begins again."""
    t = Bench(dut)
    base.tables(t, bad=0.15)
    t.settings(**base.anything(t.rng))
    await t.start()
    f = base.Traffic(t, write=0.15, jobs=0.01, regs=0.01, fail=0.08, erfail=0.15)
    steps = [s for s in STEPS if s not in WALK]
    t.rng.shuffle(steps)
    steps.sort(key=lambda s: s != "ACT2")                   # this one first, as long as there are spare blocks
    never, waited = [], {}

    def erase():
        if not (t.m.job_e or t.m.job_s or t.stop):
            t.job = (ERASE, 0, 0, (1 << ZONES) - 1)
    for step in steps:
        await f.run(t.rng.randrange(100, 400))
        began = t.k
        if step == "TBW":
            await f.rest()
            t.inp["own"] = 1
            await t.cycle(3)
            t.load()
            await t.cycle(t.rng.randrange(1, 200))
            await t.until(lambda: at(t, step), step)
            whole = t.walk

            async def again():
                t.load()
                await t.until(lambda: not t.tb, "writes of the tables", 20000)
                await whole()
            t.walk = again
            await t.reset()
            t.walk = whole
        elif step == "ACT2":
            await f.rest()
            await both_blocks_cleared(t)
            await t.reset()
        else:
            if step in ("SE1", "SE2", "SEP"):               # these belong to a Secure Erase: no other jobs until one is there
                f.job = erase
            for _ in range(40):                             # some come about with KEEP only
                await f.run(1000, until=lambda: at(t, step))
                if at(t, step):
                    break
                t.settings(**base.anything(t.rng))
            else:
                never.append(step)
            f.__dict__.pop("job", None)
            waited[step] = t.k - began
            if step in never:
                continue
            await t.reset()
        f.clear()
        await t.read_all()
        t.settings(**base.anything(t.rng))
    await f.run(2000)
    await f.rest()
    base.said(t)
    dut._log.info("cycles until a step was there: %s", dict(sorted(waited.items(), key=lambda x: -x[1])))
    need(not never, "steps that did not come about:", never)
