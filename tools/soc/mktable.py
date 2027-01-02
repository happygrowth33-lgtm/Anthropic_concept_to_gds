#!/usr/bin/env python3
"""Step tables: from a model file and the sizes of a die to everything that the controller plays and the nodes read.

  python tools/soc/mktable.py demo_a [--die demo] [--waves 2] [--layers 1] [--reuse] [--program vec.bin] [--out file]      prints the table, checks it, writes the image

make(model, die, waves, layers, reuse) -> Table:
  .entries   records in the order of sending, as dicts {kind, f: {field: value}, queue, xm, ym, patches: [(field, factor)], last}: everything written out, only
      the patches change from step to step
  .setup     raw packets before the first step (Raw), .par parameter blocks of the vector programs {address: 256 bytes}
  .plan      where everything lies: list of regions {name, layer, wave, base, step, v0, lines, line, fmt, by ..} (by: numbers of the records that use it, None =
      all); line v stands at base + v step, units of 64 bytes, the same in every half
  .image()   head (table_t of sw/ctl/ctl.h), entries, raw packets, as the program of the controller reads them
The order of work of a layer stands in Maker.layer(). A stage is a list of records that may run at the same time; the next stage of the same wave starts when
all of them have added to its counter."""
import argparse
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rules as U                                                       # noqa: E402
from rules import BLOCK, REC, ceil, line_units, up                      # noqa: E402

# counters with a fixed task: end of a step at the controller, order of the choices at the vector tiles, errors, sums of the experts at the vector tiles and, as
# sign that the flash has nothing left to read, at the controller
END, ORDER, ERROR, SUMS = 61, 63, 60, 59
FIRST, LAST = 1, 58                                                     # the others belong to the waves
ALL = -1                                                                # in place of a wave: belongs to all of them
MAGIC = 0x314C4254


def load_model(name):
    p = Path(name)
    for q in (p, HERE / "models" / f"{name}.toml", U.ROOT / "studies/soc_arch/models" / f"{name}.toml"):
        if q.is_file():
            m = tomllib.loads(q.read_text())
            m["file"] = q.stem
            return m
    raise FileNotFoundError(name)


class Raw(NS):
    """a packet as it stands in the lists of a table: kind, xm, ym, addr (25 bits), extra (64 bits), data (512 bits), far"""
    def bytes(p):
        return p.data.to_bytes(64, "little") + (U.KIND[p.kind] << 28 | p.addr).to_bytes(4, "little") + (p.far << 31 | p.ym << 10 | p.xm).to_bytes(4,
                "little") + p.extra.to_bytes(8, "little") + bytes(48)


def reg_write(offset, value, mask):
    return Raw(kind="REG", xm=mask[0], ym=mask[1], far=0, addr=U.put_bits(U.R.ADDR["REG"], offset=offset >> 2, op=1),
            extra=U.put_bits(U.R.EXTRA["REG"], strobe=15), data=value)


class Barrier:
    """Something a record waits for: all records in `adds` are done. Becomes a counter and a value."""
    def __init__(s, wave): s.wave, s.adds, s.cls, s.counter, s.value, s.own = wave, [], set(), None, None, None      # own: a counter that nobody else uses


class Table(NS):
    @property
    def end(t): return END, t.end_adds

    def head(t, follow=True, **more):
        """The words of table_t (sw/ctl/ctl.h, state of 26 December 12:38 UTC, 22 words). Everything that depends on the form of the head stands here and
        nowhere else.
        follow = False: the program does not follow lengths; then somebody else writes request tables and token numbers between the steps. t.care: what the end
        of a step gives to the care of the flash, see care_words()."""
        n, z = len(t.entries), t.die
        at = 1 + n
        w = dict(magic=MAGIC, entries=n, end=t.end_adds << 16 | END, setup=at if t.setup else 0, setup_n=len(t.setup), skip=at + len(t.setup) if t.skip else 0,
                skip_n=len(t.skip), errors=ERROR, **t.care_words())
        if follow: w.update(tokens=t.q << 16 | t.token_words, numbers=t.numbers, requests=t.requests_at)
        if z.name != "chip":                                            # 0 = the chip
            m = [(a | b, c | d) for h in range(z.H) for (a, c), (b, d) in [((z.mask("tile")[0], sum(1 << y for y in z.tile_y[h])), z.mask("vec"))]] + [(0, 0)]
            w.update(shape=z.low | z.half << 3 | z.vt << 4 | z.die << 7 | z.requests << 8 | (z.H > 1) << 15, holders0=m[0][1] << 10 | m[0][0],
                    holders1=m[1][1] << 10 | m[1][0], n_numbers=z.tokens)
        w.update(more)
        order = ["magic", "entries", "end", "quiet", "window", "lead", "setup", "setup_n", "skip", "skip_n", "share", "care", "errors", "tokens", "numbers",
                "requests", "shape", "holders0", "holders1", "n_numbers", "pause", "may_wait"]
        assert not set(w) - set(order), set(w) - set(order)
        assert all(0 <= int(v) < 1 << 32 for v in w.values()), w
        return b"".join(int(w.get(k, 0)).to_bytes(4, "little") for k in order).ljust(128, b"\0")

    def care_words(t):
        """Worn blocks are written again while nothing reads the flash: from QUIET, the last sums of the experts, over the end of the step to the first read of
        the next one. Times in cycles of 1 ns.
        lead: from the first record of a step to its first read; window: from QUIET to the end of the step, and then the pause, or the lead if the table names
        no pause; pause: the next step begins when only the lead of it is left, but only if more than may_wait blocks wait."""
        c = t.care
        if not c: return {}
        return dict(quiet=t.quiet_adds << 16 | SUMS, window=c["tail"] + (c["pause"] or c["lead"]), lead=c["lead"], pause=c["pause"], may_wait=c["may_wait"],
                share=c["share"], care=c["word"])

    def image(t, **head):
        return t.head(**head) + b"".join(U.pack_entry(e).to_bytes(128, "little") for e in t.entries) + b"".join(p.bytes() for p in t.setup + t.skip)

    def region(t, name, layer=None, wave=None, **k):
        """the only region with this name (and layer, wave ..)"""
        r = [r for r in t.plan if r["name"] == name and layer in (None, r["layer"]) and (wave is None or r["wave"] in (wave, ALL))
                and all(r.get(a) == b for a, b in k.items())]
        assert len(r) == 1, (name, layer, wave, k, len(r))
        return r[0]


def decode(z, image):
    """image -> (head words, entries, setup packets as (data, w16, w17, extra))"""
    w = np.frombuffer(image[:128], "<u4")
    assert w[0] == MAGIC
    n = int(w[1])
    at = lambda i: image[128 * i:128 * i + 128]
    raw = [(at(int(w[6]) + i)[:64], *np.frombuffer(at(int(w[6]) + i)[64:72], "<u4").tolist(), int.from_bytes(at(int(w[6]) + i)[72:80], "little"))
            for i in range(int(w[7]))]
    return w, [U.unpack_entry(z, int.from_bytes(at(i + 1), "little")) for i in range(n)], raw


# ------------------------------------------------------------------------------------------------------------ the maker
class Maker:
    def __init__(s, model, die, waves=1, layers=None, reuse=False, k_share=0, program=b"", links=None, **run):
        """program: image of the vector programs (sw/vec, vec.bin) as bytes or as name of the file; without it the lists of the table load none.
        links: register LINKS of the engine adapters, a bit per channel; None = all up. 0 if the wires links_up are connected: the adapter takes either
        k_share: part of the data time that port K of the HBM controllers gets for sure, in 1/256 (6.2)"""
        s.program = bytes(program) if isinstance(program, (bytes, bytearray)) else Path(program).read_bytes()
        assert U.FIRST + len(s.program) <= U.RAM, "the programs are longer than the RAM of a cluster"
        s.m, s.z, s.reuse, s.k_share = load_model(model) if isinstance(model, str) else model, U.die(die) if isinstance(die, str) else die, reuse, k_share
        m, z = s.m, s.z
        s.links = (1 << z.nch) - 1 if links is None else links
        s.run = {**m.get("run", {}), **run}
        s.kinds = schedule(m["model"]["layers"])
        s.kinds = list(dict.fromkeys(s.kinds)) if layers == "kinds" else s.kinds[:layers]      # layers: only the first ones, or one of every kind, for tests
        s.D, s.V, s.q, s.moe, s.exp = m["model"]["hidden"], m["model"]["vocab"], 1 + m["draft"]["tokens"], m["moe"], m.get("exp", {})
        s.requests = s.run["requests"]                                  # of a half
        per_set = z.slot_set                                            # tokens of a half in a set
        sets = ceil(s.requests * s.q, per_set)
        assert sets <= z.sets and s.requests <= z.requests, "more tokens than the die has places"
        # a wave holds whole sets and whole requests
        w = ceil(sets, waves)
        while w < sets and w * per_set % s.q: w += 1
        s.waves = [(a, min(a + w, sets) - 1) for a in range(0, sets, w)]
        s.stacks = z.D * z.H                                            # one flash stack per half; every stack holds the same number of experts
        s.per_stack = s.moe["experts"] // s.stacks
        s.experts()
        s.used = {}                                                     # sizes found in the first pass

    def experts(s):
        """how the weights of an expert lie on one channel: [0] gate and up, [1] down (tb/engine/net.py, Shape)"""
        e, z = s.moe, s.z
        per = 16 if e["weight"] == "fp4_16" else 32
        hid, inter = e["input"], e["width"]
        assert hid % (8 * per) == 0 and inter % (8 * per) == 0 and inter % (16 * z.nch) == 0 and hid % (32 * z.nch) == 0, "the engine takes whole groups only"
        grps, units = (inter // (16 * z.nch), hid // (32 * z.nch)), (hid // (8 * per), inter // (8 * per))
        beats = tuple(g * u * (per // 2 + 1) for g, u in zip(grps, units))
        s.shape_e = dict(per=per, grps=grps, units=units, beats=beats, pad=tuple(-b % 64 for b in beats), pages=tuple(ceil(b, 64) for b in beats),
                lines=(hid // 64, inter // 64))
        s.moe["experts_hbm"] = s.run.get("resident", 0)
        s.moe["experts_flash"] = s.per_stack - s.moe["experts_hbm"]
        s.res_words = s.moe["experts_hbm"] * len(s.kinds) * sum(beats)
        s.store = up(z.ring_words + s.res_words, 16)                    # first word of the store of the down results in every port

    def make(s):
        s.places = None
        s.once(); s.once()                                              # the first time the length of the table itself is not known yet
        s.places = s.lay_out()
        s.once()
        return s.table()

    # -------------------------------------------------------------------------------------------------- memory
    def lay_out(s):
        """places of all regions after the first pass: fixed data one behind the other above the border, behind them an arena per wave"""
        z = s.z
        res = ceil(s.res_words, 16)                                     # places of a port
        s.border = s.store // 16 + ceil(z.store_words, 16)
        at, out = s.border * z.ports * BLOCK, {}
        s.res_word = z.ring_words
        seen = sum(up(s.fixed[k]["units"], BLOCK) for k in ("image", "numbers", "requests"))
        if at >> 25 != at + seen - 1 >> 25: at = up(at, 1 << 25)        # what the controller reads lies in one part of 2 GiB of its window
        for key, r in s.fixed.items():
            at = up(at, r.get("align", BLOCK))
            if r.get("whole") and at >> 25 != at + r["units"] - 1 >> 25: at = up(at, 1 << 25)
            out[key] = at
            at += up(r["units"], BLOCK)
        for w in [ALL, *range(len(s.waves))]:
            mine = [r for r in s.plan if r["wave"] == w]
            start, open_, top = at, [], at
            for r in sorted(mine, key=lambda r: r["stage"]):
                n, lo = up(r["units"], BLOCK), start
                if s.reuse:                                             # first gap between the regions that live at the same time
                    for a, b in sorted((o["at"], o["at"] + up(o["units"], BLOCK)) for o in open_ if o["until"] >= r["stage"]):
                        if lo + n <= a: break
                        lo = max(lo, b)
                else: lo = top
                r["at"] = lo
                open_.append(r)
                out[r["key"]] = lo
                top = max(top, lo + n)
            at = top
        assert at // BLOCK >> z.port_lg <= z.places, "the memory of a half is too small"
        s.top = at
        return out

    def fix(s, name, layer, units, **k):
        """data that stand in memory before the first step and are never written again (or only by the controller)"""
        key = f"{name}.{layer}" if layer is not None else name
        if key not in s.fixed:
            s.fixed[key] = dict(name=name, layer=layer, wave=None, units=int(units), key=key, base=s.places[key] if s.places else 0, step=0, v0=0, lines=1,
                    line=int(units), first=-1, last=1 << 30, by=None, **k)
        return s.fixed[key]

    def region(s, name, layer, line, fmt, pieces=1, outs=0, wave=None):
        """a region with one line per token of the running wave (wave = ALL: of all waves); pieces > 1: a line consists of pieces that lie apart by lstep, one
        per tile that made them"""
        z, w, (a, b) = s.z, s.w if wave is None else wave, s.waves[s.w] if wave is None else (0, s.waves[-1][1])
        v0, n = a * z.line_set, (b - a + 1) * z.line_set
        assert line == line_units(line), (name, line)
        key = f"{name}.{layer}" + (f".w{w}" if w != ALL else "")
        r = dict(name=name, layer=layer, wave=w, key=key, step=line, v0=v0, lines=n, line=line, fmt=fmt, pieces=pieces, lstep=n * line if pieces > 1 else 0,
                outs=outs, units=n * line * pieces, stage=s.stage_no, until=s.stage_no, writers=[], readers=[])
        r["base"] = (s.places[key] - v0 * line) if s.places else 0
        assert r["base"] >= 0, "a region would begin below 0"
        assert all(o["key"] != key for o in s.plan), f"two regions with the name {key}: they would get one place"
        s.plan.append(r)
        return r

    # -------------------------------------------------------------------------------------------------- records, stages, counters
    def once(s):
        s.fixed, s.plan, s.barriers, s.par, s.chains = {}, [], [], {}, []
        z = s.z
        s.fix("image", None, 2 * s.used.get("image", 1), half=0)        # head, entries, raw packets: what the controller reads
        s.fix("numbers", None, up(ceil(z.tokens * 4, 64), 4), fmt="u32", half=0)
        s.fix("requests", None, up(ceil(z.requests * z.H * 16, 64), 4), half=0)
        s.fix("par", None, 4 * s.used.get("par", 1), half=0)
        s.kv_block = s.kv_units() // BLOCK                              # blocks of one request
        s.fix("kv", None, s.kv_block * BLOCK * s.requests, fmt="e4m3")
        s.end_barrier = Barrier(None)
        # per layer: choices of all waves are sent and stored; sums of all waves are stored
        s.turns, s.sums = ([Barrier(None) for _ in s.kinds] for _ in range(2))
        for w in range(len(s.waves)): s.chain(w)
        s.used["par"] = len(s.par)
        s.finish()

    def barrier(s, wave):
        b = Barrier(wave)
        s.barriers.append(b)
        return b

    def record(s, kind, reads=(), writes=(), wait=True, wait2=None, add=None, queue=0, steps=None, both=0, mask=None, **f):
        """wait: True = the stage before, None = nothing; steps: field or (word, bit) that names the step"""
        e = NS(kind=kind, f=dict(op=U.OP[kind], **f), cls=U.CLASS[kind], wait=s.now if wait is True else wait, wait2=wait2, add=add or s.next, queue=queue,
                patches=[], steps=steps, both=both, wave=s.w, layer=s.l, stage=s.stage_no, reads=list(reads), writes=list(writes), also=set(),
               mask=mask or s.z.mask(U.CLASS[kind]))
        for r in reads: r["until"] = max(r.get("until", 0), s.stage_no)
        for name, rs in (("readers", reads), ("writers", writes)):
            for r in rs: r.setdefault(name, []).append(e)
        e.add.adds.append(e)
        for b in (e.wait, e.wait2):
            if b is not None: b.cls.add(e.cls)
        s.stages[-1].append(e)
        return e

    def stage(s):
        """begins the next stage of this wave: it waits for everything that the stage before adds"""
        s.stage_no += 1
        s.now, s.next = s.next, s.barrier(s.w)
        s.stages.append([])

    def finish(s):
        """order of sending: stage after stage, in every stage wave after wave; the records of the experts go ahead as far as their queue has places. Then
        counters, values, patches."""
        z = s.z
        n = max(len(c) for c in s.chains)
        flow = []
        for k in range(n):
            for c in s.chains:
                if k < len(c): flow += c[k]
        ahead = min(z.queues["eng"][0], 2)
        eng = [e for e in flow if e.kind == "eng_layer"]
        flow = [e for e in flow if e.kind != "eng_layer"]
        for j, e in enumerate(eng):                                     # behind the last choices of the layer that must be done before there is a place
            mine = {id(r) for r in eng[j - ahead].feeds} if j >= ahead else ()
            at = 1 + max(i for i, r in enumerate(flow) if id(r) in mine) if mine else 0
            while at < len(flow) and flow[at].kind == "eng_layer": at += 1
            flow.insert(at, e)
        s.flow = flow
        own = [b for b in s.barriers if b.own]
        each = (LAST - len(own) - FIRST + 1) // len(s.waves)
        got, seen = {}, {}                                              # (class, counter) -> sum so far
        nodes = lambda e: bin(e.mask[0]).count("1") * bin(e.mask[1]).count("1") * (z.D if e.both else 1)
        for b in s.barriers + s.turns + s.sums + [s.end_barrier]:
            if not b.adds: continue
            if b is s.end_barrier: b.counter, b.cls = END, {"ctl"}
            elif b.wave is None: b.counter = ORDER if b in s.turns else SUMS
            elif b.own: b.counter = b.own
            else:
                i = seen.get(b.wave, 0)
                seen[b.wave] = i + 1
                b.counter = FIRST + b.wave * each + i % each
            assert b.cls, ("nobody waits for these records", [(e.kind, e.layer, e.stage) for e in b.adds])
            b.value = {}
            for c in b.cls:
                got[c, b.counter] = b.value[c] = got.get((c, b.counter), 0) + sum(nodes(e) for e in b.adds)
        s.grow = got
        s.end_adds = got["ctl", END]
        # got may be 32,768 and more in long tables (sums of 68 layers). Values and patches count modulo 2^16; what matters is how far a counter may be from the
        # value that a record waits for: Check.window in check_table.py
        tags, s.entries, bank, before = {}, [], 1, None
        for i, e in enumerate(flow):
            e.no, f = i, e.f
            f["tag"] = tags.get(e.cls, 0) & 255
            tags[e.cls] = tags.get(e.cls, 0) + 1
            # the operand banks take turns; the same operands for the same rows as in the record before are not loaded again
            if e.cls == "tile":
                same = [f.get(k) for k in ("op", "xbase", "xstep", "xshare", "beats1", "gx", "gy", "sfirst", "slast", "own")]
                f["keep"] = int(e.kind == "tile_mat" and same == before)
                bank ^= not f["keep"]
                f["bank"], before = bank, same
            for b, c, v in ((e.wait, "wait_cnt", "wait_val"), (e.wait2, "wait2_cnt", "wait2_val")):
                if b is None: continue                                  # counter 0: starts at once
                f[c], f[v] = b.counter, b.value[e.cls] & 0xFFFF
                e.patches.append((v, got[e.cls, b.counter] & 0xFFFF))
            m = z.mask(*sorted(e.add.cls | e.also))
            for c in e.also - e.add.cls: got[c, e.add.counter] = got.get((c, e.add.counter), 0) + nodes(e)
            if e.steps: e.patches.append((e.steps, 1))
            f.update(add_cnt=e.add.counter, add_val=1, add_far=2 if e.both and z.D > 1 else 0, add_xm=m[0], add_ym=m[1])
            s.entries.append(dict(kind=e.kind, f=f, queue=e.queue, xm=e.mask[0], ym=e.mask[1], patches=e.patches, last=int(i == len(flow) - 1), wave=e.wave,
                    layer=e.layer))
        for r in s.plan:
            no = [e.no for e in r["writers"] + r.get("readers", [])]
            r["first"], r["last"], r["by"] = min(no), max(no), sorted(set(no))
        s.used["image"] = 1 + len(s.entries) + len(s.setup_list())

    # -------------------------------------------------------------------------------------------------- before the first step, and the table itself
    def frequencies(s):
        """turns per position of the 32 pairs, 36 fraction bits: theta^(-2 i / 64) / (2 pi)"""
        n = max(L["attention"]["rope"] for L in s.m["layer"].values()) // 2
        return [round(2.0**36 * s.m["model"].get("theta", 10000.0) ** (-i / n) / (2 * np.pi)) for i in range(n)]

    def constants(s, half=0, die=0):
        """fields of eng_const for one stack (expert_engine, names cfg_*; two parts: [0] gate and up in the low bits, [1] down). Spaces, lead, ahead and the share
        of a layer that the ring may hold stand in the model file, [engine]"""
        assert "engine" in s.m, "the model file has no [engine]: spaces live and back, lead, ring (docs/design/tables.md, section 1)"
        z, e, c, r = s.z, s.moe, s.shape_e, s.m["engine"]
        # spaces for the inputs of the two parts beside the FP4 tiles, for the two makers of lots (tb/engine/test_dispatch.py, spaces)
        live, back, lead = r["live"], r["back"], r["lead"]
        g, i = c["lines"]
        a, q = live[0] + back[0], live[1] + back[1]
        assert a <= 4 and q <= 8 and a * g + q * i <= z.act_lines, f"the activations do not fit beside the tiles: {a} x {g} + {q} x {i} lines, there are {z.act_lines}"
        two = lambda v, w: v[0] | v[1] << w
        ones = lambda n, at: ((1 << n) - 1) << at
        words = sum(c["beats"])
        # whole experts. What is in the ring goes to tile B: too full, and tile A waits for tile B at the end of a layer. No value: all that fits
        fits = min(z.ring_words // words, 1 << 12)
        ring = min(fits, max(2, round(r.get("ring", fits) * e["experts_flash"]))) * words
        assert ring >= 2 * words, "the ring holds less than two experts"
        x = lambda k: s.exp.get(k, 0) & 63
        return dict(nf=e["experts_flash"], nr=e["experts_hbm"], first=(2 * die + half if z.D * z.H > 1 else 0) * s.per_stack, ktop=e["choices"] - 1,
                s32=int(c["per"] == 32), grps=two(c["grps"], 6), units=two(c["units"], 7), pad=two(c["pad"], 6), pages=two(c["pages"], 16),
                    exp=x("exp_i") | x("exp_o") << 6 | x("exp_d") << 12, ring=ring, rwords=words, rdown=c["beats"][0],
                    qmask=ones(live[1], 0) | ones(back[1], live[1]) << 8, smask=ones(live[0], 0) | ones(back[0], live[0]) << 4, lead=lead,
                    ahead=r.get("ahead", 0),
                    qa=sum((a * g + n * i) << 10 * n for n in range(q)), sa=sum(n * g << 10 * n for n in range(a)))

    def setup_list(s, die=0):
        """packets before the first step: all counters 0, errors to the controller, k_share of the ports, frequencies of the rotation, settings and constants of
        the engines (`first` differs from stack to stack), programs of the vector tiles"""
        z, out = s.z, []
        for k in ("tile", "vec", "eng"): out += [reg_write(4 * c, 0, z.mask(k)) for c in range(1, 64)]
        out += [reg_write(U.R.REGS["ERR_ADD"], ERROR | z.ctl[0] << 8 | z.ctl[1] << 12, z.mask(k)) for k in ("tile", "vec", "eng", "port")]
        out.append(reg_write(U.R.REGS["NODE"] + 0x18, s.k_share, z.mask("port")))      # alone; +0x200 .. +0x214 belong to the HBM controller
        for i, f in enumerate(s.frequencies()): out += [reg_write(U.R.REGS["NODE"] + 8 * i, f & 0xFFFFFFFF, z.mask("vec")),
                reg_write(U.R.REGS["NODE"] + 8 * i + 4, f >> 32, z.mask("vec"))]
        # LINKS, LINK_WAIT (in 1,024 cycles, its reset value), STORE: first word of the store of the down results, the same in every port
        out += [reg_write(U.R.REGS["NODE"] + 4 * i, v, z.mask("eng")) for i, v in enumerate((s.links, 1000, s.store))]
        for h, (x, y) in enumerate(z.engine):
            out.append(Raw(kind="REC", xm=1 << x, ym=1 << y, far=0, addr=2, extra=0, data=U.pack_record("eng_const", dict(op=2, set=0, **s.constants(h, die)))))
        for u in range(z.clusters):                                     # the same image for every cluster, one word of 32 bits for all vector tiles at once
            for i in range(0, len(s.program), 4):
                out.append(reg_write(U.R.REGS["RAM"] + u * U.RAM + U.FIRST + i, int.from_bytes(s.program[i:i + 4], "little"), z.mask("vec")))
        return out

    def table(s):
        z, seg = s.z, s.fixed["image"]["base"] >> 25
        win = lambda key: z.window | s.fixed[key]["base"] * 64 & 0x7FFFFFFF
        reqs = [dict(base=s.fixed["kv"]["base"] // BLOCK + n * s.kv_block, fbase=0, cap=s.cap) for n in range(s.requests)]
        plan = [{k: v for k, v in r.items() if k not in ("readers", "writers", "stage", "until", "at")} for r in list(s.fixed.values()) + s.plan]
        base = s.fixed["par"]["base"]
        return Table(model=s.m, die=z, waves=s.waves, kinds=s.kinds, q=s.q, D=s.D, V=s.V, exp=s.exp, entries=s.entries, setup=s.setup_list(),
                setup_of=s.setup_list, skip=[], par={base + 4 * i: b for b, i in s.par.items()}, plan=plan, end_adds=s.end_adds,
                quiet_adds=s.grow.get(("ctl", SUMS), 0), care=None,
                     reqs=reqs, freq=s.frequencies(), shape_e=s.shape_e, consts=s.constants(), per_stack=s.per_stack, border=s.border, top=s.top, segment=seg,
                     numbers=win("numbers"), requests_at=win("requests"), image_at=win("image"),
                     token_words=(s.waves[-1][1] + 1 << z.lg) // z.D, deps=s.dep, reuse=s.reuse, k_share=s.k_share, store=s.store, grow=s.grow)

    # -------------------------------------------------------------------------------------------------- the vector tiles
    def vec(s, prog, places, par, reads, writes, flags=0, wait2=None, add=None, both=0):
        """one record per cluster that has tokens"""
        steps = (5 + 2 + U.PROG[prog].index("step"), 0) if "step" in U.PROG[prog] else None      # args begin in word 5, places in the third of them
        z, (a, b) = s.z, s.waves[s.w]
        block = U.pack_par(prog, **par)
        if block not in s.par: s.par[block] = len(s.par)
        base = s.fixed["par"]["base"] + 4 * s.par[block]
        parts = min(z.clusters, (b - a + 1) * z.H)
        return [s.record("vec_run", reads, writes, wait2=wait2, add=add, both=both, steps=steps, unit=u, prog=U.ENTRY_POINT[prog],
                args=U.pack_args(prog, (a, b - a + 1, u, parts), base, places, flags)) for u in range(parts)]

    def gain(s, name, n): return s.fix(name, s.l, up(ceil(2 * n, 64), 4), fmt="fp16", n=n)

    # -------------------------------------------------------------------------------------------------- matrices
    def matrix(s, name, x, inputs, outputs, rexp, groups=1, xshare=0, whole=False, run=None, least=32):
        """records for one matrix and the running wave, results in BF16 -> region of the results; the results of slices are its pieces. x: region of the
        operands; groups > 1: every share has inputs of its own, xshare units apart;
        whole: the results of a slice must be one line without gaps; run = (n, bytes): only the first n of every `bytes` operands count, the others get weights
        of zero; least: outputs of a share at least (64 = one operand of 64 bytes for the next matrix)"""
        z, (a, b) = s.z, s.waves[s.w]
        n = b - a + 1
        slices = s.run.get("slices", {}).get(name, 1)
        wide = inputs if run is None else inputs // run[0] * run[1]
        N, F, outs, beats, turns = s.shape(wide, outputs, groups, slices, n, whole, least)
        gx, gy = rect_of(z, N)
        rects, su = z.tiles // N, ceil(outs * 2, 64)
        bstep = ceil(outs * beats, BLOCK)
        w = s.fix(f"w_{name}", s.l, bstep * BLOCK * N * turns * slices, fmt="e4m3", inputs=inputs, outputs=outputs, groups=groups, slices=slices, N=N,
                outs=outs, beats=beats, bstep=bstep, turns=turns, F=F, run=run)
        # a share of 256 bytes and more: shares side by side in a line; smaller ones: every share has lines of its own, so that a word has one writer
        dense = su % 4 == 0
        shares = F * turns
        y = s.region(f"y_{name}", s.l, su * shares if dense else su, "bf16", pieces=slices if dense else slices * shares, outs=outs * shares if dense else outs)
        tstep, lstep = y["step"], su if dense else y["lstep"]
        for sl in range(slices):
            for hh in range(turns):
                i = sl * turns + hh                                     # rectangles are given out in turn, so that several slices work at once
                packed = [(a - i * n + r * rects) for r in range(ceil((i + 1) * n, rects)) if (r + 1) * rects > i * n]
                # section 7 knows no lower end of the sets but 0: a later wave begins at its first set
                if a and any(f < a for f in packed): packed = [a + r * rects for r in range(ceil(n, rects))]
                for first in packed:
                    s.tile("tile_mat", [x, w], [y], gx=gx, gy=gy, sfirst=first, slast=b, base=w["base"] + i * N * bstep * BLOCK, beats1=beats - 1, bstep=bstep,
                            wconv=0, outs=outs, rexp=rexp,
                           xshare=xshare, xbase=x["base"] + sl * beats + (hh * F * xshare if groups > 1 else 0), xstep=x["step"], tstep=tstep, lstep=lstep,
                           dest=y["base"] + (sl * y["lstep"] + hh * F * lstep if dense else i * F * lstep))
        return y

    def shape(s, inputs, outputs, groups, slices, sets, whole, least):
        """(tiles of a rectangle, shares, outputs per share, beats, records one after the other for the groups): the shortest time, then the fewest records"""
        z, best = s.z, None
        beats = ceil(inputs // groups // slices, 64)
        for N in rect_sizes(z):
            F = z.D * z.H * N
            if groups > 1 and (groups % F or F > groups): continue
            turns = groups // F if groups > 1 else 1
            o = ceil(outputs, groups * 1) if groups > 1 else ceil(outputs, F)
            outs = up(o, 128) if o > 64 or whole else max(least, 64 if o > 32 else 32)
            rounds = ceil(sets * slices, z.tiles // N) * turns
            t = rounds * max(outs * beats, z.rows * beats) + z.rows * beats + 1e-3 * rounds
            if best is None or t < best[0]: best = t, N, F, outs, beats, turns
        return best[1:]

    # -------------------------------------------------------------------------------------------------- the layers
    def kv_units(s):
        """units of the lists of one request: all layers one behind the other, room for `cap` x 1,024 tokens"""
        a = s.m["layer"][s.kinds[0]]["attention"]
        s.cap = ceil(s.m["model"]["context"], 1024)
        s.kv_step = a["stored"] // 4                                    # koff counts in units of 4 bytes per token
        return s.kv_step * s.cap * BLOCK * len(s.kinds)

    def deps(s): return dict(deps_e=s.dep[0], deps_m=s.dep[1])

    def chain(s, w):
        """all records of one wave of tokens"""
        z = s.z
        s.w, s.l, s.stages, s.stage_no, s.next, s.dep = w, None, [], -1, None, (0, 0)
        s.chains.append(s.stages)
        D, line = s.D, ceil(s.D * 2, 64)
        s.stage()                                                       # token numbers -> first residual
        s.l = 0
        r = s.region("r", 0, line, "bf16")
        table = s.fix("embed", None, s.V * line, fmt="bf16", half=0)
        s.vec("embed", dict(numbers=s.fixed["numbers"]["base"], table=table["base"], out=r["base"]), dict(D=D, tstep=line, rstep=line, q=s.q),
                [s.fixed["numbers"], table], [r])
        add = dict(r=r)
        for l, kind in enumerate(s.kinds):
            s.l = l
            r, add = s.layer(kind, add)
        s.l = len(s.kinds)
        h = s.join(add, "r", "xh", "gain_h", store=False)[1]            # nobody reads the last residual
        s.stage()
        lh = s.matrix("head", h, D, s.V, s.exp["head"])
        s.stage()
        s.vec("sample", dict(logits=lh["base"], numbers=s.fixed["numbers"]["base"]), dict(vocab=s.V, q=s.q, **pieces(lh)), [lh, s.fixed["numbers"]], [],
                add=s.end_barrier, both=1)

    def join(s, add, r_name, x_name, gain, store=True, act=False, layer=None):
        """vector program `forward`: residual + results -> new residual, its norm = operands of the next matrices. add = {r, y, choices}. -> regions of both"""
        s.stage()
        z, line, y, ch = s.z, ceil(s.D * 2, 64), add.get("y"), add.get("choices")
        g = s.gain(gain, s.D)
        store = store and y is not None
        r = s.region(r_name, s.l, line, "bf16") if store else add["r"]
        x = s.region(x_name, s.l, line_units(ceil(s.D, 64)), "e4m3")
        par = dict(D=s.D, rstep=line, xstep=x["step"], nadd=y["pieces"] if y else 0, atstep=y["step"] if y else 0, astride=y["lstep"] if y else 0, **s.deps(),
                abase=0, alen=64 if act else 0, per_stack=s.per_stack if ch else 0, cstep=ch["step"] if ch else 0, k=s.moe["choices"] if ch else 0)
        places = dict(r=add["r"]["base"], r_out=r["base"] if store else 0, add=y["base"] if y else 0, x=x["base"], gain=g["base"],
                choices=ch["base"] if ch else 0)
        s.vec("forward", places, par, [add["r"], g] + ([y] if y else []) + ([ch] if ch else []), ([r] if store else []) + [x],
                flags=(U.FLAG["store"] if store else 0) | (U.FLAG["act"] if act else 0), wait2=add.get("wait2"))
        return r, x

    def layer(s, kind, add):
        """one layer: norm, W_Q and W_KV, rotation, attention, W_O, sum, norm, router, choices, experts. add: residual and sums of the layer before ->
        (residual, what the next one has to add)"""
        z, m, l = s.z, s.m, s.l
        a, e = m["layer"][kind]["attention"], s.exp
        H, stored = a["heads"], a["stored"]
        r, x = s.join(add, "r", "x", "gain_a")
        # -- queries, keys and values
        s.stage()
        low = a.get("q_rank")
        yq = s.matrix("qa" if low else "q", x, s.D, low or H * a["key"], e["q_a" if low else "q"], least=64)
        yk = s.matrix("kv", x, s.D, stored, e["kv"])
        if low:
            xa = s.relay(yq, "xa", 0, gain="gain_r")
            s.stage()
            yq = s.matrix("qb", xa, low, H * a["key"], e["q_b"])
        s.stage()
        kb = line_units(a["key"] // 64)
        q = s.region("query", l, H * kb, "e4m3")
        gq, gk, kv = s.gain("gain_q", a["key"]), s.gain("gain_k", stored), s.fixed["kv"]
        s.vec("rope", dict(yq=yq["base"], yk=yk["base"], q=q["base"], gain_q=gq["base"], gain_k=gk["base"], koff=l * s.kv_step),
              dict(heads=H, q=s.q, **{"q" + k: v for k, v in pieces(yq).items()}, **{"k" + k: v for k, v in pieces(yk).items()}, qstep=q["step"],
              kesize=stored // 64, **s.deps()), [yq, yk, gq, gk], [q, kv])
        # -- attention over the listed units
        s.stage()
        o, e4 = s.attention(a, q, kb), not low
        # -- W_O
        groups = a.get("out_groups", 1)
        if groups > 1:
            xo = s.relay(o, "xo", e["relay"], apart=line_units(ceil(o["outs"], 64)))
            s.stage()
            y = s.matrix("oa", xo, H * a["value"], groups * a["out_rank"], e["o_a"], groups=groups, xshare=xo["step"] // groups, least=64)
            xb = s.relay(y, "xb", e["relay_o"])
            s.stage()
            y = s.matrix("ob", xb, groups * a["out_rank"], s.D, e["o_b"], whole=True)
        else:
            s.stage()
            y = s.matrix("o", o, H * a["value"], s.D, e["o"], run=(a["value"], o["step"] // H * 64), whole=True)
        # -- router, choices, experts
        r1, xr = s.join(dict(r=r, y=y), "r1", "xr", "gain_m", act=True)
        s.stage()
        lg = s.matrix("router", xr, s.D, s.moe["experts"], e["router"])
        s.stage()
        bias = s.fix("bias", l, up(ceil(s.moe["experts"] * 4, 64), 4), fmt="s24", n=s.moe["experts"])
        ch = s.region("choices", l, line_units(ceil(s.moe["choices"], 8)), "cho")
        done = s.turns[l]
        feeds = s.vec("choose", dict(logits=lg["base"], bias=bias["base"], choices=ch["base"]),
                dict(experts=s.moe["experts"], k=s.moe["choices"], **pieces(lg), cstep=ch["step"], q=s.q), [lg, bias], [ch],
                wait2=s.turns[l - 1] if l else None, add=done, both=1)
        s.stage()
        return r1, dict(r=r1, y=s.engine(feeds), choices=ch, wait2=done)

    def engine(s, feeds):
        """the experts of a layer: one record for all waves, because every record reads the weights of all experts again. The first wave makes it, the others
        only add their choices. -> region of the sums"""
        z, l = s.z, s.l
        s.next = s.sums[l]                                              # what comes next waits for the sums of all waves
        if s.w == 0:
            sums = s.region("sums", l, ceil(s.D, 32), "bf16", pieces=s.stacks, wave=ALL)
            s.eng = s.record("eng_layer", [], [sums], wait=None, both=1, steps="step", set=0, page=l * s.moe["experts_flash"] * sum(s.shape_e["pages"]),
                    res=z.ring_words + l * s.moe["experts_hbm"] * sum(s.shape_e["beats"]), layer=l, step=0,
                             sbase=sums["base"], sstep=sums["step"], kstep=sums["lstep"], abase=0, lasts=0, climg=0, climu=0)
            s.eng.wave, s.eng.feeds, s.engines = ALL, [], {**(s.engines if l else {}), l: (s.eng, sums)}
        rec, sums = s.engines[l]
        rec.feeds += feeds
        rec.f["lasts"] += len(feeds) * z.vecs * z.D
        return sums

    def relay(s, y, name, exp, gain=None, apart=None):
        """vector program `relay`: numbers in BF16 become operands in E4M3, with a norm or only times 2^exp"""
        s.stage()
        size = y["outs"] // 64 if y["pieces"] > 1 or apart else ceil(y["outs"], 64)
        apart = apart or max(size, 1)
        x = s.region(name, s.l, line_units(y["pieces"] * apart), "e4m3")
        g = s.gain(gain, y["pieces"] * y["outs"]) if gain else None
        s.vec("relay", dict(y=y["base"], x=x["base"], gain=g["base"] if g else 0), dict(q=s.q, **pieces(y), xstep=x["step"], xlstep=apart, exp=exp, **s.deps()),
                [y] + ([g] if g else []), [x])
        return x

    def attention(s, a, q, kb):
        """chosen units, one token per chain (all that the tile can do today)"""
        z, (a0, b0) = s.z, s.waves[s.w]
        H, rd, e4 = a["heads"], a["reads"][0], not a.get("q_rank")
        per = z.slot_set
        first, n = a0 * per // s.q, min((b0 - a0 + 1) * per // s.q, s.requests - a0 * per // s.q)      # requests of this wave
        N = next(N for N in rect_sizes(z) if N >= s.q)
        gx, gy = rect_of(z, N)
        S = N // s.q
        vb = line_units(ceil(a["value"] * (1 if e4 else 2), 64))
        o = s.region("o", s.l, H * vb, "e4m3" if e4 else "bf16")
        o.update(outs=a["value"], pieces=H, lstep=vb, inside=True)      # pieces inside the line
        top = rd["count"] // rd["unit"]
        lists = s.fix("lists", s.l, z.lines * line_units(ceil(top * 8, 64)), fmt="items", top=top)
        lists.update(step=line_units(ceil(top * 8, 64)), lines=z.lines, line=line_units(ceil(top * 8, 64)))
        c, k = s.exp["score"]
        for n0 in range(first, first + n, z.tiles // N * S):
            s.tile("tile_att", [q, lists, s.fixed["kv"]], [o], gx=gx, gy=gy, e4=int(e4), chains=0, srca=1, chosen=1, causal=1, q1=s.q - 1, glg=0, tg1=s.q - 1,
                    p1=0, hg1=H - 1, koff=s.l * s.kv_step, kevery=0, kconv=0, beats1=a["key"] // 64 - 1, kesize=a["stored"] // 64,
                   voff=(a["stored"] - a["value"]) // 64, lgstep=0, outs=a["value"], nfirst=n0, c=c, k=k, rexp=s.exp["att"], qbase=q["base"], qstep=q["step"],
                   listep=lists["step"], list=lists["base"], top=top, unit=rd["unit"].bit_length() - 1, kstep=0, tstep=o["step"], lstep=0,
                   dest=o["base"])
        return o

    def tile(s, kind, reads, writes, **f): return s.record(kind, reads, writes, bank=0, keep=0, **f)


def pieces(r): return dict(pieces=r["pieces"], outs=r["outs"], tstep=r["step"], lstep=r["lstep"])


def schedule(text):
    sys.path.insert(0, str(U.ROOT / "studies/soc_models"))
    import modelfile
    return modelfile.schedule(text)


def rect_sizes(z): return [1 << k for k in range(20) if 1 << k <= z.tiles]


def rect_of(z, N):
    """codes gx, gy of a rectangle of N tiles, as square as the half allows"""
    k = N.bit_length() - 1
    gx = min((k + 1) // 2, z.cols.bit_length() - 1)
    gy = k - gx
    if 1 << gy > z.rows_y: gy = z.rows_y.bit_length() - 1; gx = k - gy
    return gx, gy


def make(model, die="demo", waves=1, layers=None, reuse=False, **k): return Maker(model, die, waves, layers, reuse, **k).make()


def show(t):
    for i, e in enumerate(t.entries):
        f = e["f"]
        skip = ("op", "tag", "add_xm", "add_ym", "add_val", "args", "prog", "wait_cnt", "wait_val", "wait2_cnt", "wait2_val", "add_cnt")
        what = U.unpack_args(f)[0] + str(U.unpack_args(f)[1]) if e["kind"] == "vec_run" else " ".join(f"{k}={v}" for k, v in f.items() if k not in skip and v)
        print(f"{i:3d} w{e['wave'] if e['wave'] >= 0 else '*'} l{e['layer']} {e['kind']:9s} wait {f.get('wait_cnt', 0):2d}:{f.get('wait_val', 0):<4d} {f.get('wait2_cnt', 0):2d}:{f.get('wait2_val', 0):<4d} add {f['add_cnt']:2d} {what[:170]}")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("model")
    a.add_argument("--die", default="demo")
    a.add_argument("--waves", type=int, default=1)
    a.add_argument("--layers", type=int)
    a.add_argument("--reuse", action="store_true")
    a.add_argument("--out")
    a.add_argument("--program", default=b"", help="vec.bin of sw/vec/build.py: the list before the first step loads it into every cluster")
    a.add_argument("--quiet", action="store_true")
    a = a.parse_args()
    t = make(a.model, a.die, a.waves, a.layers, a.reuse, program=a.program)
    if not a.quiet: show(t)
    img = t.image()
    print(f"{a.model} on {a.die}: {len(t.entries)} records, {len(t.setup)} packets before the first step, {len(img)} bytes, {len(t.waves)} waves, {t.top * 64 / 1e6:.1f} MB per half up to the last region")
    if a.out: Path(a.out).write_bytes(img)
