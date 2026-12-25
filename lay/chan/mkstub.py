"""Header of a module as a black box for the trial of the strip: mkstub.py <file.sv> [text to remove by regular expression ...] -- [port lines to add]"""
import re, sys
t = open(sys.argv[1]).read(); cut = sys.argv.index("--") if "--" in sys.argv else len(sys.argv)
m = re.search(r"^module.*?^\s*\);", t, re.S | re.M)
h = re.sub(r"//[^\n]*", "", m[0])
for r in sys.argv[2:cut]:
    h, n = re.subn(r, "", h)
    assert n, r
add = sys.argv[cut + 1:]
if add: h = re.sub(r"\s*\);$", ",\n    " + ",\n    ".join(add) + "\n);", h)
print("`default_nettype none\n" + re.sub(r"\n\s*\n+", "\n", h) + "\nendmodule\n`default_nettype wire")
