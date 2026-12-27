"""Planted faults: does the checker of the tables refuse them, does the comparison with plain products see them?

  python tb/soc/ref/mutate.py tables [name ...]     every fault of faults.py, TRIES (4) places each, in tables of both models with one and with two waves, LAYERS (2) -> check_table.check()
  python tb/soc/ref/mutate.py values                wrong numbers in tables that no rule forbids -> test_ref.py
  python tb/soc/ref/mutate.py ref [number ...]      faults in the reference itself -> test_ref.py

A table fault that is accepted is judged: is it a fault at all? Three opinions of my own: cover.py (every result there once, operands written before), order.py (a certain order for every shared place), and the numbers themselves."""
import os
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))
sys.path[:0] = [str(HERE), TOOLS]
import numpy as np  # noqa: E402

import faults  # noqa: E402

LAYERS = int(os.environ.get("LAYERS", 2))


def judge(name, w, u, reuse):
    """what is really wrong with a table that was accepted -> list of texts"""
    import cover
    import soc_ref
    import test_order
    from shares import DEMO
    from test_ref import Case
    out, log = [], None
    if name not in cases: cases[name] = Case(name, 1, 2, LAYERS)
    case = cases[name]
    try: case.play(w, None, table=u)
    except Exception as e: out.append(f"numbers: {type(e).__name__} {str(e)[:200]}")
    try:
        log, _ = test_order.play(u, soc_ref, case.data, 2)
    except Exception as e: out.append(f"play: {type(e).__name__} {str(e)[:120]}")
    try:
        t = test_order.check(u, 2, log)[0]
        if t: out.append(f"order: {t[0]}")
    except Exception as e: out.append(f"order: {type(e).__name__} {str(e)[:120]}")
    try: cover.cover(u, DEMO, {(0, 0): set(range(len(u.reqs)))}, u.q)
    except Exception as e: out.append(f"cover: {type(e).__name__} {str(e)[:200]}")
    return out


cases = {}


def tables(names):
    import check_table
    import mktable
    tries, reuse = int(os.environ.get("TRIES", 4)), bool(int(os.environ.get("REUSE", 0)))
    ts = [(m, w, mktable.make(m, "demo", waves=w, layers=LAYERS, reuse=reuse)) for m in ("demo_a", "demo_b") for w in (1, 2)]
    for m, w, t in ts: assert not check_table.check(t), (m, w, "is refused as it is")
    kinds = missed = planted = 0
    for name in names or faults.FAULTS:
        hit = seen = harmless = 0
        first, lost, t0 = "", [], time.process_time()
        for k in range(tries):
            m, w, t = ts[k % 4]
            for seed in range(5):                                       # not every table has a place for every fault
                u, text = faults.hit(t, np.random.default_rng((k, seed)), name)
                if u is not None: break
            if u is None: continue
            hit += 1
            try: out = check_table.check(u)
            except Exception as e: out = [f"the checker itself stops: {type(e).__name__} {e}"]
            if out:
                seen += 1
                first = first or f"{text} -> {out[0][:170]}"
            else: lost.append((m, w, u, text))
        planted, kinds = planted + hit, kinds + bool(hit)
        print(f"{'refused' if seen == hit else 'MISSED '} {name:40s} {seen}/{hit}  {first}" if hit else f"nowhere {name}", flush=True)
        for m, w, u, text in lost:
            why = judge(m, w, u, reuse)
            missed += bool(why)
            print(f"        accepted: {m}, {w} waves, {text}\n        " + ("harm: " + " | ".join(why) if why else "no harm that I can see: every number is right, every place has an order"), flush=True)
    print(f"{kinds} kinds of faults, {planted} planted, {missed} harmful ones accepted")
    return missed


def values(names):
    """only the numbers tell these"""
    import mktable
    from test_ref import Case, Difference
    bad = n = 0
    for m in ("demo_a", "demo_b"):
        case, t = Case(m, 2, 1, LAYERS), mktable.make(m, "demo", waves=1, layers=LAYERS)
        for k, name in enumerate(names or faults.VALUES):
            u, text = faults.hit(t, np.random.default_rng(k), name)
            if u is None: continue
            n += 1
            try:
                case.play(1, None, table=u)
                bad += 1
                print(f"MISSED  {m}: {text}", flush=True)
            except (Difference, AssertionError) as e: print(f"seen    {m}: {text} -> {str(e)[:200]}", flush=True)
    print(f"{n} wrong values, {bad} missed")
    return bad


# (what, text in soc_ref.py, text instead)
REF = [
    ("a token does not see its own entry", "own = req.len + tau", "own = req.len + tau - 1"),
    ("a token sees the entry of the next one", "lens.append(min(own + 1 - (u << f[\"unit\"]), 16))", "lens.append(min(own + 2 - (u << f[\"unit\"]), 16))"),
    ("the lists of all requests begin at the same place", "base = (req.base + (f[\"koff\"] + ch[\"g\"] * f[\"kstep\"]) * req.cap) * BLOCK", "base = ((f[\"koff\"] + ch[\"g\"] * f[\"kstep\"]) * req.cap) * BLOCK"),
    ("sums of a product are cut, not rounded, before the format", "round_out(np.rint(y).astype(np.int64), 18, f[\"rexp\"], f[\"e4\"])", "round_out(np.rint(y).astype(np.int64) >> 8 << 8, 18, f[\"rexp\"], f[\"e4\"])"),
    ("results of the attention in E4M3 without their exponent", "if f[\"e4\"]: b = bf16_e4m3(o, f[\"rexp\"])", "if f[\"e4\"]: b = bf16_e4m3(o, 0)"),
    ("slices and stacks are added from the last to the first", "for i in range(c.nadd):", "for i in reversed(range(c.nadd)):"),
    ("the residual is rounded after every addend", "x[k] = ENG.add(x[k], ENG.bf16(y))", "x[k] = ENG.bf16(to_bf16(ENG.add(x[k], ENG.bf16(y))))"),
    ("the angle of the position of the request, not of the token", "cs = VEC.angles(pos, s.m.freq)", "cs = VEC.angles(pos - tau, s.m.freq)"),
    ("keys and values normed with the gain of the queries", "norm(k[i][None], gk)", "norm(k[i][None], gq)"),
    ("the new entry one place too far", "+ pos * c.kesize, norm(", "+ (pos + 1) * c.kesize, norm("),
    ("of equal logits the last one", "best = VEC.value(lg).argmax(1)", "best = lg.shape[1] - 1 - VEC.value(lg)[:, ::-1].argmax(1)"),
    ("experts of a stack are added in the order of their numbers, not of their slots", "slots = sorted(k for q, k in down if q == T)", "slots = [k for q, k in down if q == T]"),
    ("every draft is accepted", "while a < q and tokens[T[a - 1]][1]: a += 1", "a = q"),
    ("the next token is the first of the step", "new[T[0]] = tokens[T[a - 1]][0]", "new[T[0]] = tokens[T[0]][0]"),
    ("the length grows by one, whatever was accepted", "e.len, e.acc = e.len + a, a", "e.len, e.acc = e.len + 1, a"),
    ("gate and up of an expert changed over", "gate, up_, dn = s.weights[key]", "up_, gate, dn = s.weights[key]"),
    ("the exponent of the activations is left out", "sa, act = VEC.swiglu(g, u, ei, eo)", "sa, act = VEC.swiglu(g, u, ei, 0)"),
    ("scales of the weights in 8 bits", "s = np.zeros((O, inp), np.int64), np.zeros((O, inp // c[\"per\"]), np.int64)", "s = np.zeros((O, inp), np.uint8), np.zeros((O, inp // c[\"per\"]), np.uint8)"),
    ("the bias of the router is not added", "pick, gate = VEC.route(VEC.from_bf16(lg), bias.astype(np.int64), c.k)", "pick, gate = VEC.route(VEC.from_bf16(lg), 0 * bias.astype(np.int64), c.k)"),
    ("only the last kept operands", "X = node.bank[f[\"bank\"]]", "X = node.bank[1 - f[\"bank\"]]"),
    ("sums of all stacks are added, whether their experts were chosen or not", "on = (stack == i).any(1) if c.per_stack", "on = np.ones(len(v), bool) if c.per_stack"),
    ("operands of the inner product between half and half: norm without gain", "g = s.gains(d, at.gain, n) if at.gain else None", "g = None"),
]


def ref(names):
    """faults in the reference: text replaced in a copy, played, compared"""
    from test_ref import Case, Difference
    src = (Path(TOOLS) / "soc_ref.py").read_text()
    cs = {(m, d): Case(m, 3, 2, LAYERS, data=d) for m, d in (("demo_a", "mine"), ("demo_b", "mine"))}
    bad = n = 0
    for no, (what, a, b) in enumerate(REF):
        if names and str(no) not in names: continue
        if src.count(a) != 1:
            print(f"??      {no:2d} {what}: the text stands {src.count(a)} times in soc_ref.py", flush=True)
            bad += 1
            continue
        mod = types.ModuleType(f"soc_ref_{no}")
        mod.__file__ = str(Path(TOOLS) / "soc_ref.py")
        exec(compile(src.replace(a, b), mod.__file__, "exec"), mod.__dict__)
        n, seen = n + 1, []
        for (m, d), c in cs.items():
            c.ref = mod
            try: c.play(1 + no % 2, None)
            except Exception as e:
                seen.append(f"{m}: {type(e).__name__ + ' ' if not isinstance(e, Difference) else ''}{str(e)[:180]}")
                break
        bad += not seen
        print(f"{'seen   ' if seen else 'MISSED '} {no:2d} {what} -> {seen[0] if seen else 'every number is the same, both models'}", flush=True)
    print(f"{n} faults in the reference, {bad} missed")
    return bad


if __name__ == "__main__":
    raise SystemExit(bool(dict(tables=tables, values=values, ref=ref)[sys.argv[1]](sys.argv[2:])))
