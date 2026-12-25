"""What a model does on the planned package: gap before the experts of every layer, use of the flash bandwidth, first limit.

The method of dev7/model/package_model.py for any description in models/. Differences:
  - closed formulas for a layer instead of the time steps of channel.c (robust.py --check compares the two)
  - token rows: an expert with more tokens than a tile has rows goes through HBM and is read again (Poisson spread of the tokens over the experts)
  - layers without experts (dense, Mamba) add their work to the gap before the next layer with experts
  - a draft that is one more layer with experts (MTP) streams that layer once per drafted token
  - index scans of 4-bit keys in blocks of 16 tokens (M4) run on index units; all other scans run on the FP8 tiles
Units: bytes, microseconds. 1 TB/s = 1e6 B/us, 1 PFLOPS = 1e9 FLOP/us.
"""
import math
from functools import lru_cache

import modelfile as mf

HW = dict(mat=None, copies=1, fill=None, lanes72=None, m4_index=True, keyrows=False, scan8=1.0, tileb=256e3, idx8='fp4', exp_pipes=8.0, stacks=4, channels=16, link=192e3, tile=256e3, rows=32,       # B/us per channel; token rows of a tile
          rows8=32,                                                     # tokens that a tile holds if the activations have 8 bits: 32 if its rows take 8-bit numbers, 16 if two rows share a token (two 4-bit digits)
          depth=None,                                                   # drafted tokens per step; None: as the model file says
          build4=False,                                                 # True: run the published build with 4-bit weights and 4-bit activations where there is one (moe.build_fp4)
          f8=2.5,                                                       # PFLOPS of FP8 that attention gets
          exact=False,                                                  # True: products with BF16 numbers take 2 or 4 passes of the FP8 array; False: rounded to FP8, as in package_model.py
          index=0.541,                                                  # PFLOPS in FP4 of 33 index units of 8,192 multipliers: 30 % of a layer of M4 at 294K
          lanes=None, all_lanes=False,                                  # FP32 lanes per die of a programmable vector unit (None: no limit); True: it also does norm, rotation and rounding
          soft=0, state_vec=False,                                      # way out for an attention form the tiles do not know: steps per score if the vector unit does the softmax,
                                                                        # True: it also updates the states of linear attention; the products stay on the tiles
          kv4=False,                                                    # keep the keys and values of FP8 models in 4 bits
          scans="fp8",                                                  # where the scans of models with another index than M4 run: "fp8" tiles, "index" units (8-bit keys turned into 4 bits), "best" of both for every layer
          hbm=19.2, read=2 / 3, write=0.8533,                           # TB/s at the pins, share reached by reads and by writes
          rule="half",                                                  # who gets HBM during the gap: attention half of its time ("half", as in package_model.py),
                                                                        # or the ring first until it is full, then attention all of it ("ring first")
          feed=None,                                                    # TB/s that the on-die network can bring from HBM into the attention tiles of the package; None: as much as HBM reads
          grain=None,                                                   # smallest piece that attention can read from HBM: None (only the bytes count, as in package_model.py), "block", "pair", "pc" (modelfile.fetched)
          streams=None,                                                 # lists of keys that a tile of 128 rows can follow at a time (today 1); None: rows always full
          joined=False,                                                 # True: both tiles of a channel take the same weights and work as one tile with twice the rows and half the rate; "best": the better one for every layer
          share_stream=False,                                           # tile B may take weights straight from the link: needed for 2-bit weights only
          ring=0.5, hbm_gb=288.0, hbf_gb=4 * 512 * 2**30 / 1e9, fixed_us=10.0)
PAGE = 4 * 4096
TYPICAL = {1: 1.84, 2: 2.50, 3: 2.98, 4: 3.33, 5: 3.60, 6: 3.77, 7: 3.91, 8: 3.98}     # accepted tokens by drafted tokens: median of the published curves of 15 models (InferenceX, golden_al_distribution, thinking on)


def pages(m, fmt=None):
    """(gate+up, down) lane pages of an expert on one of 16 channels, groups of 32 outputs, bytes of the expert with padding."""
    e = m["moe"]
    fmt = fmt or e.get("weight_run", e["weight"])
    d, w = e["input"], e["width"]
    if fmt in mf.PER:
        per = mf.PER[fmt]
        unit = 8 * per                                                  # inputs of a unit: one beat of scales, then weights
        beats = {"fp4_16": 9, "fp4_32": 17, "int4_32": 17, "fp2_32": 9}[fmt]
    else:
        unit, beats = 128, 17                                           # 8 bits: two 4-bit digits, each with its own scale, that meet the same activation one after the other
    up = lambda x, k: -(-x // k) * k
    d, w = up(d, unit), up(w, unit)
    out = []
    for o, i in (((2 if e.get("gated", True) else 1) * w, d), (d, w)):
        g = math.ceil(o / 512)
        out.append((math.ceil(g * (i // unit) * beats / 64), g))
    return tuple(p for p, _ in out), tuple(g for _, g in out), 16 * PAGE * sum(p for p, _ in out)


@lru_cache(None)
def lots(mean, rows):
    """Poisson: share of the experts with more tokens than rows, and mean number of further passes."""
    if mean <= 0:
        return 0.0, 0.0
    if mean > 600:
        return 1.0, mean / rows - 0.5
    p, more, extra, k, seen = math.exp(-mean), 0.0, 0.0, 0, 0.0
    while seen < 1 - 1e-9 and k < 20000:
        if k > rows:
            more += p
            extra += p * (math.ceil(k / rows) - 1)
        seen += p
        k += 1
        p *= mean / k
    return more, extra


def layer(W, A, R, tokens, hw, back=0.0, fmt=None):
    """One layer with experts: W bytes of experts, A us before their tokens are there, R bytes of HBM read in that time, back: bytes written beside the experts.
    Returns its period, the bytes that go through the ring because of the gap, and the gap."""
    if hw["joined"] == "best":
        return min((layer(W, A, R, tokens, {**hw, "joined": j}, back, fmt) for j in (False, True)), key=lambda x: x[0])
    ch = hw["stacks"] * hw["channels"]
    L, B, rd, wr = hw["link"] * ch, hw["tile"] * ch, hw["read"] * hw["hbm"] * 1e6, hw["write"] * hw["hbm"] * 1e6
    T, both, one = W / L, 2 * B, L
    if fmt == "fp2_32" and B < 1e15:                                    # a lane takes 128 weights per ns whatever their width: 72 bytes in 2.125 ns
        B *= 4 * 72 / 2.125 / 256
        both, one = 2 * B, L if hw["share_stream"] else min(L, B)
    if hw["joined"]:
        both = B
    more, extra = lots(round(tokens, 3), hw["rows"] * (1 + hw["joined"]))

    def period(x):                                                      # x bytes went to the ring during the gap
        gap = A if hw["rule"] == "half" else max(A, R / rd + x / wr)
        ring = x + extra * W                                            # what tile B reads from HBM
        return gap + max((W - x) / one, (1 + extra) * W / both, ring / min(B, hw['tileb'] * ch), ring / rd + (more * W + back) / wr, hw.get('chain_us', 0.0)), gap

    if hw["rule"] == "half":
        top = min(L, max(0.0, 1 - R / rd / A) * wr) * A if A > 0 else 0.0
    else:                                                               # x <= L * gap(x)
        top = max(L * A, R / rd / (1 / L - 1 / wr)) if wr > L else hw["ring"] * W
    lo, hi = 0.0, min(top, hw["ring"] * W)
    if period(hi)[0] <= period(hi * 0.999)[0]:
        x = hi
    else:                                                               # more than tile B can catch up with: the best amount lies below
        for _ in range(60):
            u, v = lo + (hi - lo) / 3, hi - (hi - lo) / 3
            lo, hi = (lo, v) if period(u)[0] <= period(v)[0] else (u, hi)
        x = (lo + hi) / 2
    P, gap = period(x)
    return max(T, P), x, gap


def gap(macs, read, scan, hw, vec=0):
    """Time for FP8 work, HBM reads, index scans and vector work, whichever is longest: they overlap, token by token."""
    share = 0.5 if hw["rule"] == "half" else 1.0
    return max(2 * macs / (hw["f8"] * 1e9), read / (min(share * hw["read"] * hw["hbm"], hw["feed"] or 1e9) * 1e6), 2 * scan / (hw["index"] * 1e9), vec / (hw["lanes"] * 2 * 1e3) if hw["lanes"] else 0) + hw["fixed_us"]


def slow(o, q):
    """Cycles of a job of 128 keys against the cycles its products need."""
    f = 1.0
    for t in o["scan"]:
        beats = math.ceil(t["dim"] / 64)
        products = q * t["heads"] * beats
        f = max(f, 128 * beats / products, q * 64 / max(1, t["unit"] // t["every"]) / products)
    return f


def chain(m, tokens, hw):
    """Time of the activation network of a stack for one layer: words of 72 bits, both digits, inputs of gate and up and of down."""
    if not hw["lanes72"]:
        return 0.0
    e = m["moe"]
    return tokens * e["choices"] / hw["stacks"] * (1 if e["act"] == "fp4" else 2) * (e["input"] + e["width"]) / 16 / hw["lanes72"] / 1e3


def accepted(m, q):
    """Accepted tokens per step, and whether the value is published for this model."""
    a = m["draft"].get("accept", {})
    return (a.get(str(q - 1)) or TYPICAL[min(q - 1, 8)] if q > 1 else 1.0), (q == 1 or str(q - 1) in a)


def plan(m, n=128, ctx=114400, hw=None, q=None, weight=None):
    """n requests with ctx tokens each, q tokens per request and step. Everything a decode step does."""
    hw = {**HW, **(hw or {})}
    if hw["kv4"] and m["formats"]["kv"] == "fp8" and "kv" not in m and not any(L.get("grow") for L in m["layer"].values()):
        m = {**m, "formats": {**m["formats"], "kv": "fp4_16"}}          # keys and values in 4 bits with an FP8 scale per 16, as DeepSeek-V4.1 keeps them
    ops, sch, e, D, V, dr = mf.expand(m), mf.runs(m), m.get("moe"), m["model"]["hidden"], m["model"]["vocab"], m["draft"]
    q = q or 1 + (dr["tokens"] if hw["depth"] is None else hw["depth"])
    c = {k: mf.cost(o, m, ctx, q, grain=hw["grain"], streams=hw["streams"]) for k, o in ops.items()}
    c1 = {k: mf.cost(o, m, ctx, 1, grain=hw["grain"], streams=hw["streams"]) for k, o in ops.items()}
    short = {k: max([1.0] + [4.0 / hw['exp_pipes'] / ((t['key'] + t['value']) / 64) for t in o['attend']]) for k, o in ops.items()}
    on_index = {k: any((s["fmt"].startswith("fp4") and s["unit"] == 16 and hw["m4_index"]) or hw["scans"] == "index" for s in o["scan"]) for k, o in ops.items()}      # True for M4 in every case

    def fp8(k, x):                                                      # products on the FP8 tiles per token
        return x["matrix"] * (hw['mat'](m, ops[k], n * q) if hw['mat'] else 1.0) / (hw['fill'](n * q) if hw['fill'] else 1.0) + x["attend_time"] * short.get(k, 1.0) + (0 if hw["state_vec"] else x["state"]) + (0 if on_index[k] else (slow(ops[k], q) if hw['keyrows'] else hw['scan8']) * (x["scan_fp4"] + x["scan_fp8"])) + hw["exact"] * x["more"]

    def steps(x):                                                       # steps of the vector unit per token
        return x["lanes"] + hw["all_lanes"] * x["lanes_fixed"] + hw["soft"] * x["exp"] + (x["state"] if hw["state_vec"] else 0)

    def work(k, cc, t):                                                 # t tokens of every request: products, bytes read, index products
        x = cc[k]
        less = sum(mf.entries(dict([("from", "all")]), ctx) / s["every"] * s["bytes"] / 2 for s in ops[k]["scan"] if s["fmt"] == "fp8" and not s["limit"]) if on_index[k] and hw['idx8'] == 'fp4' else 0
        return n * t * fp8(k, x), hw["copies"] * x["weights"] + n * (x["read"] - less + x["blocks"] + x["state_bytes"]), n * t * (x["scan_fp4"] + x["scan_fp8"] if on_index[k] else 0), n * t * steps(x)

    if hw["scans"] == "best":
        for k in [k for k in ops if ops[k]["scan"] and not on_index[k]]:
            there = gap(*work(k, c, q)[:3], hw)
            on_index[k] = True
            on_index[k] = gap(*work(k, c, q)[:3], hw) < there
    form = {}                                                           # layer type -> format of its experts, their bytes, tokens per tile
    for k in ops:
        if ops[k]["experts"]:
            o, build = {**e, **m["layer"][k].get("moe", {})}, hw["build4"] and "build_fp4" in e
            fmt = weight or ("fp4_16" if build else o.get("weight_run", o["weight"]))
            form[k] = fmt, e["experts"] * pages(m, fmt)[2], {**hw, "rows": hw["rows"] if build or o["act"] == "fp4" else hw["rows8"]}
    share = e["choices"] / (e["experts"] + e.get("zero", 0)) if e else 0
    hf = m["formats"].get("head", "bf16")
    head, head_b = D * V * (mf.passes(hf, hf) if hw["exact"] else 1), D * V * mf.BYTES[hf]
    cap = lambda A, R: min(R, 0.999 * A * hw["read"] * hw["hbm"] * 1e6)
    drafts = []                                                         # layers with experts that the draft streams
    if q == 1:
        end, end_r = gap(n * head, head_b, 0, hw), head_b
    elif dr["kind"] == "mtp" and e:
        drafts = [[k for k in sch if ops[k]["experts"]][-1]] * (q - 1)
        end, end_r = gap(n * q * head, head_b, 0, hw), head_b
    else:                                                               # a published count, or layers like those of the model without experts
        per = dr.get("macs", dr.get("layers", 5) * sum(fp8(k, c1[k]) for k in sch) / len(sch) + head)
        w = dr.get("weights", dr.get("layers", 5) * sum(c[k]["weights"] for k in sch) / len(sch))
        end_r = head_b + w
        soft = dr.get("layers", 5) * hw["soft"] * sum(c1[k]["exp"] for k in sch) / len(sch)
        end = gap(n * (q * head + dr.get("runs", q - 1) * per), end_r, 0, hw, n * dr.get("runs", q - 1) * soft)
    t_all = t_att = R_all = staged = streamed = 0.0
    A, R, back = end, end_r, 0.0
    for k in sch:
        a, r, s, v = work(k, c, q)
        A, R, back = A + gap(a, r, s, hw, v), R + r, back + n * c[k]["state_bytes"]
        if ops[k]["experts"]:
            fmt, W, own = form[k]
            streamed += W
            own = {**own, 'chain_us': chain(m, n * q, hw)}
            P, x, A = layer(W, A, cap(A, R), n * q * share, own, back, fmt)
            P = max(P, A + 2 * n * q * c[k]["beside"] / (hw["f8"] * 1e9))      # shared experts run beside the others
            t_all, t_att, R_all, staged = t_all + P, t_att + A, R_all + R, staged + x
            A, R, back = 0.0, 0.0, 0.0
    for k in drafts:                                                    # one token per request
        a, r, s, v = work(k, c1, 1)
        A, R = A + gap(a + n * head, r + head_b, s, hw, v), R + r + head_b
        fmt, W, own = form[k]
        streamed += W
        P, x, A = layer(W, A, cap(A, R), n * share, own, back, fmt)
        t_all, t_att, R_all, staged = t_all + P, t_att + A, R_all + R, staged + x
        A, R, back = 0.0, 0.0, 0.0
    t_all, t_att = t_all + A, t_att + A                                 # work after the last experts
    tot, kv, tab = mf.totals(m), m.get("kv", {}), m.get("table", {})
    per_req = kv["fixed"] + kv["per_token"] * ctx if kv else tot["kv"] * ctx + tot["once"] + tot["state"]
    count = sum(ops[k]["experts"] for k in sch) + len(drafts)
    W = streamed / count if count else 0                                # mean over the layers with experts
    T = W / (hw["link"] * hw["stacks"] * hw["channels"])
    acc, known = accepted(m, q)
    stored = mf.schedule(m["model"]["layers"])
    fixed_gb = hw['copies'] * (sum(c[k]["weights"] for k in stored) + V * D * 4 + dr.get("weights", 0)) / 1e9
    ring_gb = hw["ring"] * W / 1e9
    out = dict(model=m["model"]["name"], requests=n, ctx=ctx, q=q, layer_us=round(T, 1), layer_gb=round(W / 1e9, 2), step_ms=round(t_all / 1e3, 2),
               accept=acc, accept_known=known, tok_s_user=round(acc / t_all * 1e6, 1), tok_s=round(n * acc / t_all * 1e6),
               kv_gb=round(per_req / 1e9, 4), hbm_gb=round(fixed_gb + ring_gb + n * per_req / 1e9, 1), max_requests=int((hw["hbm_gb"] - fixed_gb - ring_gb) * 1e9 // per_req))
    if e:
        block = sum(q * fp8(k, c[k]) for k in sch) + sum(fp8(k, c1[k]) for k in drafts)
        toks = sum(q for k in sch if ops[k]["experts"]) + len(drafts)
        routed = e["choices"] * mf.expert(m)
        out.update(util=round(count * T / t_all, 4), att_share=round(t_att / count / T, 3), staged=round(staged / (count * W), 3), tok_per_expert=round(n * q * share, 1),
                   block_macs=round(block / toks), routed_macs=routed, ratio=round(block / toks / routed, 2), hbm_ratio=round(R_all / (count * W), 3), hbm_step_gb=round(R_all / 1e9, 1),
                   hbf_gb=round((sum(form[k][1] for k in stored if k in form) + bool(drafts) * W + tab.get("rows", 0) * tab.get("bytes", 0)) / 1e9), layers_run=count)
    return out


FREE = {"FP8 rate": dict(f8=1e6, index=1e6), "HBM rate": dict(hbm=1e6), "ring size": dict(ring=1.0), "token rows": dict(rows=10**6, rows8=10**6), "rate of tile B": dict(tile=1e9), "vector lanes": dict(lanes=None)}


def first_limit(f, base):
    """f(hw) -> use of the flash. The limit whose removal gives most back."""
    gain = {k: f(v) for k, v in FREE.items()}
    k = max(gain, key=gain.get)
    return k if gain[k] > base + 0.002 else "none", {a: round(b, 3) for a, b in gain.items()}


def most(m, ctx, hw=None, goal=0.9, top=4096, **kw):
    """Largest number of requests with at least `goal` of the flash bandwidth, by speed alone and with the memory of HBM."""
    ok = lambda n: plan(m, n, ctx, hw, **kw)["util"] >= goal
    if not ok(1):
        return 0, 0
    lo, hi = 1, 2
    while hi <= top and ok(hi):
        lo, hi = hi, hi * 2
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo, max(0, min(lo, plan(m, 1, ctx, hw, **kw)["max_requests"]))
