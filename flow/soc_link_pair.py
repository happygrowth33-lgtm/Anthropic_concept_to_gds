#!/usr/bin/env python3
"""Two soc_trial tiles that touch, one turned by 180 degrees: netlist, extracted wires and the names that the timing script needs.

  python flow/soc_link_pair.py <folder with tile.net and tile.spef of soc_link_dump.tcl>

Every wire of the link consists of two pieces, one in each tile, that meet at the edge: here they become one net with the resistors and capacitors of both.
All names are replaced by short ones (a: first tile, b: second; i<n>_a a cell, n<n>_a a net), because no two tools write brackets and slashes the same way."""
import re
import sys
from pathlib import Path

d = Path(sys.argv[1])
nets, insts, cur = {}, {}, None                             # net -> list of (cell or "port", pin, direction); cell -> kind
for line in (d / "tile.net").read_text().splitlines():
    w = line.split()
    if w[0] == "net": cur = nets.setdefault(w[1], [])
    elif w[0] == "inst": insts[w[1]] = w[2]
    else: cur.append(tuple(w))
ni = {n: k for k, n in enumerate(nets)}
ii = {n: k for k, n in enumerate(insts)}
ports = {p[1]: (n, p[2]) for n, l in nets.items() for p in l if p[0] == "port"}
link = {p for p in ports if re.match(r"l[io]_", p)}
mate = {p: ("li" if p.startswith("lo") else "lo") + p[2:] for p in link}
assert all(m in ports for m in mate.values())
width = {}
for p in ports:
    m = re.match(r"(.*)\[(\d+)\]$", p)
    if m: width[m[1]] = max(width.get(m[1], 0), int(m[2]) + 1)

plain = lambda p: re.sub(r"[\[\]]", "_", p).strip("_")
def wire(net, t):
    """name in the pair of a net of tile t"""
    p = next((x[1] for x in nets[net] if x[0] == "port"), None)
    if p in link:                                           # one net for both tiles, named after the sender
        s, q = (t, p) if p.startswith("lo") else ("ab"[t == "a"], mate[p])
        return f"w{ni[ports[q][0]]}_{s}"
    return f"{plain(p)}_{t}" if p else f"n{ni[net]}_{t}"

top = [p for p in ports if p not in link]                   # clk, rst_ni, start, stat: one set for each tile
v = ["module pair (" + ", ".join(f"{plain(p)}_{t}" for t in "ab" for p in top) + ");"]
v += [f"  {'input' if ports[p][1] == 'INPUT' else 'output'} {plain(p)}_{t};" for t in "ab" for p in top]
v += [f"  wire {x};" for x in sorted({wire(n, t) for t in "ab" for n in nets} - {f"{plain(p)}_{t}" for t in "ab" for p in top})]
v += [f"  assign {plain(p)}_{t} = {wire(ports[p][0], t)};" for t in "ab" for p in top if wire(ports[p][0], t) != f"{plain(p)}_{t}"]      # two ports on one net
pins = {}
for n, l in nets.items():
    for i, pin, _ in l:
        if i != "port": pins.setdefault(i, []).append((pin, n))
skip = re.compile(r"TAPCELL|FILLER|DECAP|TIE")
for t in "ab":
    v += [f"  {k} i{ii[i]}_{t} (" + ", ".join(f".{p}({wire(n, t)})" for p, n in pins.get(i, [])) + ");" for i, k in insts.items() if i in pins or not skip.search(k)]
(d / "pair.v").write_text("\n".join(v) + "\nendmodule\n")

# ---- wires
def with_map(text):
    """the estimate of the global routes writes full names: give them numbers, as the extraction does"""
    ids, part, lines = {}, "", []
    def num(tok):
        name, sep, sub = tok.replace("\\", "").rpartition(":") if ":" in tok else (tok.replace("\\", ""), "", "")
        return f"*{ids.setdefault(name, len(ids) + 1)}{sep}{sub}"
    head, body = text[:text.index("*PORTS")], text[text.index("*D_NET"):]
    for line in body.splitlines():
        w = line.split()
        if not w: continue
        if w[0] == "*D_NET": line = f"*D_NET {num(w[1])} {w[2]}"
        elif w[0] in ("*CONN", "*CAP", "*RES", "*END"): part = w[0]
        elif part == "*CONN": line = " ".join([w[0], num(w[1])] + w[2:])
        else: line = " ".join([w[0]] + [num(x) for x in w[1:-1]] + [w[-1]])
        lines.append(line)
    return head + "*NAME_MAP\n" + "\n".join(f"*{v} {k}" for k, v in ids.items()) + "\n\n" + "\n".join(lines) + "\n"
text = (d / "tile.spef").read_text()
if "*NAME_MAP" not in text: text = with_map(text)
head, body = text.split("*NAME_MAP", 1)
names = body[:re.search(r"^\*(PORTS|D_NET)\b", body, re.M).start()]        # and no further: the list of the ports looks the same ("*1 I")
names = {m[1]: m[2].replace("\\", "") for m in re.finditer(r"^\*(\d+) (\S+)$", names, re.M)}
unit = "\n".join(x for x in head.splitlines() if re.match(r"\*(T|C|R|L)_UNIT", x))
def node(tok, t, port_node):
    """*12:3 or *12:A or *12 (a port) -> name in the pair"""
    m = re.match(r"\*(\d+)(?::(\S+))?$", tok)
    n, sub = names[m[1]], m[2]
    if n in insts and sub and not sub.isdigit(): return f"i{ii[n]}_{t}:{sub}"
    if sub is None or n not in nets:                        # a port: the place where both pieces meet
        q = n if n in ports else None
        net = ports[q][0]
        return f"{wire(net, t)}:{port_node}" if q in link else f"{plain(q)}_{t}"
    return f"{wire(n, t)}:{int(sub) + (500000 if t == 'b' else 0)}"
known = lambda tok: (lambda n: n in nets or n in insts or n in ports)(names.get(re.match(r"\*(\d+)", tok)[1]))
joined, seen = {}, set()
for t in "ab":
    for m in re.finditer(r"^\*D_NET \*(\d+) (\S+)\n(.*?)^\*END", body, re.M | re.S):
        n = names[m[1]]
        if n not in nets: continue
        conn, cap, res, part = [], [], [], None
        for line in m[3].splitlines():
            w = line.split()
            if not w: continue
            if w[0] in ("*CONN", "*CAP", "*RES"): part = w[0]
            elif part == "*CONN":
                if w[0] == "*P":
                    q = names[re.match(r"\*(\d+)", w[1])[1]]
                    if q not in link: conn.append(f"*P {plain(q)}_{t} {w[2]}")
                elif w[0] == "*I": conn.append(f"*I {node(w[1], t, 0)} {w[2]}")
            elif part == "*CAP": cap.append([node(x, t, 999999) for x in w[1:-1] if known(x)] + [w[-1]])     # the other side of a capacitor may be a supply: ground
            elif part == "*RES": res.append([node(x, t, 999999) for x in w[1:-1]] + [w[-1]])
        j = joined.setdefault(wire(n, t), [0.0, [], [], []])
        j[0] += float(m[2]); j[1] += conn; j[2] += cap; j[3] += res
        if res: seen.add((n, t))
bare = [(n, t) for t in "ab" for n, l in nets.items() if len(l) > 1 and (n, t) not in seen]       # a wire that is missing would only look fast
assert not bare, f"{len(bare)} nets have no wires in tile.spef, for example {bare[:3]}"
out = ['*SPEF "ieee 1481-1999"', '*DESIGN "pair"', '*DATE "-"', '*VENDOR "-"', '*PROGRAM "soc_link_pair"', '*VERSION "1"', '*DESIGN_FLOW ""', "*DIVIDER /", "*DELIMITER :", "*BUS_DELIMITER []", unit, ""]
for n, (c, conn, cap, res) in joined.items():
    out += [f"*D_NET {n} {c:.6g}", "*CONN", *conn, "*CAP"] + [f"{k + 1} {' '.join(x)}" for k, x in enumerate(cap)] + ["*RES"] + [f"{k + 1} {' '.join(x)}" for k, x in enumerate(res)] + ["*END", ""]
(d / "pair.spef").write_text("\n".join(out))

# ---- names for the timing script
drv = lambda net, t: next(f"i{ii[i]}_{t}/{p}" for i, p, io in nets[net] if i != "port" and io == "OUTPUT")
def begin(net):
    """back along the repeaters to the cell that starts the wire"""
    while True:
        i, p = next((i, p) for i, p, io in nets[net] if i != "port" and io == "OUTPUT")
        if not i.startswith("rep_"): return i, p
        net = next(n for q, n in pins[i] if q == "A")
with open(d / "pair.tcl", "w") as f:
    for t in "ab":
        i, p = begin(ports["lo_clk"][0])
        f.write(f"set lo_clk_{t} i{ii[i]}_{t}/{p}\n")
        f.write(f"set wires_{t} {{" + " ".join(f"{{{q} {drv(ports[q][0], t)}}}" for q in sorted(link) if q.startswith("lo") and q != "lo_clk") + "}\n")
        f.write(f"set clk_wire_{t} {drv(ports['lo_clk'][0], t)}\n")
        run = [i for i in insts if re.search(r"u_run/meta", i)]
        f.write(f"set run_{t} {{" + " ".join(f"i{ii[i]}_{t}/D" for i in run) + "}\n")
        rise = [i for i, k in insts.items() if re.search(r"u_clk.*rise", i) and k.startswith("DFF")]
        assert len(rise) == 1, rise
        f.write(f"set rise_{t} i{ii[rise[0]]}_{t}\n")
print(f"{len(link) // 2} wires each way, {len(insts)} cells and {len(nets)} nets in a tile, {len(joined)} nets with wires in the pair")
