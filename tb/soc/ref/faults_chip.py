"""Planted faults in step tables at product size: does check_chip.py refuse them, does cover_chip.py see them?

  python tb/soc/ref/faults_chip.py [deepseek-v4.1-flash | minimax-m4] [name ...]      env WAVES (2), CONTEXT (94144), LAYERS (3 or 6)

The first five are faults that these tables really had. check_chip.py is asked without the working memory first; with it only if it finds nothing (that takes long)."""
import os
import sys
import time
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]

FAULTS = {}


def fault(f):
    FAULTS[f.__name__] = f
    return f


def recs(t, kind, l=None, w=None, ok=lambda f: True):
    return [i for i, e in enumerate(t.entries) if e["kind"] == kind and (l is None or e["layer"] == l) and (w is None or e["wave"] == w) and ok(e["f"])]


def weights(t, name, l): return next(r for r in t.plan if r["key"] == f"{name}.{l}")
def of(t, r, w=None): return recs(t, "tile_mat", None, w, lambda f: r["base"] <= f["base"] < r["base"] + r["units"])
def par(t, i): return t.entries[i]["f"]["args"] >> 32 & 0xFFFFFFFF


def streams(t, i, change):
    """change(base, tstep, pieces, flags) -> (base, pieces) for every stream of the parameter block of record i"""
    a = par(t, i)
    x, n = int.from_bytes(t.par[a], "little"), 0
    for j in range(x >> 96 & 255):
        at = 128 * (j + 1)
        g = lambda b, k: x >> at + b & (1 << k) - 1
        base, pieces = change(g(0, 31), g(32, 16), g(64, 16), g(80, 8))
        if (base, pieces) != (g(0, 31), g(64, 16)):
            n += 1
            x += (base - g(0, 31) << at) + (pieces - g(64, 16) << at + 64)
    t.par[a] = x.to_bytes(len(t.par[a]), "little")
    return n


L = 1                                                                   # the layer that is hit


@fault
def two_cuts(t):
    "the second wave reads the weights of a matrix cut in another way (twice the shares of half the outputs)"
    m = max((r for r in t.plan if r["name"].startswith("w_") and r["layer"] == L and r["N"] < 32 and r["outs"] >= 256), key=lambda r: r["outs"])
    for i in of(t, m, 1):
        f = t.entries[i]["f"]
        f["gx" if f["gx"] < 3 else "gy"] += 1
        f["outs"], f["lstep"], f["bstep"] = f["outs"] // 2, f["lstep"] // 2, f["bstep"] // 2
    return m["key"]


@fault
def one_place_for_two(t):
    "a region lies on another one that is still read later; its writers and readers agree"
    mv = [r for r in t.plan if r.get("wave") == 0 and r["layer"] == L and r["by"]]
    a, b = next((a, b) for a in mv if a["name"].startswith("y_") for b in mv if b["name"][0] in "or" and min(b["by"]) < min(a["by"]) and max(b["by"]) > max(a["by"]) and b["units"] >= a["units"])
    d, lo, hi = b["base"] - a["base"], a["base"] + a["v0"] * a["step"], a["base"] + a["v0"] * a["step"] + a["units"]
    done = set()
    for i in a["by"]:
        f = t.entries[i]["f"]
        for k in ("dest", "xbase", "qbase", "list"):
            v = 64 * a["v0"] // max(1, 64)
            if k in f and lo - a["v0"] * a["step"] <= f[k] < hi: f[k] += d
        if t.entries[i]["kind"] == "vec_run" and par(t, i) not in done:
            done.add(par(t, i))
            streams(t, i, lambda base, step, pieces, fl: (base + d if lo - a["v0"] * a["step"] <= base < hi and step == a["step"] else base, pieces))
    a["base"] += d
    return f"{a['key']} on {b['key']}"


@fault
def weights_of_the_other_sublayer(t):
    "two matrices of a layer with one shape read the same weights"
    ws = [r for r in t.plan if r["name"].startswith("w_") and r["layer"] in (L, L + 1)]
    a, b = next((a, b) for a in ws for b in ws if a is not b and all(a[k] == b[k] for k in ("inputs", "outputs", "outs", "beats", "N", "slices", "groups")))
    for i in of(t, b): t.entries[i]["f"]["base"] += a["base"] - b["base"]
    return f"{b['key']} := {a['key']}"


@fault
def slice_with_operands_of_the_first(t):
    "the second slice reads the inputs of the first"
    m = next(r for r in t.plan if r["name"].startswith("w_") and r["layer"] == L and r["slices"] > 1)
    k = [i for i in of(t, m, 0)]
    first = min(t.entries[i]["f"]["xbase"] for i in k)
    hit = [i for i in k if t.entries[i]["f"]["xbase"] == first + m["beats"]]
    for i in hit: t.entries[i]["f"]["xbase"] = first
    return f"{m['key']}, records {hit}"


@fault
def slices_not_added(t):
    "the program that adds the slices of a matrix reads the first one only"
    y = next(r for r in t.plan if r.get("wave") == 0 and r["layer"] == L and r.get("slices", 1) > 1 and r["pieces"] == r["slices"])
    readers = [i for i in y["by"] if t.entries[i]["kind"] == "vec_run"]
    n = streams(t, readers[0], lambda base, step, pieces, fl: (base, 1 if base == y["base"] else pieces))
    return f"{y['key']}, {n} stream of record {readers[0]}" if n else None


@fault
def attention_twice(t):
    "an attention record works on the requests of the one before"
    a, b = recs(t, "tile_att", L, 0)[:2]
    t.entries[b]["f"]["nfirst"] = t.entries[a]["f"]["nfirst"]
    return f"record {b}"


@fault
def last_set_missing(t):
    "a matrix leaves out the last set of the wave"
    i = recs(t, "tile_mat", L, 1)[0]
    t.entries[i]["f"]["slast"] -= 1
    return f"record {i}"


@fault
def one_chosen_entry_group_less(t):
    "eight chosen units less than the model reads"
    k = recs(t, "tile_att", None, 0, lambda f: f.get("top"))
    for i in k: t.entries[i]["f"]["top"] -= 8
    return f"records {k[:4]} .." if k else None


@fault
def window_too_short(t):
    "one entry of the window less"
    k = recs(t, "tile_att", L, 0, lambda f: f.get("srcb"))
    for i in k: t.entries[i]["f"]["win"] -= 1
    return f"records {k}" if k else None


@fault
def list_of_another_place(t):
    "the attention reads the entries from the block behind the right one"
    k = recs(t, "tile_att", None, 0, lambda f: f.get("srca"))
    t.entries[k[0]]["f"]["koff"] += 1
    return f"record {k[0]}"


@fault
def results_only_here(t):
    "results that the other die needs stay on the own die"
    k = recs(t, "tile_att", L, 0, lambda f: f.get("both"))
    if not k: return None
    t.entries[k[0]]["f"]["both"] = 0
    return f"record {k[0]}"


@fault
def one_too_early(t):
    "a record waits for one result less"
    i = recs(t, "tile_mat", L, 1, lambda f: f.get("wait_val"))[3]
    t.entries[i]["f"]["wait_val"] -= 1
    return f"record {i}"


@fault
def kept_operands_of_another(t):
    "a record keeps the operands of the bank, but another matrix has loaded it"
    i = recs(t, "tile_mat", L, 0, lambda f: not f.get("keep"))[2]
    t.entries[i]["f"]["keep"] = 1
    return f"record {i}"


@fault
def one_mark_less(t):
    "the engine does not wait for the last sender of activations"
    k = recs(t, "eng_layer")
    if not k: return None
    t.entries[k[0]]["f"]["lasts"] -= 1
    return f"record {k[0]}"


@fault
def tokens_left_out(t):
    "a program of the vector tiles leaves out the last set"
    i = recs(t, "vec_run", L, 1)[0]
    f = t.entries[i]["f"]
    f["args"] -= 1 << 8
    return f"record {i}"


@fault
def a_column_missing(t):
    "a record does not go to the tiles of one column"
    i = recs(t, "tile_mat", L, 0)[1]
    e = t.entries[i]
    e["xm"] &= ~(1 << 3)
    return f"record {i}"


def main(args):
    import check_chip
    import mkchip
    from cover_chip import Cover
    model = args[0] if args else "deepseek-v4.1-flash"
    waves, context, layers = int(os.environ.get("WAVES", 2)), int(os.environ.get("CONTEXT", 94144)), int(os.environ.get("LAYERS", 3 if "v4.1" in model else 6))
    m = tomllib.loads((mkchip.MODELS / f"{model}.toml").read_text())
    global L
    L = layers - 1 if "v4.1" in model else layers - 2
    make = lambda: mkchip.make(model, context, waves, layers)
    n = missed = 0
    for name in ["none", *(args[1:] or FAULTS)]:
        t, t0 = make(), time.process_time()
        try: what = "the table as it is" if name == "none" else FAULTS[name](t)
        except (StopIteration, IndexError, ValueError): what = None
        if what is None:
            print(f"nowhere  {name}", flush=True)
            continue
        said = []
        for memory in (False, True):
            try: out = check_chip.Chip(t).run(memory)
            except Exception as x: out = [f"stops: {type(x).__name__} {x}"]
            if out: said = [("with the memory: " if memory else "") + str(out[0])[:170]]; break
        mine = []
        try:
            c = Cover(t, m)
            c.idle = {}
            c.run(lambda *a, **k: None)
            mine = c.faults
        except Exception as x: mine = [f"{type(x).__name__} {x}"]
        n += name != "none"
        missed += name != "none" and not said
        print(f"{'as it is' if name == 'none' else 'refused ' if said else 'ACCEPTED'} {name} ({(FAULTS[name].__doc__ if name != 'none' else what)}; {what}) {time.process_time() - t0:.0f} s\n      check_chip: {said[0] if said else 'accepted'}\n      cover_chip: {str(mine[0])[:170] if mine else 'nothing'}", flush=True)
    print(f"{model}, {waves} waves, {layers} layers: {n} faults planted, {n - missed} refused by check_chip.py, {missed} accepted")
    return 0


if __name__ == "__main__": raise SystemExit(main(sys.argv[1:]))
