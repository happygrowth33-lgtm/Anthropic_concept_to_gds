"""Decisions D15 and D17 of the second round, asked of the reference, the tables and their checker.

  python tb/soc/ref/test_round2.py [places] [blocks] [image]

D15: place of the words that an attention tile writes at a port of its own die = 32 h + 8 (row in the half) + x - 1, in every mesh; words for the other die name none.
D17: q at the end of the blocks of `embed` and `choose`; one cluster per vector tile in the small die; frequency sets 0 and 1 only; programs of the vector tiles in the list before the first step."""
import copy
import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]
import numpy as np  # noqa: E402

import check_table  # noqa: E402
import mktable  # noqa: E402
import rules as U  # noqa: E402
import soc_ref as ref  # noqa: E402
import test_records as TR  # noqa: E402

TILE_Y = {"chip": ((1, 2, 3, 4), (8, 9, 10, 11)), "demo": ((1, 2),)}
bad = []


def say(ok, text):
    print(f"{'good ' if ok else 'FAILS'}  {text}", flush=True)
    if not ok: bad.append(text)


def places():
    ref.E4 = TR.Flat((256,))
    for name, ys in TILE_Y.items():
        z, got = U.die(name), {}
        for d in range(z.D):
            for h, col in enumerate(ys):
                for p, y in enumerate(col):
                    for x in range(1, z.cols + 1):
                        f = TR.full(U, "tile_mat", dict(slast=0, beats1=3, outs=128, base=0, bstep=8, xbase=64 * 100, xstep=4, dest=64 * 900, tstep=4, lstep=4096, both=int(z.D > 1), gx=z.cols.bit_length() - 1, gy=z.rows_y.bit_length() - 1))
                        s, node = object.__new__(ref.Play), NS(kind="tile", d=d, x=x, y=y, id=(d, x, y))
                        s.t, s.z, s.m, s.trace, s.out, s.no, s.step, s.at, s.turn = NS(q=8), z, TR.Blank(z), True, [], 0, 0, node.id, {}
                        s.log, s.tr = NS(reads=[], writes=[]), NS(ask=[], hwr=[], hwq=[], add=[])
                        s.tile_mat(node, f), s.leave(node, "tile_mat", f)
                        own = {w.place for w in s.tr.hwr if not w.far}
                        far = [w.place for w in s.tr.hwr if w.far]
                        if own != {32 * h + 8 * p + x - 1} or any(k is not None for k in far) or z.D > 1 and len(far) * 2 != len(s.tr.hwr): got[d, x, y] = own, far[:1]
                        assert len(s.tr.hwr) >= z.rows
        say(not got, f"D15, {name}: every tile of {z.D} dies writes from its place 32 h + 8 p + x - 1" + (f"; first other one: {next(iter(got.items()))}" if got else ""))


def blocks():
    for m in ("demo_a", "demo_b"):
        t = mktable.make(m, "demo", 1, 1)
        want = 1 + t.model["draft"]["tokens"]
        n = {}
        for e in t.entries:
            if e["kind"] != "vec_run": continue
            prog, tok, _, par, _ = U.unpack_args(e["f"])
            if prog in ("embed", "choose"):
                assert U.PAR[prog][-1] == "q", "q is not the last word of the block"
                n[prog] = n.get(prog, 0) + (int.from_bytes(t.par[par][4 * (len(U.PAR[prog]) - 1):4 * len(U.PAR[prog])], "little") == want)
        say(set(n) == {"embed", "choose"} and all(n.values()), f"D17, {m}: q = {want} stands last in the blocks: {n}")
        say(t.die.clusters == 1 and {e["f"]["unit"] for e in t.entries if e["kind"] == "vec_run"} == {0}, f"D17, {m}: one cluster, every record names cluster 0")

        def refused(what, change):
            u = copy.deepcopy(t)
            change(u)
            x = [str(a) for a in check_table.check(u) if "image does not hold" not in str(a)]
            say(bool(x), f"D17, {m}, planted, {what}: {x[0][:150] if x else 'ACCEPTED'}")
        k = next(i for i, e in enumerate(t.entries) if e["kind"] == "vec_run")
        refused("cluster 1", lambda u: u.entries[k]["f"].update(unit=1))

        def norm(v):
            def f(u):
                e = u.entries[k]
                e["kind"], e["f"] = "vec_norm", {n: x for n, x in {**dict.fromkeys(U.REC["vec_norm"], 0), **e["f"], "op": U.OP["vec_norm"], "fset": v}.items() if n in U.REC["vec_norm"]}
            return f
        refused("frequency set 2", norm(2))
        refused("frequency set 3", norm(3))

        def wrong_q(u):
            for a, b in list(u.par.items()):
                for e in u.entries:
                    if e["kind"] == "vec_run" and U.unpack_args(e["f"])[3] == a and U.unpack_args(e["f"])[0] == "choose": u.par[a] = b[:28] + (want + 1).to_bytes(4, "little") + b[32:]
        refused("another q in a block of `choose`", wrong_q)


def image():
    """programs of the vector tiles: the list writes them to the RAM of every cluster of all vector tiles"""
    words = {at: 0x13 + 4096 * i for i, at in enumerate(range(0, 4 * 600, 4))}
    try: t = mktable.make("demo_a", "demo", 1, 1, program=b"".join(w.to_bytes(4, "little") for w in words.values()))
    except Exception as x: return say(False, f"D17: a program of 600 words: {type(x).__name__} {x}")
    ram = [p for p in t.setup if p.kind == "REG" and (p.addr & 0x3FFFF) * 4 >= U.R.REGS["RAM"]]
    got = {(p.addr & 0x3FFFF) * 4 - U.R.REGS["RAM"] - getattr(U, "FIRST", 0): p.data for p in ram}
    say(got == words and {(p.xm, p.ym) for p in ram} == {tuple(t.die.mask("vec"))}, f"D17: {len(ram)} writes for a program of {len(words)} words, one mask reaches all vector tiles")
    x = [str(a) for a in check_table.check(t)]
    print(f"       the checker says about this table: {x[0][:160] if x else 'nothing'}")
    for p in ram[7:8]: t.setup.remove(p)
    x = [str(a) for a in check_table.check(t) if "image does not hold" not in str(a)]
    say(any("program" in a for a in x), f"D17, planted, one word of the program is not written: {x[0][:160] if x else 'ACCEPTED'}")


if __name__ == "__main__":
    e4 = ref.E4
    todo = sys.argv[1:] or ["places", "blocks", "image"]
    if "places" in todo: places()
    ref.E4 = e4
    if "blocks" in todo: blocks()
    if "image" in todo: image()
    print(f"{'FAIL' if bad else 'PASS'}: {len(bad)} points are not as decided")
    raise SystemExit(bool(bad))
