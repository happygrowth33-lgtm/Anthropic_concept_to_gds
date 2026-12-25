"""Model description files (models/*.toml): load, expand to primitive operations, count.

A file says how a model is built; expand() turns every layer type into a list of primitive operations. The names of
the attention kinds below are only shorthands: a layer may also list primitives directly (matrix, attend, scan, state,
vec), so that a new kind of layer needs no change here.

Primitives (all counts are per token and layer):
  matrix   weights x activations            in, out, groups, w: format of the weights, a: arithmetic, beside: may run beside the experts
  attend   softmax attention, data x data   heads, kv (vectors per token), key, value (numbers), cand (entries), bytes (of an entry), shared (one read per request)
  scan     index: queries x all index keys  heads, dim, keys (entries), bytes (of a key), top, unit
  state    linear attention                 heads, key, value: a matrix per head and request, read and written in every step
  vec      element-wise work                numbers that pass a norm, a rotation, a gate, an activation function, a rounding, an addition; FP32 products of residual mixing
"""
import math
import tomllib
from pathlib import Path

BYTES = {"fp4_16": 0.5625, "fp4_32": 0.53125, "int4_32": 0.5625, "fp2_32": 0.28125, "fp8": 1.0, "mxfp8": 1.03125, "bf16": 2.0, "fp32": 4.0}
PER = {"fp4_16": 16, "fp4_32": 32, "int4_32": 32, "fp2_32": 32}        # numbers per scale of the packed formats
# steps of one FP32 lane per number (assumed): a multiply-add, a table step or a conversion is one step
STEPS = dict(norm=2, rope=2, gate=3, act=4, add=1, mix=1, round=1)
FIXED = ("norm", "rope", "round")                                      # what norm_rope_q8 does today


def load(path):
    m = tomllib.loads(Path(path).read_text())
    assert m["format"] == 1
    m["file"] = Path(path).stem
    return m


def schedule(text):
    """'dense*3 (own reuse*3)*2' -> list of layer types in the order of execution."""
    tok = text.replace("(", " ( ").replace(")", " ) ").split()
    def seq(i):
        out = []
        while i < len(tok) and tok[i] != ")":
            if tok[i] == "(":
                part, i = seq(i + 1)
                i += 1                                                 # the closing bracket
                n = 1
                if i < len(tok) and tok[i].startswith("*"):
                    n, i = int(tok[i][1:]), i + 1
                out += part * n
            else:
                name, _, n = tok[i].partition("*")
                out += [name] * int(n or 1)
                i += 1
        return out, i
    return seq(0)[0]


def runs(m):
    """Layer types in the order of execution; a loop runs layers from..to (counted from 0) several times with the same weights.
    `as` names the layer type that stands for a layer in the second and later passes: same matrices, other reads."""
    s, l = schedule(m["model"]["layers"]), m["model"].get("loop")
    if not l:
        return s
    body, later = s[l["from"]:l["to"] + 1], l.get("as", {})
    return s[:l["from"]] + body + [later.get(k, k) for k in body] * (l["times"] - 1) + s[l["to"] + 1:]


def expert_traffic(m):
    """Bytes of HBM per token and layer for the experts: activations written and read in FP8, the down results of every choice written and read in BF16
    (eng_out, eng_reduce). 129 KB for M4 and 133 KB for V4.1-Flash; package_model.py has 169 KB and 122 KB."""
    e = m["moe"]
    return e["input"] * (2 + 4 * e["choices"])


def entries(r, ctx):
    """How many stored entries a query looks at."""
    f, c = r["from"], r.get("count", 0)
    if f == "window":
        return min(c, ctx)
    if f == "all":
        return ctx
    if f == "pooled":
        return ctx / c
    if f == "select":
        return min(c, ctx)
    raise ValueError(f)


def expand(m):
    """layer type -> dict(matrix, attend, scan, state, vec, experts, grow, fixed)."""
    D, fixed = m["model"]["hidden"], m["formats"]["fixed"]
    kvb = BYTES[m["formats"]["kv"]]
    out = {}
    for name, L in m["layer"].items():
        mats = [dict(x) for x in L.get("matrix", [])]
        att, scan, state = [dict(x) for x in L.get("attend", [])], [dict(x) for x in L.get("scan", [])], [dict(x) for x in L.get("state", [])]
        vec = dict(norm=0, rope=0, gate=0, act=0, add=0, mix=0)
        for k, v in L.get("vec", {}).items():
            vec[k] += v
        grow, once = L.get("grow", 0.0), L.get("once", 0.0)            # bytes of HBM per token of context, and per request
        a = L.get("attention")
        own = (a or {}).get("weight", fixed)                           # format of this layer's attention matrices
        def mat(n, i, o, g=1, **kw):
            mats.append({**dict(n=n, i=i, o=o, g=g, w=own), **kw})
        if a:
            k, H = a["kind"], a.get("heads", 0)
            vec["norm"] += D
            stored = 0
            if k == "gqa":
                q, v = a["dim"], a.get("value", a["dim"])
                mat("q", D, H * q), mat("k", D, a["kv"] * q), mat("v", D, a["kv"] * v)
                stored, key, val, kv, o = a["kv"] * (q + v), q, v, a["kv"], H * v
                vec["rope"] += a.get("rope", 0) * (H + a["kv"])
                vec["norm"] += a.get("qk_norm", 0) * (H + a["kv"]) * q
            elif k == "mla":
                r, c, nope, rope, v = a.get("q_rank", 0), a["kv_rank"], a["nope"], a["rope"], a["value"]
                if r:
                    mat("q_a", D, r), mat("q_b", r, H * (nope + rope))
                else:
                    mat("q", D, H * (nope + rope))
                mat("kv", D, c + rope), mat("to_latent", H * nope, H * c, H), mat("from_latent", H * c, H * v, H)
                stored, key, val, kv, o = c + rope, c + rope, c, 1, H * v
                vec["norm"] += r + c
                vec["rope"] += rope * (H + 1)
            elif k == "shared":                                        # all heads look at one vector per token
                r, q, v = a.get("q_rank", 0), a["key"], a["value"]
                if r:
                    mat("q_a", D, r), mat("q_b", r, H * q)
                    vec["norm"] += r
                else:
                    mat("q", D, H * q)
                mat("kv", D, a["stored"])
                stored, key, val, kv, o = a["stored"], q, v, 1, H * v
                vec["rope"] += a.get("rope", 0) * (H + 1)
                vec["norm"] += a.get("qk_norm", 0) * (H * q + a["stored"])
            elif k == "delta":                                         # Gated DeltaNet and Kimi delta attention
                K, V, qh = a["key"], a["value"], a.get("key_heads", H)
                mat("q", D, qh * K), mat("k", D, qh * K), mat("v", D, H * V), mat("beta", D, H)
                if a["forget"] == "channel" and a.get("rank"):
                    mat("f_a", D, a["rank"]), mat("f_b", a["rank"], H * K)
                elif a["forget"] == "channel":
                    mat("f", D, H * K)
                else:
                    mat("alpha", D, H)
                state.append(dict(kind="delta", heads=H, key=K, value=V, bytes=a.get("bytes", 2)))
                conv = (2 * qh * K + H * V)
                vec["mix"] += a.get("conv", 4) * conv                  # depthwise convolution over the last tokens
                vec["act"] += conv + (H * K if a["forget"] == "channel" else H) * 2 + H
                vec["norm"] += 2 * qh * K + H * V                      # l2 norm of q and k, norm of the output
                once += (a.get("conv", 4) - 1) * conv * 2
                o = H * V
            elif k == "mamba2":
                S, V = a["state"], a["value"]
                inner = H * V
                mat("in", D, 2 * inner + 2 * a["groups"] * S + H)
                conv = inner + 2 * a["groups"] * S
                state.append(dict(kind="ssm", heads=H, key=S, value=V, bytes=a.get("bytes", 2)))
                vec["mix"] += a.get("conv", 4) * conv + inner
                vec["act"] += conv + inner + 2 * H
                vec["norm"] += inner
                once += (a.get("conv", 4) - 1) * conv * 2
                o = inner
            else:
                raise ValueError(k)
            if k in ("gqa", "mla", "shared"):
                for r in a["reads"]:
                    b = r.get("bytes", stored * kvb)
                    att.append(dict(heads=H, kv=kv, key=key, value=val, cand=r, bytes=b, shared=r["from"] != "select", a=m["formats"].get("attention", "bf16")))
                    if "grow" not in L:
                        if r["from"] in ("all", "select"):
                            grow = max(grow, b)
                        elif r["from"] == "pooled":
                            grow += b / r["count"]
                        else:
                            once += b * r["count"]
            if a.get("gate") == "full":
                mat("gate", D, o)
                vec["gate"] += o
            elif a.get("gate") == "rank":
                mat("g_a", D, a["rank"]), mat("g_b", a["rank"], o)
                vec["gate"] += o
            elif a.get("gate") == "head":
                mat("gate", D, H)
                vec["gate"] += o
            if a.get("compress"):                                      # pooling of keys and values with a softmax gate
                mat("compress", D, a["compress"] * stored_dim(a))
                vec["act"] += a["compress"] * stored_dim(a)
            g = a.get("out_groups", 0)
            if g:
                mat("o_a", o, g * a["out_rank"], g), mat("o_b", g * a["out_rank"], D)
            else:
                mat("o", o, D)
        x = L.get("index")
        if x:
            q_in = a.get("q_rank", 0) or D
            mat("index_q", q_in, x["heads"] * x["dim"])
            if x.get("weights", True):
                mat("index_w", D, x["heads"])
            if x.get("own", True):
                mat("index_k", x.get("key_in", D), x.get("key_heads", 1) * x["dim"])
            scan.append(dict(heads=x["heads"], dim=x["dim"], every=x.get("every", 1), limit=x.get("limit", 0), bytes=x.get("bytes", x["dim"] * BYTES[x["fmt"]]),
                             top=x["top"], unit=x.get("unit", 1), fmt=x["fmt"], score=x.get("score", "relu_sum")))
            if x.get("own", True) and "grow" not in L:
                grow += scan[-1]["bytes"] / scan[-1]["every"]
        f = L.get("ffn", 0)                                            # a dense network in place of the experts, or beside them
        if f:
            n = 3 if m["formats"].get("ffn_gated", True) else 2
            mat("ffn", D, (n - 1) * f, w=fixed), mat("ffn_d", f, D, w=fixed)
            vec["act"] += f
        if L.get("ffn", 0) or L.get("experts"):
            vec["norm"] += D
        if L.get("experts"):
            e = m["moe"]
            if e.get("router") != "none":
                mat("router", D, e["experts"] + e.get("zero", 0), a="bf16", w=e.get("router_format", "bf16"))
            if e["input"] != D:
                mat("latent_down", D, e["input"], w=fixed), mat("latent_up", e["input"], D, w=fixed)
                vec["norm"] += e["input"]
            if e.get("shared", 0):
                n = 3 if e.get("gated", True) else 2
                w = e.get("shared_weight", fixed)
                mat("shared", D, (n - 1) * e["shared"], beside=True, w=w), mat("shared_d", e["shared"], D, beside=True, w=w)
                vec["act"] += e["shared"]
        r = m.get("residual", {})
        s = r.get("streams", 1)
        sub = bool(a) + bool(L.get("ffn") or L.get("experts"))
        if s > 1 and r.get("kind") == "hyper":                         # hyper-connections: weights from the streams, mixing before and after a sublayer
            mat("mix_fn", s * D, s * (s + 2), w="fp32", a="bf16", x=sub)
            vec["mix"] += sub * (s + s * (s + 1)) * D
        elif r.get("kind") == "gated":
            mat("mix_a", s * D, r["rank"], a="bf16"), mat("mix_b", r["rank"], s * D, a="bf16")
            vec["mix"] += sub * 2 * s * D
        elif r.get("kind") == "blocks":                                # a softmax over the outputs of earlier blocks of layers
            vec["mix"] += sub * 2 * r["blocks"] * D
        vec["add"] += sub * D
        for t in mats:
            t.setdefault("g", 1), t.setdefault("w", fixed), t.setdefault("a", "fp8"), t.setdefault("beside", False), t.setdefault("x", 1)
        vec["round"] = sum(t["o"] * t["x"] for t in mats if not t["beside"])
        out[name] = dict(matrix=mats, attend=att, scan=scan, state=state, vec=vec, experts=bool(L.get("experts")), grow=grow, once=once, beside=bool(L.get("beside")))
    return out


def stored_dim(a):
    return a["stored"] if a["kind"] == "shared" else a.get("kv_rank", 0)


def macs(t):
    return t["i"] * t["o"] // t["g"] * t["x"]


def passes(w, a):
    """Passes of the FP8 array for one product: a BF16 significand is split into two of 4 bits."""
    return (1 + (w in ("bf16", "fp32"))) * (1 + (a in ("bf16", "fp32")))


def fetched(n, unit, size, ctx, grain):
    """Bytes of HBM time (at the rate of long reads) for n chosen entries of `size` bytes that lie in pieces of `unit` entries.
    None: only the bytes, as in package_model.py. "block": rtl/hbm today, whole 4 KiB blocks. "pair": eight pseudo-channels in lockstep, 512 bytes at least and one activation of a
    bank pair every 9 ns = 1,800 bytes. "pc": every pseudo-channel on its own, bursts of 32 bytes, one activation every 4 ns = 100 bytes."""
    piece, k = unit * size, n / unit
    if grain is None or piece % 4096 == 0:
        return n * size
    if grain == "block":
        if piece > 4096:
            return k * 4096 * math.ceil(piece / 4096)
        per, total = 4096 // piece, max(ctx / unit, k)
        return 4096 * total / per * (1 - (1 - k / total) ** per)       # chosen at random: how many different blocks
    if grain == "pair":
        return k * max(1800, 512 * math.ceil(piece / 512))
    return k * max(100, 32 * math.ceil(piece / 32))


def fill(t, q, streams):
    """Share of the 128 rows of an attention tile that work, if it can follow `streams` lists of keys at a time. None: all of them, as in package_model.py."""
    if not streams:
        return 1.0
    rows, part = t["heads"] / t["kv"] * q, 128 // streams               # queries of a request that look at the same keys
    return rows / (math.ceil(rows / part) * part)


def cost(op, m, ctx, q, state_macs=4, grain=None, streams=None):
    """One token of a layer: products by kind (more: further passes of the FP8 array if BF16 is kept), and what a request reads from HBM."""
    c = dict(matrix=0, attend=0, attend_time=0, scan_fp4=0, scan_fp8=0, state=0, beside=0, more=0, exp=0, weights=0, read=0.0, blocks=0.0, state_bytes=0, scores=0)
    for t in op["matrix"]:
        c["weights"] += macs(t) * BYTES[t["w"]]
        c["beside" if t["beside"] else "matrix"] += macs(t)
        c["more"] += 0 if t["beside"] else macs(t) * (passes(t["w"], t["a"]) - 1)
    for t in op["attend"]:
        n = entries(t["cand"], ctx)
        c["attend"] += t["heads"] * (t["key"] + t["value"]) * n
        c["attend_time"] += t["heads"] * (t["key"] + t["value"]) * n / fill(t, q, streams)
        c["more"] += t["heads"] * (t["key"] + t["value"]) * n * (passes(m["formats"]["kv"], t["a"]) - 1) / fill(t, q, streams)
        c["exp"] += t["heads"] * n
        c["blocks"] += (fetched(n, t["cand"].get("unit", 1), t["bytes"], ctx, grain) if t["cand"]["from"] == "select" else n * t["bytes"]) * (1 if t["shared"] else q)
    for t in op["scan"]:
        n = ctx / t["every"]
        n = min(n, t["limit"]) if t["limit"] else n
        c["scan_fp4" if t["fmt"].startswith("fp4") else "scan_fp8"] += t["heads"] * t["dim"] * n
        c["scores"] += n
        c["read"] += (min(ctx / t["every"], t["limit"] * q) if t["limit"] else n) * t["bytes"]
    for t in op["state"]:
        c["state"] += state_macs * t["heads"] * t["key"] * t["value"]     # decay, read, correction, second read
        c["more"] += 3 * state_macs * t["heads"] * t["key"] * t["value"]
        c["state_bytes"] += t["heads"] * t["key"] * t["value"] * t["bytes"]
    c["lanes_fixed"] = sum(STEPS[k] * v for k, v in op["vec"].items() if k in FIXED)
    c["lanes"] = sum(STEPS[k] * v for k, v in op["vec"].items() if k not in FIXED) + (4 * (m["moe"]["experts"] + m["moe"].get("zero", 0)) if op["experts"] else 0)
    c["read"] += expert_traffic(m) * q if op["experts"] else 0
    return c


def totals(m):
    """Parameters and memory from the description, to compare with the published values."""
    ops, sch = expand(m), schedule(m["model"]["layers"])
    e = m.get("moe")
    D, V = m["model"]["hidden"], m["model"]["vocab"]
    fixed = sum(sum(macs(t) for t in ops[n]["matrix"]) for n in sch)
    kv = once = state = 0
    for n in runs(m):                                                  # every pass of a loop keeps its own keys, values and states
        kv += ops[n]["grow"]
        once += ops[n]["once"]
        state += sum(t["heads"] * t["key"] * t["value"] * t["bytes"] for t in ops[n]["state"])
    embed = V * D * (1 if m["model"].get("tied") else 2)
    routed = act = 0
    if e:
        n = sum(ops[x]["experts"] for x in sch)
        routed, act = n * e["experts"] * expert(m), n * e["choices"] * expert(m)
    return dict(fixed=fixed, embed=embed, routed=routed, total_b=(fixed + embed + routed) / 1e9, active_b=(fixed + embed + act) / 1e9, kv=kv, once=once, state=state,
                moe_layers=sum(ops[x]["experts"] for x in sch), layers=len(sch), runs=len(runs(m)))


def expert(m):
    e = m["moe"]
    return (3 if e.get("gated", True) else 2) * e["input"] * e["width"]
