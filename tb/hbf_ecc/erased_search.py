#!/usr/bin/env python3
"""Look for programmed words that the erased rule takes for erased after a few errors.

A word counts as erased when two marker cells read 1 and at most 8 cells of c[571:0] read 0.
A code word with z zeros in c[571:0] gets there with 2 wrong marker cells and z - 8 zeros
read as 1. So the question is how few zeros a code word can have: c = all ones + e on
c[571:0], where e has the remainder of the all-ones word modulo g(x). Three searches:
  1. generalised birthday search over four lists of 3-cell sets (Wagner, CRYPTO 2002): the
     lists come from four disjoint quarters of the 572 cells, pairs are matched on 20 bits of
     the remainder, then the two lists of pairs on the other 40; finds a 12-zero code word.
  2. every pair of cells e1: the all-ones word with e1 cleared goes through the reference
     decoder (bch_ref.py), which finds any e2 of up to 6 cells that completes a code word.
     Each code word with at most 8 zeros is found this way, so the list is complete.
  3. the same with random sets of three cells: code words with 9 zeros, as a sample.

  python tb/hbf_ecc/erased_search.py      writes results/ecc_erased.json (about 2 minutes)
"""
import itertools
import json
import math
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bch_ref as ref  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LOWB = 20
LOW = np.uint64((1 << LOWB) - 1)


def pairs(sa, sb, key):
    """All (i, j) with the low bits of sa[i] ^ sb[j] equal to key; returns i, j, sums."""
    order = np.argsort(sb & LOW, kind="stable")
    sbl = (sb & LOW)[order]
    want = (sa & LOW) ^ np.uint64(key)
    lo = np.searchsorted(sbl, want, "left")
    cnt = np.searchsorted(sbl, want, "right") - lo
    ia = np.repeat(np.arange(len(sa)), cnt)
    off = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    ib = order[np.repeat(lo, cnt) + off]
    return ia, ib, sa[ia] ^ sb[ib]


def completions(cells_list):
    """For each set e1 (polynomial positions), the code words all-ones + e1 + e2 with |e2| <= 6."""
    ones = ref.syndromes(ref.MASK_N)                     # S_j of the all-ones c[571:0]
    pw = [[ref.EXP[j * k % ref.Q] for k in range(ref.N)] for j in range(2 * ref.T + 1)]
    out = set()
    for e1 in cells_list:
        s = [0] + [ones[j] ^ _xor(pw[j][k] for k in e1) for j in range(1, 2 * ref.T + 1)]
        if not any(s[1:]):
            e2 = []
        else:
            lam, length = ref.berlekamp_massey(s)
            if length > ref.T:
                continue
            e2 = ref.roots(lam)
            if len(e2) != length or any(k >= ref.N for k in e2):
                continue
        out.add(tuple(sorted(set(e1) ^ set(e2))))
    return out


def _xor(it):
    v = 0
    for x in it:
        v ^= x
    return v


def as_word(zeros_poly):
    """Code word with zeros at these polynomial positions of c[571:0]; checked by the encoder."""
    c = ref.MASK_N
    for k in zeros_poly:
        c ^= 1 << ref.poly_to_cell(int(k))
    c |= (ref.popcount(c) & 1) << ref.N
    assert ref.encode(c & ref.MASK_K) == c, "not a code word"
    return c


def main():
    n = ref.N
    col = np.array([ref.polymod(1 << k, ref.GEN) for k in range(n)], dtype=np.uint64)
    target = np.bitwise_xor.reduce(col)                 # remainder of the all-ones word
    perm = np.random.default_rng(1).permutation(n)
    q = n // 4
    lists = []
    for g in range(4):
        cells = perm[g * q:(g + 1) * q]
        t = np.array(list(itertools.combinations(range(q), 3)), dtype=np.int64)
        lists.append((cells[t], col[cells[t[:, 0]]] ^ col[cells[t[:, 1]]] ^ col[cells[t[:, 2]]]))
    found = None
    for v in range(4096):
        ia, ib, sab = pairs(lists[0][1], lists[1][1], v)
        ic, idd, scd = pairs(lists[2][1], lists[3][1], v ^ int(target & LOW))
        order = np.argsort(scd)
        want = sab ^ target
        pos = np.clip(np.searchsorted(scd[order], want), 0, len(order) - 1)
        hit = np.nonzero(scd[order][pos] == want)[0]
        if len(hit):
            h = hit[0]
            k = order[pos[h]]
            found = np.concatenate([lists[0][0][ia[h]], lists[1][0][ib[h]], lists[2][0][ic[k]], lists[3][0][idd[k]]])
            break
    assert found is not None, "no solution in 4096 tries"
    # the code word: ones everywhere in c[571:0] except at the cells of e
    zeros = sorted(ref.poly_to_cell(int(k)) for k in found)
    c = ref.MASK_N
    for z in zeros:
        c ^= 1 << z
    c |= (ref.popcount(c) & 1) << ref.N
    data = c & ref.MASK_K
    assert ref.encode(data) == c, "not a code word"
    # 2 wrong marker cells and 4 zeros read as 1: the reference and the hardware call it erased
    seen = c | 0b011 << (ref.N + 1)
    for z in zeros[:len(zeros) - ref.ZMAX]:
        seen |= 1 << z
    d, nc, u, e = ref.decode(seen)
    out = {"tries": v + 1, "zeros_in_c571_0": len(zeros), "zero_cells": zeros, "data_hex": f"{data:0128x}",
           "parity_cell": c >> ref.N & 1,
           "erased_after": {"wrong_marker_cells": 2, "zeros_read_as_one": len(zeros) - ref.ZMAX,
                            "total_wrong_cells": 2 + len(zeros) - ref.ZMAX, "reference_says_erased": bool(e)}}
    pairs_all = list(itertools.combinations(range(n), 2))
    few = sorted(completions(pairs_all), key=len)
    for z in few:
        as_word(z)
    rnd = random.Random(2)
    n3 = 300000
    nine = sorted(completions([tuple(rnd.sample(range(n), 3)) for _ in range(n3)]), key=len)
    nine_words = []
    for z in nine:
        c = as_word(z)
        nine_words.append({"zeros": len(z), "zero_cells": sorted(ref.poly_to_cell(int(k)) for k in z),
                           "data_hex": f"{c & ref.MASK_K:0128x}", "parity_cell": c >> ref.N & 1})
    res = {"wagner_12_zeros": out,
           "all_pairs": {"sets_tried": len(pairs_all), "code_words_with_at_most_8_zeros": len(few),
                         "zero_counts": [len(z) for z in few]},
           "random_triples": {"sets_tried": n3, "code_words_found": len(nine_words), "words": nine_words[:8]},
           "expected_binomial": {str(z): math.comb(n, z) / 2 ** ref.R for z in range(6, 13)},
           "note": "expected_binomial: number of code words with exactly z zeros in c[571:0] if the 2^512 code "
                   "words were spread like random words (an estimate, not a property of the code)"}
    (ROOT / "results/ecc_erased.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({k: v for k, v in res.items() if k != "random_triples"}, indent=None)[:1500])
    print("random triples:", len(nine_words), "code words, zeros:", [w["zeros"] for w in nine_words][:20])


if __name__ == "__main__":
    main()
