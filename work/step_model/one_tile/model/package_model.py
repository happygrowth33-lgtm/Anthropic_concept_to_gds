#!/usr/bin/env python3
"""One package running a mixture-of-experts model: HBF streams all experts, HBM hides the attention gaps.

  python model/package_model.py            table of design points, results/package_model.json
  python model/package_model.py --check    the channel model against the RTL runs in results/m4_*.json,
                                           the HBM rule against the controller runs in results/hbm_efficiency.json

Two parts:
  channel()  one HBF channel over a list of layers, in time steps (channel.c). The same
             rules as rtl/weight_stage.sv: a group of weights whose tokens are there goes
             to tile A at link rate, any other group goes to an HBM ring and from there
             to tile B. Writes for the layer in work go before reads, writes for a later
             layer wait for the reads of the older one.
  package()  turns requests, stacks and FP8 rate into the gaps channel() needs and
             returns step time, tokens per second and what HBM has to deliver.
  HBM        reads and writes share its time: a second of reads brings what the controller
             reaches when it only reads, a second of writes what it reaches when it only writes.

Units: bytes, microseconds. 1 GB/s = 1e3 B/us, 1 TB/s = 1e6 B/us, 1 PFLOPS = 1e9 FLOP/us.
"""
import ctypes
import json
import os
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, replace
from itertools import product
from pathlib import Path

from flash_order import ORDERS, channel_rate

ROOT = Path(__file__).resolve().parent.parent

# ------------------------------------------------------------------- the parts
CH = 16                                  # channels per HBF stack
LINK = 192e3                             # B/us per channel, Speed Grade 3
TILE = 256e3                             # B/us, what one FP4 tile takes at 1 GHz
ROWS = 32                                # tokens per tile and pass
PAGE = 4 * 4096                          # one page on each of the four lanes
SRAM = 64 * PAGE                         # page buffers of the four lanes
F8 = 1.78                                # PFLOPS that attention gets: 128 FP8 tiles, as many as have a place on the compute dies, at 85 % of their peak (tb/attn)
HBM_RUN = "9375_slow"                    # HBM4 at 9,375 Mb/s; reads of one bank group 2.5 ns apart, the slower of two published values


# --------------------------------------------------------------- the two models
@dataclass(frozen=True)
class Model:
    """What a decode step asks for. "Blocking" work must end before the experts of a layer can start."""
    name: str
    layers: int                          # MoE layers; every one has 384 routed experts
    topk: int                            # routed experts per token
    qtok: int                            # tokens a request computes per step: 1 + drafted
    accept: float                        # tokens a step yields per request
    expert_w: int                        # weights of an expert
    pages: tuple                         # (gate+up, down) of an expert on one channel, pages on each lane
    grps: tuple                          # (gate+up, down) groups of 32 outputs on one channel
    att_macs: callable                   # (layer, context) -> blocking MACs per token
    att_req: callable                    # (layer, context) -> bytes read from HBM per request
    att_w: float                         # bytes of fixed weights read from HBM per layer
    shared_macs: float                   # shared expert, per token; runs next to the routed ones
    end_macs: float                      # per request, from the last expert of a step to the first layer of the next
    end_w: float                         # bytes of weights read from HBM in that time
    fixed_w: float                       # bytes of weights that stay in HBM
    kv: callable                         # context -> bytes of HBM per request
    flash_extra: float = 0               # bytes in HBF next to the routed experts
    kv_flash: callable = lambda ctx: 0   # context -> bytes of HBF per request, key/value blocks that HBM does not keep
    end_req: callable = lambda ctx: 0    # context -> bytes per request that attention reads from HBM between the last expert and the first layer

    experts = 384

    @property
    def size(self):
        return tuple(p * PAGE for p in self.pages)

    @property
    def layer_b(self):                   # bytes streamed per layer, page padding included
        return self.experts * CH * sum(self.size)

    @property
    def model_b(self):
        return self.layers * self.layer_b


# MiniMax M4: arXiv 2612.11484, 2612.09588, 2612.07395. 554M blocking MACs, 541 MB and 7.6 MB
# per layer at 114.4K tokens are derived from them. Four dense layers (8 tokens per request) and the
# draft model (five layers, 7 drafted tokens; width not published, M4's assumed) fall between two
# steps; so does the LM head for all 15 of them, for which 200K entries as in MiniMax M2 are assumed.
_M4_ATT, _M4_FFN = 554e6, 110.1e6         # per token and layer: attention; shared expert, in the dense layers the feed-forward network
M4 = Model("MiniMax M4", layers=64, topk=4, qtok=8, accept=4.16, expert_w=3 * 7168 * 5120, pages=(158, 79), grps=(20, 14),
           att_macs=lambda layer, ctx: _M4_ATT,
           att_req=lambda layer, ctx: 7.6e6 + 18 * (ctx - 114.4) * 1e3,          # 18 B of index per token of context
           att_w=541.3e6, shared_macs=_M4_FFN, end_macs=(4 * 8 + 5 * 7) * (_M4_ATT + _M4_FFN) + (8 + 7) * 7168 * 200e3, end_w=9 * 541.3e6 + 7168 * 200e3,
           end_req=lambda ctx: 9 * (7.6e6 + 18 * (ctx - 114.4) * 1e3),
           fixed_w=37.8e9, kv=lambda ctx: {114: 0.475e9, 294: 0.787e9}[ctx],
           kv_flash=lambda ctx: 68 * 256 * ctx * 1e3)                            # 256 bytes per token and layer; the draft model's are not published

# DeepSeek-V4.1-Flash: arXiv 2609.19969 and DeepSeek's engine DeepInfer (commit cdd32f0c); the same
# for the 0909, 1017 and 1214 weights. Layers 0, 1: window only. 2, 8, 14, 20: full scan of the
# index. 24, 28, 32, 36: scan of 16,384 candidates. The others reuse the list. Counted at the FP8
# rate although DeepSeek runs them otherwise: index scoring (4-bit keys), attention scores and LM
# head (BF16). Accepted tokens: 3.51 on the 0909 weights (InferenceX), 3.50 on 1214 (one user's
# run of 39 requests).
def _ds_macs(layer, ctx):
    n = ctx * 1e3
    if layer < 2:
        return 135.0e6
    if layer in (2, 8, 14):
        return 179.3e6 + 2048 * n
    if layer == 20:
        return 176.7e6 + 4096 * n
    return 174.0e6 + 4096 * min(16384, n) if layer in (24, 28, 32, 36) else 168.6e6


def _ds_req(layer, ctx):
    n = ctx * 1e3
    scan = {2: 34 * n, 8: 34 * n, 14: 34 * n, 20: 68 * n}.get(layer, 68 * min(6 * 16384, n) if layer in (24, 28, 32, 36) else 0)
    return scan + 133 * 528 + (6 * 512 * 288 if layer >= 2 else 0) + 730e3      # index, window, KV rows, expert activations


V41F = Model("DeepSeek-V4.1-Flash", layers=40, topk=6, qtok=6, accept=3.51, expert_w=3 * 5120 * 2304, pages=(48, 24), grps=(9, 10),
             att_macs=_ds_macs, att_req=_ds_req, att_w=179.9e6, shared_macs=35.4e6,
             end_macs=6 * 661.9e6 + 5 * 1635.1e6, end_w=7.93e9 + 1.32e9,       # LM head and draft model
             fixed_w=9.85e9 + 7.93e9 + 0.97e9, kv=lambda ctx: 890e3 * ctx + 3.04e6, flash_extra=209.7e9)
MODELS = {"m4": M4, "v41f": V41F}


# ------------------------------------------------------------------ one channel
def library():
    """model/channel.c as a shared library, built when it is missing or older than the source."""
    src, lib = ROOT / "model/channel.c", ROOT / "build/model/channel.so"
    if not lib.exists() or lib.stat().st_mtime < src.stat().st_mtime:
        lib.parent.mkdir(parents=True, exist_ok=True)
        tmp = lib.with_suffix(f".{os.getpid()}")
        subprocess.run([os.environ.get("CC", "cc"), "-O2", "-shared", "-fPIC", "-o", tmp, src], check=True)
        tmp.replace(lib)
    return ctypes.CDLL(str(lib))


LIB = library()


def controller(run=HBM_RUN):
    """What the HBM controller RTL got out of the HBM4 model (tb/hbm/run.py eff): share of the pin rate when it only reads
    and only writes; power of the DRAM: W per pseudo-channel without traffic, pJ per bit written, read in order, read in 4 KiB blocks."""
    d = json.loads((ROOT / "results/hbm_efficiency.json").read_text())[run]
    raw = d["about"]["limits_calculated"]["raw"]                    # GB/s of eight pseudo-channels = Gb/s of one, so mW / rate = pJ/bit
    w, r, k, part = (d[x] for x in ("write_only", "read_only", "blocks_only", "gap_0.235"))
    a, b = part["write"] / w["write"], part["read"] / r["read"]     # time that writes and reads take in a run with idle time
    mw = "core_mw_per_pc"
    rest = (part[mw] - a * w[mw] - b * r[mw]) / (1 - a - b)
    return dict(read=r["read"] / raw, write=w["write"] / raw, rest_w=rest / 1e3, pj_write=(w[mw] - rest) / w["write"],
                pj_read=(r[mw] - rest) / r["read"], pj_block=(k[mw] - rest) / k["attention"])


HBM = controller()


def channel(gaps, experts, stage=True, hbm=205e3, ring=8.4e6, link=LINK, tr=2.0, gather=1.0, dt=0.5, warm=0, yields=True, m=M4, pins=0, share=None, slots=128, tiles=2):
    """gaps[L]: time between the last result of layer L-1 and the first token of layer L.

    Returns time per layer, share of the link used, ring space used, bytes through the ring.
    The first `warm` layers are left out of the average. yields=False is the rule of the first
    version, writes before reads in every case: a slow HBM then never empties the ring.
    pins: experts of a layer that stay in HBM. hbm: its rate, B/us, or a pair: only reads, only writes. share[L]: the part of HBM's
    time that the stream may use during the gap before layer L; all of it without a list. slots: parts that rtl/weight_stage.sv can follow.
    tiles: expert tiles of the channel, 2 as built, or one that takes the stream and what comes from HBM.
    """
    d = ctypes.c_double
    rates = hbm if isinstance(hbm, tuple) else (hbm, hbm)
    out = (d * 4)()
    buf_cap = SRAM - link * tr                                      # pages on their way occupy slots too
    if LIB.channel((d * len(gaps))(*gaps), len(gaps), experts, (d * 2)(*m.size), (d * 2)(*(s / g for s, g in zip(m.size, m.grps))), int(stage),
                   int(yields), pins, slots, (d * 2)(*rates), (d * len(gaps))(*(share or [1] * len(gaps))), d(ring), d(link), d(TILE), tiles, d(buf_cap), d(gather), d(dt), warm, out):
        raise RuntimeError("no progress")
    return dict(zip(("layer_us", "util", "ring", "staged"), out))


# ------------------------------------------------------------- the whole package
def slots_for(experts):
    """Parts that the table of the ring follows: 128 as built (weight_stage, PART_LG = 7); with more experts per stack as many as half a layer has, two per expert."""
    return max(128, 1 << (experts - 1).bit_length())


def package(model="m4", n=128, stacks=4, f8=F8, hbm=19.2, ring=0.5, stage=True, link=LINK, ctx=114, dt=None, pins=0, use=(HBM["read"], HBM["write"]), room=0.0, tiles=2):
    """n requests, f8 effective PFLOPS of FP8, hbm TB/s at the pins for the whole package, use: share of it that only reads and only writes reach,
    ring: the most it may hold, as a share of a layer, ctx in K tokens, pins experts per layer and stack that stay in HBM. room: GB of HBM; if it is given, the
    pins and the ring that fit into it and make the step shortest are chosen. tiles: expert tiles per flash channel, 2 as built or 1."""
    m = MODELS[model]
    experts, size, channels = m.experts // stacks, sum(m.size), stacks * CH      # experts per layer and stack
    rd, wr = (x * hbm * 1e6 for x in use)

    def gap(macs, read):                                            # never more than half of HBM's time for attention
        return max(n * 2 * macs / (f8 * 1e9), read / (0.5 * rd)) + 10

    last = m.end_w + n * m.end_req(ctx)
    read = [m.att_w + n * m.att_req(i, ctx) for i in range(m.layers)]
    att = [gap(m.qtok * m.att_macs(i, ctx), r) for i, r in enumerate(read)]
    att[0] += gap(m.end_macs, last)
    layers = list(zip(att, [(last + read[0]) / rd] + [b / rd for b in read[1:]]))              # before each layer: the gap, and HBM's time that attention takes in it
    slow, fill, base = max(1 / TILE, channels / rd), wr / channels, m.fixed_w + n * m.kv(ctx)
    alone = experts * size / TILE if tiles == 1 else 0                 # us that a single tile needs for all experts, wherever they come from

    def ways(pins, ring, layers=layers):
        """Attention that is done early leaves HBM no time for the ring, and the experts may then wait longer than was won. Where HBM is faster than the link, the
        step is also tried with attention that goes on until the ring has taken the whole stream or is full, or as full as tile B empties it meanwhile."""
        out, fresh = [layers], (experts - pins) * size
        if stage and ring and fill > link:
            full = min(ring * fresh, max(0, (fresh / link - pins * size * slow) / (slow + 1 / link)))
            if alone:                                                   # one tile: until stream and ring end together
                full = min(full, max(0, fresh - link * alone, fresh - slots_for(experts) * size / 2))
            later = [(max(g, min(b + full / fill, b * fill / (fill - link))), b) for g, b in layers]
            out = [later] * (later != layers) + out
        return out

    def play(pins, ring):
        """The step on the channel model, the faster of the two ways."""
        tried, fresh = [], (experts - pins) * size
        for way in ways(pins, ring):
            gaps, left = [g for g, _ in way], [1 - b / g for g, b in way]                      # HBM's time that attention leaves free in each gap
            tried.append((channel(gaps * 2, experts, stage and ring > 0, hbm=(rd / channels, fill), share=left * 2,          # the first step warms up, the second one counts
                                  ring=ring * fresh, link=link, dt=dt or fresh / link / 1000, warm=m.layers, m=m, pins=pins, slots=slots_for(experts), tiles=tiles), gaps, left))
        return min(tried, key=lambda x: x[0]["layer_us"])

    def guess(pins, ring):
        """The same in closed form: us of the step, or None if there is no room."""
        fresh, cap, best = (experts - pins) * size, ring * (experts - pins) * size, None
        for way in ways(pins, ring, few):
            us = most = 0
            for (g, b), count in zip(way, few.values()):
                r = min(cap, g * link, (g - b) * fill)
                most, us = max(most, r), us + count * max(fresh / link, g + max((fresh - r) / link, (r + pins * size) * slow, alone))
            if (not room or (base + (most + m.layers * pins * size) * channels) / 1e9 <= room) and (best is None or us < best):
                best = us
        return best

    few, tried = Counter(layers), {}
    options = product(range(experts * 7 // 8 + 1), (0, 0.1, 0.2, 0.3, 0.5)) if room else ()
    if stage and not room and slow > 1 / link:                      # a channel gets less from HBM than from flash: a ring that is filled less can be faster
        options = [(pins, x) for x in (0.1, 0.2, 0.3, ring) if x <= ring]
    if options:
        found = sorted((us, k) for k in options if (us := guess(*k)) is not None)[:3]
        tried = {k: play(*k) for _, k in found}
        fits = [k for k, (r, _, _) in tried.items() if not room or (base + (r["ring"] + m.layers * k[0] * size) * channels) / 1e9 <= room]
        pins, ring = min(fits, key=lambda k: tried[k][0]["layer_us"], default=(0, ring))
    t_layer, pin_b = (experts - pins) * size / link, m.layers * pins * channels * size
    r, gaps, left = tried.get((pins, ring)) or play(pins, ring)
    step = r["layer_us"] * m.layers
    rate = m.accept / (step * 1e-6)
    ring_b = r["ring"] * channels
    flash_b = m.model_b - pin_b
    return dict(model=model, requests=n, stacks=stacks, f8_pflops=f8, hbm_tbs=hbm, stage=stage, link_gbs=link / 1e3, ctx=ctx, pins=pins,
                layer_us=round(t_layer, 1), att_share=round(sum(gaps) / m.layers / t_layer, 3), util=round(r["util"], 3),
                stack_tbs=round(r["util"] * link * CH / 1e6, 2), step_ms=round(step / 1e3, 1),
                tok_s_user=round(rate, 1), tok_s=round(rate * n), roof_user=round(m.accept * channels * link * 1e6 / flash_b, 1),
                ring=ring, ring_gb=round(ring_b / 1e9, 1), staged=round(r["staged"], 3), hbm_ch_gbs=round(min(left) * fill / 1e3),
                hbm_gb=round((base + ring_b + pin_b) / 1e9, 1), hbf_gb=round((m.model_b + m.flash_extra + n * m.kv_flash(ctx)) / 1e9),
                hbm_step_gb=round((sum(read) + last + 2 * r["staged"] * flash_b + pin_b) / 1e9, 1), hbf_step_gb=round(flash_b / 1e9, 1),
                hbm_block_gb=round(n * (m.end_req(ctx) + sum(m.att_req(i, ctx) for i in range(m.layers))) / 1e9, 1),      # of hbm_step_gb: 4 KiB blocks
                tok_per_expert=round(n * m.qtok * m.topk / m.experts, 1),
                fp4_pflops=round(n * m.qtok * m.layers * m.topk * m.expert_w * 2 / step / 1e9, 3),
                fp8_pflops=round(n * 2 * (m.qtok * sum(m.att_macs(i, ctx) + m.shared_macs for i in range(m.layers)) + m.end_macs) / step / 1e9, 3))


def shape(name):
    """Expert of an open model as far as a channel cares: pages and groups of its two parts (sizes from tb/m4.py); the rest is V4.1-Flash's and not used."""
    sys.path.insert(0, str(ROOT / "tb"))
    from m4 import OPEN
    hidden, inter = OPEN[name]
    part = ((2 * inter // CH, hidden), (hidden // CH, inter))                       # outputs on this channel, inputs
    return replace(V41F, name=name, pages=tuple(-(-(o // 32 * (i // 256) * 17) // 64) for o, i in part), grps=tuple(o // 32 for o, _ in part))


def nand_rate(r, m):
    """GB/s that the flash side of an RTL run can give a channel: the link's 192, or what 1/tR and the order of the experts in flash leave."""
    if r["tr_blk"]:                                                 # short reads in an open block: 3 of 4 pages are on the same word line, a block opens every 1,024
        return min(192, r["planes"] * 4096 / ((3 * r["tr_wl"] + r["tr_blk"]) / 4 + r["tr_ns"] / 1024))
    if r["planes"] * 4096 / r["tr_ns"] > 1.1 * 192:
        return 192
    return channel_rate(r.get("order", ORDERS[2]), m.pages, r["experts"], r["layers"], r["planes"], r["tr_ns"])


def slots(f, r):
    """Parts that the circuit of a stored run could follow: noted in the row or in the name of the file, 64 before 25 December 2026, 15:00."""
    named = re.search(r"PART_LG(\d)", f.stem)
    return r.get("slots") or (1 << int(named[1]) if named else 64)


def check():
    """The channel model on every run of a channel in RTL. A run that it has no rule for is an error, not an omission."""
    seen, left = [], []
    for f in sorted((ROOT / "results").glob("m4_ROWS*.json")):
        for r in json.loads(f.read_text()):
            name = r.get("model", "m4")
            m = MODELS.get(name) or shape(name)
            gap, limit = r["att"] * r["layer_us"], nand_rate(r, m)
            got = channel([r.get("first", 0) * r["layer_us"]] + [gap] * (r["layers"] - 1), r["experts"], bool(r["stage"]), r["hbm_gbs"] * 1e3, r.get("ring_mb", 8.39) * 1e6,
                          link=limit * 1e3, tr=min(r["tr_ns"], 2000) / 1e3, dt=r["layer_us"] / 1000, yields="oldrule" not in f.stem, m=m, pins=r.get("res", 0), slots=slots(f, r))
            rate, uneven = got["util"] * limit, bool(r.get("hot") or r.get("nil"))  # uneven: experts with tokens for several passes or for none; the model has no
            seen.append((abs(rate / r["hbf_gbs"] - 1), abs(got["staged"] - r["staged_share"]) if not uneven else 0, f.stem, r["case"]))     # rule for how much of them goes through HBM
            print(f"{name:8s} {r['case']:34s} flash {limit:5.1f}  RTL {r['hbf_gbs']:6.1f}  model {rate:6.1f} GB/s   through HBM {r['staged_share']:.3f} {got['staged']:.3f}{'  (uneven tokens: rate only)' if uneven else ''}")
    seen.sort(reverse=True)
    print(f"channel model: {len(seen)} runs, none left out; difference in the rate {100 * seen[0][0]:.1f} % at most ({seen[0][2]}, {seen[0][3]}), "
          f"{100 * sum(s[0] for s in seen) / len(seen):.2f} % in the mean, below 1.5 % in {sum(s[0] < 0.015 for s in seen)}; share through HBM {max(s[1] for s in seen):.3f} at most")
    return seen[0][0]


def check_hbm():
    """The rule for HBM's time and the four power values on every run of the controller."""
    time, power = [], []
    raw = json.loads((ROOT / "results/hbm_efficiency.json").read_text())[HBM_RUN]
    pins = raw.pop("about")["limits_calculated"]["raw"]
    for name, d in raw.items():
        if "core_mw_per_pc" not in d:
            continue
        block = 0 if name.endswith("weights") or name == "weights_only" else d["attention"]
        line = d["read"] + d["attention"] - block
        busy = d["write"] / (HBM["write"] * pins) + (line + block) / (HBM["read"] * pins)
        mw = 1e3 * HBM["rest_w"] + d["write"] * HBM["pj_write"] + line * HBM["pj_read"] + block * HBM["pj_block"]
        time += [busy] if d["empty"] < 0.001 else []                # the controller always had something to do
        power.append(abs(mw / d["core_mw_per_pc"] - 1))
    print(f"HBM rule: {len(time)} saturated runs take {min(time):.3f} to {max(time):.3f} of the time it has; power within {100 * max(power):.1f} % in {len(power)} runs")
    return max(abs(x - 1) for x in time)


def roof_points(model):
    """RTL runs without an attention gap: tokens per expert, operations per byte, TFLOPS and TB/s of a stack."""
    out = {}
    for f in sorted((ROOT / "results").glob("m4_ROWS*.json")):
        for r in json.loads(f.read_text()):
            if (r.get("model", "m4"), r["att"], r["stage"], r.get("first", 0), r["tr_ns"], r["tr_blk"]) == (model, 0, 0, 0, 2000, 0):
                bw = r["hbf_gbs"] * 0.016
                out[r["tokens"]] = dict(tok=r["tokens"], x=round(r["stack_tflops"] / bw, 3), y=r["stack_tflops"], bw=round(bw, 3))
    return [out[t] for t in sorted(out)]


SWEEP = [dict(n=n) for n in (32, 64, 128, 192, 256)] + [dict(n=n, stage=False) for n in (32, 128, 256)] + \
        [dict(n=128, f8=f) for f in (0.5, 1.0, 1.5, 2.5, 5.0)] + [dict(n=128, hbm=h) for h in (9.6, 14.4)] + \
        [dict(n=256, hbm=h) for h in (9.6, 14.4)] + [dict(n=128, stacks=s) for s in (3, 6, 8)] + \
        [dict(n=128, link=x * 1e6 / 16) for x in (1.40, 1.6, 2.80)]
POINTS = SWEEP + [dict(model="v41f", **kw) for kw in SWEEP + [dict(n=n, stacks=s, hbm=h) for s in (1, 2) for h in (4.8, 9.6) for n in (32, 128)]]


if __name__ == "__main__":
    if "--check" in sys.argv:
        channel_off, hbm_off = check(), check_hbm()
        sys.exit(channel_off > 0.03 or hbm_off > 0.05)
    rows = [package(**kw) for kw in POINTS]
    keys = ("model", "requests", "stacks", "f8_pflops", "hbm_tbs", "stage", "link_gbs", "att_share", "util", "stack_tbs", "step_ms",
            "tok_s_user", "roof_user", "tok_s", "ring_gb", "hbm_gb", "hbm_ch_gbs", "fp4_pflops", "fp8_pflops")
    print(" ".join(f"{k:>10s}" for k in keys))
    for r in rows:
        print(" ".join(f"{str(r[k]):>10s}" for k in keys))
    (ROOT / "results/package_model.json").write_text("[" + ",\n ".join(json.dumps(r) for r in rows) + "]\n")
