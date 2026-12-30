"""Build an audited set of dbWire operations from the original and C3 full DEFs."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import re
import sys

if not __debug__:
    raise RuntimeError("Run with assertions enabled")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trial import TRIMS

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def nets(path):
    with path.open() as f:
        for line in f:
            if line.startswith("NETS "):
                assert line == "NETS 29430 ;\n"
                break
        body = []
        for line in f:
            if line == "END NETS\n":
                assert not body
                return
            if not body:
                assert line.startswith("    - "), line
                name = line.split()[1]
            body.append(line)
            if line.rstrip().endswith(";"):
                yield name, "".join(body)
                body = []
    raise ValueError("Unterminated NETS")

def primitive(line):
    s = line.removesuffix(";").strip().split()
    if s[:2] == ["+", "ROUTED"]:
        s[:2] = ["NEW"]
    assert s[0] == "NEW" and re.fullmatch(r"M[1-9]", s[1]) and s[2] == "(", s
    m, x, y = s[1], int(s[3]), int(s[4])
    k = s.index(")")
    assert k in (5, 6)
    ext1 = int(s[5]) if k == 6 else ""
    rest = s[k+1:]
    if rest[0] == "(":
        assert len(rest) in (4, 5) and rest[-1] == ")"
        a = x if rest[1] == "*" else int(rest[1])
        b = y if rest[2] == "*" else int(rest[2])
        assert x == a or y == b
        return m, x, y, "wire", a, b, ext1, int(rest[3]) if len(rest)==5 else ""
    assert ext1 == "", line
    if rest[0] == "RECT":
        assert len(rest) == 7 and rest[1] == "(" and rest[-1] == ")"
        return m, x, y, "patch", *map(int, rest[2:6])
    assert len(rest) == 1 and re.fullmatch(r"VIA[1-9][1-9]", rest[0]), line
    return m, x, y, "via", rest[0], "", "", ""

def main(original, trial, dest):
    changes = {}
    trims = {n: (x, y) for n, x, y in TRIMS}
    counts = collections.Counter()
    rows = []
    total = 0
    for (name, before), (n, after) in zip(nets(original), nets(trial), strict=True):
        total += 1
        assert name == n
        if before == after:
            continue
        key = name.replace("\\", "")
        assert key not in changes
        start, old = before.split("      + ROUTED ")
        start2, new = after.split("      + ROUTED ")
        assert start == start2
        use = re.search(r"\+ USE (SIGNAL|CLOCK)\b", start)[1]
        old = "      + ROUTED " + old.removesuffix(" ;\n")
        new = "      + ROUTED " + new.removesuffix(" ;\n")
        mode = "append"
        if key in trims:
            x, y = trims[key]
            label = f"NEW M4 ( {x} {y} ) RECT ( 20 -12 53 12 )"
            assert old.count(label)==1
            old = old.replace(label, label.replace("53 12 )","52 12 )"))
            mode = "replace"
        assert new.startswith(old)
        added = new[len(old):].strip().splitlines()
        for line in added:
            assert primitive(line)[3] == "patch"
        assert added or mode=="replace"
        counts[use] += 1
        counts["new_rect"] += len(added)
        counts[mode] += 1
        changes[key] = dict(raw=name, use=use, mode=mode, additions=len(added))
        for line in (new.splitlines() if mode=="replace" else added):
            op = primitive(line)
            counts[op[3]] += 1
            rows.append("\t".join(map(str,(name, key, use, mode, *op))))
    assert total == 29430 and set(trims) <= changes.keys()
    assert (counts["new_rect"],counts["CLOCK"],counts["SIGNAL"],counts["replace"])==(511,3,450,2)
    (dest/"ops.tsv").write_text("\n".join(rows)+"\n")
    obj = dict(original=digest(original), proposed=digest(trial), ops=digest(dest/"ops.tsv"),
               nets=total, counts=dict(counts), edits=changes)
    (dest/"edits.json").write_text(json.dumps(obj, indent=1)+"\n")
    print(counts, "clocks", [n for n,d in changes.items() if d["use"]=="CLOCK"])

if __name__=="__main__":
    main(*map(Path,sys.argv[1:]))
