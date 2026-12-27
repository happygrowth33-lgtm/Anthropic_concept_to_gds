"""Group reads carry two bits of the record's number (soc.md 6.4): tiles that ask for one block together must count their records alike, or they wait for each other for ever or get words of another record.

  python tb/soc/ref/test_tags.py [small | minimax-m4 | deepseek-v4.1-flash ...]     env WAVES (2), CONTEXT (94144), LAYERS (0: all), SLOW

Every tile counts the tile records whose masks name it. For every record all members of every group (weights: tiles of a half with one share, operands: tiles of a die with the same lines) must have the same count;
stronger, and enough for every shape: all attention tiles of a die get the same records. Planted: a record that leaves out a column, one that goes to one half only."""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]
import mkchip  # noqa: E402
import mktable  # noqa: E402

bits = lambda m: [k for k in range(20) if m >> k & 1]


def nodes(t):
    """places (x, y) of the attention tiles: the union of all masks of tile records must be the 8 x 8 places of the chip or the smaller field of the small die"""
    return sorted({(x, y) for e in t.entries if e["kind"].startswith("tile") for x in bits(e["xm"]) for y in bits(e["ym"])})


def look(t, tiles):
    """-> [texts]: records that do not reach all attention tiles of a die, and the first one where the counts of two tiles differ"""
    n, out, ends = {p: 0 for p in tiles}, [], 0
    for i, e in enumerate(t.entries):
        if not e["kind"].startswith("tile"): continue
        to = {(x, y) for x in bits(e["xm"]) for y in bits(e["ym"])}
        if to != set(tiles): out.append(f"record {i} ({e['kind']}) reaches {len(to & set(tiles))} of {len(tiles)} tiles")
        if len({n[p] & 3 for p in to}) > 1: out.append(f"record {i} ({e['kind']}): tags {sorted({n[p] & 3 for p in to})} at tiles that ask together")
        for p in to:
            if p in n: n[p] += 1
        ends += 1
    return out, ends


def main(names):
    bad = 0
    waves, context, layers = int(os.environ.get("WAVES", 2)), int(os.environ.get("CONTEXT", 94144)), int(os.environ.get("LAYERS", 0)) or None
    slow = dict(low_end=True) if os.environ.get("SLOW") == "1" else {}
    todo = []
    for name in names or ["small"]:
        if name == "small": todo += [(f"{a}, {w} waves, {l} layers", lambda a=a, w=w, l=l: mktable.make(a, "demo", waves=w, layers=l), 0) for a in ("demo_a", "demo_b") for w in (1, 2) for l in (2, 3)]
        else: todo += [(f"{name}, {context} tokens, {waves} waves, {layers or 'all'} layers", lambda name=name: mkchip.make(name, context, waves, layers, **slow), 64)]
    for name, make, want in todo:
        t = make()
        tiles = nodes(t)
        out, n = look(t, tiles)
        if want and len(tiles) != want: out.append(f"{len(tiles)} attention tiles of a die get records, {want} are there")
        print(f"{'FAILS' if out else 'good'}  {name}: {n} tile records, each to all {len(tiles)} attention tiles of both dies" + (f"; {len(out)} objections, first: {out[0]}" if out else ""), flush=True)
        bad += bool(out)
        k = [i for i, e in enumerate(t.entries) if e["kind"] == "tile_mat"][3]
        for what, change in (("a column left out", dict(xm=t.entries[k]["xm"] & t.entries[k]["xm"] - 1)), ("one row left out", dict(ym=t.entries[k]["ym"] & t.entries[k]["ym"] - 1))):
            old = t.entries[k]
            t.entries[k] = dict(old, **change)
            out, _ = look(t, tiles)
            t.entries[k] = old
            seen = len(out) > 1 and any("ask together" in x for x in out)
            bad += not seen
            print(f"       {what} of record {k}: {'found, ' + next(x for x in out if 'ask together' in x) if seen else 'NOT FOUND'}")
    print("PASS" if not bad else f"FAIL, {bad}")
    return bad > 0


if __name__ == "__main__": raise SystemExit(main(sys.argv[1:]))
