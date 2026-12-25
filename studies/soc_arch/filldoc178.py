"""Turns the base of tools/filldoc.py from 2.5 into 1.78 PFLOPS: python3 filldoc178.py FILE (changed in place)."""
import sys
from pathlib import Path
p = Path(sys.argv[1])
s = p.read_text()
for a, b in [
    ('BASE = dict(hbf=4, hbm=8, f8=2.5, n=128, nand="2us", ctx=294, split=0)', 'BASE = dict(hbf=4, hbm=8, expert_tiles=2, f8=pm.F8, n=128, nand="2us", ctx=294, split=0)'),
    ('big, quick = both(hbf=6, hbm=6, f8=10.0), both(hbf=8, hbm=4, f8=5.0, n=64)\n', 'big = both(hbf=6, hbm=6, f8=1.0)                                                   # more FP8 has no place beside the expert tiles of six stacks\n'),
    ('    line("**Base: 4 HBF, 8 HBM4, 2.5 PFLOPS**", *both()),\n', '    line(f"**Base: 4 HBF, 8 HBM4, {BASE[\'f8\']} PFLOPS**", *both()),\n'),
    ('''    line("6 HBF, 6 HBM4, 10 PFLOPS", *big),
    line("8 HBF, 4 HBM4, 5 PFLOPS, 64 requests", *quick)])
u = sorted(100 * r["util"] for r in big + quick)
''', '''    line("6 HBF, 6 HBM4, 1 PFLOPS", *big)])
assert not any(r["fails"] for r in both() + big), "a configuration of the table has no place"
u = sorted(100 * r["util"] for r in big)
'''),
    ('num(max(r["interposer"] for r in big + quick))', 'num(max(r["interposer"] for r in big))')]:
    assert s.count(a) == 1, (s.count(a), a[:80])
    s = s.replace(a, b)
p.write_text(s)
