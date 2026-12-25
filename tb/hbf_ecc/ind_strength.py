#!/usr/bin/env python3
"""Second calculation of the strength of the code, and results/ecc_strength.json held against it.

  python tb/hbf_ecc/ind_strength.py        writes results/ecc_ind_strength.json; exit code 1 on a difference

All exact (integers and fractions). A word is lost when 7 or more of its 573 cells c[572:0] are wrong;
strength.py takes 1 minus the lower part of the binomial, here the upper tail is summed term by term.
Then what strength.py does not ask: how much hangs on the definition of UBER (lost words per bit read, or
the wrong cells in them), how often a word is wrong without a flag, and how often a word of an erased
page is not seen as erased (two of its three marker cells wrong, or more than 8 zeros).
"""
import json
import math
import sys
from fractions import Fraction as F
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[2] / "results"
CELLS, T, K, PER_PAGE = 573, 6, 512, 64


def tail(n, least, p):
    """P(at least `least` of n cells wrong)."""
    a, b = p.numerator, p.denominator
    return F(sum(math.comb(n, k) * a**k * (b - a) ** (n - k) for k in range(least, n + 1)), b**n)


def page(word):
    return 1 - (1 - word) ** PER_PAGE


def wrong_cells(p):
    """Share of the cells that are wrong and stand in a lost word."""
    a, b = p.numerator, p.denominator
    return F(sum(k * math.comb(CELLS, k) * a**k * (b - a) ** (CELLS - k) for k in range(T + 1, CELLS + 1)), CELLS * b**CELLS)


def largest(rate, limit):
    """Largest p in steps of 1e-12 with rate(p) <= limit; rate rises with p."""
    lo, hi = 10**6, 10**10
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if rate(F(mid, 10**12)) <= limit else (lo, mid)
    return lo / 1e12


def miscorrected(w):
    """Even words at least 14 away are code words with probability 2^-60: those within 6 cells of w wrong ones."""
    n = 0
    for j in range(T + 1):
        for back in range(min(w, j) + 1):
            if w + j - 2 * back >= 14 and (w + j) % 2 == 0:
                n += math.comb(w, back) * math.comb(CELLS - w, j - back)
    return n / 2**60


def main():
    theirs = json.loads((RESULTS / "ecc_strength.json").read_text())
    out, worst = {}, 0.0
    for row in theirs["table"]:
        p = F(str(row["raw_ber"]))
        word = tail(CELLS, T + 1, p)
        for name, mine in (("word_fail", word), ("page_fail", page(word)), ("uber", word / K)):
            worst = max(worst, abs(row[name] / float(mine) - 1))
    out["table"] = {"rows": len(theirs["table"]), "largest_relative_difference": worst}

    out["largest_raw_ber"] = {}
    for u, theirs_p in theirs["max_raw_ber_for_uber"].items():
        mine = largest(lambda p: tail(CELLS, T + 1, p) / K, F(u))
        out["largest_raw_ber"][u] = {"here": mine, "ecc_strength.json": theirs_p,
                                     "if_every_wrong_cell_of_a_lost_word_counts": largest(wrong_cells, F(u))}
        worst = max(worst, abs(theirs_p / mine - 1))
    p16 = F(str(out["largest_raw_ber"]["1e-16"]["here"]))
    word = tail(CELLS, T + 1, p16)
    silent = sum(float(math.comb(CELLS, w) * p16**w * (1 - p16) ** (CELLS - w)) * miscorrected(w) for w in range(8, 40))
    out["at_the_limit_for_1e-16"] = {"raw_ber": float(p16), "word_lost": float(word), "page_lost": float(page(word)),
                                     "word_wrong_without_a_flag": silent, "the_same_per_bit": silent / K}

    out["miscorrection"] = {str(w): miscorrected(w) for w in range(7, 25)}
    worst = max([worst] + [abs(theirs["miscorrection_theory"][w] - m) for w, m in out["miscorrection"].items()])

    out["erased_words"] = []
    for s in ("1e-5", "7.528e-5", "1e-4", "1e-3", "3e-3", "1e-2"):
        p = F(s)
        marks, zeros = 3 * p**2 * (1 - p) + p**3, tail(CELLS - 1, 9, p)
        missed = 1 - (1 - marks) * (1 - zeros)
        out["erased_words"].append({"raw_ber": float(p), "not_seen_as_erased": float(missed), "because_of_markers": float(marks),
                                    "because_of_zeros": float(zeros), "page_with_such_a_word": float(page(missed))})

    out["ok"] = worst < 1e-5
    (RESULTS / "ecc_ind_strength.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))
    sys.exit(not out["ok"])


main()
