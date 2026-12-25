"""Breaks lines of more than 160 characters of a Python file inside brackets, at the outermost place that fits; checks that the file means the same."""
import ast, io, sys, tokenize
from pathlib import Path
LIM = 160
for name in sys.argv[1:]:
    p = Path(name); old = p.read_text(); text = old; stuck = set()
    for _ in range(300):
        lines = text.splitlines(keepends=True)
        long = [i for i, l in enumerate(lines) if len(l.rstrip("\n")) > LIM and l not in stuck]
        if not long: break
        i = long[0]
        stack, cand = [], []
        for t in tokenize.generate_tokens(io.StringIO(text).readline):
            if t.start[0] > i + 1: break
            here = t.start[0] == i + 1
            if t.type == tokenize.OP and t.string in "([{": stack.append(t.end)
            elif t.type == tokenize.OP and t.string in ")]}": stack.pop()
            elif here and stack and t.type == tokenize.OP and t.string == "," and 70 < t.end[1] <= LIM: cand.append((len(stack), -t.end[1], t.end[1], stack[-1]))
            elif here and stack and 70 < t.start[1] <= LIM and (t.string in ("+",) and t.type == tokenize.OP or t.type == tokenize.NAME and t.string in ("and", "or", "for", "if")):
                cand.append((len(stack) + 0.5, -t.start[1], t.start[1], stack[-1]))
        cand = [c for c in cand if lines[i][c[2]:].strip() and not lines[i][c[2]:].strip().startswith("#")]
        if not cand: stuck.add(lines[i]); continue
        _, _, col, (r, c) = min(cand)
        ind = c if r == i + 1 else len(lines[i]) - len(lines[i].lstrip())
        lines[i] = lines[i][:col].rstrip() + "\n" + " " * ind + lines[i][col:].lstrip()
        text = "".join(lines)
    assert ast.dump(ast.parse(old)) == ast.dump(ast.parse(text)), name
    p.write_text(text)
    print(p.name, [i + 1 for i, l in enumerate(text.splitlines()) if len(l) > LIM])
