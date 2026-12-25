> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Block ecc: BCH encoder and decoder of the HBF base die

Folders `rtl/hbf_ecc`, `tb/hbf_ecc`; results `results/ecc_*.json`. S = $S.
Commands from the repository root with `export PATH=$S/eda/bin:$PATH BUILD_ROOT=$S/build/hbf_ecc JOBS=1`.

## Requirements and where they come from
| # | Requirement | Source | Status |
|---|---|---|---|
| R1 | Base die encodes and decodes ECC | spec.txt 4.4 l.695; ecc.md l.3 | met |
| R2 | Flags for table 12: UECC 0x4/0x6, many corrected 0x5, erased 0x7 ("Read Data = Invalid") | spec.txt table 12 l.2341-2392; ecc.md l.3-4 | uecc, erased, ncorr 0..6 given; codes and the 0x5 threshold belong to the read path |
| R3 | UBER 1e-16 | spec.txt table 33 l.4614-4617 | met for raw BER <= 7.53e-5 (calculated) |
| R4 | 576 cells per 64-byte beat; BCH GF(2^10), x^10+x^3+1, t=6, roots a^1..a^11, degree 60, shortened to 572 | ecc.md l.8-10 | met; degree 60 found twice, independently |
| R5 | Bit order; c[572] = XOR of c[571:0]; markers c[575:573] = 000; erased cells read 1 | ecc.md l.11-13 | met |
| R6 | Erased: >= 2 marker cells read 1 and <= 8 zeros in c[571:0] | ecc.md l.14 | met |
| R7 | bch_enc one word per cycle, pipelined | ecc.md l.17 | met, latency 2 |
| R8 | bch_dec one word per cycle, fixed latency <= 20, tag of parameterised width, the six outputs | ecc.md l.18-20 | met, latency 9; TAG_W 8 and 3 tested |
| R9 | Syndromes by XOR trees; binary BM without inversion, t steps unrolled; parallel root search over 572 | ecc.md l.20-21 | met |
| R10 | uecc: roots vs degree, parity cell vs corrections, root on a shortened position | ecc.md l.21-23 | met as read below |
| R11 | Hold or gate the late stages on clean words; measure the saving | ecc.md l.23-24 | hold met and measured; clock gating not tried |
| R12 | Tables from a readable generator | ecc.md l.25-26 | met: gen_gf.py (`--check`) |
| R13 | Table-based Python reference, independent of the RTL | ecc.md l.29 | met: bch_ref.py (BM with division, trial of every position) |
| R14 | 0..6 errors always corrected: random, all single, bursts, parity only, markers only | ecc.md l.29-30 | met |
| R15 | 7 errors always flagged: reasoning plus a large sample | ecc.md l.30-31 | met: d >= 14; 3.04 M words, none miscorrected |
| R16 | 8+ errors: miscorrection rate on >= 200,000 words against theory | ecc.md l.31-32 | met: 6 M words with 8, more with 9..21 |
| R17 | Erased words with 0..8 zeros flagged | ecc.md l.33 | met |
| R18 | Programmed words never flagged with up to 6 errors | ecc.md l.33 | not for every data word: open point 1 |
| R19 | Strength table, largest raw BER for UBER 1e-15 / 1e-17, exact binomial, checked by simulation | ecc.md l.34-36 | met |
| R20 | Synthesis asap7 at 1,000 ps; area, power per corrected GB; 4 dec + 2 enc per channel, 64 dec per stack | ecc.md l.37-38 | met; power of the decoder only |
| R21 | Style rules; 1 GHz, aim >= 1.15 GHz (<= 870 ps) | common.md l.31-38 | met: 789.6 ps |
| R22 | Reference, random traffic, corners, assertions, >= 10 planted bugs all caught | common.md l.39-44 | 21 of 22 caught; the one missed changes nothing observable (below) |
| R23 | Each simulation <= about 2 min; small parameters if a synthesis takes > 10 min | common.md l.29, l.50-51 | simulations met; decoder synthesis 20 min at full size (the code is fixed, nothing to shrink) |

## The code and the decisions (bch_code_pkg.sv, gen_gf.py)
g(x) = 61'h1b642bb95045c4ad, degree 60: gen_gf.py and the reference bch_ref.py derive it on their own and agree.
a^1..a^12 are roots (the even ones are conjugates), so d >= 13 on c[571:0]; the parity cell makes every stored word
even, so d >= 14 on c[572:0]. Hence 7 wrong cells are never within 6 of another code word: always uecc.
Decision, my reading of ecc.md l.21-23 (the literal one would call a lone wrong parity cell uecc, against
"0 to 6 errors always corrected", l.29):
- BM gives L and Lambda. uecc if L > 6, or if Lambda does not have exactly L roots among the 572 real positions
  (fewer roots and roots on shortened positions both show up as fewer than L).
- Parity of c[572:0] differs from L mod 2: the parity cell is wrong too, one more corrected cell; uecc if the total > 6.
- o_ncorr = corrected cells of c[572:0] (markers not counted); 0 with uecc or erased.
- erased (R6) wins and excludes uecc. Data on erased: as read; on uecc: not valid (the attempted correction).
  Table 12 says "Read Data = Invalid" for both; the read path shows zeros (tb/hbf/ref.py l.240).

## Architecture
bch_enc: input register, 60 check bits and the parity cell as XOR trees over the 512 data bits, output register.
bch_dec: 9 stages, one word per cycle, no back-pressure (no ready: the consumer takes every word), all outputs registered.
```
 i_code -> [1 c1] -> [2 syndromes S1,S3..S11 (60 XOR trees), parity, marker majority, zeros per 8 cells]
        -> [3 BM steps 0,1] -> [4..7 BM steps 2..5] -> [8 root search, 572 positions, roots per group of 7]
        -> [9 decision, data ^ roots] -> o_*
 alongside: valid, dirty (syndrome != 0), tag, data, parity; zero count of erased candidates in stages 2-5
```
- BM: inversionless, binary (t = 6 steps, B shifts two places per step); Lambda kept to degree 6, B to 5. Anything
  beyond means L > 6, which is flagged anyway, so this is exact for L <= 6.
- Root search: Lambda(x) = A(x) + L3(x^3) + Lambda5 x^5, A = Lambda0 + Lambda1 x + Lambda2 x^2 + Lambda4 x^4 and
  L3(y) = Lambda3 y + Lambda6 y^2 are affine in the bits of x: two 32-entry half tables each, 1024 XOR forms of
  Lambda5; three additions per position. A 7:3 counter per group of 7 positions.
- Stage 9 never counts to 8: roots <= deg Lambda <= L for L <= 6, so "count = L" is "count = L mod 4, and for L >= 4
  at least 3 roots". Balanced trees of 2-bit adders and of a 3-level threshold; assertion a_deg checks the premise.
- HOLD = 1 (default): the registers of stages 3-8 load only words with a non-zero syndrome.

## Interface (both: `default_nettype none, one clock, active-low asynchronous reset of valid and flags only)
| module | parameters | inputs | outputs | latency |
|---|---|---|---|---|
| bch_enc | TAG_W = 8 | clk, rst_n, i_valid, i_tag[TAG_W], i_data[512] | o_valid, o_tag, o_code[576] | ENC_LAT = 2 |
| bch_dec | TAG_W = 8, HOLD = 1 | clk, rst_n, i_valid, i_tag[TAG_W], i_code[576] | o_valid, o_tag, o_data[512], o_ncorr[3], o_uecc, o_erased | DEC_LAT = 9 |
o_ncorr and the flags are 0 without o_valid. ENC_LAT, DEC_LAT, K, N, CW, MK are in bch_code_pkg.
rtl/hbf/hbf_ecc_dec.sv (read path) instantiates bch_dec with these names; tb/hbf/bch_dec_sw.sv is its stand-in.

## Numbers measured (each with the command that reproduces it)
Functional, 18 tests (`TESTS=<group>` with the three groups of mutate.py, each one simulation of 20-110 s):
`python tb/hbf_ecc/run.py func`, `... func HOLD=0`, `... func TAG_W=3`: 18 of 18 pass in each. No assertion fired.
They cover all 576 single cells, all 163,878 pairs of c[572:0], 1-6 random, bursts, check cells only, markers,
reset in flight, 40,000 words with 7 errors, 17,000 with 8-24 (bit-exact against the reference), raw BER 3e-3 and
1e-2, erased with 0..8 zeros, programmed words, the look-alikes below, 3,000 shortened-position patterns, the hold.
Statistics (tb_ecc_stat: encoder -> errors -> decoder -> encoder again, every answer checked in the bench):
`bash tb/hbf_ecc/stat_runs.sh` (22 runs of 1 M words), then `python tb/hbf_ecc/strength.py` -> results/ecc_strength.json:
| wrong cells | words | miscorrected | expected (theory) | | raw BER | words | lost | theory |
|---|---|---|---|---|---|---|---|---|
| 7 (+3 markers in 1 M) | 3 M | 0 | 0 | | 2e-3 | 2 M | 2.000e-4 | 1.857e-4 |
| 8 | 6 M | 226 (3.77e-5) | 229.0 (3.816e-5) | | 3e-3 | 1 M | 1.953e-3 | 1.953e-3 |
| 9 / 10 / 12 | 2 M / 1 M / 1 M | 1 / 40 / 44 | 0.8 / 41.4 / 41.5 | | 5e-3 | 1 M | 2.660e-2 | 2.681e-2 |
| 20 / 21 | 1 M / 1 M | 29 / 0 | 41.5 / 0.4 | | 1e-2 | 1 M | 0.3500 | 0.3502 |
6 errors plus 2 wrong markers: 2 M words, all corrected. No answer the code does not allow in any run.
Theory: P_mis(w) = sum over j <= 6 with j = w mod 2 and overlaps o with w + j - 2o >= 14 of C(w,o) C(573-w,j-o) / 2^60.
Strength (exact binomial over the 573 cells, UBER = P(word lost) / 512; `python tb/hbf_ecc/strength.py`):
| raw BER | 1e-5 | 5e-5 | 1e-4 | 1e-3 | 2e-3 | 3e-3 | 5e-3 | 1e-2 |
|---|---|---|---|---|---|---|---|---|
| word lost | 3.86e-20 | 2.96e-15 | 3.69e-13 | 2.37e-6 | 1.86e-4 | 1.95e-3 | 2.68e-2 | 0.350 |
| 4 KiB page lost | 2.47e-18 | 1.89e-13 | 2.36e-11 | 1.52e-4 | 1.18e-2 | 0.118 | 0.824 | 1.0 |
| UBER | 7.54e-23 | 5.77e-18 | 7.21e-16 | 4.63e-9 | 3.63e-7 | 3.82e-6 | 5.24e-5 | 6.84e-4 |
Largest raw BER: 1.0482e-4 for UBER 1e-15, 7.5280e-5 for 1e-16 (the specification's), 5.4097e-5 for 1e-17.
Erased look-alikes (`python tb/hbf_ecc/erased_search.py` -> results/ecc_erased.json, 155 s): all 163,306 pairs of
cells through the reference decoder find every code word with <= 8 zeros in c[571:0]: exactly one, with 8 zeros.
300,000 random triples find four with 9 zeros; a birthday search finds one with 12. Random-word estimate C(572,z)/2^60:
0.23 (z = 8), 15 (9), 830 (10), 2.0e6 (12) code words.
Synthesis (`FLOW_ROOT=$S/synth_hbf_ecc CPUS=1 FILES="rtl/hbf_ecc/bch_code_pkg.sv rtl/hbf_ecc/bch_<x>.sv"
flow/run_orfs.sh bch_<x> asap7 1000 60 synth`, then `python tb/hbf_ecc/synth_report.py` -> results/ecc_synth.json,
which runs flow/synth_sta.sh):
| module | cells | area um^2 | flip-flops | min period | worst path |
|---|---|---|---|---|---|
| bch_dec | 76,229 | 10,810.1 (seq. 1,912.7) | 6,553 | 789.6 ps (1,266 MHz) | lam[46] -> m4_in[7], stage 8 |
| bch_enc | 11,230 | 1,703.0 (seq. 321.8) | 1,103 | 410.2 ps (2,438 MHz) | d1[73] -> o_code[551] |
Calculated, cell area only (no wires, density or clock tree): channel 4 dec + 2 enc = 46,646 um^2; stack 64 dec +
32 enc = 0.746 mm^2. The decoder run took 20 minutes under load (earlier versions 33 and 49 min).
Power of the decoder (`FLOW_ROOT=$S/synth_hbf_ecc python tb/hbf_ecc/power.py` -> results/ecc_power.json; OpenSTA,
typical corner, 1 GHz, register activity from test_hold_toggles in results/ecc_hold.json, 0.75 words per cycle =
48 GB/s = one decoder's share of 3.07 TB/s; no glitches, wires or clock tree):
| raw BER | HOLD=1 | HOLD=0 | HOLD=1 energy |
|---|---|---|---|
| 1e-4 | 23.3 mW | 25.8 mW | 31.0 pJ per word, 0.48 mJ per GB |
| 1e-3 | 32.9 mW | 34.6 mW | 43.9 pJ per word, 0.69 mJ per GB |
Idle with the clock running: 7.2 mW. 64 decoders at 1e-4: 1.49 W per stack (calculated).
Hold (same traffic, results/ecc_hold.json): late-stage register bits that change -49 % at 1e-4 (5.2 % dirty words),
-34 % at 1e-3; power -9.7 % and -4.9 %. Without hold a clean word gives the late stages the constant values of zero
syndromes, so they change for a dirty word and again for the clean word after it; the hold removes the second change.
Planted bugs (`python tb/hbf_ecc/mutate.py` -> results/ecc_mutate.json; each mutant built alone, groups run until one
fails): 22 bugs of 19 kinds (encoder, bit order, BM, decision, root count, root range, correction, erased rule,
hold, alignment, output, ncorr, generated table), 21 caught. Missed: "late stages load every word" (enables of
stages 3-8 = valid): syn[2] still loads dirty words only, so stages 3-8 reload the values they hold, bit for bit;
no output and no register bit changes, so no test can see it. The hold that matters is on syn[2]: loading it for
clean words is caught by the hold check in test_hold_toggles (late registers still for 400 clean words). The stage
enables d[k-1] are what a clock-gating flow would turn into gated clocks, so they stay.

## Assumptions
- Errors are independent and equally likely in every cell, both directions (binomial over 573 cells).
- One decoder sees 0.75 words per cycle (3.07 TB/s over 64 decoders at 1 GHz); power at the typical corner.
- The read path turns the flags into table-12 codes and does not use data of uecc or erased words.
- The parity reading of R10 above; erased has priority over uecc.

## Open points
1. R18 cannot hold for every data word with the erased rule kept exactly: the code word with 8 zeros (cells 36, 86,
   287, 307, 327, 355, 443, 466; data all ones elsewhere) reads as erased with only its two marker cells wrong, the
   9-zero ones with 3 wrong cells, the 12-zero one with 6. test_erased_lookalike pins this behaviour. Data with up to 8
   zeros of its own still has >= 21 zeros after encoding (test_programmed_never_erased), random data about 286;
   scrambling the data in the write path would make the risk negligible for any host data.
2. Clock gating (`INFER_CLKGATES`) not tried: hold keeps the late registers still but their clock pins still toggle;
   the idle 7.2 mW is mostly that clock load.
3. Encoder power not estimated (no write traffic figure).
4. tb/hbf/bch_dec_sw.sv gives other data on erased words (it flips its roots) and maybe on uecc with L > 6; both are
   invalid data, so only a bit-for-bit data comparison of invalid words would differ.
