#!/usr/bin/env python3
"""castidx.py <folder>...: every index or part select that contains a sized cast whose operand is signed.

A cast N'(x) keeps the sign of x (IEEE 1800, 6.24.1). With int / integer / signed / genvar operands only, the result is a
signed N-bit value: as an index its upper half is negative. Tools do not agree on what they do then."""
import re, sys
from pathlib import Path

def close(s, i):                                    # position behind the bracket that opens at i
    o, c = s[i], {'(': ')', '[': ']', '{': '}'}[s[i]]; d = 0
    for j in range(i, len(s)):
        if s[j] == o: d += 1
        elif s[j] == c:
            d -= 1
            if d == 0: return j + 1
    return len(s)

KEY = {'int', 'integer', 'signed', 'unsigned', 'logic'}
found = seen = 0
for root in sys.argv[1:]:
    for f in sorted(Path(root).rglob("*.sv")) + sorted(Path(root).rglob("*.v")):
        t = f.read_text(errors="replace")
        t2 = re.sub(r"//[^\n]*", lambda m: " " * len(m.group()), t)
        t2 = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group()), t2, flags=re.S)
        # names that are signed in this file
        sgn = set(re.findall(r"\b(?:int|integer|genvar)\s+(?:unsigned\s+)?(\w+)", t2)) - set(re.findall(r"\bint\s+unsigned\s+(\w+)", t2))
        for m in re.finditer(r"\b(?:int|integer)\s+(?!unsigned)([^;()]*);", t2):
            sgn |= set(re.findall(r"(?:^|,)\s*(\w+)", m.group(1)))
        sgn |= set(re.findall(r"\blogic\s+signed\s*(?:\[[^\]]*\])?\s*(\w+)", t2))
        par = set(re.findall(r"\b(?:parameter|localparam)\s+(?:int\s+)?(\w+)\s*=", t2)) | set(re.findall(r",\s*(?:parameter\s+)?(?:int\s+)?([A-Z]\w*)\s*=", t2))
        for m in re.finditer(r"(?<![\w'])(\d+|[A-Za-z_]\w*|\))'\(", t2):
            a = m.end() - 1; b = close(t2, a); inner = t2[a + 1:b - 1]
            if m.group(1) in ("signed", "unsigned"): continue
            seen += 1
            ids = [w for w in re.findall(r"(?<![\w'.$])[A-Za-z_]\w*", inner)]
            if re.search(r"\d+\s*'[hbdo]|\$unsigned|\{|\[|'\(", inner): continue        # one unsigned operand makes the sum unsigned; a select is unsigned
            vars_ = [w for w in ids if w not in par and not w.isupper() and w not in KEY]
            if not vars_ or not all(w in sgn for w in vars_): continue
            # is it inside an index?
            k, d = m.start(), 0; idx = False
            while k > 0:
                k -= 1
                if t2[k] in ")]}": d += 1
                elif t2[k] in "([{":
                    if d: d -= 1
                    else:
                        idx = t2[k] == '[' and k > 0 and re.match(r"[\w\])]", t2[k-1]) is not None
                        if idx or t2[k] in '{': break
                elif t2[k] in ";": break
            if idx:
                line = t2.count("\n", 0, m.start()) + 1; found += 1
                print(f"{f}:{line}: {t.splitlines()[line-1].strip()[:170]}")
print(f"{seen} casts looked at, {found} with a signed operand inside an index")
