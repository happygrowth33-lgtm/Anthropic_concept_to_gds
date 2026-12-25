"""same.py <a.v> <b.v>: are two netlists the same apart from the names that yosys has given (n<number>_)?
Every such name is replaced by a hash of all that defines it, down to registers and ports with names of the design. Equal sets of statements then mean equal logic."""
import hashlib, re, sys
sys.setrecursionlimit(200000)
import threading; threading.stack_size(512 << 20)
NAME = re.compile(r"\bn\d+_\b")
sha = lambda s: hashlib.sha256(s.encode()).hexdigest()[:24]

def statements(path):
    mods, body = {}, None
    lines = [l for l in open(path).read().splitlines() if not l.startswith("/*") and l.strip()]
    i = 0
    while i < len(lines):
        l = lines[i]
        if l.startswith("module "):
            name = l.split("(")[0].split(None, 1)[1].strip(); body = mods.setdefault(name, []); body.append(l); i += 1; continue
        if l.startswith("endmodule"): body = None; i += 1; continue
        j = i + 1                                                   # a statement: two spaces, everything deeper belongs to it, and its closing line
        while j < len(lines) and (lines[j].startswith("    ") or re.match(r"  (endfunction|end|\))", lines[j])): j += 1
        body.append("\n".join(lines[i:j])); i = j
    return mods

def canon(body):
    width, defs = {}, {}
    for k, s in enumerate(body):
        if (m := re.match(r"  (?:wire|reg)\s+((?:signed )?(?:\[\d+:\d+\] )?)(n\d+_)( \[.*\])?;", s)): width[m[2]] = m[1] + (m[3] or "")
    def names_defined(s):
        if s.startswith("  function"): return {re.search(r"(n\d+_);", s.splitlines()[0])[1]}
        if s.startswith("  assign"): return set(NAME.findall(s[9:].split(" = ")[0]))
        if s.startswith("  always") or s.startswith("  initial"): return {m[1] for m in re.finditer(r"(?:^|\) |else )\s*(n\d+_)(?:\[[^=]*?\])? <?= ", s, re.M)}
        if re.match(r"  (wire|reg|input|output)", s): return set()
        return set(NAME.findall(s))                                 # an instance
    for k, s in enumerate(body):
        for n in names_defined(s): defs.setdefault(n, []).append(k)
    memo, stack, cycles, loose = {}, set(), [0], set()
    def h(n):
        if n in memo: return memo[n]
        if n in stack: cycles[0] += 1; return "cycle"
        stack.add(n)
        if n not in defs: loose.add(n)
        r = sha(width.get(n, "function") + "|" + "|".join(sorted(sub(body[k], n) for k in defs.get(n, ()))))
        stack.discard(n); memo[n] = r
        return r
    def sub(s, own=None): return NAME.sub(lambda m: "SELF" if m[0] == own else h(m[0]), s)
    out = []
    for s in body:
        if re.match(r"  (wire|reg)\s+(?:signed )?(?:\[\d+:\d+\] )?n\d+_", s): continue
        out.append(sub(s))
    return sorted(out), len(defs), cycles[0], len(loose)

def main():
    a, b = statements(sys.argv[1]), statements(sys.argv[2]); ok = set(a) == set(b)
    for m in sorted(a):
        x, nx, cx, lx = canon(a[m]); y, ny, cy, ly = canon(b[m]) if m in b else ([], 0, 0, 0)
        same = x == y; ok &= same
        print(f"{m}: {len(x)} / {len(y)} statements, {nx} / {ny} given names, {cx} / {cy} in a circle, {lx} / {ly} without a definition: {'SAME' if same else 'DIFFERENT'}")
        if not same:
            from collections import Counter
            for s in list((Counter(x) - Counter(y)))[:3] + list((Counter(y) - Counter(x)))[:3]: print("   ", s[:200])
    print("same logic" if ok else "NOT the same")
    sys.exit(0 if ok else 1)
t = threading.Thread(target=main); t.start(); t.join()
