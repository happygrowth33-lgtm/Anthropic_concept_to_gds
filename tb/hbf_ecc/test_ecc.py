"""Encoder and decoder of the base-die ECC against bch_ref.py, bit for bit.

Every test resets the bench, feeds words with random idle cycles and checks each answer
for its tag and its exact latency as well as its value.
"""
import json
import os
import random
from collections import deque
from itertools import combinations
from pathlib import Path

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer

import bch_ref as ref

P = {k: int(v) for k, v in (p.split("=") for p in os.environ.get("HBF_PARAMS", "").split(",") if p)}
TAG_W, HOLD = P.get("TAG_W", 8), P.get("HOLD", 1)
TMASK = (1 << TAG_W) - 1
ENC_LAT, DEC_LAT = 2, 9
NC = ref.N + 1                                  # cells c[572:0] under the code and parity
MARK = ref.N + 1                                # first marker cell
DATA = ref.MASK_K


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    for s in (dut.e_valid, dut.d_valid, dut.e_tag, dut.d_tag, dut.e_data, dut.d_code, dut.tog_clr):
        s.value = 0
    dut.rst_n.value = 0
    await Timer(3, "ns")
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1


def quiet(dut):
    assert int(dut.do_ncorr.value) == 0 and int(dut.do_uecc.value) == 0 and int(dut.do_erased.value) == 0


async def decode(dut, words, gap=0.2, seed=1):
    """Answers (data, ncorr, uecc, erased) for the words; checks tag and latency of each."""
    rng = random.Random(seed)
    out, due, i, cyc = [], deque(), 0, 0
    while len(out) < len(words):
        await FallingEdge(dut.clk)
        cyc += 1
        if int(dut.do_valid.value):
            assert due and due[0][0] == cyc, f"answer at cycle {cyc} for no word"
            _, j = due.popleft()
            assert int(dut.do_tag.value) == j & TMASK, "tag"
            out.append((int(dut.do_data.value), int(dut.do_ncorr.value),
                        int(dut.do_uecc.value), int(dut.do_erased.value)))
        else:
            assert not due or due[0][0] != cyc, f"answer of word {due[0][1]} missing"
            quiet(dut)
        if i < len(words) and rng.random() >= gap:
            dut.d_valid.value, dut.d_tag.value, dut.d_code.value = 1, i & TMASK, words[i]
            due.append((cyc + DEC_LAT, i))
            i += 1
        else:
            dut.d_valid.value = 0
    dut.d_valid.value = 0
    return out


def same(g, w):
    """Answers agree; with uecc the data is not valid and not compared."""
    return g[1:] == w[1:] if g[2] and w[2] else g == w


def compare(got, want, words, what):
    bad = [i for i, (g, w) in enumerate(zip(got, want)) if not same(g, w)]
    for i in bad[:5]:
        g, w = got[i], want[i]
        print(f"{what} word {i}: got ncorr {g[1]} uecc {g[2]} erased {g[3]} data ok {g[0] == w[0]}; "
              f"want ncorr {w[1]} uecc {w[2]} erased {w[3]}; word {words[i]:#x}")
    assert not bad, f"{what}: {len(bad)} of {len(want)} words wrong"


def ref_answers(words):
    data, ncorr, uecc, erased = ref.decode_bits(ref.to_bits(words, ref.CW))
    return [(d, int(n), int(u), int(e)) for d, n, u, e in zip(data, ncorr, uecc, erased)]


def code_words(rng, n):
    datas = [rng.getrandbits(ref.K) for _ in range(n)]
    return datas, [ref.encode(d) for d in datas]


def flips(rng, cells, w):
    m = 0
    for c in rng.sample(cells, w):
        m |= 1 << c
    return m


async def corrected(dut, rng, cws, datas, masks, what, gap=0.2):
    """Words cws[i] ^ masks[i] must come back with their data and the number of wrong cells."""
    words = [cws[i % len(cws)] ^ m for i, m in enumerate(masks)]
    want = [(datas[i % len(cws)], ref.popcount(m & ((1 << NC) - 1)), 0, 0) for i, m in enumerate(masks)]
    got = await decode(dut, words, gap=gap, seed=rng.random())
    compare(got, want, words, what)
    return words, got


# ---------------------------------------------------------------- reference
@cocotb.test()
async def test_reference_itself(dut):
    """The reference corrects 0..6 wrong cells and flags 7, before it judges the hardware."""
    rng = random.Random(11)
    datas, cws = code_words(rng, 300)
    gb = ref.encode_bits(ref.to_bits(datas, ref.K))
    assert ref.from_bits(gb) == cws, "generator matrix and division disagree"
    for i, c in enumerate(cws):
        assert ref.syndromes(c) == [0] * 13 and ref.popcount(c & ((1 << NC) - 1)) % 2 == 0
        for w in range(8):
            m = flips(rng, list(range(NC)), w)
            d, n, u, e = ref.decode(c ^ m)
            assert (d, n, u, e) == ((datas[i], w, 0, 0) if w <= 6 else (c & DATA ^ m & DATA, 0, 1, 0)), (i, w)


# ---------------------------------------------------------------- encoder
@cocotb.test()
async def test_encoder(dut):
    """Corner and random data, random idle cycles: code word, tag and latency."""
    await start(dut)
    rng = random.Random(2)
    datas = [0, DATA, 0x5555 * ((1 << ref.K) // 0xFFFF), 0xAAAA * ((1 << ref.K) // 0xFFFF)]
    datas += [1 << i for i in range(ref.K)] + [DATA ^ 1 << i for i in range(0, ref.K, 7)]
    datas += [rng.getrandbits(ref.K) for _ in range(3000)]
    out, due, i, cyc = [], deque(), 0, 0
    while len(out) < len(datas):
        await FallingEdge(dut.clk)
        cyc += 1
        if int(dut.eo_valid.value):
            assert due and due[0][0] == cyc, "encoder answer at the wrong cycle"
            _, j = due.popleft()
            assert int(dut.eo_tag.value) == j & TMASK
            out.append(int(dut.eo_code.value))
        else:
            assert not due or due[0][0] != cyc, "encoder answer missing"
        if i < len(datas) and rng.random() >= 0.25:
            dut.e_valid.value, dut.e_tag.value, dut.e_data.value = 1, i & TMASK, datas[i]
            due.append((cyc + ENC_LAT, i))
            i += 1
        else:
            dut.e_valid.value = 0
    dut.e_valid.value = 0
    bad = [k for k, (o, d) in enumerate(zip(out, datas)) if o != ref.encode(d)]
    assert not bad, f"{len(bad)} code words wrong, first for data {datas[bad[0]]:#x}"


# ---------------------------------------------------------------- decoder
@cocotb.test()
async def test_clean(dut):
    """Programmed words without errors, among them all-zero and all-one data."""
    await start(dut)
    rng = random.Random(3)
    datas, cws = code_words(rng, 2000)
    datas, cws = [0, DATA] + datas, [ref.encode(0), ref.encode(DATA)] + cws
    await corrected(dut, rng, cws, datas, [0] * len(cws), "clean")


@cocotb.test()
async def test_single(dut):
    """Every one of the 576 cells wrong alone, each in another code word."""
    await start(dut)
    rng = random.Random(4)
    datas, cws = code_words(rng, ref.CW)
    await corrected(dut, rng, cws, datas, [1 << c for c in range(ref.CW)], "single")


@cocotb.test()
async def test_double(dut):
    """All 163,878 pairs of wrong cells in c[572:0]."""
    await start(dut)
    rng = random.Random(5)
    datas, cws = code_words(rng, 997)
    masks = [1 << a | 1 << b for a, b in combinations(range(NC), 2)]
    await corrected(dut, rng, cws, datas, masks, "double", gap=0.0)


@cocotb.test()
async def test_random_1_to_6(dut):
    """1 to 6 wrong cells anywhere in c[572:0], and any marker cells wrong as well."""
    await start(dut)
    rng = random.Random(6)
    datas, cws = code_words(rng, 1000)
    masks = [flips(rng, list(range(NC)), w) | rng.randrange(8) << MARK for w in range(1, 7) for _ in range(4000)]
    rng.shuffle(masks)
    await corrected(dut, rng, cws, datas, masks, "random 1-6")


@cocotb.test()
async def test_bursts(dut):
    """Bursts of 2 to 6 cells at every place, in cell order and in polynomial order."""
    await start(dut)
    rng = random.Random(7)
    datas, cws = code_words(rng, 500)
    masks = [((1 << n) - 1) << s for n in range(2, 7) for s in range(NC - n + 1)]
    cell = [ref.poly_to_cell(k) for k in range(ref.N)]
    masks += [sum(1 << cell[k] for k in range(s, s + n)) for n in range(2, 7) for s in range(ref.N - n + 1)]
    await corrected(dut, rng, cws, datas, masks, "bursts")


@cocotb.test()
async def test_check_cells_only(dut):
    """Wrong cells only among the 60 check bits and the parity cell."""
    await start(dut)
    rng = random.Random(8)
    datas, cws = code_words(rng, 500)
    masks = [flips(rng, list(range(ref.K, NC)), w) for w in range(1, 7) for _ in range(600)]
    await corrected(dut, rng, cws, datas, masks, "check cells")


@cocotb.test()
async def test_markers(dut):
    """Programmed words with 1 to 3 wrong marker cells, alone or with 1 to 6 other wrong cells."""
    await start(dut)
    rng = random.Random(9)
    datas, cws = code_words(rng, 300)
    masks = [m << MARK | flips(rng, list(range(NC)), w) for m in range(1, 8) for w in range(7) for _ in range(60)]
    await corrected(dut, rng, cws, datas, masks, "markers")


@cocotb.test()
async def test_seven(dut):
    """Exactly 7 wrong cells: always uecc."""
    await start(dut)
    rng = random.Random(10)
    datas, cws = code_words(rng, 1000)
    words = [cws[i % len(cws)] ^ flips(rng, list(range(NC)), 7) ^ rng.randrange(2) << MARK for i in range(40000)]
    got = await decode(dut, words, gap=0.05, seed=10)
    compare(got, [(w & DATA, 0, 1, 0) for w in words], words, "seven")


@cocotb.test()
async def test_heavy(dut):
    """8 to 24 wrong cells: exactly the answers of the reference, miscorrections included."""
    await start(dut)
    rng = random.Random(12)
    datas, cws = code_words(rng, 1000)
    words = [cws[i % len(cws)] ^ flips(rng, list(range(NC)), 8 + i % 17) for i in range(17000)]
    want = ref_answers(words)
    got = await decode(dut, words, gap=0.1, seed=12)
    compare(got, want, words, "heavy")
    mis = sum(1 for w, (d, n, u, e) in zip(range(len(words)), want) if not u and d != datas[w % len(cws)])
    print(f"heavy: {mis} miscorrected of {len(words)}")


@cocotb.test()
async def test_raw_error_rate(dut):
    """Each of the 576 cells wrong with probability 3e-3 and 1e-2, against the reference."""
    await start(dut)
    rng = np.random.default_rng(13)
    pyr = random.Random(13)
    datas, cws = code_words(pyr, 1000)
    base = ref.to_bits(cws, ref.CW)
    words = []
    for p in (3e-3, 1e-2):
        err = (rng.random((10000, ref.CW)) < p).astype(np.uint8)
        words += ref.from_bits(base[np.arange(10000) % len(cws)] ^ err)
    got = await decode(dut, words, gap=0.1, seed=13)
    compare(got, ref_answers(words), words, "raw error rate")


def erased_word(rng, zeros, marks, par):
    """All cells 1 except `zeros` cells of c[571:0]; parity cell and markers as given."""
    w = ref.MASK_N
    for c in rng.sample(range(ref.N), zeros):
        w ^= 1 << c
    return w | par << ref.N | marks << MARK


@cocotb.test()
async def test_erased(dut):
    """Erased pages: 0 to 8 zeros with two or three marker cells at 1 are erased; with fewer
    marker cells at 1, or more zeros, the word is decoded like any other."""
    await start(dut)
    rng = random.Random(14)
    major, minor = [3, 5, 6, 7], [0, 1, 2, 4]
    words = [erased_word(rng, z, m, rng.randrange(2)) for z in range(9) for m in major for _ in range(40)]
    n_erased = len(words)
    words += [erased_word(rng, z, m, rng.randrange(2)) for z in range(9) for m in minor for _ in range(25)]
    words += [erased_word(rng, z, m, rng.randrange(2)) for z in range(9, 20) for m in major for _ in range(25)]
    got = await decode(dut, words, gap=0.2, seed=14)
    want = ref_answers(words)
    assert all(w[3] == 1 for w in want[:n_erased]) and not any(w[3] for w in want[n_erased:])
    compare(got, want, words, "erased")


@cocotb.test()
async def test_programmed_never_erased(dut):
    """Data with almost no zeros, 2 or 3 marker cells wrong and up to 6 zeros read as 1: the
    word is still corrected, never taken for erased."""
    await start(dut)
    rng = random.Random(15)
    datas = [DATA] + [DATA ^ flips(rng, list(range(ref.K)), z) for z in range(1, 9) for _ in range(40)]
    cws = [ref.encode(d) for d in datas]
    least = min(ref.N - ref.popcount(c & ref.MASK_N) for c in cws)
    words, want = [], []
    for d, c in zip(datas, cws):
        zero = [i for i in range(ref.N) if not c >> i & 1]
        for w in range(7):
            m = flips(rng, zero, min(w, len(zero))) | rng.choice([3, 5, 6, 7]) << MARK
            words.append(c ^ m)
            want.append((d, ref.popcount(m & ((1 << NC) - 1)), 0, 0))
    got = await decode(dut, words, gap=0.2, seed=15)
    compare(got, want, words, "programmed, not erased")
    print(f"fewest zeros in c[571:0] of these code words: {least}")


# Code words with few zeros in c[571:0], found by erased_search.py (cell indices of the zeros).
# With z zeros, 2 wrong marker cells and z - 8 zeros read as 1 make the word erased by rule.
FEW_ZEROS = [
    [36, 86, 287, 307, 327, 355, 443, 466],                         # the only one with <= 8 zeros
    [162, 195, 232, 248, 337, 379, 407, 436, 487],
    [15, 20, 63, 100, 177, 178, 192, 194, 307, 524, 541, 549],
]


@cocotb.test()
async def test_erased_lookalike(dut):
    """Programmed words with few zeros (code words found by erased_search.py): the boundary of
    the erased rule, cell by cell. Two wrong marker cells and z - 8 zeros read as 1 give erased
    (with 8 zeros the two marker cells alone); nine zeros left, or one wrong marker cell, and
    the word is corrected."""
    await start(dut)
    rng = random.Random(19)
    words, want = [], []
    for zc in FEW_ZEROS:
        c = ref.MASK_N
        for z in zc:
            c ^= 1 << z
        c |= (ref.popcount(c) & 1) << ref.N
        d = c & DATA
        assert ref.encode(d) == c, "not a code word"
        ones = [k for k in range(ref.N) if k not in zc]
        for _ in range(20):
            # up > 0: zeros read as 1; up < 0: ones read as 0; z - up zeros are left
            for marks, up in ((2, len(zc) - ref.ZMAX), (2, len(zc) - ref.ZMAX - 1), (1, 6 - 1), (3, len(zc) - ref.ZMAX),
                              (0, 6)):
                m = 0
                for i in rng.sample(range(3), marks):
                    m |= 1 << (MARK + i)
                m |= flips(rng, zc, up) if up >= 0 else flips(rng, ones, -up)
                words.append(c ^ m)
                erased = marks >= 2 and len(zc) - up <= ref.ZMAX
                want.append(((c ^ m) & DATA, 0, 0, 1) if erased else (d, abs(up), 0, 0))     # erased: data as read
    assert [w[3] for w in ref_answers(words)] == [w[3] for w in want]
    got = await decode(dut, words, gap=0.2, seed=19)
    compare(got, want, words, "erased look-alike")


@cocotb.test()
async def test_shortened_positions(dut):
    """Error patterns with positions beyond the 572 real ones (x^p mod g(x) added to the check
    bits) must be uecc: their roots fall on shortened positions."""
    await start(dut)
    rng = random.Random(16)
    datas, cws = code_words(rng, 500)
    words = []
    for i in range(3000):
        u = 1 + i % 6
        m = 0
        for p in rng.sample(range(ref.N, ref.Q), u):
            m ^= ref.polymod(1 << p, ref.GEN) << ref.K
        m ^= flips(rng, list(range(NC)), rng.randrange(7 - u))
        words.append(cws[i % len(cws)] ^ m)
    want = ref_answers(words)
    assert all(w[2] for w in want)
    got = await decode(dut, words, gap=0.2, seed=16)
    compare(got, want, words, "shortened positions")


@cocotb.test()
async def test_reset_in_flight(dut):
    """Reset while words are in the pipeline: their answers never come; the next words decode."""
    await start(dut)
    rng = random.Random(17)
    datas, cws = code_words(rng, 40)
    for i in range(6):
        await FallingEdge(dut.clk)
        dut.d_valid.value, dut.d_tag.value, dut.d_code.value = 1, i & TMASK, cws[i] ^ 1 << i
    await FallingEdge(dut.clk)
    dut.d_valid.value = 0
    dut.rst_n.value = 0
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    for _ in range(DEC_LAT + 3):
        await FallingEdge(dut.clk)
        assert int(dut.do_valid.value) == 0
        quiet(dut)
    masks = [flips(rng, list(range(NC)), 1 + i % 6) for i in range(34)]
    await corrected(dut, rng, cws[6:], datas[6:], masks, "after reset")


TOGS = ("tog_c1", "tog_pipe", "tog_zero", "tog_late", "tog_out", "tog_net", "n_cyc")


@cocotb.test()
async def test_hold_toggles(dut):
    """Register bits that change in the decoder for read traffic: busy 3 cycles in 4, every cell
    wrong with probability 1e-4 (5.6 % of the words need correcting), then 1e-3. Each part is
    written to results/ecc_hold.json for this HOLD setting (and tag width, if not 8). Then the hold
    itself: after one word with wrong cells, clean words must leave the late registers alone with
    HOLD, and without HOLD the first of them loads the empty state."""
    await start(dut)
    rng = np.random.default_rng(18)
    pyr = random.Random(18)
    datas, cws = code_words(pyr, 2000)
    base = ref.to_bits(cws, ref.CW)
    path = Path(os.environ["RESULTS"]) / "ecc_hold.json"
    allr = json.loads(path.read_text()) if path.exists() else {}
    for p in (1e-4, 1e-3):
        err = (rng.random((20000, ref.CW)) < p).astype(np.uint8)
        masks = ref.from_bits(err)
        dut.tog_clr.value = 1
        await FallingEdge(dut.clk)
        dut.tog_clr.value = 0
        words, _ = await corrected_or_ref(dut, pyr, cws, datas, masks, base, err)
        await FallingEdge(dut.clk)
        res = {k: int(getattr(dut, k).value) for k in TOGS}
        gb = int(dut.grp_bits.value)
        res.update(words=len(words), dirty=int((err[:, :NC].sum(axis=1) > 0).sum()), hold=HOLD, tag_w=TAG_W, raw_ber=p,
                   bits={k: gb >> 16 * i & 0xFFFF for i, k in enumerate(TOGS[:6])})
        allr[f"HOLD{HOLD}_p{p:g}" + (f"_TAG_W{TAG_W}" if TAG_W != 8 else "")] = res
        print(res)
    path.write_text(json.dumps(allr, indent=1) + "\n")

    dirty = [cws[0] ^ (0b1011 << 100)]
    compare(await decode(dut, dirty, gap=0, seed=1), ref_answers(dirty), dirty, "hold: word with 3 wrong cells")
    dut.tog_clr.value = 1
    await FallingEdge(dut.clk)
    dut.tog_clr.value = 0
    clean = cws[1:401]
    compare(await decode(dut, clean, gap=0.25, seed=2), ref_answers(clean), clean, "hold: clean words")
    await FallingEdge(dut.clk)
    late = int(dut.tog_late.value)
    if HOLD:
        assert late == 0, f"HOLD: {late} bits of the late stages changed for clean words"
    else:
        assert late > 0, "without HOLD the late stages load every word"


async def corrected_or_ref(dut, rng, cws, datas, masks, base, err):
    """Words with random wrong cells, checked against the reference."""
    words = ref.from_bits(base[np.arange(len(masks)) % len(cws)] ^ err)
    got = await decode(dut, words, gap=0.25, seed=rng.random())
    compare(got, ref_answers(words), words, "hold traffic")
    return words, got
