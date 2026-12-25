"""cone.py <blif> <cell> ...: inputs of the logic in front of flip-flops, and who reads them."""
import re, sys
sys.dont_write_bytecode = True; sys.path.insert(0, "lay/sign/dev")
import lec_rtl
s = lec_rtl.Side(sys.argv[1])
for c in sys.argv[2:]:
    seen, stack, ends = set(), [c + "._.ff.D"], set()
    while stack:
        n = stack.pop()
        if n in seen: continue
        seen.add(n); g = s.at.get(n)
        if g is None: ends.add(n)
        else: stack += g[:-1]
    print(c, len(seen), sorted(ends)[:14], len(ends))
