"""Rule check of an ASAP7 GDS with the kit's own deck, unchanged, and a few rules of ours (drc_own.py) on our geometry engine (mdrc.py).

  python3 drc_asap7.py <gds> <report.json> [jobs]

KLayout needs about 80 processor minutes for a block of 85 x 85 um with the same rules, this about one. drc_prove.py shows
that both find the same places. The layout is cut into windows of 30 um that see 2 um beyond their edge (the longest
distance in these rules is 1.8 um); a marker counts in the window that holds its centre. ACTIVE.LUP.1 looks 30 um far and runs
over the whole block instead; there every transistor also gets its distance to the nearest well tap.

Hard macros of ours inside the block (names in MACROS) have a report of their own. A window that lies inside one of them
gets the rules from the macro's highest metal upwards; all rules again as soon as anything of this level stands below that.
"inside" names these macros with the number of their layout: judge.py wants the same number in the macro's own check.

A whole die: STEP="30 30.24" (um in x and y, multiples of its pitches) cuts it into windows of just this size, and windows with the same content, the
margin included, are checked once. "times": how many there are of each, their markers count as often. REGION="x1 y1 x2 y2" (um): only this part.

Written: the report with the number of markers of every rule, split by who drew the shapes under the marker, and beside it
<report>.lyrdb.gz for KLayout's marker browser. For a rule of a layer (first word of its name) shapes of that layer count:
  wires   one of them is a signal wire, a port or a via of the router
  power   otherwise, one of them is a wire of VDD or VSS or a via made for the power grid
  cells   all of them stand inside cells of the kit (or of a macro)
"""
import collections
import ctypes
import gzip
import json
import multiprocessing
import os
import resource
import sys
import time
from xml.sax.saxutils import escape

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mdrc          # noqa: E402

WINDOW, MARGIN = 30.0, 2.0
STEP, REGION = ([float(v) for v in os.environ.get(k, "").split()] for k in ("STEP", "REGION"))
METALS = (19, 20, 30, 40, 50, 60, 70, 80, 90)
STACK = (20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 96)            # M2 to M9, V9, pad
ROUTED = dict(M1=19, V1=21, M2=20, V2=25, M3=30, V3=35, M4=40, V4=45, M5=50, V5=55, M6=60, V6=65, M7=70, V7=75, M8=80, V8=85, M9=90, V9=95)


def box_of(kind, row):
    if kind == mdrc.PAIRS: x, y = row[0:4:2] + row[5:9:2], row[1:4:2] + row[6:10:2]
    elif kind == mdrc.QUADS: x, y = row[0:8:2], row[1:8:2]
    else: x, y = row[0:4:2], row[1:4:2]
    return min(x), min(y), max(x), max(y)


def text_of(kind, row, u):
    p = lambda i: f"{row[i] * u:.10g},{row[i + 1] * u:.10g}"
    if kind == mdrc.PAIRS: return f"edge-pair: ({p(0)};{p(2)})|({p(5)};{p(7)})"
    if kind == mdrc.EDGES: return f"edge: ({p(0)};{p(2)})"
    if kind == mdrc.QUADS: return f"polygon: ({p(0)};{p(2)};{p(4)};{p(6)})"
    return f"polygon: ({p(0)};{row[0] * u:.10g},{row[3] * u:.10g};{p(2)};{row[2] * u:.10g},{row[1] * u:.10g})"


def markers(layer):
    """One entry per marker: polygons of several rectangles and joined quads count once."""
    kind, seen = layer.kind(), {}
    for i, row in enumerate(layer.read()):
        key = row[4] if kind == mdrc.REGION else row[8] if kind == mdrc.QUADS else i
        b = box_of(kind, row); o = seen.get(key)
        seen[key] = (kind, row, b) if o is None else (kind, o[1], (min(o[2][0], b[0]), min(o[2][1], b[1]), max(o[2][2], b[2]), max(o[2][3], b[3])))
    return seen.values()


def start(gds):
    global DBU, RULES, OURS, PLACES, LAYERS
    DBU, RULES = mdrc.open_gds(gds), [mdrc.load_deck(), mdrc.load_deck(os.path.dirname(os.path.abspath(__file__)) + "/drc_own.py")]
    OURS = {n: p for n in os.environ.get("MACROS", "").split() for p in [mdrc.places(n)] if p[1]}
    PLACES = [(b, top) for _, boxes, top in OURS.values() for b in boxes]; d = mdrc.Deck(DBU, (0, 0, 1, 1), on_output=lambda *_: None)
    for r in RULES: r.drc(d)
    LAYERS = sorted(d.used)


def hide(on):
    for c, _, _ in OURS.values(): mdrc.E.gds_hide(c, on)


def upper(w):
    """The layers that are enough in the window w, None: all."""
    near = [(b, top) for b, top in PLACES if b[0] <= w[2] and b[2] >= w[0] and b[1] <= w[3] and b[3] >= w[1]]
    if len(near) != 1: return None
    (b, top), = near; keep = {n for n in STACK if n >= top}
    if b[0] > w[0] or b[1] > w[1] or b[2] < w[2] or b[3] < w[3]: return None
    hide(1); more = any(mdrc.Layer(None, mdrc.E.gds_layer(n, 0, *w)).count() for n in LAYERS if n not in keep); hide(0); return None if more else keep


def around(core): m = round(MARGIN / DBU); return core[0] - m, core[1] - m, core[2] + m, core[3] + m


def content(w):
    """The same number for windows with the same shapes."""
    keep = upper(w); some = [n for n in LAYERS if keep is None or n in keep]; o = (ctypes.c_uint64 * 2)()
    mdrc.E.gds_content((ctypes.c_int * len(some))(*some), len(some), *w, o); return keep and min(keep), w[2] - w[0], w[3] - w[1], o[0], o[1]


def window(core, times=1):
    """All rules but latch-up in one window; returns markers and the merged metal area inside the core as a proof of cover."""
    found, names, outer = [], {}, around(core)

    def out(layer, name):
        if name.startswith("ACTIVE.LUP"): return
        v = [(kind, row, b) for kind, row, b in markers(layer) if core[0] * 2 <= b[0] + b[2] < core[2] * 2 and core[1] * 2 <= b[1] + b[3] < core[3] * 2]
        if not v: return
        n = ROUTED.get(name.removeprefix("OWN.").split(".")[0])                        # an edge of a distance rule stands on one shape only: the other is up to 45 nm away
        who = mdrc.origins(n, outer, [b for _, _, b in v], round(0.045 / DBU) if layer.kind() == mdrc.EDGES and ".S." in name else 0) if n else [4] * len(v)
        found.extend((name, "wires" if w & 2 else "power" if w & 1 else "cells", times, text_of(kind, row, DBU)) for (kind, row, b), w in zip(v, who))

    only = upper(outer); d = mdrc.Deck(DBU, outer, on_output=out, only=only)
    for r in RULES: r.drc(d)
    names.update(d.text)
    area = [mdrc.E.region_area(l.h) for l in (mdrc.Layer(d, mdrc.E.gds_layer(n, 0, *core)) for n in METALS)]
    return found, names, area, only is not None


def latchup():
    """The rule itself instead of the deck's statement (which grows all transistors and looks whether a well tap touches the merged
    area): every transistor within 30 um of a tap of its well; and how far the farthest one is."""
    hide(1); d = mdrc.Deck(DBU); active, gate, nwell, nsel, psel = (d.input(n) for n in (11, 7, 1, 12, 13))
    mos, far, broken = active.interacting(gate), {}, 0
    for name, dev, tap in (("nmos", mos & nsel, (active & psel) - nwell), ("pmos", mos & psel, active & nsel & nwell)):
        lo, hi = 0, round(100 / DBU)
        while (hi - lo) * DBU > 0.05:                            # smallest growth of the taps that reaches every transistor
            mid = (lo + hi) // 2; lo, hi = (mid, hi) if dev.not_interacting(tap.sized(mid)).count() else (lo, mid)
        n = dev.not_interacting(tap.sized(round(30 / DBU))).count(); broken += n
        far[name] = dict(devices=dev.count(), taps=tap.count(), farthest_um=round(hi * DBU, 2) if tap.count() else None, beyond_30_um=n)
    hide(0); return far, broken


def one(job):
    return latchup() if job == "latchup" else window(*job)


def main(gds, report, jobs=1):
    t0, jobs = time.time(), int(jobs); start(gds); box = [round(v / DBU) for v in REGION] or mdrc.extent(); top = mdrc.E.gds_top().decode()
    def cut(a, b, k):
        n = max(1, round((b - a) * DBU / WINDOW)); return (list(range(a, b, round(STEP[k] / DBU))) if STEP else [a + (b - a) * i // n for i in range(n)]) + [b + 1]
    xs, ys = cut(box[0], box[2], 0), cut(box[1], box[3], 1)
    cores = [(x, y, x2, y2) for y, y2 in zip(ys, ys[1:]) for x, x2 in zip(xs, xs[1:])]
    whole = [mdrc.E.region_area(l.h) for l in (mdrc.Layer(None, mdrc.E.gds_layer(n, 0, *box)) for n in METALS)] if len(cores) < 200 else None
    found, text, seen, far, inside = [], {}, [0] * len(METALS), None, 0; assert sum((c[2] - c[0]) * (c[3] - c[1]) for c in cores) == (box[2] + 1 - box[0]) * (box[3] + 1 - box[1])
    times = dict.fromkeys(cores, 1)
    if STEP:
        first, times = {}, collections.Counter()
        for c in cores: times[first.setdefault(content(around(c)), c)] += 1
        print(f"{time.time() - t0:6.0f} s  {len(cores)} windows, {len(times)} different ones", flush=True)
    pool = multiprocessing.Pool(jobs, start, (gds,), maxtasksperchild=8) if jobs > 1 else None
    for k, r in enumerate(pool.imap_unordered(one, ["latchup", *times.items()]) if pool else map(one, ["latchup", *times.items()])):
        if len(r) == 2: far = r; continue
        found += r[0]; text.update(r[1]); seen = [p + q for p, q in zip(seen, r[2])]; inside += r[3]
        if k % 50 == 0 or k == len(times): print(f"{time.time() - t0:6.0f} s  window {k}/{len(times)}  {len(found)} markers", flush=True)
    assert STEP or whole in (None, seen), "the windows do not cover the block"
    by_rule, origin = collections.Counter(), collections.defaultdict(collections.Counter)
    for n, _, t, _ in found: by_rule[n] += t
    if far[1]: by_rule["ACTIVE.LUP.1"] = far[1]; origin["cells"]["ACTIVE.LUP.1"] = far[1]
    for n, o, t, _ in found: origin[o][n] += t
    out = dict(top=top, rules_checked=len(text), violations=sum(by_rule.values()), wires=sum(origin["wires"].values()), by_rule=dict(by_rule.most_common()),
               origin={o: dict(c.most_common()) for o, c in origin.items()}, latchup=far[0], windows=len(cores), different_windows=len(times), upper_metals_only=inside, inside={n: dict(placed=len(p[1]), layout=f"{mdrc.E.gds_mark(p[0]):016x}") for n, p in OURS.items()}, seconds=round(time.time() - t0),
               processor_seconds=round(sum(getattr(resource.getrusage(w), k) for w in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN) for k in ("ru_utime", "ru_stime"))), memory_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)
    json.dump(out, open(report, "w"), indent=1)
    with gzip.open(os.path.splitext(report)[0] + ".lyrdb.gz", "wt") as f:
        f.write(f'<?xml version="1.0" encoding="utf-8"?>\n<report-database>\n <description>kit deck on mdrc</description>\n <top-cell>{top}</top-cell>\n <categories>\n')
        for n in sorted(by_rule): f.write(f"  <category><name>{n}</name><description>{escape(text.get(n, ''))}</description></category>\n")
        f.write(f" </categories>\n <cells><cell><name>{top}</name></cell></cells>\n <items>\n")
        for n, o, k, t in found: f.write(f"  <item><category>'{n}'</category><cell>{top}</cell><comment>{o}{f', {k} times' if k > 1 else ''}</comment><values><value>{t}</value></values></item>\n")
        f.write(" </items>\n</report-database>\n")
    print(json.dumps(out))


if __name__ == "__main__":
    main(*sys.argv[1:])
