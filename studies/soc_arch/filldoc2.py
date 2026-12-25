"""Second change for tools/filldoc.py: packages with one FP4 tile per flash channel, and what the flash waits for in a step. python3 filldoc2.py FILE (changed in place)."""
import sys
from pathlib import Path
p = Path(sys.argv[1])
s = p.read_text()
for a, b in [
    ('''end=f"{r['end_ms']:.1f}", writes=f"{r['writes_ms']:.1f}", ''',
     '''end=f"{r['end_ms']:.1f}", first=f"{r['wait_first_ms']:.1f}", later=f"{r['wait_later_ms']:.1f}", writes=f"{r['wait_writes_ms']:.1f} ms" if r["wait_writes_ms"] >= 0.05 else "–", '''),
    ('big = both(hbf=6, hbm=6, f8=1.0) ',
     'one6, one8 = (both(hbf=h, hbm=12 - h, expert_tiles=1, f8=f, n=n) for h, f, n in ((6, 2.22, 128), (8, 1.78, 64)))\nbig = both(hbf=6, hbm=6, f8=1.0) '),
    ('    line("6 HBF, 6 HBM4, 1 PFLOPS", *big)])\n',
     '    line("6 HBF, 6 HBM4, 1 PFLOPS", *big),\n    line("6 HBF, 6 HBM4, 2.2 PFLOPS, one FP4 tile per channel", *one6),\n    line("8 HBF, 4 HBM4, 1.8 PFLOPS, one FP4 tile per channel, 64 requests", *one8)])\n'),
    ('assert not any(r["fails"] for r in both() + big), "a configuration of the table has no place"\n',
     'assert not any(r["fails"] for r in both() + big + one6 + one8), "a configuration of the table has no place"\n'
     '# the same in the exact model, experts pinned in spare HBM: the base and the packages with one FP4 tile per channel, 128 and 64 requests\n'
     'for name, kw in dict(base=dict(), one6=dict(hbf=6, hbm=6, expert_tiles=1, f8=2.22), one8=dict(hbf=8, hbm=4, expert_tiles=1, f8=1.78)).items():\n'
     '    for n in (64, 128) if name != "one8" else (64,):\n'
     '        F |= {f"real.{name}.{n}.{k}": f"{r[\'real_tok_s_user\']:.1f}" for k, r in zip("mv", both(**kw, n=n, split=1))}\n')]:
    assert s.count(a) == 1, (s.count(a), a[:80])
    s = s.replace(a, b)
p.write_text(s)
