"""Plays the records of a decode step for every model: the rule "load, compute, store, then count" makes a layer a chain of records that wait for each other.
What a record costs comes from the shapes of the brief (rectangles of tiles, shares, outputs filled up, load of the operands at `x` bytes per cycle, weights read again by every record and wave, whole rounds of lists, one token per
chain if a token has its own list). play_core.c plays the chain of a gap for W waves of tokens. The time of the experts: flash, ring, store of the down results as random pieces.
Units: us, bytes, package. Settings: H. Run:  python play.py            all models, writes play.json"""
import ctypes, json, math, sys
from functools import lru_cache
from pathlib import Path
sys.dont_write_bytecode = True
W0 = Path(__file__).resolve().parent
sys.path[:0] = [str(W0), str(W0.parent / "work_soc_models")]
import modelfile as mf                                                  # noqa: E402
import perf3 as perf                                                    # noqa: E402
import numpy as np                                                      # noqa: E402
core = ctypes.CDLL(str(W0 / "play_core.so"))
core.play.restype = ctypes.c_double
A_ = np.ctypeslib.ndpointer(dtype=np.float64)
I_ = np.ctypeslib.ndpointer(dtype=np.int32)
c_d = ctypes.c_double
core.play.argtypes = [ctypes.c_int, I_] + [A_] * 7 + [c_d, ctypes.c_int, c_d, c_d, ctypes.c_int] + [c_d] * 6 + [A_]
H = dict(own=8, slices=8, tiles=32, x=64, eff=.95, hbm=.97, lanes=384, lat=.8, link=236e3, mib=0, waves=4, lists=2, parts=16, div=8, ram_part=4, down="buffer", grain="pair", copies=1, feed=11.2e6, keys="fp8", over=False, shares=(0.0, .5, 1.0), rings=(.1, .2, .3, .4, .5), rows8=16, state=.8, wport=64.0, row6=4, free=())                             # wport: GB/s of writes of the network into a port, the near link sets it; row6: words per cycle and die into the vector tiles, the middle of row 6 sets it (8 = no limit but their own ports)
RD, WR, L = 12.8e6, 16.384e6, 192e3 * 64                                # B/us: 64 ports of 200 and 256 GB/s, 64 channels of 192 GB/s
SIZES = sorted({a * b for a in (1, 2, 4, 8) for b in (1, 2, 3, 6)})
@lru_cache(None)
def sizes(tiles):                                                       # rectangles of a half: 8 columns x 6 rows (48) or x 4 rows (32)
    return SIZES if tiles == 48 else sorted({a * b for a in (1, 2, 4, 8) for b in (1, 2, 4, 8) if tiles % (a * b) == 0 and a * b <= tiles and b <= tiles // 8})
S1 = ("q", "q_a", "k", "v", "kv", "gate", "g_a", "beta", "alpha", "f", "f_a", "compress", "index_w", "in")
MIX = mf.STEPS["mix"]
up = lambda x, k: -(-x // k) * k
def rnd(outs):                                                          # numbers BF16 of a share: 32, 64 or a multiple of 128
    return 32 if outs <= 32 else 64 if outs <= 64 else up(outs, 128)
@lru_cache(None)
def group(inp, outs, g, a, tiles, x, own, slices=8):
    """Matrices with the same operands, one wave of `a` sets of 128 tokens: list of (cycles, cycles of the first load, cycles of the last record, how often the weights are read, records, tiles of a rectangle, slices).
    A share makes some outputs from all inputs of its slice (at most 8,192); a slice is a record of its own with rectangles of its own, the vector tile adds the results of the slices."""
    out, sets, s0 = [], math.ceil(a / 2) if own else a, math.ceil(inp / g / 8192)
    for s in [s0 * k for k in (1, 2, 4, 8) if k <= slices]:
        ig = inp // g // s if g > 1 else up(math.ceil(inp / s), 64)
        if s > s0 and (g > 1 or ig < 256): break
        best = None
        for N in sizes(tiles):
            F, rects = (2 if own else 4) * N, tiles // N
            hs, o1 = (math.ceil(g / F), sum(rnd(math.ceil(o / g)) for o in outs)) if g >= F else (1, sum(rnd(math.ceil(o / F)) for o in outs))
            comp, load = o1 * math.ceil(ig / 64), 128 * ig / x
            r = math.ceil(sets * s / rects)
            cyc = r * hs * max(comp, load)
            key = cyc + load + 1e-3 * r
            if best is None or key < best[0]: best = key, cyc, load, comp, max(1, r / s), r * hs, N, s
        out.append(best[1:])
    return out
@lru_cache(None)
def slots(heads, kv, q, Rw, chosen, tiles, lists, parts, outs):
    """Attention of Rw requests in a half: list of (rounds, parts) that are worth a look; a round takes 1 / parts of a list"""
    G, Hg, out = kv, math.ceil(heads / kv), []
    for C in (1, 2, 4):
        if C > lists: break
        Tc = 1 if chosen else 128 // C // Hg
        if not Tc or Hg > 128 // C: continue
        Tg = math.ceil(q / Tc)
        N = tiles * (C // Tg) if Tg <= C else tiles // next((s for s in sizes(tiles) if s * C >= Tg), 10**9)
        if not N: continue
        for P in range(1, parts + 1):
            out.append((math.ceil(Rw * G * P / N), P))
    best = {}
    for r, P in out:
        if P not in best or r < best[P]: best[P] = r
    return tuple((r, P) for P, r in best.items())
class Play:
    def __init__(s, m, ctx, n, h=H):
        s.m, s.ctx, s.n, s.h = m, ctx, n, h
        s.q = 1 + m["draft"]["tokens"]
        mf.STEPS["mix"] = MIX * .5
        s.ops, s.sch, s.e = mf.expand(m), mf.runs(m), m.get("moe")
        mf.STEPS["mix"] = MIX
        s.D, s.res = m["model"]["hidden"], m.get("residual", {})
        s.memo = {}
        s.count = [0, 0, 0]                                             # records on tiles, on vector tiles, steps of the chain
    def wave(s, W, q):
        """requests per half and wave, sets of 128 tokens per wave, waves, tokens of the package per wave"""
        Rh = math.ceil(s.n / 4)
        Rw = math.ceil(Rh / W)
        return Rw, math.ceil(Rw * q / 32), math.ceil(Rh / Rw), s.n * q / math.ceil(Rh / Rw)
    def chain(s, k, W, q, first):
        """[(resource, load us, compute us, us of the last record, operand bytes, stream bytes, link bytes, bytes written into the ports)] of one wave of layer type k, place where the activations leave, their us, records, HBM bytes of the fixed weights"""
        key = k, W, q, first
        if key in s.memo: return s.memo[key]
        h, m, op, e, D = s.h, s.m, s.ops[k], s.e, s.D
        Rw, a, _, tok = s.wave(W, q)
        cy = 1e-3 / h["eff"]
        lim = h["mib"] * 2**20 / h["ram_part"]
        hb = lambda b, both=False: 0.0 if tok * b * (1 if both else .5) <= lim else tok * b * (2 if both else 1)     # HBM bytes of one pass over a region with b bytes per token
        wr = RD / WR
        out, nrec, wread, addst, addin = [], [0, 0], 0.0, 0.0, 0.0
        fl = dict(vin=0.0, vout=0.0, vfar=0.0, res=0.0, rfar=0.0, blk=0.0, opr=0.0, pieces=0.0, sums=0.0)      # bytes of the package on the memory plane by kind; pieces: requests; sums: bytes from the engines
        ownd = lambda *ns: all((t[x]["i"] / t[x]["g"] / 64 <= h["own"] or sum(mf.macs(t[x]) for x in ns if x in t) < 12e6) for x in ns if x in t)      # weights once per die, every die works on its own tokens
        t = {}
        for x in op["matrix"]:
            if not x["beside"]: t[x["n"]] = x
        ex = bool(op["experts"] and e)
        c3 = math.ceil(8 * a / 3) / (8 * a / 3)                         # three clusters share 8 tokens of every set
        def V(steps, rd=0.0, wrt=0.0, inp=0.0, outp=0.0, link=0.0, nums=0.0):      # steps of the FPUs per token; HBM bytes read and written; bytes per token into and out of the vector tiles; bytes per token to the other die; numbers through norm_rope_q8
            nonlocal addst, addin
            steps, inp, addst, addin = steps + addst, inp + addin, 0.0, 0.0
            if steps + inp + outp <= 0: return
            c = max(tok / 2 * steps / (h["lanes"] * 1e3) * c3, tok / 2 * nums / (h["lanes"] * 4e3) * c3, tok / 2 * inp / (8 * 256e3), tok / 2 * outp / (8 * 256e3), *(tok / 2 * (inp * i * (8 - i) / 16 / h["row6"] + link * i / 8) / 256e3 for i in range(1, 9)))
            fl["vin"] += tok * inp; fl["vout"] += tok * (outp - link); fl["vfar"] += tok * link
            out.append([1, 0.0, c, c, 0.0, rd + wrt * wr, link * tok / 2, tok * outp])
            nrec[1] += 3
        def beside(names):
            c = b = 0.0
            for n in names:
                x = t2[n]
                g = group(x["i"], (x["o"],), x["g"], a, h["tiles"], h["x"], 0, 1)[0]
                c += (g[0] * cy + g[1] * 1e-3) * x["x"]; b += mf.macs(x) * mf.BYTES[x["w"]] * g[3]
            return c, b
        def T(names):                                                   # matrices that wait for the same counter; the ones with the same inputs share a load
            nonlocal wread, addst, addin
            names = [n for n in names if n in t]
            if not names: return
            by = {}
            for n in names: by.setdefault((t[n]["i"], t[n]["g"], t[n]["x"] if n not in ("mix_fn", "mix_a", "mix_b") else 1), []).append(t[n])
            load = comp = opb = stb = lk = wrb = 0.0
            lastc = 0.0
            for (i, g, rep), xs in by.items():
                own = ownd(*[x["n"] for x in xs])
                w1 = sum(mf.macs(x) // x["x"] * mf.BYTES["fp8" if x["w"] == "fp32" else x["w"]] for x in xs)
                O, best = sum(x["o"] for x in xs), None
                for cyc, ld, la, reads, recs, N, parts in group(i, tuple(x["o"] for x in xs), g, a, h["tiles"], h["x"], own, h["slices"]):
                    cross = 0 if own else O * parts * tok / 2
                    ad = max((parts - 1) * O / (h["lanes"] * 1e3), 2 * parts * O / (h["row6"] * 256e3)) * tok / 2
                    c = max(cyc * cy, w1 * (2 if own else 1) * reads / (RD * h["hbm"]), cross / h["link"]) + ld * 1e-3 + ad
                    if best is None or c < best[0]: best = c, cyc * cy, ld * 1e-3, la * cy, w1 * (2 if own else 1) * reads, recs, cross, parts
                _, cyc, ld, la, w, recs, cross, parts = best
                addst += (parts - 1) * O; addin += 2 * (parts - 1) * O
                for _ in range(rep):
                    if not comp: load = ld
                    comp += cyc; lastc = la
                    opb += hb(i, not own)
                    fl["opr"] += tok * i * (1 if own else 2); fl["blk"] += w; fl["res"] += 2 * O * parts * tok - 2 * cross; fl["rfar"] += 2 * cross
                    stb += w + hb(2 * O * parts) * wr
                    wread += w
                    lk += cross; wrb += 2 * O * parts * tok
                    nrec[0] += recs
            out.append([0, load, comp, lastc, opb, stb, lk, wrb])
        v = op["vec"]
        subs = bool(op["attend"] or op["state"]) + bool(ex or "ffn" in t) or 1
        ranks = sum(t[n]["o"] for n in ("q_a", "kv", "second_q_a", "second_kv") if n in t and "q_b" in t)
        att = op["attend"]
        ffn = t["ffn"]["o"] if "ffn" in t else 0
        actf = t["ffn_d"]["i"] if "ffn_d" in t else 0
        lat_n = e["input"] if ex and "latent_down" in t else 0
        side = (MIX * .5 * v["mix"] + v["add"]) / subs                  # FP32 steps of the residual scheme per sublayer
        w_rope, w_gate, w_ffn = 4 * (v["act"] - actf), 3 * v["gate"], 4 * actf
        two = 2 if any(n.startswith("second_") for n in t) else 1
        streams = s.res.get("streams", 1)
        rs, ws = (2 * D * s.res["blocks"], 2 * D) if s.res.get("kind") == "blocks" else (2 * D * streams, 2 * D * streams)
        def start(res_in, sums, *nxt):                                  # results or sums into the residual streams, norm, operands of the products `nxt`
            r, i = hb(res_in) + tok * (sums + rs), res_in + sums + rs
            m1 = "mix_fn" if "mix_fn" in t else "mix_a" if "mix_a" in t else None
            far = 0 if ownd(*nxt) else 1
            if m1:
                fm = 0 if ownd(m1) else 1
                V(side * .5, r, tok * ws + hb(2 * streams * D if fm else streams * D, fm), i, ws + (1 + fm) * streams * D, fm * streams * D, streams * D)
                T([m1])
                if m1 == "mix_a": T(["mix_b"])
                o1 = 2 * t["mix_fn" if m1 == "mix_fn" else "mix_b"]["o"]
                V(side * .5, tok * rs + hb(o1), hb(D, far), rs + o1, (1 + far) * D, far * D, D)
            else:
                V(side, r, tok * ws + hb(D, far), i, ws + (1 + far) * D, far * D, D)
        def through(names, lanes, inp, nums, extra_out=0.0, kv=0.0):    # results of the products before become operands of `names`
            names = [n for n in names if n in t]
            if not names: return
            ri = sum({t[n]["i"]: t[n]["i"] for n in names}.values())
            far = 0 if ownd(*names) else 1
            V(lanes, hb(inp) + tok * kv / 2, hb(ri, far) + tok * kv / 2, inp + kv / 2, (1 + far) * ri + kv / 2, far * ri, nums)
        sums = (2 * e["input"] * (e["choices"] if e.get("expert_norm") else 4 * (1 - .75 ** e["choices"]))) if e and first else 0
        if e and first and e.get("expert_norm"): addst += 3 * e["choices"] * e["input"]      # square, gain, sum of every result
        o_out = 0
        if first and "latent_up" in t:
            far = 0 if ownd("latent_up") else 1
            V(3 * lat_n, tok * sums, hb(lat_n, far), sums, (1 + far) * lat_n, far * lat_n, lat_n)
            T(["latent_up"])
            sums, o_out = 0, 2 * D
        if op["attend"] or op["state"]:
            for pr in (["second_"] if two == 2 else []) + [""]:
                low = [pr + n for n in S1]
                if pr + "q_a" not in t: low.append(pr + "index_q")
                if pr + "index_k" in t and t[pr + "index_k"]["i"] == D: low.append(pr + "index_k")
                if "message_down" in t and not pr:
                    start(o_out, sums, "message_down"); T(["message_down"]); T(["message_up"]); through(low, 0, 2 * D, D)
                else: start(o_out, sums, *low)
                sums = 0
                T(low)
                late = [n for n in (pr + "q_b", pr + "f_b", pr + "g_b") if n in t] + ([pr + "index_q"] if pr + "q_a" in t and pr + "index_q" in t else []) + ([pr + "index_k"] if pr + "index_k" in t and t[pr + "index_k"]["i"] != D else [])
                nums = sum(t[n]["o"] for n in low if n in t)
                if late:
                    through(late, 0, 2 * nums, ranks / two)
                    T(late)
                    nums = sum(t[n]["o"] for n in late)
                nq = sum(x["heads"] * x["key"] for x in att[:1]) + sum(3 * x["heads"] * x["key"] for x in op["state"]) + sum(x["heads"] * x["dim"] for x in op["scan"])
                kvb = 2 * op["grow"]
                lat2 = pr + "to_latent" in t
                far = 0 if not lat2 or ownd(pr + "to_latent") else 1
                V(w_rope / two, hb(2 * nums) + tok * kvb / 2, hb(nq, far) + tok * kvb / 2, 2 * nums + kvb / 2, (1 + far) * nq + kvb / 2, far * nq, nums)
                T([pr + "to_latent"])
                rq = s.n / math.ceil(math.ceil(s.n / 4) / Rw)
                if not pr:
                    for x in op["scan"]:
                        keys = min(s.ctx / x["every"], x["limit"] * q if x["limit"] else 1e18)
                        kb = {"fp4_16": 112, "fp4_32": 120}.get(x["fmt"], 128)
                        beats = math.ceil(x["dim"] / 64)
                        Tm = max(1, min(q, 512 // (x["heads"] * beats)))
                        best = None
                        for Tg in range(math.ceil(q / Tm), q + 1):
                            Tq = math.ceil(q / Tg)
                            per = max(Tq * x["heads"] * beats, 128 * x["dim"] / h["x"], Tq * kb / 2 / max(1, x["unit"] // x["every"]))
                            for P in range(1, h["parts"] + 1):
                                r = math.ceil(Rw * Tg * P / h["tiles"])
                                cyc = r * max(1, math.ceil(keys / P / kb)) * per
                                if best is None or cyc < best[0] * .999: best = cyc, r, P
                        fl["blk"] += rq * keys * x["bytes"] + tok * x["heads"] * x["dim"]
                        out.append([0, 128 * x["dim"] / h["x"] * 1e-3, best[0] * cy, best[0] / best[1] * cy, 0.0, rq * keys * x["bytes"] + hb(x["heads"] * x["dim"]), 0.0, 0.0])
                        nrec[0] += best[1] + (best[2] > 1)
                nxt = [n for n in (pr + "from_latent", pr + "o_a", pr + "o") if n in t][:1]
                far = 0 if ownd(*nxt) else 1
                if att:                                                 # reads of a layer that share one softmax are one job; a second attention is a job of its own
                    main = att[:1] if pr else (att[1:] if two == 2 and len(att) > 1 else att)
                    x = main[0]
                    ent = sum(mf.entries(y["cand"], s.ctx) for y in main)
                    chosen = any(not y["shared"] for y in main)
                    kvr = sum((mf.fetched(mf.entries(y["cand"], s.ctx), y["cand"].get("unit", 1), y["bytes"], s.ctx, h["grain"]) if y["cand"]["from"] == "select" else mf.entries(y["cand"], s.ctx) * y["bytes"]) * (1 if y["shared"] else q) for y in main) * rq
                    beats, res = (x["key"] + x["value"]) / 64, x["heads"] * x["value"]
                    gated = bool(v["gate"]) and pr + "from_latent" not in t
                    best = None
                    for r, P in slots(x["heads"], x["kv"], q, Rw, chosen and h["keys"] != "union", h["tiles"], h["lists"], h["parts"], x["value"]):
                        one = max(math.ceil(ent / P) * beats, 128 * x["value"] / h["div"]) + 200
                        ct = r * one * cy
                        join = 0 if P == 1 else max(P * res / (h["lanes"] * 1e3), 2 * P * res / (h["row6"] * 256e3)) * tok / 2 + h["lat"]
                        c = max(ct, kvr / (RD * h["hbm"])) + join
                        if best is None or c < best[0] * .999: best = c, ct, one * cy, P, r
                    _, ct, one, P, r = best
                    joins = P > 1 or gated
                    b1 = res * (2 * P if joins else 1)
                    out.append([0, 2 * x["key"] * 64 / h["x"] * 1e-3, ct, one, hb(x["heads"] * x["key"]), kvr + hb(b1, 0 if joins else far) * wr, 0.0 if joins else far * res * tok / 2, tok * b1 * (1 if joins else 1 + far)])
                    nrec[0] += r
                    fl["blk"] += kvr; fl["opr"] += tok * x["heads"] * x["key"]; fl["res"] += tok * b1 - (0 if joins else far * res * tok); fl["rfar"] += 0 if joins else far * res * tok
                    fl["pieces"] += sum(mf.entries(y["cand"], s.ctx) / y["cand"].get("unit", 1) * q for y in main if y["cand"]["from"] == "select") * rq
                    if joins: V((P * res if P > 1 else 0) + w_gate * gated, hb(b1) + hb(2 * res) * gated, hb(res, far), b1 + 2 * res * gated, (1 + far) * res, far * res, res)
                for x in op["state"]:
                    mac = s.n * (4 * q + 3 * perf.accepted(m, q)[0]) * x["heads"] * x["key"] * x["value"] / math.ceil(math.ceil(s.n / 4) / Rw)
                    c = mac / (4 * h["tiles"] * 8192e3 * h["state"]) if not h.get("state_vec") else mac / (2 * h["lanes"] * 1e3 * h["state_vec"])      # on the attention tiles, or on the FPUs: 1 product per cycle and lane in FP32, 2 in BF16
                    res = x["heads"] * x["value"]
                    out.append([1 if h.get("state_vec") else 0, 0.0 if h.get("state_vec") else .3, c, c / 4, hb(3 * x["heads"] * x["key"]), rq * x["heads"] * x["key"] * x["value"] * x["bytes"] * (1 + wr) + hb(2 * res) * wr, 0.0, rq * x["heads"] * x["key"] * x["value"] * x["bytes"] + 2 * res * tok])
                    nrec[0] += 4
                    V(w_gate, hb(4 * res), hb(res, far), 4 * res, (1 + far) * res, far * res, res)
                if pr + "from_latent" in t:
                    T([pr + "from_latent"])
                    if v["gate"]:
                        res = t[pr + "from_latent"]["o"]
                        far = 0 if ownd(pr + "o") else 1
                        V(w_gate, hb(4 * res), hb(res, far), 4 * res, (1 + far) * res, far * res, res)
                T([pr + "o_a"] if pr + "o_a" in t else [pr + "o"]); T([pr + "o_b"])
                o_out = 2 * D
                if pr and pr + "ffn" in t:
                    f = t[pr + "ffn"]["o"]
                    start(o_out, 0, pr + "ffn"); T([pr + "ffn"]); through([pr + "ffn_d"], 4 * f / 2, 2 * f, f / 2); T([pr + "ffn_d"])
        if "ffn" in t:
            start(o_out, sums, "ffn"); sums = 0
            T(["ffn"]); through(["ffn_d"], w_ffn, 2 * ffn, actf); T(["ffn_d"])
            o_out = 2 * D
        leave = act = 0
        if ex:
            start(o_out, sums, "router", "latent_down")
            leave = len(out)
            if "latent_down" in t:
                T(["latent_down", "router"]); V(0, hb(2 * lat_n), 0, 2 * lat_n, 0, 0, lat_n)
            else: T(["router"])
            n = e["experts"] + e.get("zero", 0)
            V(4 * n, hb(2 * n), 0, 2 * n)
            o = {**e, **m["layer"][k].get("moe", {})}
            act = tok * math.ceil(up(e["input"], 128) / 128) * (1 if o["act"] == "fp4" else 2) / 1e3
        t2 = {x["n"]: x for x in op["matrix"] if x["beside"]}
        bs = beside(list(t2)) if t2 else (0.0, 0.0)
        fl["sums"] = tok * (2 * e["input"] * (e["choices"] if e.get("expert_norm") else 4 * (1 - .75 ** e["choices"]))) if ex else 0.0
        s.memo[key] = out, leave, act, nrec, wread, bs, fl
        return s.memo[key]
    def gap(s, keys, W, q, f, k, WB, first=True, more=0.0):
        """us, bytes in the ring; keys: layer types that follow each other up to the next experts"""
        st, leave, act = [], 0, 0.0
        for i, key in enumerate(keys):
            c = s.chain(key, W, q, first and i == 0)
            leave, act = (len(st) + c[1], c[2]) if s.ops[key]["experts"] else (leave, act)
            st = st + c[0]
        if not st: return 0.0, 0.0
        h = s.h
        nw = s.wave(W, q)[2]
        a = np.array(st, dtype=np.float64)
        fr = h["free"]
        if "tiles" in fr: a[a[:, 0] == 0, 1:4] = 0
        if "vector" in fr: a[a[:, 0] == 1, 2:4] = 0
        if "hbm" in fr: a[:, 4:6] = 0
        if "link" in fr: a[:, 6] = 0
        if "act" in fr: act = 0.0
        lat = 0.0 if "latency" in fr else h["lat"]
        if h["over"]:                                                   # the rule of design.py: everything overlaps, 10 us per layer
            x = f * WB
            g = max(a[a[:, 0] == 0, 2].sum() * nw, a[a[:, 0] == 1, 2].sum() * nw, a[:, 6].sum() * nw / h["link"], a[:, 4:6].sum() * nw / (RD * h["hbm"]) + x / (WR * h["hbm"]), x / L, act * nw) + 10 * len(keys)
            return g, x
        r = np.zeros(3)
        a = np.ascontiguousarray(a.T)
        g = core.play(len(st), a[0].astype(np.int32).copy(), a[1].copy(), a[2].copy(), a[3].copy(), a[4].copy(), a[5].copy(), a[6].copy(), a[7].copy(), h["wport"] * 64e3, nw, lat, act, leave, f * WB if WB else 0.0, k, RD * h["hbm"], WR * h["hbm"], L, h["link"], r)
        assert g >= 0, (s.m["file"], keys, W)
        return g, r[0]
    def experts(s, key, q, share_tok):
        """what the time of the experts needs: (bytes of the layer, function (gap, bytes in the ring) -> us of the layer)"""
        h, e, m = s.h, s.e, s.m
        o = {**e, **m["layer"][key].get("moe", {})}
        WB = e["experts"] * perf.pages(m, o.get("weight_run", o["weight"]))[2]
        rows = 32 if o["act"] == "fp4" else h["rows8"]
        tok = s.n * q
        gr = math.ceil(up(e["input"], 128) / 512)
        n9 = {"none": 0.0, "words": 9 + 9 * gr, "buffer": 9 + 9 * math.ceil(gr / 4)}[h["down"]] if gr >= 4 or h["down"] == "none" else 9 * (1 + (gr if h["down"] == "words" else 1))
        down = tok * e["choices"] / 4 * n9 / 1e3 if h["down"] != "none" else tok * 4 * e["choices"] * e["input"] / RD
        chain = tok * e["choices"] / 4 * (1 if o["act"] == "fp4" else 2) * (e["input"] + e["width"]) / 16 / 8 / 1e3
        c = s.chain(key, 1, q, False)
        bes, bw = c[5]
        out = s.n * q * 2 * e["input"] * (e["choices"] if e.get("expert_norm") else 4 * (1 - .75 ** e["choices"])) / 4 / 32e3      # results leave a stack at 32 GB/s
        opts = []
        for j in (1, 2):
            more, extra = perf.lots(round(tok * share_tok, 3), rows * j)
            opts.append((more, extra, 512e3 * 64 / j))
        back = sum(s.n * x["heads"] * x["key"] * x["value"] * x["bytes"] for x in s.ops[key]["state"]) * 0
        def us(g, x):
            P = min(g + max((WB - x) / L, (1 + ex) * WB / both, (x + ex * WB) / (224e3 * 64), ((x + ex * WB + bw) / RD + (mo * WB + back) / WR) / h["hbm"] + down, chain) for mo, ex, both in opts)
            return max(WB / L, P, g + bes + 2.0, out)
        return WB, us
    def layer(s, keys, q, first=True, tok1=False, more=0.0):
        """shortest time of a layer with experts and of what comes before them: (us, gap, waves, share k, ring)"""
        key = keys, q, first, more
        if key in s.memo: return s.memo[key]
        e, h, best = s.e, s.h, None
        WB, us = s.experts(keys[-1], q, e["choices"] / (e["experts"] + e.get("zero", 0)))
        seen = set()
        for W in (1, 2, 3, 4, 6, 8):
            if W > h["waves"]: break
            nw = s.wave(W, q)[2]
            if nw in seen: continue
            seen.add(nw)
            for k in h["shares"]:
                for f in h["rings"]:
                    g, x = s.gap(keys, W, q, f, k, WB, first)
                    P = us(g + more, x) if x >= f * WB - 1 else us(g + more, min(f * WB, x + more * L))
                    if best is None or P < best[0]: best = P, g + more, W, k, f, WB / L
        s.memo[key] = best
        return best
    def step(s):
        m, e, h, n, q, D, V = s.m, s.e, s.h, s.n, s.q, s.D, s.m["model"]["vocab"]
        dr = m["draft"]
        rate = 4 * h["tiles"] * 8192e3 * h["eff"] * .85                 # head and drafts: products per us, 85 % of the shapes filled
        head, head_b = D * V, D * V * mf.BYTES[m["formats"].get("head", "bf16")]
        fp8 = lambda k, qq: sum(mf.macs(t) for t in s.ops[k]["matrix"]) + sum(t["heads"] * (t["key"] + t["value"]) * mf.entries(t["cand"], s.ctx) for t in s.ops[k]["attend"]) + sum(4 * t["heads"] * t["key"] * t["value"] for t in s.ops[k]["state"])
        mtp = dr["kind"] == "mtp" and e and q > 1
        if q == 1 or mtp:
            end = max(n * q * head / rate, head_b / (RD * h["hbm"])) + 3
        else:
            per = dr.get("macs", dr.get("layers", 5) * sum(fp8(k, 1) for k in s.sch) / len(s.sch) + head)
            w = dr.get("weights", dr.get("layers", 5) * sum(sum(mf.macs(t) * mf.BYTES[t["w"]] for t in s.ops[k]["matrix"]) for k in s.sch) / len(s.sch))
            end = max(n * (q * head + dr.get("runs", q - 1) * per) / rate, (head_b + w) / (RD * h["hbm"])) + 8 * h["lat"] * dr.get("layers", 5) + 3
        tot = ideal = gaps = 0.0
        pend, cnt, det = (), {}, {}
        firstlayer = True
        for k in s.sch:
            pend += (k,)
            if not s.ops[k]["experts"]: continue
            r = s.layer(pend, q, True, more=end if firstlayer else 0.0)
            firstlayer = False
            tot += r[0]; gaps += r[1]; ideal += r[5]
            cnt[pend] = cnt.get(pend, 0) + 1; det[pend] = r
            pend = ()
        if pend:
            g, _ = s.gap(pend, 1, q, 0.0, 1.0, 0.0)
            tot += g; gaps += g
        if not cnt: tot += end; gaps += end
        if mtp:                                                         # every drafted token streams one more layer of experts
            k = [k for k in s.sch if s.ops[k]["experts"]][-1]
            r = s.layer((k,), 1, True, more=max(n * head / rate, head_b / (RD * h["hbm"])) + 2)
            tot += r[0] * (q - 1); gaps += r[1] * (q - 1); ideal += r[5] * (q - 1)
        acc, _ = perf.accepted(m, q)
        out = dict(file=m["file"], requests=n, tok_s=round(n * acc / tot * 1e6), step_ms=round(tot / 1e3, 3), use=round(ideal / tot, 4), gap=round(gaps / tot, 3))
        if cnt:
            k = max(cnt, key=cnt.get); r = det[k]
            c = [s.chain(x, r[2], q, i == 0) for i, x in enumerate(k)]
            nw = s.wave(r[2], q)[2]
            rec = sum(x[3][0] + x[3][1] for x in c) * nw
            out.update(layer=k[-1], us=round(r[0], 1), gap_us=round(r[1], 1), waves=nw, k=r[3], ring=r[4], records=rec, steps=sum(len(x[0]) for x in c), all_records=round(sum(cnt[x] * s.wave(det[x][2], q)[2] * sum(sum(s.chain(y, det[x][2], q, i == 0)[3]) for i, y in enumerate(x)) for x in cnt)),
                       tiles=round(sum(y[2] for x in c for y in x[0] if not y[0]) * nw, 1), vector=round(sum(y[2] for x in c for y in x[0] if y[0]) * nw, 1), link=round(sum(y[6] for x in c for y in x[0]) * nw / h["link"], 1),
                       hbm=round(sum(y[4] + y[5] for x in c for y in x[0]) * nw / RD, 1), act=round(sum(x[2] for x in c) * nw, 1))
        return out
def memory(m, ctx, h=H):                                                # requests that fit into the HBM: as in perf3.plan, matrices that both dies keep count twice
    mf.cost = COST
    ops = mf.expand(m)
    r = perf.plan(m, 1, ctx)
    more = 0.0
    for k in mf.schedule(m["model"]["layers"]):
        for t in ops[k]["matrix"]:
            if not t["beside"] and (t["i"] / t["g"] / 64 <= h["own"] or mf.macs(t) < 12e6): more += mf.macs(t) * mf.BYTES["fp8" if t["w"] == "fp32" else t["w"]]
    return int((288e9 - (r["hbm_gb"] - r["kv_gb"]) * 1e9 - more) // (r["kv_gb"] * 1e9 + mf.totals(m)["state"])) if r["kv_gb"] else 4096      # a state has two places, so that a step can be repeated
COST = mf.cost
def best_run(m, ctx, h=H, only=None):
    top = max(1, min(128, memory(m, ctx, h)))
    ns = only or sorted({top} | {n for n in range(max(1, int(top * .8)), top + 1) if n % (16 if top > 64 else 8 if top > 24 else 4) == 0})
    best = None
    for n in ns:
        r = Play(m, ctx, n, h).step()
        if best is None or r["tok_s"] > best["tok_s"]: best = r
    return best
def load_models(folder=W0 / "models", future=True):
    return [mf.load(f) for f in sorted(folder.glob("*.toml"))] + ([mf.load(f) for f in sorted((folder / "future").glob("*.toml"))] if future else [])
if __name__ == "__main__":
    import time
    t0 = time.process_time()
    ms = load_models()
    if len(sys.argv) > 1: ms = [m for m in ms if m["file"] in sys.argv[1].split(",")]
    res = {}
    for m in ms:
        res[m["file"]] = {}
        for ctx in (8000, 114400, 294000):
            if ctx > m["model"]["context"]: continue
            r = best_run(m, ctx)
            res[m["file"]][ctx] = r
            print(f"{m['file']:20s} {ctx:6d}", {k: v for k, v in r.items() if k not in ("file",)}, flush=True)
    print("seconds of CPU", round(time.process_time() - t0, 1))
    if len(sys.argv) == 1: (W0 / "play.json").write_text(json.dumps(res, indent=0))
