"""Turns the base of the ontology page from 2.5 into 1.78 PFLOPS: python3 base178.py FOLDER (its files are changed in place). Prints a line for every change."""
import re, sys
from pathlib import Path
root = Path(sys.argv[1])


def edit(name, pairs):
    p = root / name
    s = p.read_text()
    for a, b in pairs:
        assert s.count(a) == 1, (name, s.count(a), a[:80])
        s = s.replace(a, b)
        print(f"{name}:{s[:s.index(b)].count(chr(10)) + 1}: {b.strip()[:110]}")
    p.write_text(s)


p = root / "objects.toml"
lines = p.read_text().split("\n")
for i, x in enumerate(lines):
    if x.startswith("where = {") and (y := re.sub(r"\b(f8|f8_pflops) = 2\.5\b", r"\1 = 1.78", x)) != x:
        lines[i] = y
        print(f"objects.toml:{i + 1}: {y[:110]}")
p.write_text("\n".join(lines))
edit("page.py", [
    ("from package_model import MODELS, roof_points", "from package_model import F8, MODELS, roof_points"),
    ('== (4, 8, 2.5, 294)]', '== (4, 8, F8, 294)]'),
    ('== (k, 128, "2us", 294, 2.5, 0)', '== (k, 128, "2us", 294, F8, 0)'),
    ("# reason: HBF or HBM too small, or no room at the die edge", "# reason: HBF or HBM too small, no room at the die edge or on the compute dies"),
    ('f = f[:3] if f[:3] in ("HBF", "HBM") else "edge"', 'f = f[:3] if f[:3] in ("HBF", "HBM") else "area" if f == "compute die area" else "edge"'),
    ("repo=repo, roof=roof,", "repo=repo, f8=F8, roof=roof,"),
    ('TEXT = {"wire_pj": PJ_WIRE,', 'TEXT = {"f8": F8, "wire_pj": PJ_WIRE,')])
edit("page.html", [
    ("an effective 2.5 PFLOPS of FP8", "an effective [[f8:g]] PFLOPS of FP8"),
    ("kept only what fits the capacity and the length of the die edge", "kept only what fits the capacity, the length of the die edge and the area of the compute dies"),
    ("p[0]===4&&p[1]===8&&p[2]===2.5&&p[3]===128", "p[0]===4&&p[1]===8&&p[2]===D.f8&&p[3]===128"),
    ("because the die edge is too short, ", "because the die edge is too short, ${f(D.dropped.area||0)} because the blocks have no place on the compute dies, "),
    ("'4 HBF + 8 HBM4, FP8 as effective rate',2.5,", "'4 HBF + 8 HBM4, FP8 as effective rate',D.f8,")])
