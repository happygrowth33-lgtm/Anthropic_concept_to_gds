"""Every field of every record, of the parameter blocks, of the request table and of the constants of the engine: who looks at it?

  python tb/soc/ref/fields.py play        small tables: one field of one record is changed, the record is played again on the same memory: does anything that leaves the node change?
  python tb/soc/ref/fields.py values      which values stand in the small tables and in the tables of the products
  python tb/soc/ref/fields.py all         both, then the class of every field; a field that changes nothing is put to the checker of the tables with another value

Classes: P played (another value gives another result or another packet), R refused by the play, C ignored by the play but refused by the checker, - ignored by both.
A field of class - is an error of the reference or of the tables, unless the text says that it is only a label."""
import hashlib
import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]
import numpy as np  # noqa: E402

import rules as U  # noqa: E402
import soc_ref as ref  # noqa: E402

LOOP = ("wait_cnt", "wait_val", "wait2_cnt", "wait2_val")


def digest(x, h):
    if isinstance(x, NS): x = sorted(vars(x).items())
    if isinstance(x, dict): x = sorted(x.items(), key=repr)
    if isinstance(x, np.ndarray): h.update(repr(x.shape).encode() + np.ascontiguousarray(x).tobytes())
    elif isinstance(x, (list, tuple)):
        h.update(b"(")
        for a in x: digest(a, h)
        h.update(b")")
    else: h.update(repr(x).encode())
    return h


def others(name, v, w):
    """other values of a field of w bits"""
    lo, hi = (-(1 << w - 1), (1 << w - 1) - 1) if name in U.SIGNED else (0, (1 << w) - 1)
    out = [x for x in dict.fromkeys((v ^ 1, v + 1, v + 2, v - 1, 2 * v, v + 16, hi)) if lo <= x <= hi and x != v]
    return out[:5]


class Probe(ref.Play):
    """plays a step; the first records of every kind and shape are played again and again with one other field"""

    def __init__(s, t, mem, found=None, most=6):
        super().__init__(t, mem, None, True)
        s.found, s.count, s.most, s.busy = {} if found is None else found, {}, most, False

    def once(s, kind, node, f, change=None):
        """-> digest of all that leaves the node, or the refusal"""
        z = s.z
        keep = {k: getattr(node, k) for k in ("bank", "cho") if hasattr(node, k)}
        turn, logs = dict(s.turn), {k: len(v) for k, v in vars(s.log).items() if isinstance(v, list)}
        tr, out = s.tr, s.out
        s.out, s.tr = [], NS(step=s.step, no=s.no, node=node.id, kind=kind, ask=[], hwr=[], hwq=[], act=[], cho=[], event=[], flash=[], add=[])
        s.busy = True
        try:
            with np.errstate(all="ignore"):
                after = getattr(ref.Play, kind)(s, node, f)
                s.leave(node, kind, f)
            x = "same", digest((s.out, s.tr, after is None, [vars(s.log)[k][n:] for k, n in logs.items()]), hashlib.sha256()).hexdigest()
        except AssertionError as e: x = "refused", str(e)[:70]
        except Exception as e: x = "played", type(e).__name__           # it asks for something that is not there: so the field counts
        s.busy = False
        for k in ("bank", "cho"):
            if hasattr(node, k): delattr(node, k)
        for k, v in keep.items(): setattr(node, k, v)
        s.turn = turn
        for k, n in logs.items(): del vars(s.log)[k][n:]
        s.tr, s.out = tr, out
        return x

    def tell(s, key, base, x):
        """notes what another value did"""
        y = "played" if x[0] == "played" or x[0] == "same" and x[1] != base[1] else "refused" if x[0] == "refused" else "nothing"
        s.found.setdefault(key, {}).setdefault(y, x[1] if y == "refused" else "")

    def known(s, *key): return "played" in s.found.get(key, {})

    def probe(s, kind, node, f):
        base = s.once(kind, node, f)
        assert base[0] == "same", (kind, base)
        for n, (_, w) in U.REC[kind].items():
            if n in LOOP or n == "op": continue
            for v in others(n, f.get(n, 0), w):
                if s.known(kind, n): break
                s.tell((kind, n), base, s.once(kind, node, {**f, n: v}))
        if "wait_cnt" in U.REC[kind]:                                   # the loop looks at them before the record begins
            q, ok = node.queue, None
            node.queue = [(s.no, kind, f)]
            for n in LOOP:
                if n not in U.REC[kind]: continue
                a = [s.may_start(node)]
                for v in ((f.get(n, 0) + 1 & 63, f.get(n, 0) + 7 & 63) if n.endswith("cnt") else (f.get(n, 0) + 1000, 40000)):
                    node.queue = [(s.no, kind, {**f, n: v, **({n.replace("cnt", "val"): 1 + f.get(n.replace("cnt", "val"), 0)} if n.endswith("cnt") else {})})]
                    a.append(s.may_start(node))
                s.found.setdefault((kind, n), {}).setdefault("played" if len(set(a)) > 1 else "nothing", "")
            node.queue = q
        if kind == "vec_run": s.blocks(node, f, base)
        if kind == "eng_layer":
            for n in s.t.consts:
                old = s.t.consts[n]
                for v in (old ^ 1, old + 1, old * 2 + 4, 0):
                    if v == old or s.known("constants", n): continue
                    s.t.consts[n], w = v, s.weights
                    s.weights = {}
                    s.tell(("constants", n), base, s.once(kind, node, f))
                    s.t.consts[n], s.weights = old, w

    def blocks(s, node, f, base):
        prog, tok, flags, par, at = U.unpack_args(f)
        real, args = U.unpack_par, U.unpack_args
        try:
            for n in U.PAR[prog]:
                for step in (1, 4, -1, 64, -32, 200):
                    if s.known(f"block of {prog}", n): break
                    U.unpack_par = lambda p, b: {**real(p, b), n: real(p, b)[n] + step}
                    s.tell((f"block of {prog}", n), base, s.once("vec_run", node, f))
            U.unpack_par = real
            for n in U.PROG[prog]:
                for step in (4, 1024):
                    if s.known(f"args of {prog}", n): break
                    U.unpack_args = lambda f: (prog, tok, flags, par, {**at, n: at[n] + step})
                    s.tell((f"args of {prog}", n), base, s.once("vec_run", node, f))
            for i, n in enumerate(("first set", "sets", "part", "parts")):
                for step in (1, 2, -1):
                    if s.known(f"args of {prog}", n): break
                    U.unpack_args = lambda f: (prog, (*tok[:i], tok[i] + step, *tok[i + 1:]), flags, par, at)
                    s.tell((f"args of {prog}", n), base, s.once("vec_run", node, f))
            for n, bit in U.FLAG.items():
                if s.known(f"args of {prog}", f"flag {n}"): continue
                U.unpack_args = lambda f: (prog, tok, flags ^ bit, par, at)
                s.tell((f"args of {prog}", f"flag {n}"), base, s.once("vec_run", node, f))
            U.unpack_args = lambda f: (prog, tok, flags, par + 4, at)
            s.tell((f"args of {prog}", "address of the block"), base, s.once("vec_run", node, f))
        finally: U.unpack_par, U.unpack_args = real, args

    def table_entry(s, node, kind, f):
        """fields of the request table: read by the tiles and by the vector programs"""
        base = s.once(kind, node, f)
        for n, _, _ in [x[:3] for x in U.R.REQTAB]:
            if s.known("request table", n): continue
            for (d, h), rows in s.m.table.items():
                for r in rows:
                    if r is None: continue
                    old = getattr(r, n)
                    setattr(r, n, old + 1 if n != "live" else 0)
                x = s.once(kind, node, f)
                for r in rows:
                    if r is not None: setattr(r, n, getattr(r, n) - 1 if n != "live" else 1)
                s.tell(("request table", n), base, x)


def wrap(kind):
    real = getattr(ref.Play, kind)

    def f(s, node, a):
        if not s.busy:
            what = U.unpack_args(a)[0] if kind == "vec_run" else kind
            shape = what, *(bool(a.get(n)) for n in ("keep", "xshare", "lstep", "gx", "kstep"))
            if kind == "vec_run":                                       # what is zero has no effect: one record for every pattern of zeros
                p, _, flags, par, at = U.unpack_args(a)
                shape = p, flags, *(v != 0 for v in at.values()), *(v not in (0, 1) for v in U.unpack_par(p, s.t.par[par]).values())
            n = s.count.get(what, 0)
            if n < s.most and shape not in s.count and s.works(kind, node, a):
                s.count[what], s.count[shape] = n + 1, 1
                if not s.only: s.probe(kind, node, a)
                if kind in ("tile_att", "vec_run") and (not s.only or a.get("koff", 1)): s.table_entry(node, kind, a)
        return real(s, node, a)
    return f


def works(s, kind, node, f):
    """a node that has something to do: idle ones look at few fields"""
    if kind != "tile_mat" and kind != "tile_att": return True
    n = len(s.out)
    keep, asked = getattr(node, "bank", {}), len(s.tr.ask)
    getattr(ref.Play, kind)(s, node, f)
    y = len(s.out) > n
    del s.out[n:], s.tr.ask[asked:]
    node.bank = keep
    return y


for k in ("tile_mat", "tile_att", "vec_run", "eng_layer"): setattr(Probe, k, wrap(k))
Probe.works, Probe.only = works, False


def small(waves=(1,), names=("demo_a", "demo_b"), layers=1):
    import mktable
    return [(f"{n}, {w} waves", mktable.make(n, "demo", w, layers)) for n in names for w in waves]


def play(all=True):
    found = {}
    for name, t in small() if all else ():
        p = Probe(t, ref.load(t, ref.random_data(name.split(",")[0], 3)), found)
        for q in p.nodes.values(): q.cnt = [0] * 64
        p.play(0)
        print(f"# {name}: {sum(v for k, v in p.count.items() if isinstance(k, str))} records looked at, {len(found)} fields so far", flush=True)
    for name, t in small(layers=2):                                     # what counts from the second layer on: the place of its entries
        p = Probe(t, ref.load(t, ref.random_data(name.split(",")[0], 3)), found)
        p.only = True
        for q in p.nodes.values(): q.cnt = [0] * 64
        p.play(0)
        print(f"# {name}, 2 layers: fields of the request table that change something: {', '.join(k[1] for k, v in found.items() if k[0] == 'request table' and 'played' in v)}", flush=True)
    return found


def products(waves=(1, 2), names=("minimax-m4", "deepseek-v4.1-flash")):
    import mkchip
    return [(f"{n}, {w} waves", mkchip.make(n, int(os.environ.get("CONTEXT", 94144)), w, int(os.environ.get("LAYERS", 3)))) for n in names for w in waves]


def values(tables):
    """{(kind or block, field): {value: how often}}"""
    out = {}

    def put(a, n, v): x = out.setdefault((a, n), {}); x[v] = x.get(v, 0) + 1
    for _, t in tables:
        for e in t.entries:
            f = {**dict.fromkeys(U.REC[e["kind"]], 0), **e["f"]}
            for n, v in f.items(): put(e["kind"], n, int(v))
            if e["kind"] != "vec_run": continue
            prog, tok, flags, par, at = U.unpack_args(f)
            for n, v in zip(("first set", "sets", "part", "parts"), tok): put(f"args of {prog}", n, v)
            for n, b in U.FLAG.items(): put(f"args of {prog}", f"flag {n}", int(bool(flags & b)))
            if U.PAR.get(prog):
                for n, v in at.items(): put(f"args of {prog}", n, v)
                for n, v in U.unpack_par(prog, t.par[par]).items(): put(f"block of {prog}", n, v)
            else:
                c = U.unpack_streams(t.par[par])
                for n, v in c.items():
                    if n != "streams": put(f"block of {prog}", n, v)
                    else:
                        for k, a in enumerate(v):
                            for m, y in (a if isinstance(a, dict) else vars(a)).items(): put(f"stream of {prog}", m, y)
        for n, v in t.consts.items(): put("constants", n, int(v))
        for r in t.reqs:
            for n, v in r.items(): put("request table", n, int(v))
    return out


def short(x):
    if x is None: return "no such record"
    v = sorted(x)
    return " ".join(map(str, v)) if len(v) < 5 else f"{v[0]} .. {v[-1]} ({len(v)})"


def ask_checker(todo, tables):
    """{(kind, field): text of the checker or None} for fields that the play ignores: the first record of the kind gets another value"""
    import check_table
    out = {}
    for name, t in tables:
        for kind, n in todo:
            if (kind, n) in out and out[kind, n]: continue
            if kind == "constants":
                p = next(p for p in t.setup if p.kind == "REC")
                old, f = p.data, U.unpack_record("eng_const", p.data)
                f[n] ^= 1
                p.data = U.pack_record("eng_const", f)
                x = check_table.check(t)
                p.data = old
            elif kind in U.REC:
                k = [i for i, e in enumerate(t.entries) if e["kind"] == kind]
                if not k: continue
                k = [i for i in k if t.entries[i]["f"].get(n)] or k     # one where it is not zero, if there is one
                f = t.entries[k[0]]["f"]
                had, old = n in f, f.get(n, 0)
                f[n] = others(n, old, U.REC[kind][n][1])[0]
                x = check_table.check(t)
                if had: f[n] = old
                else: del f[n]
            elif kind.startswith("args of ") and n.startswith("flag "):
                k = [i for i, e in enumerate(t.entries) if e["kind"] == "vec_run" and U.unpack_args(e["f"])[0] == kind[8:]]
                if not k: continue
                f = t.entries[k[0]]["f"]
                old = f["args"]
                f["args"] = old ^ U.FLAG[n[5:]] << 24
                x = check_table.check(t)
                f["args"] = old
            elif kind.startswith("block of "):
                k = [(a, i) for i, e in enumerate(t.entries) if e["kind"] == "vec_run" for a in [U.unpack_args(e["f"])] if a[0] == kind[9:]]
                if not k: continue
                at = k[-1][0][3]
                old, w = t.par[at], 4 * U.PAR[kind[9:]].index(n)
                t.par[at] = old[:w] + (int.from_bytes(old[w:w + 4], "little") ^ 64).to_bytes(4, "little") + old[w + 4:]
                x = check_table.check(t)
                t.par[at] = old
            else: continue
            x = [str(a) for a in x if "image does not hold" not in str(a)]
            out[kind, n] = x[0] if x else None
    return out


def kinds():
    """a record of a kind that no table has: does the checker refuse it?"""
    import check_table
    name, t = small((1,), ("demo_a",))[0]
    i = next(i for i, e in enumerate(t.entries) if e["kind"] == "vec_run")
    j = next(i for i, e in enumerate(t.entries) if e["kind"] == "tile_mat")
    m = next(i for i, e in enumerate(t.entries) if e["kind"] == "eng_layer")
    for kind in U.REC:
        if any(e["kind"] == kind for e in t.entries): continue
        k = i if kind.startswith("vec") else j if kind.startswith("tile") else m
        old = t.entries[k]
        t.entries[k] = dict(old, kind=kind, f={n: v for n, v in {**dict.fromkeys(U.REC[kind], 0), **{n: v for n, v in old["f"].items() if n in U.REC[kind]}, "op": U.OP[kind]}.items()})
        try: x = [str(a) for a in check_table.check(t) if "image does not hold" not in str(a)]
        except Exception as e: x = [f"the checker stops: {type(e).__name__} {str(e)[:60]}"]
        t.entries[k] = old
        print(f"# a record of kind {kind} in the place of record {k}: {'refused: ' + x[0][:130] if x else 'ACCEPTED by the checker'}; the play {'has it' if hasattr(ref.Play, kind) else 'does not know it'}", flush=True)


def table(found, a, b, refused):
    n = {}
    for key in sorted(set(found) | set(a) | set(b), key=lambda k: (k[0], list(U.REC.get(k[0], ())).index(k[1]) if k[0] in U.REC else 0, k[1])):
        x = found.get(key)
        c = "." if x is None else "P" if "played" in x else "R" if "refused" in x else "C" if refused.get(key) else "-"
        n[c] = n.get(c, 0) + 1
        text = "" if c in "P." else x.get("refused", "") if c == "R" else refused[key][:110] if c == "C" else "IGNORED"
        print(f"{c} {key[0]:20s} {key[1]:20s} small: {short(a.get(key)):28s} products: {short(b.get(key)):40s} {text}")
    print("# P played, R refused by the play, C ignored by the play but refused by the checker, - ignored by both, . never played (no such record in the small tables):", n)


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what == "values": table({}, values(small((1, 2))), values(products()), {})
    elif what == "table": play(False)
    else:
        found = play()
        if what == "play":
            for (a, b), x in sorted(found.items()): print(f"{a:20s} {b:22s} {'P' if 'played' in x else 'R' if 'refused' in x else '-'}  {x.get('refused', '') if 'played' not in x else ''}")
        else:
            todo = [k for k, x in found.items() if "played" not in x and "refused" not in x]
            print("# ignored by the play:", todo, flush=True)
            kinds()
            table(found, values(small((1, 2))), values(products()), ask_checker(todo, small((1,))))
