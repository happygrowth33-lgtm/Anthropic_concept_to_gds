> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Block ecc: BCH encoder and decoder of the HBF base die

Folders `rtl/hbf_ecc`, `tb/hbf_ecc`; results `results/ecc_*.json`. S = $S.
Commands from the repository root with `export PATH=$S/eda/bin:$PATH BUILD_ROOT=$S/build/hbf_ecc JOBS=1`.
Checked by a second engineer on 25 Dec 2026 ("Independent check"); the RTL came through unchanged (files of 24 Dec 23:44).
(D) = run by the designer on the same RTL, not repeated by the checker. Everything else was run by the checker.

## Requirements and where they come from
| # | Requirement | Source | Status |
|---|---|---|---|
| R1 | Base die encodes and decodes ECC | spec.txt 4.4 l.695; ecc.md l.3 | met |
| R2 | Flags for table 12: UECC 0x4/0x6, many corrected 0x5, erased 0x7 | spec.txt table 12 l.2341-2392; ecc.md l.3-4 | uecc, erased, ncorr 0..6 given; codes and the 0x5 threshold are made in hbf_rd_fill |
| R3 | UBER 1e-16 | spec.txt table 33 l.4614-4617 | met for raw BER <= 7.53e-5 (calculated twice) |
| R4 | 576 cells per 64-byte beat; BCH GF(2^10), x^10+x^3+1, t=6, roots a^1..a^11, degree 60, shortened to 572 | ecc.md l.8-10 | met; four programs derive the same generator |
| R5 | Bit order; c[572] = XOR of c[571:0]; markers c[575:573] = 000; erased cells read 1 | ecc.md l.11-13 | met |
| R6 | Erased: >= 2 marker cells read 1 and <= 8 zeros in c[571:0] | ecc.md l.14 | met |
| R7 | bch_enc one word per cycle, pipelined | ecc.md l.17 | met, latency 2 |
| R8 | bch_dec one word per cycle, fixed latency <= 20, tag of parameterised width, the six outputs | ecc.md l.18-20 | met, latency 9; TAG_W 7 and 8 tested, 3 (D) |
| R9 | Syndromes by XOR trees; binary BM without inversion, t steps unrolled; parallel root search over 572 | ecc.md l.20-21 | met |
| R10 | uecc: roots vs degree, parity cell vs corrections, root on a shortened position | ecc.md l.21-23 | met as read below |
| R11 | Hold or gate the late stages on clean words; measure the saving | ecc.md l.23-24 | hold met and measured; clock gates only in the layout runs |
| R12 | Tables from a readable generator | ecc.md l.25-26 | met: gen_gf.py (`--check`) |
| R13 | Table-based Python reference, independent of the RTL | ecc.md l.29 | met: bch_ref.py; a second one in C++: ind_ref.hpp |
| R14 | 0..6 errors always corrected: random, all single, bursts, parity only, markers only | ecc.md l.29-30 | met |
| R15 | 7 errors always flagged: reasoning plus a large sample | ecc.md l.30-31 | met: d >= 14; 200,000 words and 3 M (D), none miscorrected |
| R16 | 8+ errors: miscorrection rate on >= 200,000 words against theory | ecc.md l.31-32 | met: 1.1 M words with 8 cells, 6 M (D), more with 9..21 |
| R17 | Erased words with 0..8 zeros flagged | ecc.md l.33 | met |
| R18 | Programmed words never flagged with up to 6 errors | ecc.md l.33 | not for every data word: open point 1 |
| R19 | Strength table, largest raw BER for UBER 1e-15 / 1e-17, exact binomial, checked by simulation | ecc.md l.34-36 | met; calculated twice |
| R20 | Synthesis asap7 at 1,000 ps; area, power per corrected GB; 4 dec + 2 enc per channel, 64 dec per stack | ecc.md l.37-38 | met (D); power of the decoder only |
| R21 | Style rules; 1 GHz, aim >= 1.15 GHz (<= 870 ps) | common.md l.31-38 | 1 GHz met; the aim only without wires: 789.6 ps (D), 915 ps after global routing (layout trial at 900 ps) |
| R22 | Reference, random traffic, corners, assertions, >= 10 planted bugs all caught | common.md l.39-44 | 35 of 36 caught; the missed one changes nothing observable |
| R23 | Each simulation <= about 2 min; small parameters if a synthesis takes > 10 min | common.md l.29, l.50-51 | met: whole second bench 82 s of processor time (15 min at a load of 45); decoder synthesis 20 min (nothing to shrink) |

## The code and the decisions (bch_code_pkg.sv, gen_gf.py)
g(x) = 61'h1b642bb95045c4ad, degree 60. a^1..a^12 are roots (the even ones are conjugates), so d >= 13 on c[571:0]; the
parity cell makes every stored word even, so d >= 14 on c[572:0]: 7 wrong cells are never within 6 of another code word.
Decision, my reading of ecc.md l.21-23 (the literal one would call a lone wrong parity cell uecc, against
"0 to 6 errors always corrected", l.29; the checker comes to the same reading):
- BM gives L and Lambda. uecc if L > 6, or if Lambda does not have exactly L roots among the 572 real positions
  (fewer roots and roots on shortened positions both show up as fewer than L).
- Parity of c[572:0] differs from L mod 2: the parity cell is wrong too, one more corrected cell; uecc if the total > 6.
- o_ncorr = corrected cells of c[572:0] (markers not counted); 0 with uecc or erased.
- erased (R6) wins and excludes uecc. Data on erased: as read; on uecc: not valid (the attempted correction).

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
- Root search: Lambda(x) = A(x) + L3(x^3) + Lambda5 x^5; A and L3 are affine in the bits of x, read from two 32-entry
  half tables each, Lambda5 x^5 from 1024 XOR forms; three additions per position. A 7:3 counter per group of 7.
- Stage 9 never counts to 8: roots <= deg Lambda <= L for L <= 6, so "count = L" is "count = L mod 4, and for L >= 4
  at least 3 roots". Assertion a_deg checks the premise.
- HOLD = 1 (default): the registers of stages 3-8 load only words with a non-zero syndrome.

## Interface (both: `default_nettype none, one clock, active-low asynchronous reset of valid and flags only)
| module | parameters | inputs | outputs | latency |
|---|---|---|---|---|
| bch_enc | TAG_W = 8 | clk, rst_n, i_valid, i_tag[TAG_W], i_data[512] | o_valid, o_tag, o_code[576] | ENC_LAT = 2 |
| bch_dec | TAG_W = 8, HOLD = 1 | clk, rst_n, i_valid, i_tag[TAG_W], i_code[576] | o_valid, o_tag, o_data[512], o_ncorr[3], o_uecc, o_erased | DEC_LAT = 9 |
o_ncorr and the flags are 0 without o_valid. ENC_LAT, DEC_LAT, K, N, CW, MK are in bch_code_pkg.
Users: `hbf_ecc_dec` (TAG_W 7) four times in `hbf_rd_core.sv` l.288, `hbf_boot_io.sv` l.104-108 (one of each, TAG_W 1),
`hbf_wr_ld.sv` l.108-111 (two encoders). All go by o_valid and the tag, none by the number of cycles: 9 fits, 10 would too.

## Numbers measured (each with the command that reproduces it)
Second bench in C++ with its own reference, every answer compared: `python tb/hbf_ecc/run.py ind` -> results/ecc_ind.json,
1.58 M decoded and 0.20 M encoded words, no wrong answer: all 576 single and all 165,600 double errors of the 576 cells;
60,000 words each with 3, 4, 5, 6 errors, 200,000 with 7, 300,000 with 8..12; bursts of 2..24 cells at every place; errors
only in check, parity and marker cells; erased words with every number of zeros and every marker value; all 39 paths of BM
that 1..6 errors can take and all 63 combinations of zero discrepancies; every sequence of four out of 16 kinds of word
(idle, clean, 1..12 errors, erased, look-alikes); every busy/idle pattern over 13 cycles; 6,000 resets at any moment with
busy inputs; gf_mul for all 2^20 pairs. Idle inputs carry garbage, registers start with random contents. Ten of these tests
again with TAG_W=7 (read path) and with HOLD=0, 356,831 decoded words each: no wrong answer.
Cocotb tests (`python tb/hbf_ecc/run.py func`, also HOLD=0, TAG_W=3): 18 of 18 pass, no assertion fired (D).
Statistics (D) (tb_ecc_stat: encoder -> errors -> decoder -> encoder again): `bash tb/hbf_ecc/stat_runs.sh` (22 runs of
1 M words), then `python tb/hbf_ecc/strength.py` -> results/ecc_strength.json; the checker compared counts and theory:
| wrong cells | words | miscorrected | expected (theory) | | raw BER | words | lost | theory |
|---|---|---|---|---|---|---|---|---|
| 7 (+3 markers in 1 M) | 3 M | 0 | 0 | | 2e-3 | 2 M | 2.000e-4 | 1.857e-4 |
| 8 | 6 M | 226 (3.77e-5) | 229.0 (3.816e-5) | | 3e-3 | 1 M | 1.953e-3 | 1.953e-3 |
| 9 / 10 / 12 | 2 M / 1 M / 1 M | 1 / 40 / 44 | 0.8 / 41.4 / 41.5 | | 5e-3 | 1 M | 2.660e-2 | 2.681e-2 |
| 20 / 21 | 1 M / 1 M | 29 / 0 | 41.5 / 0.4 | | 1e-2 | 1 M | 0.3500 | 0.3502 |
Second bench, 8 cells: 44 of 1.1 M words, 42.0 expected (default run and `TESTS=w8 ... ind WORDS=1000000 SEED=81`).
Theory: P_mis(w) = sum over j <= 6 with j = w mod 2 and overlaps o with w + j - 2o >= 14 of C(w,o) C(573-w,j-o) / 2^60.
Strength (exact binomial over the 573 cells, UBER = P(word lost) / 512; calculated a second time by
`python tb/hbf_ecc/ind_strength.py` -> results/ecc_ind_strength.json, no difference):
| raw BER | 1e-5 | 5e-5 | 1e-4 | 1e-3 | 2e-3 | 3e-3 | 5e-3 | 1e-2 |
|---|---|---|---|---|---|---|---|---|
| word lost | 3.86e-20 | 2.96e-15 | 3.69e-13 | 2.37e-6 | 1.86e-4 | 1.95e-3 | 2.68e-2 | 0.350 |
| 4 KiB page lost | 2.47e-18 | 1.89e-13 | 2.36e-11 | 1.52e-4 | 1.18e-2 | 0.118 | 0.824 | 1.0 |
| UBER | 7.54e-23 | 5.77e-18 | 7.21e-16 | 4.63e-9 | 3.63e-7 | 3.82e-6 | 5.24e-5 | 6.84e-4 |
Largest raw BER: 1.0482e-4 for UBER 1e-15, 7.5280e-5 for 1e-16 (the specification's), 5.4097e-5 for 1e-17. At 7.528e-5 a
page is lost with 3.28e-12, a word is wrong without a flag with 1.0e-20. If every wrong cell of a lost word counted: 5.79e-5.
Words near the erased one (`TESTS=closest python tb/hbf_ecc/run.py ind`: all 31 M sets of three cells through the reference, a
complete list): 11 code words have at most 9 zeros in c[571:0], one of them 8 (cells 36, 86, 287, 307, 327, 355, 443, 466;
data all ones elsewhere), ten of them 9. Each is 12 of the 576 cells away from the erased word (9 in c[572:0] and the three
markers), every other code word at least 14. Data with 0, 1, 2, 3 zeros of their own have at least 31, 17, 16, 14 zeros
after encoding, random data about 286. erased_search.py -> results/ecc_erased.json found the 8-zero word first (D).
An all-ones word with k wrong cells (test "pages", 2,000 words for each k): erased up to k = 8 except when two of the wrong
cells are markers; k = 9: 95 % uecc; from 11 on all uecc. The first answer that is wrong without a flag needs 5 wrong cells
(two markers and three zeros of a look-alike), 2,772 p^5. Not seen as erased, nearly always two wrong markers (3 p^2):
1.7e-8 per word, 1.1e-6 per 4 KiB page at raw BER 7.5e-5; 3.0e-6 and 1.9e-4 at 1e-3 (ind_strength.py).
Synthesis (D) (`FLOW_ROOT=$S/synth_hbf_ecc CPUS=1 FILES="rtl/hbf_ecc/bch_code_pkg.sv rtl/hbf_ecc/bch_<x>.sv"
flow/run_orfs.sh bch_<x> asap7 1000 60 synth`, then `python tb/hbf_ecc/synth_report.py` -> results/ecc_synth.json):
| module | cells | area um^2 | flip-flops | min period, no wires | layout engineers, same RTL, clock gates: after synthesis; with wires |
|---|---|---|---|---|---|
| bch_dec | 76,229 | 10,810.1 | 6,553 | 789.6 ps, stage 8 (lam[46] -> m4_in[7]) | 900 ps: 65,353 cells, 9,614.8 um^2, 761 ps; 915 ps after global routing |
| bch_enc | 11,230 | 1,703.0 | 1,103 | 410.2 ps (d1[73] -> o_code[551]) | 800 ps: 9,291 cells, 1,491.9 um^2, 393 ps; 598 ps after the clock tree |
Calculated, cells only: 4 dec + 2 enc per channel 46,646 um^2, 0.746 mm^2 per stack; with the start-up unit's pair 0.947 mm^2.
Power of the decoder (D) (`FLOW_ROOT=... python tb/hbf_ecc/power.py` -> results/ecc_power.json; OpenSTA, typical corner, 1 GHz,
register activity from test_hold_toggles in results/ecc_hold.json, 0.75 words per cycle; no glitches, wires, clock tree):
raw BER 1e-4: 23.3 mW, 31.0 pJ per word, 0.48 mJ per GB (HOLD=0: 25.7 mW); 1e-3: 32.9 mW, 43.9 pJ, 0.69 mJ (34.6 mW); idle
7.2 mW; 64 decoders at 1e-4: 1.49 W. The hold saves 49 % of the bit changes in the late stages at 1e-4, 34 % at 1e-3.
Planted bugs (`python tb/hbf_ecc/mutate.py` -> results/ecc_mutate.json): 22 of the designer (D), 14 of the checker (8 built one
by one, 6 in one model with a switch per bug, whose control run without a bug had no wrong answer); 35 of 36 caught.
Missed: "late stages load every word": syn[2] still loads dirty words only, so they reload what they hold, bit for bit.

## Assumptions
- Errors are independent and equally likely in every cell, both directions (binomial over 573 cells).
- One decoder sees 0.75 words per cycle (3.07 TB/s over 64 decoders at 1 GHz); power at the typical corner.
- The read path turns the flags into table-12 codes and does not use data of uecc or erased words.

## Independent check (25 Dec 2026)
Field, generator, encoder and decoder built again from the algebra before the design was opened (Python; then `ind_ref.hpp`:
minimal polynomials by trial, extended Euclid, every answer held against "even code word within 6 cells"). All tables of
bch_code_pkg are equal to it. RTL read twice line by line, lint at TAG_W 1, 7, 64 and HOLD 0 without a warning. No error found
in the RTL. Wrong and fixed: (1) these notes said that data with up to 8 zeros have at least 21 zeros after encoding; that was
the minimum of 321 samples, the true minimum is 16 for two zeros, 14 for three, 8 for the look-alike. (2) 5 of the 14 new
planted bugs passed all 18 cocotb tests: a word in decoder stage 8 or in the encoder survives a reset; Lambda_5 or B_5
dropped after BM step 2, seen only when two discrepancies are zero (once in 10^6 words); register length cut to 3 bits.
The second bench catches them and is the first group of mutate.py now.
A changed decoder has to pass: `run.py ind` (default list, TAG_W=7, HOLD=0), `run.py func` (three settings), mutate.py with its
patterns moved to the new text; the latency stands in ind_bench.cpp l.36 and test_ecc.py l.23.

## Open points
1. R18 cannot hold for every data word with the erased rule kept exactly: the code word with 8 zeros reads as erased with only
   its two marker cells wrong, the ten with 9 zeros with 3 wrong cells. The data are scrambled now before the encoder
   (hbf_scr in hbf_wr_ld, taken off in hbf_rd_fill; hbf_boot_io has its own pattern), so no plausible host data come near it.
2. A word of an erased page with two wrong markers is uecc. `hbf_rd_fill` decides by word: the page is retried and, at the last
   stage, reported as lost. Deciding by page (nearly all words erased = erased page) would end that.
3. As a hard macro (105.84 um wide, M2-M5) this decoder could not be routed; one with a local root search and the same latency is
   being made (notes_lay_dec.md). That one and the folded `bch_dec_seq` for the start-up unit are not covered by this check.
4. Encoder power not estimated. 5. tb/hbf/bch_dec_sw.sv gives other (invalid) data on erased words and maybe on uecc.
