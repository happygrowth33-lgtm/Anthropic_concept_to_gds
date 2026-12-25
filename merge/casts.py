#!/usr/bin/env python3
"""Indexes that are a cast of a sum or a difference: x[2'(i + k)]. With int variables the synthesis keeps the sign and reads another bit than the simulator.
  casts.py [folder]      lists every place, and what the operands are (int variables make it wrong)"""
import re, sys
from pathlib import Path
R = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent / "repo/rtl"); n = 0
for p in sorted(R.rglob("*.sv")):
    t = re.sub(r"/\*.*?\*/|//[^\n]*", lambda m: re.sub(r"[^\n]", " ", m[0]), p.read_text(), flags=re.S)
    ints = set(re.findall(r"\bint\s+(?:unsigned\s+)?(\w+)", t)) | set(re.findall(r"\bgenvar\s+(\w+)", t))
    for m in re.finditer(r"\[\s*((?:\w+|\([^()]*\))\s*'\s*)\(", t):
        i = m.end(); d = 1
        while d: d += {"(": 1, ")": -1}.get(t[i], 0); i += 1
        body = t[m.end():i - 1]
        if not re.search(r"[-+*/%]", re.sub(r"\[[^\]]*\]", "", body)): continue
        used = sorted(set(re.findall(r"\b[A-Za-z_]\w*\b", body)) & ints)
        n += 1; print(f"{p.relative_to(R)}:{t[:m.start()].count(chr(10)) + 1}: [{m[1].strip()}({body})] ints: {' '.join(used) or '-'}")
print(n, "places")
