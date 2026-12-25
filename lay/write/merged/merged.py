#!/usr/bin/env python3
"""merged.py <run>: registers that the synthesis makes one of, because they get the same from the same clock and reset. One of the two may be a register that somebody
has put at a pin for the way; then the pin hangs on a register far away. Compares the design as it was read with the design after "opt": names on the same flip-flop."""
import collections, json, re, subprocess, sys
from pathlib import Path
S = Path(__file__).resolve().parents[3]; H = S / "lay/write/merged"; sys.path.insert(0, str(S / "lay/flow"))
import lay  # noqa: E402
run = sys.argv[1]; b = re.sub(r"_asap7_.*", "", run); FF = "t:$dff t:$adff t:$dffe t:$adffe t:$aldff t:$sdff t:$sdffe t:$sdffce t:$aldffe"
(H / "s.ys").write_text(f"""read_rtlil /work/results/asap7/{b}/base/1_1_yosys_canonicalize.rtlil
hierarchy -top {b}
proc
setattr -mod -unset keep_hierarchy *
flatten
opt_expr
opt_clean
memory -nomap
memory_map
simplemap {FF}
opt_clean
write_json /m/a.json
opt -full
opt_dff
opt -full
write_json /m/b.json
""")
subprocess.run(["docker", "run", "--rm", "--name", "write_merged", "--memory", "2000m", "--cpu-shares", "16384", "-v", f"{lay.RUNS / run}/results:/work/results:ro", "-v", f"{H}:/m", lay.IMAGE,
                "bash", "-c", "/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys -q /m/s.ys"], check=True)


def flops(f):
    m = json.load(open(H / f))["modules"][b]; q = {c["connections"]["Q"][0]: n for n, c in m["cells"].items() if re.match(r"\$_\w*DFF", c["type"])}; out = {}
    for n, w in m["netnames"].items():
        if n.startswith("$"): continue
        for i, x in enumerate(w["bits"]):
            if x in q: out[f"{n}[{i}]" if len(w["bits"]) > 1 else n] = q[x]
    return out, m


a, _ = flops("a.json"); c, m = flops("b.json"); groups = collections.defaultdict(lambda: collections.defaultdict(list))
for n, ff in c.items():
    if n in a: groups[ff][a[n]].append(n)
pins = {f"{p}[{i}]" if len(w["bits"]) > 1 else p for p, w in m["ports"].items() if w["direction"] == "output" for i in range(len(w["bits"]))}
seen = collections.Counter(); first = {}
for ff, g in groups.items():
    if len(g) < 2: continue
    names = [min(v, key=len) for v in g.values()]; at = [n for v in g.values() for n in v if n in pins]
    k = tuple(sorted(re.sub(r"\[\d+\]", "[]", n) for n in names)); seen[k] += 1; first.setdefault(k, (names, at))
print(len(set(a.values())), "flip-flops read,", len(set(c.values())), "left;", sum(seen.values()), "groups merged")
for k, n in seen.most_common(): print(f"{n:5}  {' = '.join(first[k][0])}{'   PIN ' + ' '.join(first[k][1][:2]) if first[k][1] else ''}")
for f in ("a.json", "b.json"): (H / f).unlink()
