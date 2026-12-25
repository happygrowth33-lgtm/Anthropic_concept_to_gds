"""Model description files (models/*.toml, every field is explained in format.toml): load one and turn its layers into primitive operations.

The names of the attention kinds are shorthands. A layer may also list its primitives directly, so a new kind of layer needs no change here.
Counts are per token and layer:
  matrix   weights x activations     inputs i, outputs o, groups g, x times; w: format of the weights; beside: may run beside the experts
  attend   softmax attention         heads, kv (vectors per token), key, value (numbers), cand (entries), bytes of an entry, shared (one read per request)
  scan     search in an index        heads, dim, a key for every `every` tokens, at most `limit` keys, bytes of a key, unit, fmt
  state    linear attention          heads, key, value: a matrix per head and request, read and written in every step
  vec      numbers through a gate, an activation function, an addition, the mixing of residual streams
"""
import math
import tomllib
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "models"
BYTES = {"fp4_16": 0.5625, "fp4_32": 0.53125, "int4_32": 0.5625, "fp2_32": 0.28125, "fp8": 1.0, "mxfp8": 1.03125, "bf16": 2.0, "fp32": 4.0}     # per number, scales included
UNIT = {"fp4_16": (128, 9), "fp4_32": (256, 17), "int4_32": (256, 17), "fp2_32": (256, 9)}      # inputs of a unit of an expert, its beats of 64 bytes for 32 outputs
# Tokens a step yields by drafted tokens where a model has no published value: median of 15 published curves (InferenceX, golden_al_distribution, thinking on)
TYPICAL = {1: 1.84, 2: 2.50, 3: 2.98, 4: 3.33, 5: 3.60, 6: 3.77, 7: 3.91, 8: 3.98}


def load(name):
    """A model by its file name without .toml, or by a path."""
    path = next((p for p in (FOLDER / f"{name}.toml", FOLDER / f"future/{name}.toml", Path(name)) if p.exists()), None)
    if path is None:
        raise SystemExit(f"no model file {name}; there are: {', '.join(names())}")
    m = tomllib.loads(path.read_text())
    assert m["format"] == 1, f"{path}: unknown format"
    m["file"] = path.stem
    return m


def names():
    return [p.stem for p in sorted(FOLDER.glob("*.toml")) + sorted((FOLDER / "future").glob("*.toml"))]


# ------------------------------------------------------------------- the layers
def schedule(text):
    """'dense*3 (own reuse*3)*2' -> list of layer types in the order of execution."""
    words = text.replace("(", " ( ").replace(")", " ) ").split()

    def seq(i):
        out = []
        while i < len(words) and words[i] != ")":
            if words[i] == "(":
                part, i = seq(i + 1)
                i += 1                                                  # the closing bracket
                times = 1
                if i < len(words) and words[i].startswith("*"):
                    times, i = int(words[i][1:]), i + 1
                out += part * times
            else:
                name, _, times = words[i].partition("*")
                out += [name] * int(times or 1)
                i += 1
        return out, i
    return seq(0)[0]


def runs(m):
    """Layer types as they run. A loop runs the layers from..to several times with the same weights; `as` names what stands for a layer in later passes."""
    s, loop = schedule(m["model"]["layers"]), m["model"].get("loop")
    if not loop:
        return s
    body, later = s[loop["from"]:loop["to"] + 1], loop.get("as", {})
    return s[:loop["from"]] + body + [later.get(k, k) for k in body] * (loop["times"] - 1) + s[loop["to"] + 1:]


def entries(cand, ctx):
    """How many stored entries a query looks at."""
    kind, count = cand["from"], cand.get("count", 0)
    return {"window": min(count, ctx), "select": min(count, ctx), "all": ctx, "pooled": ctx / max(count, 1)}[kind]


def macs(t):
    return t["i"] * t["o"] // t["g"] * t["x"]


class _Layer:
    """Collects the primitives of one layer type."""

    def __init__(s, m, L):
        s.m, s.L, s.D, s.fixed = m, L, m["model"]["hidden"], m["formats"]["fixed"]
        s.matrix, s.attend, s.scan, s.state = ([dict(x) for x in L.get(k, [])] for k in ("matrix", "attend", "scan", "state"))
        s.vec = {k: L.get("vec", {}).get(k, 0) for k in ("gate", "act", "add", "mix")}
        s.grow, s.once = L.get("grow", 0.0), L.get("once", 0.0)         # bytes of HBM per token of context and per request
        a = L.get("attention")
        s.own = (a or {}).get("weight", s.fixed)                        # format of this layer's attention matrices
        if a:
            s.attention(a)
        if "index" in L:
            s.index(a, L["index"])
        if L.get("ffn"):                                                # a dense network in place of the experts, or beside them
            s.mat("ffn", s.D, (2 if m["formats"].get("ffn_gated", True) else 1) * L["ffn"], w=s.fixed)
            s.mat("ffn_d", L["ffn"], s.D, w=s.fixed)
            s.vec["act"] += L["ffn"]
        if L.get("experts"):
            s.experts(m["moe"])
        s.residual(m.get("residual", {}), bool(a) + bool(L.get("ffn") or L.get("experts")))
        for t in s.matrix:
            for k, v in dict(g=1, w=s.fixed, a="fp8", beside=False, x=1).items():
                t.setdefault(k, v)

    def mat(s, n, i, o, g=1, **kw):
        s.matrix.append(dict(n=n, i=i, o=o, g=g, w=s.own) | kw)

    def attention(s, a):
        kind, H, D = a["kind"], a.get("heads", 0), s.D
        if kind in ("gqa", "mla", "shared"):
            stored, key, val, kv, out = getattr(s, kind)(a, H, D)
            for r in a["reads"]:
                b = r.get("bytes", stored * BYTES[s.m["formats"]["kv"]])
                s.attend.append(dict(heads=H, kv=kv, key=key, value=val, cand=r, bytes=b, shared=r["from"] != "select"))
                if "grow" not in s.L:
                    if r["from"] in ("all", "select"):
                        s.grow = max(s.grow, b)
                    elif r["from"] == "pooled":
                        s.grow += b / r["count"]
                    else:
                        s.once += b * r["count"]
        else:
            stored, out = 0, getattr(s, kind)(a, H, D)
        gate = a.get("gate")                                            # a sigmoid on the output: one value per number, through a small rank, or one per head
        if gate == "rank":
            s.mat("g_a", D, a["rank"]), s.mat("g_b", a["rank"], out)
        elif gate:
            s.mat("gate", D, out if gate == "full" else H)
        s.vec["gate"] += out if gate else 0
        if a.get("compress"):                                           # keys and values pooled with a softmax gate
            n = a["compress"] * (a["stored"] if kind == "shared" else a.get("kv_rank", 0))
            s.mat("compress", D, n)
            s.vec["act"] += n
        g = a.get("out_groups", 0)
        if g:
            s.mat("o_a", out, g * a["out_rank"], g), s.mat("o_b", g * a["out_rank"], D)
        else:
            s.mat("o", out, D)

    def gqa(s, a, H, D):                                                # one key and value per group of heads
        q, v, kv = a["dim"], a.get("value", a["dim"]), a["kv"]
        s.mat("q", D, H * q), s.mat("k", D, kv * q), s.mat("v", D, kv * v)
        return kv * (q + v), q, v, kv, H * v

    def mla(s, a, H, D):                                                # latent attention, computed without unpacking the latent vector
        r, c, q, v = a.get("q_rank", 0), a["kv_rank"], a["nope"] + a["rope"], a["value"]
        if r:
            s.mat("q_a", D, r), s.mat("q_b", r, H * q)
        else:
            s.mat("q", D, H * q)
        s.mat("kv", D, c + a["rope"]), s.mat("to_latent", H * a["nope"], H * c, H), s.mat("from_latent", H * c, H * v, H)
        return c + a["rope"], c + a["rope"], c, 1, H * v

    def shared(s, a, H, D):                                             # all heads look at one vector per token
        r, q, v = a.get("q_rank", 0), a["key"], a["value"]
        if r:
            s.mat("q_a", D, r), s.mat("q_b", r, H * q)
        else:
            s.mat("q", D, H * q)
        s.mat("kv", D, a["stored"])
        return a["stored"], q, v, 1, H * v

    def delta(s, a, H, D):                                              # Gated DeltaNet and Kimi delta attention
        K, V, qh = a["key"], a["value"], a.get("key_heads", H)
        s.mat("q", D, qh * K), s.mat("k", D, qh * K), s.mat("v", D, H * V), s.mat("beta", D, H)
        channel = a["forget"] == "channel"
        if channel and a.get("rank"):
            s.mat("f_a", D, a["rank"]), s.mat("f_b", a["rank"], H * K)
        else:
            s.mat("f" if channel else "alpha", D, H * K if channel else H)
        s.state.append(dict(kind="delta", heads=H, key=K, value=V, bytes=a.get("bytes", 2)))
        conv = 2 * qh * K + H * V                                       # a depthwise convolution over the last tokens
        s.vec["mix"] += a.get("conv", 4) * conv
        s.vec["act"] += conv + (H * K if channel else H) * 2 + H
        s.once += (a.get("conv", 4) - 1) * conv * 2
        return H * V

    def mamba2(s, a, H, D):
        S, inner = a["state"], H * a["value"]
        conv = inner + 2 * a["groups"] * S
        s.mat("in", D, inner + conv + H)
        s.state.append(dict(kind="ssm", heads=H, key=S, value=a["value"], bytes=a.get("bytes", 2)))
        s.vec["mix"] += a.get("conv", 4) * conv + inner
        s.vec["act"] += conv + inner + 2 * H
        s.once += (a.get("conv", 4) - 1) * conv * 2
        return inner

    def index(s, a, x):
        own = x.get("own", True)                                        # false: the keys of another layer
        s.mat("index_q", a.get("q_rank", 0) or s.D, x["heads"] * x["dim"])
        if x.get("weights", True):
            s.mat("index_w", s.D, x["heads"])
        if own:
            s.mat("index_k", x.get("key_in", s.D), x.get("key_heads", 1) * x["dim"])
        b, every = x.get("bytes", x["dim"] * BYTES[x["fmt"]]), x.get("every", 1)
        s.scan.append(dict(heads=x["heads"], dim=x["dim"], every=every, limit=x.get("limit", 0), bytes=b, unit=x.get("unit", 1), fmt=x["fmt"]))
        if own and "grow" not in s.L:
            s.grow += b / every

    def experts(s, e):
        if e.get("router") != "none":
            s.mat("router", s.D, e["experts"] + e.get("zero", 0), w=e.get("router_format", "bf16"), a="bf16")
        if e["input"] != s.D:                                           # latent experts: two projections around them
            s.mat("latent_down", s.D, e["input"], w=s.fixed), s.mat("latent_up", e["input"], s.D, w=s.fixed)
        if e.get("shared", 0):
            w = e.get("shared_weight", s.fixed)
            s.mat("shared", s.D, (2 if e.get("gated", True) else 1) * e["shared"], beside=True, w=w), s.mat("shared_d", e["shared"], s.D, beside=True, w=w)
            s.vec["act"] += e["shared"]

    def residual(s, r, sub):                                            # sub: sublayers, each with its own way back into the residual streams
        n, D, kind = r.get("streams", 1), s.D, r.get("kind")
        if kind == "hyper" and n > 1:                                   # weights computed from the streams, mixing before and after a sublayer
            s.mat("mix_fn", n * D, n * (n + 2), w="fp32", a="bf16", x=sub)
            s.vec["mix"] += sub * (n + n * (n + 1)) * D
        elif kind == "gated":
            s.mat("mix_a", n * D, r["rank"], a="bf16"), s.mat("mix_b", r["rank"], n * D, a="bf16")
            s.vec["mix"] += sub * 2 * n * D
        elif kind == "blocks":                                          # a softmax over the outputs of earlier blocks of layers
            s.vec["mix"] += sub * 2 * r["blocks"] * D
        s.vec["add"] += sub * D


def expand(m):
    """layer type -> its primitives, `experts`, and what it keeps in HBM: `grow` bytes per token of context, `once` per request."""
    out = {}
    for name, L in m["layer"].items():
        s = _Layer(m, L)
        out[name] = dict(matrix=s.matrix, attend=s.attend, scan=s.scan, state=s.state, vec=s.vec, experts=bool(L.get("experts")), grow=s.grow, once=s.once)
    return out


# ------------------------------------------------------------------ the experts
def expert_bytes(m, fmt):
    """Bytes of one expert in flash, spread over the 16 channels of a stack and filled up to whole pages on each of the four lanes of a channel."""
    e = m["moe"]
    unit, beats = UNIT.get(fmt, (128, 17))                              # 8 bits: two digits of 4 bits, each with its own scale
    d, w = (-(-x // unit) for x in (e["input"], e["width"]))            # units
    pages = 0
    for outs, units in (((2 if e.get("gated", True) else 1) * w * unit, d), (d * unit, w)):       # gate and up, down
        pages += math.ceil(math.ceil(outs / 512) * units * beats / 64)
    return 16 * 4 * 4096 * pages


def expert_weights(m):
    """Numbers in one expert."""
    e = m["moe"]
    return (3 if e.get("gated", True) else 2) * e["input"] * e["width"]


def accepted(m):
    """Tokens a step yields per request, and whether the value is published for this model."""
    n, known = m["draft"]["tokens"], m["draft"].get("accept", {})
    return (known.get(str(n)) or TYPICAL[min(n, 8)] if n else 1.0), (not n or str(n) in known)
