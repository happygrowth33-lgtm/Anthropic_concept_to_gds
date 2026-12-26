"""The small models as products of whole matrices: what the chip has to leave in memory, written from the equations alone. No tables, tiles, shares, ports, waves or records.

One layer for all tokens at once; r is the residual stream, every rounding of the circuits stands where it happens:
    x  = Q8(norm(r))                                 yq = BF16(W_Q x)      yk = BF16(W_KV x)
    q  = Q8(rot(norm(yq per head), p))               kv = Q8(rot(norm(yk), p)), entry p of the list of the request
    o  = BF16(softmax(q . k) v over the listed blocks of 16 entries, entries behind p do not count)
    r1 = BF16(r + BF16(W_O Q8(o)))
    x2 = norm(r1), as E4M3 for the router and as FP4 for the experts
    choice, gate = router(BF16(W_R x2) + bias)
    s  = BF16(sum over the chosen experts of a stack: gate x BF16(D Q4(SiLU(G x2) x (U x2))))   in FP32, in the order of the choices
    r' = BF16(r1 + s of stack 0 + s of stack 1 ...)
The number formats come from the references of the circuits (tb/attn/ref.py, tb/vec/ref.py, tb/engine/ref_engine.py, tb/m4.py); products, softmax and quotients are done here once more in another way.
`python tb/soc/ref/plain.py` compares these with the references of the circuits and runs one layer of random numbers.
"""
import importlib.util
import os
import sys
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np  # noqa: E402

TB = Path(__file__).resolve().parents[2]


def _load(name, path):                                                  # two references are called ref.py
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


att = _load("ref_attn", TB / "attn/ref.py")
vec = _load("ref_vec", TB / "vec/ref.py")
eng = _load("ref_engine", TB / "engine/ref_engine.py")
m4 = _load("m4", TB / "m4.py")
I = np.int64
E8 = np.array([(-1 if c & 128 else 1) * (c & 7 if c & 120 == 0 else (8 + (c & 7)) << (c >> 3 & 15) - 1) for c in range(256)], np.float64)     # E4M3 x 2**9


# ------------------------------------------------------------------------------------------------------------------------------ pieces
def prod8(w, x):
    """E4M3 codes w [outputs, inputs], x [tokens, inputs] -> exact sums [tokens, outputs] in units of 2**-18."""
    assert x.shape[1] <= 1 << 16                                        # 2**16 x 2**36 fits a float64
    return (E8[x] @ E8[w].T).astype(I)


def bf16(v, frac, exp=0):
    """Whole numbers v x 2**(exp - frac) -> BF16 codes, nearest, ties to even; below 2**-126: +0 as the circuits do."""
    return vec.from_fixed(v, frac, 8, exp)


def fp32(code):
    return eng.bf16(code)


def bf16_of(f):
    """FP32 numbers -> BF16 codes, nearest even."""
    return vec.from_float(f.astype(np.float64), 8)


def powers():
    """For every E4M3 magnitude the largest q / 4096 whose power of two still rounds to it or below: borders in log2, from the midpoints."""
    g = np.sort(E8[:0x79])
    return np.log2((g[:-1] + g[1:]) / 2) - 9 - 7


STEP = powers()


def prob(q):
    """E4M3 codes nearest to 2**(q / 4096) x 2**7, q <= 4095. The only tie, half of the smallest number, goes to the even code 0."""
    return np.searchsorted(STEP, np.asarray(q) / 4096.0, side="right") - (np.asarray(q) == -17 * 4096)


def quotient(a, d):
    """BF16 of (a x 2**-18) / (d x 2**-9), whole numbers, nearest even; 0 if d is 0."""
    a, d = np.broadcast_arrays(np.asarray(a, I), np.asarray(d, I))
    n, dd = np.abs(a), np.maximum(d, 1)
    e = vec.bits(n) - vec.bits(dd)
    e -= np.where(e >= 0, n < dd << np.clip(e, 0, 62), n << np.clip(-e, 0, 62) < dd)                    # 2**e <= n / d < 2**(e + 1)
    top, bot = n << np.clip(7 - e, 0, 62), dd << np.clip(e - 7, 0, 62)
    m, r = top // bot, top % bot
    m += (2 * r > bot) | ((2 * r == bot) & (m & 1 == 1))
    e, m = e + (m == 256), np.where(m == 256, 128, m)
    return np.where((n == 0) | (d == 0), 0, np.where(a < 0, 0x8000, 0) + ((e - 9 + 127) << 7) + m - 128)


def softmax(q, kv, seen, c, k):
    """q [heads, 256] codes, kv [blocks, 16, 256] codes in the order in which they are read, seen [blocks, 16]: which entries count -> BF16 [heads, 192]."""
    acc, den = np.zeros((len(q), 192), I), np.zeros(len(q), I)
    m = np.full(len(q), -(1 << 40), I)                                  # nothing seen yet
    for b in range(len(kv)):
        s = np.clip(prod8(kv[b], q) * int(c) >> int(k), -(1 << 21), (1 << 21) - 1)                       # [heads, entries], units of 2**-12
        new = np.maximum(m, np.where(seen[b], s >> 12, -(1 << 40)).max(1))
        rise = np.where(m == -(1 << 40), 0, new - m)
        p = np.where(seen[b], prob(s - np.where(new == -(1 << 40), 0, new)[:, None] * 4096), 0)
        w = E8[p]
        acc = (acc >> np.minimum(rise, 63)[:, None]) + (w @ E8[kv[b][:, 64:]]).astype(I)
        den = (den >> np.minimum(rise, 63)) + w.sum(1).astype(I)
        m = new
    return quotient(acc, den[:, None])


def norm(code, gain, deps, pos=None, freq=None):
    """BF16 [vectors, n] -> (E4M3 codes, FP4 scales, FP4 codes); pos: rotation of the first 64 numbers by the position of every vector."""
    if pos is None:
        return vec.norm_rope(vec.from_bf16(code), np.broadcast_to(gain, code.shape), deps)
    out = []
    for p in np.unique(pos):
        at = np.flatnonzero(pos == p)
        out.append((at, vec.norm_rope(vec.from_bf16(code[at]), np.broadcast_to(gain, (len(at), code.shape[1])), deps, False, *vec.angles(int(p), freq))))
    back = np.argsort(np.concatenate([a for a, _ in out]))
    return tuple(np.concatenate([o[i] for _, o in out])[back] for i in range(3))


def expert(w, codes, scales, exp_i, exp_o, exp_d):
    """w = ((G, sG), (U, sU), (D, sD)): FP4 codes and E4M3 scales; the FP4 inputs of some tokens -> BF16 results."""
    g, u = (m4.matmul64(*w[j], codes, scales) for j in (0, 1))
    n = len(codes)
    sa, a = vec.swiglu(g.reshape(n, -1, 16), u.reshape(n, -1, 16), exp_i, exp_o)
    return bf16(m4.matmul64(*w[2], a.reshape(n, -1), sa), 20, exp_d)


# ------------------------------------------------------------------------------------------------------------------------------ layer
def layer(M, W, r, req, pos, lists, old):
    """M: sizes and constants; W: weights of the layer; r BF16 [tokens, D]; req, pos: request and position of every token; lists[t]: blocks (numbers of units) that token t reads, in this order;
    old: {request: E4M3 [entries, 256]} keys and values, changed in place. Returns everything that is worth a look."""
    n, H = len(r), M["heads"]
    out = {"r": r}
    x = norm(r, W["ga"], M["deps"])[0]
    if "QA" in W:                                                       # W_Q as a product of two narrow matrices with a norm between them
        out["ya"] = bf16(prod8(W["QA"], x), 18, W["exp_qa"])
        out["xa"] = norm(out["ya"], W["gr"], M["deps"])[0]
        yq = bf16(prod8(W["QB"], out["xa"]), 18, W["exp_q"])
    else: yq = bf16(prod8(W["Q"], x), 18, W["exp_q"])
    yk = bf16(prod8(W["KV"], x), 18, W["exp_k"])
    q = norm(yq.reshape(n * H, 256), W["gq"], M["deps"], np.repeat(pos, H), M["freq"])[0].reshape(n, H, 256)
    kv = norm(yk, W["gk"], M["deps"], pos, M["freq"])[0]
    for t in range(n): old[req[t]][pos[t]] = kv[t]                      # all new entries are there before anybody looks at them
    o = np.zeros((n, H, 192), I)
    for t in range(n):
        have, e = old[req[t]], np.array([u for u in lists[t] if u * 16 <= pos[t]], int)[:, None] * 16 + np.arange(16)       # units behind the token's own one are not read; the list may name them, in a later step they count
        o[t] = softmax(q[t], have[e], e <= pos[t], M["c"], M["k"])
    xo = e4m3_of(o, W["exp_a"]).reshape(n, -1)
    if "OA" in W:                                                       # W_O as a grouped matrix, one group per head, and one that mixes them
        ga = [bf16(prod8(w, xo[:, 192 * g:192 * g + 192]), 18, W["exp_oa"]) for g, w in enumerate(W["OA"])]
        out["yoa"] = np.concatenate(ga, 1)
        out["xob"] = e4m3_of(out["yoa"], W["exp_b"])
        yo = [bf16(prod8(W["OB"], out["xob"]), 18, W["exp_o"])]
    else:                                                               # inputs in slices, every slice is rounded
        cut = M["slice"]
        yo = [bf16(prod8(W["O"][:, a:a + cut], xo[:, a:a + cut]), 18, W["exp_o"]) for a in range(0, xo.shape[1], cut)]
    f = fp32(r)
    for y in yo: f = eng.add(f, fp32(y))
    r1 = bf16_of(f)
    x8, sx, x4 = norm(r1, W["gm"], M["deps"])
    x4 = x4.reshape(n, -1)
    lg = bf16(prod8(W["R"], x8), 18, W["exp_r"])
    pick, gate = vec.route(vec.from_bf16(lg), W["bias"], M["choices"])
    d = np.zeros((n, M["choices"], r.shape[1]), I)
    for e in np.unique(pick):
        t, j = np.nonzero(pick == e)
        d[t, j] = expert(W["experts"][e], x4[t], sx[t], W["exp_i"], W["exp_out"], W["exp_d"])
    per = M["experts"] // M["stacks"]
    f, sums = fp32(r1), {}
    for s in range(M["stacks"]):
        for t in range(n):
            here = pick[t] // per == s
            if here.any():
                sums[t, s] = bf16_of(eng.reduce(gate[t][here], d[t][here]).view(np.float32))
                f[t] = eng.add(f[t], fp32(sums[t, s]))
    out.update(x=x, yq=yq, yk=yk, q=q, kv=kv, o=o, xo=xo, yo=yo, r1=r1, x8=x8, sx=sx, x4=x4, lg=lg, pick=pick, gate=gate, sums=sums, end=bf16_of(f))
    return out


def e4m3_of(code, exp):
    """BF16 codes x 2**exp -> E4M3, nearest even, at most 448, what rounds to zero is +0."""
    c = att.to_e4m3(fp32(code).astype(np.float64) * 2.0**exp)
    return np.where(c & 127 == 0, 0, c)


def model(M, W, S, steps):
    """All layers, `steps` times. S: num [requests, q] numbers of the tokens, len [requests], old[layer][request], lists[layer][token]; S is not changed.
    Between the steps: the drafts that the model confirms are accepted, the next tokens follow from the results. -> list of steps, each {layers: [...], head...}"""
    num, length = np.array(S["num"]), np.array(S["len"])
    R, q = num.shape
    old = [{k: np.array(v) for k, v in o.items()} for o in S["old"]]
    out = []
    for _ in range(steps):
        req, pos = np.repeat(np.arange(R), q), (length[:, None] + np.arange(q)).ravel()
        r = M["embed"][num.ravel()]
        L = []
        for a, w in enumerate(W):
            L.append(layer(M, w, r, req, pos, S["lists"][a], old[a]))
            r = L[-1]["end"]
        xh = norm(r, M["gh"], M["deps"])[0]
        lh = bf16(prod8(M["head"], xh), 18, M["exp_h"])
        v = fp32(lh)
        best = np.argmax(v, 1).reshape(R, q)                            # of equal ones the first
        took = np.ones(R, I)
        for i in range(R):
            while took[i] < q and best[i, took[i] - 1] == num[i, took[i]]: took[i] += 1
        out.append(dict(layers=L, xh=xh, lh=lh, best=best, took=took, num=num, len=length, old=[{k: np.array(v) for k, v in o.items()} for o in old]))
        num = np.concatenate([best[np.arange(R), took - 1][:, None], best[:, 1:]], 1)
        length = length + took
    return out


# ------------------------------------------------------------------------------------------------------------------------------ proof of the pieces
def check(seed=1):
    """The pieces that are written here in another way than in the references of the circuits give the same bits."""
    r = np.random.default_rng(seed)
    assert (E8 == np.where(np.arange(256) & 127 == 127, E8, att.E4M3)).all()
    q = np.arange(-30 * 4096, 4096)
    assert (prob(q) == att.prob(q)).all(), "probabilities"
    codes = att.CODES
    w, x = codes[r.integers(0, len(codes), (40, 256))], codes[r.integers(0, len(codes), (30, 256))]
    assert (prod8(w, x) == att.matmul(w, x).T).all()
    n = 0
    for trial in range(40):
        big = trial % 4
        a = r.integers(-(1 << (47 if big else 20)), 1 << (47 if big else 20), 500)
        d = r.integers(1, 1 << (29 if trial % 3 else 8), 500)
        if big == 2: a = d * r.integers(1, 512, 500) * (1 << int(r.integers(0, 8))) // 2                # ties
        a[:3], d[3:5] = 0, 0
        assert (quotient(a, d) == att.bf16_div(a, d)).all(), "quotient"
        n += 500
    for trial in range(12):
        blocks, H = int(r.integers(1, 9)), 6
        small = lambda s: att.to_e4m3(r.normal(size=s) * r.choice([.3, 1, 4]))
        qq, kv = small((H, 256)), small((blocks, 16, 256))
        if trial > 8: qq, kv = codes[r.integers(0, len(codes), qq.shape)], codes[r.integers(0, len(codes), kv.shape)]
        lens = r.integers(0, 17, blocks)
        c, k = 47274, 25 if trial < 9 else 33
        a = softmax(qq, kv, np.arange(16) < lens[:, None], c, k)
        b = att.attend(qq, kv, lens, c, k)[0]
        assert (a == b).all(), ("attention", trial, (a != b).sum())
    print("products, probabilities, quotients and attention equal the references of the circuits")


# ------------------------------------------------------------------------------------------------------------------------------ random models
SIZES = {   # hidden, heads, experts, width of an expert, choices, numbers per scale of the expert weights, inputs of a slice of W_O; rank of W_Q and outputs of a group of W_O
    "A": dict(D=256, heads=8, experts=40, width=128, choices=4, per=16, slice=768),
    "B": dict(D=512, heads=4, experts=24, width=256, choices=6, per=32, slice=8192, rank=128, group=64),
}


def make(r, kind="A", layers=1, requests=4, q=2, longest=200, vocab=64):
    """Sizes, constants and random weights in the formats of the circuits, numbers of an ordinary size. r: numpy generator."""
    M = dict(SIZES[kind], stacks=1, c=47274, k=25)
    D, H, E = M["D"], M["heads"], M["experts"]
    e4 = lambda o, i, s=1.0: att.to_e4m3(r.normal(size=(o, i)) * s / np.sqrt(i))
    gains = lambda n: vec.fp16_code((1 + r.normal(size=n) * .1) * np.sqrt(n))
    M.update(deps=vec.deps_code(256e-6), freq=[int(2**36 / (2 * np.pi) * 10000.0 ** (-j / 32)) for j in range(32)], embed=vec.from_float(r.normal(size=(vocab, D))), gh=gains(D), head=e4(vocab, D), exp_h=0)
    fp4 = lambda o, i: (m4.random_codes(r, (o, i)), m4.random_scales(r, (o, i // 16), 0x38, 0x48) if M["per"] == 16 else m4.mxfp4_scale(r.integers(6, 10, (o, i // 32)), 16))
    W = []
    for _ in range(layers):
        w = dict(KV=e4(256, D), R=e4(E, D, 2.0), ga=gains(D), gq=gains(256), gk=gains(256), gm=gains(D), bias=r.integers(-(1 << 20), 1 << 20, E), experts=[(fp4(M["width"], D), fp4(M["width"], D), fp4(D, M["width"])) for _ in range(E)],
                 exp_qa=0, exp_q=0, exp_k=0, exp_a=1, exp_oa=0, exp_b=0, exp_o=0, exp_r=0)
        if "rank" in M: w.update(QA=e4(M["rank"], D), gr=gains(M["rank"]), QB=e4(256 * H, M["rank"]), OA=[e4(M["group"], 192) for _ in range(H)], OB=e4(D, M["group"] * H))
        else: w.update(Q=e4(256 * H, D), O=e4(D, 192 * H))
        W.append(w)
    x, s = m4.random_codes(r, (8, D)), np.full((8, D // 16), 0x38)      # binary points of the experts: gates of a few units
    g, u = (m4.matmul64(*W[0]["experts"][0][j], x, s).astype(float) / 2**20 for j in (0, 1))
    ei = int(np.rint(1 - np.log2(g.std())))
    eo = int(np.rint(2 - np.log2((np.maximum(g, 0) * u).std() * 4.0**ei)))
    y = expert(W[0]["experts"][0], x, s, ei, eo, 0)
    ed = int(np.rint(1 - np.log2(np.std(fp32(y).astype(float)))))
    for w in W: w.update(exp_i=ei, exp_out=eo, exp_d=ed)
    lens = r.integers(1, longest, requests)
    pos = (lens[:, None] + np.arange(q)).ravel()
    old = [{i: att.to_e4m3(r.normal(size=(longest + 8 * q + 16, 256)) * 1.2) for i in range(requests)} for _ in range(layers)]
    lists = [[sorted({0, int(p) // 16, *r.integers(0, p // 16 + 1, 4).tolist()}) for p in pos] for _ in range(layers)]
    return M, W, dict(num=r.integers(0, vocab, (requests, q)), len=lens, old=old, lists=lists)


def look(name, code):
    v = fp32(code).astype(float)
    return f"{name} {np.sqrt((v * v).mean()):.3g}"


if __name__ == "__main__":
    check()
    for kind in "AB":
        M, W, S = make(np.random.default_rng(5), kind, layers=2)
        for i, st in enumerate(model(M, W, S, 2)):
            for a, out in enumerate(st["layers"]):
                print(f"model {kind} step {i} layer {a}: rms", ", ".join(look(n, out[n]) for n in ("r", "yq", "yk", "o", "r1", "lg", "end")), "; choices", np.bincount(out["pick"].ravel(), minlength=M["experts"]))
            print("    tokens", st["best"].tolist(), "accepted", st["took"].tolist())
