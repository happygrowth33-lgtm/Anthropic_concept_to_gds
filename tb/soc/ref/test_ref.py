"""The reference of the small die (tools/soc/soc_ref.py, played from a step table) against plain products of whole matrices (plain.py): every number that a step leaves in memory, bit by bit.

  python tb/soc/ref/test_ref.py [demo_a demo_b]      env SEEDS (1-5), WAVES (1,2), STEPS (2), LAYERS (3), DATA (his; mine: other lists, drafts that are right)

The memory is read here once more from the plan (line v of a region: base + v step), tokens and homes come from shares.py. One line per run, a difference stops with the first place where it shows."""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]                     # TOOLS: another copy of tools/soc
import numpy as np  # noqa: E402  (plain sets the number of threads)

import adapt  # noqa: E402
import plain  # noqa: E402
from shares import DEMO, I, home, token  # noqa: E402


class Difference(AssertionError):
    pass


class Memory:
    """What stands in the halves of a die, read by regions of the plan."""

    def __init__(self, t, mem, z=DEMO):
        self.t, self.z = t, z
        self.half = {(d, h): np.frombuffer(memoryview(mem.half[d, h]), np.uint8) for d in range(z.dies) for h in range(z.halves)}
        self.plan = {}
        for p in t.plan: self.plan.setdefault((p["name"], p["layer"]), []).append(p)

    def raw(self, name, layer, T):
        """bytes [tokens, pieces, bytes of a piece] of a region; every token is in one wave only"""
        T = np.asarray(T, I)
        d, h, v = home(self.z, T)
        out = None
        for p in self.plan[name, layer]:
            k = np.flatnonzero((v >= p.get("v0", 0)) & (v < p.get("v0", 0) + p["lines"]))
            if not len(k): continue
            nb = {"bf16": 2, "e4m3": 1, "cho": 8, "items": 8}[p["fmt"]]
            size = p["outs"] * nb if p.get("outs") else p["line"] * 64
            at = (p["base"] + v[k] * p["step"])[:, None] + np.arange(p.get("pieces", 1)) * p.get("lstep", 0)
            b = at[:, :, None] * 64 + np.arange(size)
            out = np.zeros((len(T), *b.shape[1:]), np.uint8) if out is None else out
            for a in range(len(k)): out[k[a]] = self.half[int(d[k[a]]), int(h[k[a]])][b[a]]
        return out

    def bf16(self, name, layer, T, n):
        x = self.raw(name, layer, T)
        return x.reshape(len(T), -1, 2).astype(I) @ np.array([1, 256])[:, None] if n is None else (x[..., 0::2].astype(I) | x[..., 1::2].astype(I) << 8).reshape(len(T), -1)[:, :n]

    def e4m3(self, name, layer, T, n): return self.raw(name, layer, T).reshape(len(T), -1)[:, :n].astype(I)

    def choices(self, layer, T, k):
        """experts and gates [tokens, k]: 8 bytes each = gate 0+16, expert 16+11, slot 27+5, token 32+11, valid 45"""
        x = np.frombuffer(np.ascontiguousarray(self.raw("choices", layer, T).reshape(len(T), -1)[:, :8 * k]).tobytes(), "<u8").reshape(len(T), k).astype(I)
        assert (x >> 27 & 31 == np.arange(k)).all() and (x >> 32 & 2047 == np.asarray(T)[:, None]).all() and (x >> 45 == 1).all(), "slot, token or valid of a choice"
        return x >> 16 & 2047, x & 0xFFFF

    def entries(self, layer, rho, n, cap=1024):
        """the first n entries of the list of a request: [n, 256] E4M3"""
        p = self.plan["kv", None][0]
        size = p["line"] // len(self.t.reqs)
        at = (p["base"] + rho * size + layer * (size // len(self.t.kinds))) * 64
        return self.half[0, 0][at:at + n * 256].reshape(n, 256).astype(I)


def compare(mem, st, M, W, T, req, where):
    """One step of plain.model against the memory. -> numbers compared"""
    n = 0

    def eq(name, a, b):
        nonlocal n
        a, b = np.asarray(a), np.asarray(b)
        if a.shape != b.shape: raise Difference(f"{where}: {name} has the shape {a.shape} in memory, expected {b.shape}")
        if not (a == b).all():
            i = tuple(int(x) for x in np.argwhere(a != b)[0])
            raise Difference(f"{where}: {name} differs in {int((a != b).sum())} of {a.size} numbers, first at {i}: {int(a[i]):x} in memory, {int(b[i]):x} expected")
        n += a.size

    D, H, low = M["D"], M["heads"], "QA" in W[0]
    L = len(W)
    for l, s in enumerate(st["layers"]):
        tag = lambda x: f"layer {l}, {x}"
        eq(tag("residual"), mem.bf16("r", l, T, D), s["r"])
        eq(tag("operands of W_Q"), mem.e4m3("x", l, T, D), s["x"])
        if low:
            eq(tag("W_Q, narrow half"), mem.bf16("y_qa", l, T, s["ya"].shape[1]), s["ya"])
            eq(tag("norm between"), mem.e4m3("xa", l, T, s["xa"].shape[1]), s["xa"])
        eq(tag("queries"), mem.bf16("y_qb" if low else "y_q", l, T, H * 256), s["yq"])
        eq(tag("keys and values"), mem.bf16("y_kv", l, T, 256), s["yk"])
        eq(tag("queries after norm and rotation"), mem.e4m3("query", l, T, H * 256), s["q"].reshape(len(T), -1))
        for rho in np.unique(req):
            m = int(st["len"][rho]) + st["num"].shape[1]
            eq(tag(f"list of request {rho}"), mem.entries(l, int(rho), m), st["old"][l][int(rho)][:m])
        if low:
            eq(tag("attention"), mem.bf16("o", l, T, H * 192), s["o"].reshape(len(T), -1))
            eq(tag("operands of W_O"), mem.raw("xo", l, T).reshape(len(T), H, -1)[:, :, :192].reshape(len(T), -1), s["xo"])
            eq(tag("W_O, groups"), mem.bf16("y_oa", l, T, s["yoa"].shape[1]), s["yoa"])
            eq(tag("operands of the mixing half"), mem.e4m3("xb", l, T, s["xob"].shape[1]), s["xob"])
            eq(tag("W_O"), mem.bf16("y_ob", l, T, D), s["yo"][0])
        else:
            eq(tag("attention"), mem.e4m3("o", l, T, H * 192), s["xo"])
            y = mem.raw("y_o", l, T)
            y = (y[..., 0::2].astype(I) | y[..., 1::2].astype(I) << 8).reshape(len(T), len(s["yo"]), -1)[:, :, :D]
            eq(tag("W_O, slices"), y, np.stack(s["yo"], 1))
        eq(tag("residual in the middle"), mem.bf16("r1", l, T, D), s["r1"])
        eq(tag("operands of the router"), mem.e4m3("xr", l, T, D), s["x8"])
        eq(tag("router"), mem.bf16("y_router", l, T, M["experts"]), s["lg"])
        pick, gate = mem.choices(l, T, M["choices"])
        eq(tag("choices"), pick, s["pick"])
        eq(tag("gates"), gate, s["gate"])
        have = sorted(s["sums"])
        eq(tag("sums of the experts"), np.stack([mem.bf16("sums", l, [T[t]], M["stacks"] * D)[0].reshape(M["stacks"], D)[k] for t, k in have]), np.stack([s["sums"][x] for x in have]))
    eq("last residual", mem.bf16("r", L, T, D), st["layers"][-1]["end"])
    eq("operands of the head", mem.e4m3("xh", L, T, D), st["xh"])
    eq("logits", mem.bf16("y_head", L, T, st["lh"].shape[1]), st["lh"])
    return n


class Case:
    """Random numbers of one seed and what they give in `steps` steps; the plays with one and with two waves are compared with the same result."""

    def __init__(self, name, seed, steps, layers=None, data="his", ref=None):
        import soc_ref
        self.name, self.seed, self.steps, self.layers, self.ref = name, seed, steps, layers, ref or soc_ref
        if os.environ.get("PATCH"): wide(self.ref)
        self.data = self.ref.random_data(name, seed)
        if data == "mine": self.data = own(self.data, np.random.default_rng(1000 + seed))
        self.M, self.W, self.S = adapt.rebuild(self.data)
        self.W, self.S["old"], self.S["lists"] = self.W[:layers], self.S["old"][:layers], self.S["lists"][:layers]
        if data == "mine": self.right_drafts(np.random.default_rng(2000 + seed))
        self.want = plain.model(self.M, self.W, self.S, steps)

    def right_drafts(self, r):
        """Random drafts are never right. Token tau does not depend on the tokens behind it, so the drafts of some requests are made right one after the other."""
        R, q = self.S["num"].shape
        some = r.integers(0, q, R)                                      # so many drafts of a request will be accepted
        for tau in range(1, q):
            best = plain.model(self.M, self.W, self.S, 1)[0]["best"]
            for rho in range(R):
                if tau <= some[rho]: self.S["num"][rho, tau] = best[rho, tau - 1]
        self.data["num"] = self.S["num"].copy()

    def play(self, waves, order=None, table=None, look=True):
        """-> numbers compared; order: seed for the order in which records start (None: as they are sent)"""
        import mktable
        ref, want, S = self.ref, self.want, self.S
        t = table or mktable.make(self.name, "demo", waves=waves, layers=self.layers)
        mem = ref.load(t, self.data)
        play = ref.Play(t, mem, order)
        R, q = S["num"].shape
        T = token(DEMO, 0, 0, np.arange(R * q))
        req = np.repeat(np.arange(R), q)
        n, where = 0, f"{self.name}, {waves} waves, seed {self.seed}, step "
        for s in range(self.steps):
            play.play(s)
            if look or s == self.steps - 1: n += compare(Memory(t, mem), want[s], self.M, self.W, T, req, where + str(s))
            told = {x[3]: x[4:] for x in play.log.tokens if x[0] == s}
            if not set(T.tolist()) <= set(told): raise Difference(f"{where}{s}: tokens that nobody reports: {sorted(set(T.tolist()) - set(told))}")
            got = np.array([told[int(x)][0] for x in T]).reshape(R, q)
            if (got != want[s]["best"]).any(): raise Difference(f"{where}{s}: chosen tokens {got.tolist()}, expected {want[s]['best'].tolist()}")
            ref.between_steps(t, mem, told)
            if s + 1 < self.steps:
                num = np.frombuffer(mem.half[0, 0], "<u4", 32, mem_at(t))[T].reshape(R, q)
                length = [mem.table[0, 0][rho].len for rho in range(R)]
                if (num != want[s + 1]["num"]).any() or length != want[s + 1]["len"].tolist(): raise Difference(f"{where}{s}: next tokens {num.tolist()} lengths {length}, expected {want[s + 1]['num'].tolist()} {want[s + 1]['len'].tolist()}")
        self.log, self.table = play.log, t
        return n


def wide(ref):
    """numbers of 8 bits overflow in scale_int of tb/m4.py: found by this comparison, 12:40 UTC"""
    if hasattr(ref.M4, "was"): return
    ref.M4.was = ref.M4.scale_int
    ref.M4.scale_int = lambda c: ref.M4.was(np.asarray(c, np.int64))


def mem_at(t): return next(p for p in t.plan if p["name"] == "numbers")["base"] * 64


def own(d, r):
    """Lists that the reference may not have thought of: a unit missing, only the first one, the newest one just begun, tokens that read other units than their neighbours."""
    R, q, top = np.asarray(d["lists"][0]).shape
    for l in range(len(d["lists"])):
        a = np.array(d["lists"][l])
        for rho in range(R):
            for tau in range(q):
                p = int(d["len"][rho]) + tau
                have = np.arange(p // 16 + 1)
                n = int(r.integers(1, min(top, len(have)) + 1))
                pick = sorted(r.choice(have, n, replace=False).tolist())
                a[rho, tau] = pick + list(range(p // 16 + 1, p // 16 + 1 + top - n))       # units behind the token: nothing in them counts
        d["lists"][l] = a
    return d


def main(names):
    lo, _, hi = os.environ.get("SEEDS", "1-5").partition("-")
    waves, steps, layers = [int(w) for w in os.environ.get("WAVES", "1,2").split(",")], int(os.environ.get("STEPS", 2)), int(os.environ.get("LAYERS", 0)) or None
    data, bad = os.environ.get("DATA", "his"), 0
    for name in names or ["demo_a", "demo_b"]:
        for seed in range(int(lo), int(hi or lo) + 1):
            t0 = time.time()
            c = Case(name, seed, steps, layers, data)
            for w in waves:
                for order in (None, seed):                              # as sent; at random, as far as the counters allow
                    try:
                        n = c.play(w, order)
                        print(f"same    {name}, {w} waves, seed {seed}, {'in the order of the table' if order is None else 'in random order'}: {n} numbers of {steps} steps, bit by bit; accepted {[s['took'].tolist() for s in c.want]}; {time.time() - t0:.0f} s", flush=True)
                    except Difference as e:
                        bad += 1
                        print(f"DIFFERS {e}", flush=True)
    print("all the same" if not bad else f"{bad} runs differ")
    return bad


if __name__ == "__main__":
    raise SystemExit(bool(main(sys.argv[1:])))
