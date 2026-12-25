"""Ports of the top module of a yosys netlist: python netports.py <netlist.v> <top>  ->  direction, width, name; sums at the end."""
import re, sys
t = open(sys.argv[1]).read(); top = sys.argv[2]
m = re.search(r"module\s+\\?%s\s*\(.*?endmodule" % re.escape(top), t, re.S)[0]
tot = {}
for d, a, b, n in re.findall(r"^\s*(input|output|inout)\s+(?:wire\s+|reg\s+)?(?:\[(\d+):(\d+)\]\s*)?(\\?\S+?)\s*;", m, re.M):
    w = abs(int(a) - int(b)) + 1 if a else 1
    tot[d] = tot.get(d, 0) + w; print(f"{d:6} {w:5} {n}")
print("sum", tot, sum(tot.values()))
