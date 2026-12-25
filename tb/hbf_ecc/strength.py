#!/usr/bin/env python3
"""Strength of the base-die ECC against the raw bit error rate p of the NAND cells.

  python tb/hbf_ecc/strength.py        writes results/ecc_strength.json

Cells fail independently with probability p. A 64-byte word is lost when 7 or more of its
573 cells c[572:0] are wrong (the marker cells do not matter for programmed data). Then
  P_word = P(Bin(573, p) >= 7),  P_page = 1 - (1 - P_word)^64 for a 4 KiB page,
  UBER   = P_word / 512, the usual convention: a lost word per user bit read.
All of it in exact integer arithmetic; p is a decimal fraction. Miscorrections: a word with
w >= 8 wrong cells is miscorrected when a code word lies within 6 of it. Estimate: every word of
even weight >= 14 (the minimum distance) is a code word with probability 2^-60, as in a random
code of the same size. A word at distance j from the w wrong cells that flips o of them back
has weight w + j - 2o, so
  P_mis(w) = sum over j <= 6 with j = w mod 2, and o with w + j - 2o >= 14, of
             C(w, o) C(573 - w, j - o) / 2^60
  P_mis(7) = 0, P_mis(8) = C(565, 6) / 2^60, P_mis(9) = C(564, 5) / 2^60,
  P_mis(w) -> (1 + C(573,2) + C(573,4) + C(573,6)) / 2^60 for large even w,
           -> (C(573,1) + C(573,3) + C(573,5)) / 2^60 for large odd w.
The simulated runs in results/ecc_stat.json (tb_ecc_stat, every answer checked by encoding
the decoded data again) are compared with these numbers.
"""
import json
import math
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
N, T, K, WORDS_PER_PAGE = 573, 6, 512, 64
RED = 60                                        # check bits: cosets of each parity = 2^60
TABLE = ["1e-6", "2e-6", "5e-6", "1e-5", "2e-5", "5e-5", "7.5e-5", "1e-4", "2e-4", "5e-4",
         "1e-3", "2e-3", "3e-3", "5e-3", "1e-2"]


def p_word(p):
    """P(at least T+1 of N cells wrong), exact for a rational p."""
    a, b = p.numerator, p.denominator
    ok = sum(math.comb(N, k) * a**k * (b - a)**(N - k) for k in range(T + 1))
    return Fraction(b**N - ok, b**N)


def p_page(pw):
    return 1 - (1 - pw)**WORDS_PER_PAGE


def p_weight(p, w):
    return math.comb(N, w) * p**w * (1 - p)**(N - w)


def p_mis(w):
    """Chance that a word with w wrong cells is miscorrected (random-code estimate, see above)."""
    if w <= T:
        return 0.0
    tot = 0
    for j in range(w % 2, T + 1, 2):
        for o in range(0, min(w, j) + 1):
            if w + j - 2 * o >= 2 * T + 2:
                tot += math.comb(w, o) * math.comb(N - w, j - o)
    return tot / 2**RED


def max_p(uber):
    """Largest p (to 4 significant digits) with P_word / 512 <= uber, by bisection on exact values."""
    lo, hi = Fraction(1, 10**9), Fraction(1, 10)
    target = Fraction(uber) * K
    while hi - lo > lo / 10**5:
        mid = (lo + hi) / 2
        mid = Fraction(round(mid * 10**12), 10**12)
        if p_word(mid) <= target:
            lo = mid
        else:
            hi = mid
    return float(lo)


def wilson(k, n, z=1.96):
    if n == 0:
        return [0.0, 1.0]
    ph = k / n
    d = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / d
    h = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / d
    return [max(0.0, c - h), min(1.0, c + h)]


def main():
    rows = []
    for s in TABLE:
        p = Fraction(s)
        pw = p_word(p)
        rows.append({"raw_ber": float(p), "word_fail": float(pw), "page_fail": float(p_page(pw)),
                     "uber": float(pw / K), "errors_per_word": float(N * p),
                     "words_with_errors": float(1 - (1 - p)**N)})
    limits = {f"{u:.0e}": max_p(u) for u in (1e-15, 1e-16, 1e-17)}
    mis = {w: p_mis(w) for w in range(7, 25)}

    sims = []
    stat = ROOT / "results/ecc_stat.json"
    for name, r in (json.loads(stat.read_text()).items() if stat.exists() else []):
        n, bad = r["n_words"], r["n_uecc"] + r["n_mis"]
        if r["mode"] == 1:
            p = r["p"]
            want = float(p_word(Fraction(p)))
            want_mis = sum(p_weight(p, w) * p_mis(w) for w in range(T + 2, 80))
        else:
            want, want_mis = (1.0 if r["w"] > T else 0.0), p_mis(r["w"])
        sims.append({"run": name, "words": n, "lost": bad, "lost_rate": bad / n, "lost_ci95": wilson(bad, n),
                     "lost_theory": want, "miscorrected": r["n_mis"], "mis_rate": r["n_mis"] / n,
                     "mis_ci95": wilson(r["n_mis"], n), "mis_theory": want_mis, "bad_answers": r["n_bad"],
                     **({"raw_ber": r["p"]} if r["mode"] == 1 else {"wrong_cells": r["w"]})})

    # runs of the same kind (independent seeds) pooled, for a tighter comparison with theory
    pooled = {}
    for s in sims:
        r = json.loads(stat.read_text())[s["run"]]
        key = f"raw_ber={r['p']:.3g}" if r["mode"] == 1 else f"wrong_cells={r['w']}+markers={r['mw']}"
        q = pooled.setdefault(key, {"runs": 0, "words": 0, "lost": 0, "miscorrected": 0, "bad_answers": 0,
                                    "lost_theory": s["lost_theory"], "mis_theory": s["mis_theory"]})
        for k in ("words", "lost", "miscorrected", "bad_answers"):
            q[k] += s[k]
        q["runs"] += 1
    for q in pooled.values():
        q.update(lost_rate=q["lost"] / q["words"], lost_ci95=wilson(q["lost"], q["words"]),
                 mis_rate=q["miscorrected"] / q["words"], mis_ci95=wilson(q["miscorrected"], q["words"]),
                 mis_expected_count=q["mis_theory"] * q["words"])

    out = {"code": "BCH t=6 over GF(2^10), 512 data + 60 check + 1 parity + 3 marker cells; "
                   "word lost when >= 7 of 573 cells are wrong",
           "uber_definition": "P(word lost) / 512 user bits",
           "spec_uber": "1e-16 (OCP HBF specification, Table 33)",
           "table": rows, "max_raw_ber_for_uber": limits, "miscorrection_theory": mis,
           "simulated_pooled": pooled, "simulated": sims}
    path = ROOT / "results/ecc_strength.json"
    path.write_text(json.dumps(out, indent=1) + "\n")
    print(f"{'raw BER':>9} {'word lost':>11} {'page lost':>11} {'UBER':>11}")
    for r in rows:
        print(f"{r['raw_ber']:9.1e} {r['word_fail']:11.3e} {r['page_fail']:11.3e} {r['uber']:11.3e}")
    print("largest raw BER for UBER", {k: f"{v:.4e}" for k, v in limits.items()})
    for k, q in pooled.items():
        print(f"{k} ({q['runs']} runs, {q['words']} words): lost {q['lost_rate']:.4e} theory {q['lost_theory']:.4e}; "
              f"miscorrected {q['miscorrected']} expected {q['mis_expected_count']:.1f}, rate {q['mis_rate']:.3e} "
              f"[{q['mis_ci95'][0]:.2e}, {q['mis_ci95'][1]:.2e}] theory {q['mis_theory']:.3e}; bad {q['bad_answers']}")


if __name__ == "__main__":
    main()
