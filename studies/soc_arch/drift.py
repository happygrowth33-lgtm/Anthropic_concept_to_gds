"""How far may the phase of two neighbours move after the start, for other lengths of the crossing (function of the network study)."""
import sys, io, contextlib
sys.dont_write_bytecode = True
sys.path.insert(0, "$S/work_soc_noc")
import noc
for d, st in ((4, 2), (5, 2), (6, 2), (6, 3), (7, 3), (8, 3), (8, 4)):
    s = 0
    while s < 6000 and min(noc.meso(d, st, s + 20)[:2]) >= 0:
        s += 20
    lo, hi, wait = noc.meso(d, st, 0)
    print(d, "words, start after", st, "registers: swing", s, "ps, early", round(lo), "late", round(hi), "cycles", round(wait, 2))
T, bot, top = 1.23, 2.19, 3.31
for name, own in (("neighbours in a column", T), ("neighbours in a row, farthest tile, trunk through row 8", 6 * T + bot), ("the same, second trunk row under the channel between rows 7 and 6: branches there", 6 * T), ("HBM port row 0", 6 * T + bot + .5)):
    print(name, round(2 * .1 * (noc.TREE + own * noc.PS_MM)), "ps")
