"""Tile records as the product tables have them (tools/soc/mkchip.py): fields, addresses, waits and masks of the first layers of a model, for shape "chip" with 128 rows. Data are random, the records are real.

  python tb/soc/tile/real.py minimax-m4             prints the records that a tile gets"""
import json
import os
import sys
from pathlib import Path

import tile_ref as T

ROOT = Path(__file__).resolve().parents[3]
MODEL = {"m4": "minimax-m4", "v41": "deepseek-v4.1-flash"}


def table(model, context=114400, layers=2):
    """-> dict(records = [(kind, fields)], requests = [(base, fbase, cap)], q, context); kept in a file, because the tool needs some seconds"""
    keep = Path(os.environ.get("WORK", "/tmp")) / f"records_{model}_{context}_{layers}.json"
    if keep.exists():
        return json.loads(keep.read_text())
    sys.path[:0] = [str(ROOT / "tools/soc"), str(ROOT / "studies/soc_models")]
    import mkchip
    t = mkchip.make(MODEL.get(model, model), context, 1, layers)
    out = dict(records=[(e["kind"], {k: int(v) for k, v in e["f"].items() if k != "op"}) for e in t.entries if e["kind"].startswith("tile")], requests=[(r["base"], r["fbase"], r["cap"]) for r in t.reqs], q=t.q, context=t.context)
    keep.write_text(json.dumps(out))
    return out


def fill(m, model, first=0, count=12, beats=20000, blocks=128, kinds=None):
    """Puts real records into a Maker. Long matrices are cut: fewer outputs, everything else as it is. All data of one kind, because regions are used again."""
    t = table(model)
    g = m.g
    if first == 0 and not m.entries:
        for rho, (base, fbase, cap) in enumerate(t["requests"]):
            m.table[rho] = T.Request(base=base, len=t["context"] - int(g.integers(0, 3000)), live=1, fbase=fbase, cap=cap, acc=3)
        m.start = list(m.table)
    for kind, f in t["records"][first:first + count]:
        f = dict(f)
        if kind == "tile_mat" and (f["beats1"] + 1) * f["outs"] > beats:
            per = 256 if f["e4"] else 128
            f["outs"] = min(f["outs"], max(per, beats // (f["beats1"] + 1) // per * per))
        units = None
        if kind == "tile_att" and not T.is_error(m.z, T.Rec(kind, **f)):
            f["top"] = min(f["top"], blocks)
            j = T.plan(m.z, m.me, T.Rec(kind, **f), m.table)
            if not j.idle:
                units = [int(u) for u in g.permutation(-(-j.att["seen"] // 16))[:f["top"]]]
                units.sort()
        m.put(kind, f, 0, units=units, kinds=kinds or ("small", "small"), query="small")
    return m


if __name__ == "__main__":
    t = table(sys.argv[1])
    for i, (k, f) in enumerate(t["records"]):
        print(i, k, {n: v for n, v in f.items() if v and n not in ("add_xm", "add_ym", "add_far", "add_val")})
