"""Count the wires between the parts of the strip, from Verilator's tree.   wires.py <tree.json> [out.json]
A net is a variable (or one element of a packed array) of hbf_base_die_ch or hbf_channel; its width comes from the port of the part it is connected to."""
import json, sys, collections, re
t = json.load(open(sys.argv[1]))
nodes = {}
def walk(n, f):
    if isinstance(n, dict):
        f(n)
        for v in n.values(): walk(v, f)
    elif isinstance(n, list):
        for v in n: walk(v, f)
def reg(n):
    if "addr" in n and "type" in n: nodes[n["addr"]] = n
walk(t, reg)
def width(d):
    n = nodes[d]; ty = n["type"]
    if ty == "BASICDTYPE":
        r = n.get("range")
        if r: a, b = map(int, r.split(":")); return abs(a - b) + 1
        return {"integer": 32, "int": 32, "byte": 8}.get(n.get("keyword"), 1)
    if ty in ("PACKARRAYDTYPE", "UNPACKARRAYDTYPE"):
        r = n.get("declRange") or n.get("range"); a, b = map(int, re.findall(r"-?\d+", r)[:2])
        return (abs(a - b) + 1) * width(n["refDTypep"] if n.get("refDTypep") not in (None, "UNLINKED") else n["childDTypep"])
    if ty in ("REFDTYPE", "ENUMDTYPE", "CONSTDTYPE", "TYPEDEF"): return width(n["refDTypep"] if n.get("refDTypep") not in (None, "UNLINKED") else n["dtypep"])
    if ty == "STRUCTDTYPE": return sum(width(m["dtypep"]) for m in n["membersp"])
    raise SystemExit(ty + " " + json.dumps(n)[:300])
mods = {m["name"]: m for m in t["modulesp"] if m["type"] == "MODULE"}
def cells(m):
    out = []
    walk(m.get("stmtsp", []), lambda n: out.append(n) if n["type"] == "CELL" else None) if True else None
    return out
def refs(e):
    r = []
    walk(e, lambda n: r.append((n["name"], n.get("access"))) if n.get("type") in ("VARREF", "VARXREF") else None)
    return r
def table(mod):
    res = {}
    for c in cells(mods[mod]):
        for p in c["pinsp"]:
            v = nodes.get(p["modVarp"])
            if v is None: continue
            try: w = width(v["dtypep"])
            except KeyError as e: w = -1
            res[(c["name"], p["name"])] = (v["direction"], w, sorted({r[0] for r in refs(p.get("exprp", []))}))
    return res
if __name__ == "__main__":
    names = [m for m in mods if m.startswith(("hbf_base_die_ch", "hbf_channel"))]
    out = {}
    for m in names:
        for (c, p), v in table(m).items(): out.setdefault(m, {}).setdefault(c, {})[p] = v
    json.dump(out, open(sys.argv[2], "w"), indent=0)
    for m in out:
        for c in out[m]:
            i = sum(v[1] for v in out[m][c].values() if v[0] == "INPUT"); o = sum(v[1] for v in out[m][c].values() if v[0] == "OUTPUT")
            print(m, c, "in", i, "out", o)
