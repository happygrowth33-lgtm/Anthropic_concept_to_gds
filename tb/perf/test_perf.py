"""Runs of tb_perf.sv: both dies from no supply, the link comes up, the firmware opens the channel, then whole layers of a real model.

Several runs share one start: the simulation is copied (fork) when the channel is open, and every copy goes on with the settings of its run. A run with OF=<name>
is a copy of the run <name> just before the end of its first layer and goes on with its own TR, SHIFT, RBER, US and LAYERS; so it needs no first layer of its own.
Settings of a run (NAME=value behind `run.py run`; / stands between two runs):
  MODEL=m4 | v41f     shapes of MiniMax M4 or DeepSeek-V4.1-Flash
  EXPERTS=<n>         experts of a layer on this stack, 96 in the product. With fewer of them pause, ring and the time of the choices are scaled
  LAYERS=<n>          layers with tokens; the stream runs on into the one behind them
  ATT=<x>[,<x> ..]    pause before every layer, in read times of a layer (EXPERTS experts); the last one counts for all layers behind it
  US=<x>[,<x> ..]     the same in us for 96 experts, as model/step gives them (scaled with EXPERTS)
  RING=<x>            ring in HBM, in layers                                               RES=<n>  experts that stay in HBM (part of EXPERTS)
  BLOCKS=<n>[,<n> ..] blocks of 4 KiB that attention reads from this HBM port before every layer of 96 experts (scaled with EXPERTS), evenly over the pause
                      or, with FAST=1, as fast as the port gives them; K_SHARE=<n>: its part of the controller's time in 1/256
  TR=<ns>             time of a page in the array             SHIFT=<n>  pages per 1000 whose read level has moved (second reads)
  RBER=<x>            raw bit errors                          LAT=<cycles>  way of the PHYs
  SPACES=<gate+up live, down live, gate+up background, down background>  split of the activation RAMs   LEAD=<see cfg_lead in expert_engine.sv>
  AT=pause            with OF=: the copy is made just before the first choice of the run <name> instead; only SPACES and LEAD can differ
  SAMPLE=<n>          tokens of every layer whose sums are compared bit for bit with the reference (all: every one)
  SKIP=<n>            layers before the measurement           SEED, BIN=<cycles of a line of bins.csv>
  STOP=<cycles>       end after so many cycles, whatever has been reached (first words, profile of the simulator)
  AFTER=<n>           end when n of the LAYERS have their last sum: what the words of the next layer do to the end of the last one that counts is in it
"""
import ctypes
import fcntl
import json
import os
import shutil
import sys
import time
import traceback
from pathlib import Path

import cocotb
import numpy as np
import ref_perf
from cocotb.triggers import First, RisingEdge, Timer
from cocotb.utils import get_sim_time
from net import Shape
from test_dispatch import pack, spaces

import analyse

SET = {}                                                # of the run that goes on in this process
BASE, P = Path(os.environ.get("WORK", ".")), {k: int(v) for k, v in (a.split("=") for a in os.environ.get("PERF_PARAMS", "").split(",") if a)}
PAGES = 1 << P.get("PL_LG", 7) + P.get("BLK_LG", 10) + P.get("LB_W", 2)
# channels of a stack, hidden, expert hidden, numbers per scale, choices, tokens of a layer, spaces for gate+up and down inputs: live, background, lead
MODELS = {"m4": (16, 7168, 5120, 16, 4, 1024, (1, 3), (1, 1), 1), "v41f": (16, 5120, 2304, 32, 6, 768, (2, 3), (2, 3), 2)}
STACKS, SHARE = 4, 96                                   # experts of a layer: 384
CTL, STAT, LOW, HIGH, GO, CNT = 0x8000, 0x8004, 0x8008, 0x800C, 0x8010, 0x8040
WRITE, MMIO, READY, DOWN, ERROR = 1 << 31, 1 << 30, 1 << 16, 1 << 17, 1 << 18
CFG = ("cfg_nf", "cfg_nr", "cfg_first", "cfg_ktop", "cfg_s32", "cfg_grps", "cfg_units", "cfg_pad", "cfg_pages", "cfg_exp_i", "cfg_exp_o", "cfg_exp_d", "cfg_ring", "cfg_rwords", "cfg_rdown",
       "cfg_qmask", "cfg_smask", "cfg_lead", "cfg_qa", "cfg_sa", "cfg_layers", "cfg_tokens", "cfg_wrap")
COUNTERS = ("tx flits", "rx flits", "replays", "repeated", "nops", "crc errors", "sequence errors", "idle", "retrains", "sideband errors")
BUCC, BUCSTS, VID, FIOSZ, MAXDLU, RDCFG, BLKCFG, WRCFG, COPY, ISTAT = 0x00C, 0x010, 0x300, 0x03C, 0x318, 0x330, 0x334, 0x33C, 0x358, 0x370


def E(name, default=None):
    return SET.get(name, default)


def now():
    return get_sim_time("ns")


class Host:
    """The control processor of the compute die: registers beside the link, and through its sideband those of the base die."""

    def __init__(self, dut):
        self.dut, self.turn = dut, 0

    async def reg(self, addr, data=None):
        d = self.dut
        old = int(d.n_ca.value)
        d.cs.value = (data is not None) << 48 | addr << 32 | (data or 0)
        self.turn ^= 1
        d.cs_go.value = self.turn
        t0 = now()
        while int(d.n_ca.value) == old:
            await Timer(4, "ns")
            assert now() - t0 < 2000, f"no answer from register {addr:#x}"
        return int(d.ca.value)

    async def side(self, how, addr, data=0, ns=100_000):
        if how & WRITE:
            await self.reg(LOW, data)
        await self.reg(GO, how | MMIO | addr)
        t0 = now()
        while (s := await self.reg(STAT)) >> 5 & 1:
            await Timer(100, "ns")
            assert now() - t0 < ns, f"the access to {addr:#x} of the base die does not end"
        assert s >> 8 & 7 == 0, f"register {addr:#x} of the base die: status {s >> 8 & 7}"
        return await self.reg(LOW)

    async def link_up(self, ns=100_000):
        t0, s = now(), 0
        while s & (READY | DOWN | ERROR) != READY:
            assert now() - t0 < ns, f"the link does not come up: STAT {s:#x}, PHY {int(self.dut.phy_state.value):#x}"
            await Timer(200, "ns")
            s = await self.reg(STAT)

    async def open_channel(self):
        """What the firmware does with a channel after READY (tb/hbf_client/host.py), as far as registers go."""
        assert await self.side(0, BUCSTS) & 3 == 1, "the channel is not ready"
        assert await self.side(0, VID) >> 16 == 0x4246, "not this product"
        size = 4 * await self.side(0, FIOSZ)
        assert size == PAGES, f"the channel has {size} pages, the bench thinks {PAGES}"
        units = await self.side(0, MAXDLU)
        for a, v in ((RDCFG, 5 << 8 | 3 << 4), (BLKCFG, 2 << 4 | 1), (WRCFG, 128 << 16 | 128 << 8 | units), (ISTAT, 0x7FFF)):
            await self.side(WRITE, a, v)
        await self.side(WRITE, BUCC, await self.side(0, BUCC) & ~0xC1 | 1 << 6 | 1)

    async def settled(self, ns=2_000_000):
        """A start without saved tables owes two copies of them, written beside the traffic: one plane is away for an erase and for every program, 3 ms and 75 us in a
        product. The firmware waits until that is over (tb/hbf_client/host.py), here with the short array times of the start."""
        t0 = now()
        while (n := await self.side(0, COPY)) < 2:
            await Timer(5, "us")
            assert now() - t0 < ns, f"the tables are not saved: copy {n}"

    async def counters(self):
        return {n: await self.reg(CNT + 4 * k) for k, n in enumerate(COUNTERS)}


def choices(r, tokens, k):
    """(tokens, k) numbers of experts, without repetition, every expert equally likely; those of this stack come first (0 .. 95)."""
    return np.argsort(r.random((tokens, STACKS * SHARE)), 1)[:, :k]


def split(here, folder, sizes=None):
    """The copy of the simulation writes its files into its own folder. sizes: how long they were when the copy was made, if the original has written on since."""
    folder.mkdir(parents=True)
    for fd in os.listdir("/proc/self/fd"):
        try:
            path = Path(os.readlink(f"/proc/self/fd/{fd}"))
        except OSError:
            continue
        if path.name in ("bins.csv", "layers.csv", "sums.txt") and path.parent == here.resolve():
            shutil.copy(path, folder / path.name)
            if sizes:
                os.truncate(folder / path.name, sizes[path.name])
            new = os.open(folder / path.name, os.O_WRONLY | os.O_APPEND)
            os.dup2(new, int(fd))
            os.close(new)


def copies(dut, sets, here, bad, sizes=None):
    """One copy of the whole simulation after the other; gives back the settings and the folder in a copy, nothing in the original when all copies have ended."""
    for s in sets:
        pid = os.fork()
        if not pid:
            SET.clear()
            SET.update(s)
            folder = Path(os.environ["RUNS"]) / f"run_{s['AS']}"
            split(here, folder, sizes)
            return folder
        if os.waitpid(pid, 0)[1]:
            bad.append(s["AS"])
    return None


@cocotb.test()
async def perf(dut):
    sets, bad = json.loads(os.environ["SETS"]), []
    SET.update(sets[0])
    host = await both_dies(dut)
    folder = copies(dut, [s for s in sets if "OF" not in s], BASE, bad)
    if folder:
        code = 1
        try:
            await layers_of(dut, host, folder, [{**SET, **s} for s in sets if s.get("OF") == E("AS")])
            code = 0
        except BaseException:                           # nothing of a copy may get back into the runner
            dut._log.error(f"PERF {E('AS')} failed\n{traceback.format_exc()}")
        os._exit(code)
    assert not bad, f"failed: {bad}"


async def both_dies(d):
    """From no supply to an open channel."""
    init = dict(half=500, phase=int(np.random.default_rng([int(E("SEED", 1)), 1]).integers(1000)), jitter=40, power=0, rst_n=1, cs_go=0, cs=0, w_lat=int(E("LAT", 8)), w_sb_lat=120, w_err=0,
                f_tr=int(E("BOOT_TR", 200)), f_tprog=500, f_ters=1000, f_rber=0, f_shift_pm=0, f_stall_pm=0, load=0, start=0, **{n: 0 for n in CFG})
    for n, v in init.items():
        getattr(d, n).value = int(v)
    await Timer(3, "ns")
    d.rst_n.value = 0
    await Timer(100, "ns")
    d.power.value = 1
    await Timer(500, "ns")
    d.rst_n.value = 1
    host, w0 = Host(d), time.time()
    await host.link_up()
    t_link = now()
    while not int(d.run.value):
        await Timer(1, "us")
        assert now() < 2_000_000 and not int(d.fatal.value), "the channel does not start"
    d._log.info(f"PERF link up at {t_link:.0f} ns, channel runs at {now():.0f} ns, {time.time() - w0:.0f} s")
    await host.open_channel()
    d._log.info(f"PERF channel open at {now():.0f} ns, {time.time() - w0:.0f} s")
    await host.settled()
    d._log.info(f"PERF tables saved at {now():.0f} ns, {time.time() - w0:.0f} s")
    return host


async def layers_of(dut, host, folder, others=()):
    """The layers of one run, from an open channel to its line in the results. others: the runs that are copies of this one."""
    model, experts, layers, res = E("MODEL", "m4"), int(E("EXPERTS", 96)), int(E("LAYERS", 3)), int(E("RES", 0))
    ring_, seed, stop, after_ = float(E("RING", 0.5)), int(E("SEED", 1)), int(E("STOP", 0)), int(E("AFTER", 0))
    nch, hid, inter, per, k, tokens, live, back, lead = MODELS[model]

    def split_of(live, back, lead):
        """The split of the activation RAMs that this run asks for, else the one of the product."""
        n = [int(x) for x in E("SPACES", "").split(",") if x] or [*live, *back]
        return tuple(n[:2]), tuple(n[2:]), int(E("LEAD", lead))
    live, back, lead = split_of(live, back, lead)
    shape, nf, r = Shape(nch, hid, inter, per), experts - res, np.random.default_rng([seed, 570])
    words, pages = sum(shape.beats), sum(shape.pages)
    each = pages * 4 * 4096 / 192                       # cycles that the link needs for an expert
    wrap = PAGES // (4 * pages * nf)                    # layers that the flash of the bench holds
    late = tokens * k * (1 - experts / SHARE)           # the choices come one per cycle, however few experts there are
    ring = min(round(ring_ * nf * words), 1 << 20)
    chan = ref_perf.Channel(shape, np.load(BASE / "table.npy"), nf, res, wrap)
    chan.binary_points()
    most = max([layers] + [int(o["LAYERS"]) for o in others])
    picks = [choices(r, tokens, k) for _ in range(most)]
    gates = [r.integers(0x3C00, 0x3F80, (tokens, k)) for _ in range(most)]          # BF16 between 2**-7 and 1

    def pauses():
        """Before every layer: attention in cycles, what it reads, how fast; into the files that the bench reads at the edge of load."""
        att = [float(a) * 1000 / (SHARE * each) for a in E("US").split(",")] if E("US") else [float(a) for a in E("ATT", "0.485").split(",")]
        att = (att + [att[-1]] * layers)[:layers]
        pause = [max(2, round(a * experts * each - late)) for a in att]
        blocks = [float(b) for b in E("BLOCKS", "8194" if model == "m4" else "7131").split(",")]
        blocks = [round(b * experts / SHARE) for b in (blocks + [blocks[-1]] * layers)[:layers]]
        pace = [1024 if int(E("FAST", 0)) else min(1024, -(-b * 16 * 1024 // p)) for b, p in zip(blocks, pause)]
        for n, v in dict(p=pause, kn=blocks, kr=pace).items():
            (BASE / f"{n}.hex").write_text("\n".join(f"{x:x}" for x in v + [0] * (16 - layers)) + "\n")
        return att, pause, blocks, pace

    def choose():
        """The choices and their gates, for the bench to read at the same edge; written anew by every copy, because another run may have put its own there."""
        (BASE / "c.hex").write_text("\n".join(f"{int(g) << 16 | int(e):08x}" for p, q in zip(picks, gates) for e, g in zip(p.ravel(), q.ravel())) + "\n")

    def cells():
        dut.f_tr.value, dut.f_tprog.value, dut.f_ters.value = int(E("TR", 2000)), 75_000, 3_000_000
        dut.f_shift_pm.value, dut.f_rber.value = int(E("SHIFT", 0)), int(float(E("RBER", 0)) * 2**32)

    lock = open(BASE / "lock", "w")                     # copies that run side by side share the files from which the bench loads
    fcntl.flock(lock, fcntl.LOCK_EX)
    att, pause, blocks, pace = pauses()
    choose()
    lots = [(int((n := np.bincount(p.ravel(), minlength=STACKS * SHARE)[:experts]).sum()), int((-(-n // 32)).sum()), int(n.max()), int((n == 0).sum())) for p in picks]
    dut._log.info(f"PERF {E('AS')} {model}: {experts} experts ({res} in HBM), {words} words each, {pages * 4} pages each, layer {nf * each / 1000:.1f} us on the link, pauses {pause} cycles with {blocks} blocks of attention, "
                  f"ring {ring} words, flash holds {wrap} layers, binary points {chan.exp_i} {chan.exp_o} {chan.exp_d}, choices, lots, longest list, empty experts per layer {lots}")

    d = dut
    init = dict(cfg_nf=nf, cfg_nr=res, cfg_first=0, cfg_ktop=k - 1, cfg_s32=per == 32, cfg_grps=pack(shape.grps, 6), cfg_units=pack(shape.units, 7), cfg_pad=pack(shape.pad, 6),
                cfg_pages=pack(shape.pages, 16), cfg_exp_i=chan.exp_i & 63, cfg_exp_o=chan.exp_o & 63, cfg_exp_d=chan.exp_d & 63, cfg_ring=ring, cfg_rwords=words, cfg_rdown=shape.beats[0],
                **spaces(*shape.lines, live, back, lead), cfg_layers=layers, cfg_tokens=tokens, cfg_wrap=wrap, w_err=int(float(E("FLIT_ERRORS", 0)) * 2**32))
    assert set(init) - {"w_err"} == set(CFG), set(init) ^ set(CFG)
    for n, v in init.items():
        getattr(d, n).value = int(v)
    d.load.value = 1
    cells()
    await Timer(5, "ns")
    lock.close()
    await Timer(1, "us")
    before = await host.counters()
    d.start.value = 1
    t0, w0, cpu, c0 = now(), time.time(), time.process_time(), int(d.cycles.value)
    c1 = c0                                             # w0, cpu and c1: from where the speed of the simulation counts
    watch, moved, last = ("n_take", "n_words", "n_live", "n_back", "n_hr", "n_sum", "at_layer"), now(), None
    said, checked, right, bad = 0, 0, 0, []
    n = E("SAMPLE", "8")

    def sums(la):
        """The sums of a layer: one for every token that has chosen an expert of this stack, and for a sample of them the right ones."""
        got, here = ref_perf.read_sums(folder / "sums.txt", shape)[la], np.flatnonzero((picks[la] < experts).any(1))
        assert sorted(got) == list(here), f"layer {la}: sums for {len(got)} tokens instead of {len(here)}"
        some, count = here if n == "all" else np.random.default_rng([seed, 571, la]).permutation(here)[:int(n)], 0
        for t, v in chan.sums(la, picks[la], gates[la], np.sort(some)).items():
            wrong = np.flatnonzero(got[t] != v)
            assert not len(wrong), f"layer {la}, token {t}: {len(wrong)} of {len(v)} sums wrong, output {wrong[0]}: {got[t][wrong[0]]:08x} instead of {v[wrong[0]]:08x}"
            count += len(v)
        d._log.info(f"PERF {E('AS')} layer {la}: {count} sums right, bit for bit, of {len(some)} tokens; there are sums for all {len(here)}")
        return count

    while not int(d.finished.value):
        await First(RisingEdge(d.finished), Timer(1 if others else 10, "us"))
        early = bool(others) and others[0].get("AT") == "pause"                     # the first choice of the first layer is near; or the first layer is nearly done
        if others and (int(d.cycles.value) - c0 > pause[0] - 3000 if early else int(d.n_take.value) > nf * words - 3000):
            sizes = {f.name: f.stat().st_size for f in folder.glob("*.*")}
            sys.stdout.flush(), sys.stderr.flush()
            pid = os.fork()                             # this run goes on in a copy of its own; when it has ended, the others start from here, one after the other
            if pid:
                if os.waitpid(pid, 0)[1]:
                    bad.append(E("AS"))
                copy = copies(d, others, folder, bad, sizes)
                if not copy:
                    assert not bad, f"failed: {bad}"
                    return
            others, w0, cpu, c1 = (), time.time(), time.process_time(), int(d.cycles.value)
            if pid:
                bad.clear()
                folder, (live, back, lead) = copy, split_of(live, back, lead)
                for n_, v in spaces(*shape.lines, live, back, lead).items():        # nothing is on its way in the pause
                    getattr(d, n_).value = int(v)
            if pid and not early:
                layers, lock = int(E("LAYERS", 3)), open(BASE / "lock", "w")
                fcntl.flock(lock, fcntl.LOCK_EX)
                att, pause, blocks, pace = pauses()
                choose()
                cells()
                d.cfg_layers.value, d.load.value = layers, 0
                await Timer(5, "ns")
                d.load.value = 1
                await Timer(5, "ns")
                lock.close()
        if checked < int(d.at_layer.value) - 1:         # everything of this layer has left the buffers of the files
            right, checked = right + sums(checked), checked + 1
        at = [int(getattr(d, n).value) for n in watch]
        moved, last = moved if at == last else now(), at
        c = int(d.cycles.value) - c0
        assert now() - moved < 60_000 + 2 * max(pause), f"stuck in cycle {c}: {dict(zip(watch, at))}"
        assert int(d.n_wrong.value) == 0 and int(d.n_lost.value) == 0, f"wrong words from the lanes: {int(d.n_wrong.value)}, first {int(d.wrong.value):#x}, lost pages {int(d.n_lost.value)}"
        if time.time() - said > 60:
            said = time.time()
            d._log.info(f"PERF {E('AS')} cycle {c}, {(c + c0 - c1) / (time.time() - w0 + 1e-9):.0f} per s, {(c + c0 - c1) / (time.process_time() - cpu + 1e-9):.0f} per s of a processor, {dict(zip(watch, at))}")
        if stop and c >= stop or after_ and at[-1] >= after_:
            break
    speed, alone = ((int(d.cycles.value) - c1) / t for t in (time.time() - w0, time.process_time() - cpu))
    await Timer(1, "us")
    after = await host.counters()
    link = {n: after[n] - before[n] for n in COUNTERS}
    out = {n: int(getattr(d, n).value) for n in ("cycles", "at_layer", "n_done", "n_take", "n_words", "n_wrong", "n_lost", "n_refresh", "n_live", "n_back", "n_hw", "n_hr", "n_k", "n_sum", "m_ring",
                                                 "m_rows", "t_first", "senses", "n_fixed", "n_uecc", "slips")}
    if after_ and not int(d.finished.value):            # the last layer that counts has ended while the words of the next one came, as in a longer run; that one does not count
        ctypes.CDLL(None).fflush(None)
        layers = after_
        pause, blocks, pace, att, lots = pause[:layers], blocks[:layers], pace[:layers], att[:layers], lots[:layers]
    setting = dict(model=model, experts=experts, resident=res, layers=layers, tokens=tokens, choices=k, pause=[round(a, 4) for a in att], pause_cycles=pause, ring=round(ring / nf / words, 3), ring_words=ring,
                   attention_blocks=blocks, attention_pace=pace, k_share=int(E("K_SHARE", 32)), tr=int(E("TR", 2000)), planes=1 << P.get("PL_LG", 7), shift_pm=int(E("SHIFT", 0)), rber=float(E("RBER", 0)), seed=seed,
                   clocks=P.get("CLOCKS", 1), lots=lots, spaces=[*live, *back], lead=lead)
    (folder / "run.json").write_text(json.dumps(dict(setting=setting, end=out, link=link, cycles_per_s=round(speed), cycles_per_cpu_s=round(alone), start_us=round(t0 / 1000, 1))) + "\n")
    d._log.info(f"PERF {speed:.0f} cycles per s, {alone:.0f} per s of a processor; {out}; link {link}")
    assert out["n_wrong"] == 0 and out["n_lost"] == 0 and out["slips"] == 0
    if stop:
        return
    for la in range(checked, layers):
        right += sums(la)
    res = analyse.run(folder, shape, int(E("SKIP", 1)), right)
    path = Path(os.environ["RESULTS"]) / "perf_channel.json"
    path.parent.mkdir(exist_ok=True)
    with open(path.with_suffix(".lock"), "w") as lock:  # two simulations may end at the same time
        fcntl.flock(lock, fcntl.LOCK_EX)
        old = [x for x in (json.loads(path.read_text()) if path.exists() else []) if x["name"] != E("AS")]
        path.write_text("[" + ",\n ".join(json.dumps(x) for x in sorted(old + [dict(name=E("AS"), **res)], key=lambda x: x["name"])) + "]\n")
    d._log.info(f"PERF {E('AS')} {json.dumps(res)}")
