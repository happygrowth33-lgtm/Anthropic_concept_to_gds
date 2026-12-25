> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Block `ecc`: error correction of the HBF base die (folder rtl/hbf_ecc, tb/hbf_ecc)

OCP HBF v0.7.0 asks the base die for "ECC encoding and decoding" (4.4) and for the status codes of table 12
(UECC 0x4/0x6, high correctable errors 0x5, erased page 0x7), but leaves the code to the vendor. No vendor has
published one. This is our choice; keep it exactly, because the NAND model and the controller are built on it.

## The code, fixed
- One code word per 64-byte beat: 576 cells = 512 data + 64 spare (12.5 %, the usual share of a NAND page).
- BCH over GF(2^10), primitive polynomial x^10 + x^3 + 1, designed distance for t = 6: roots a^1, a^3, ..., a^11,
  generator of degree 60, shortened to 572 bits. Check the degree yourself.
- Bit order of a stored word c[575:0]: c[511:0] = data, data bit i is the coefficient of x^(60+i);
  c[571:512] = parity, bit 512+j is the coefficient of x^j; c[572] = XOR of c[571:0], so that seven errors are
  detected and not miscorrected; c[575:573] = 000 in a programmed word. Erased cells read 1.
- Erased word: at least two of the three marker cells read 1 and at most 8 cells of c[571:0] read 0.

## Modules
- `bch_enc`: data[511:0] -> c[575:0], one word per cycle, pipelined.
- `bch_dec`: one word per cycle, fixed latency (aim for 20 cycles or fewer, say what you reach), a tag of
  parameterised width that travels along, outputs: valid, tag, corrected data, number of corrected cells (0..6),
  `uecc`, `erased`. Syndromes by XOR trees with proper pipelining; key equation without inversion (binary
  Berlekamp-Massey, t steps, unrolled); parallel root search over all 572 positions. A word is `uecc` when the
  number of roots does not match the degree, when the parity cell disagrees with the number of corrections, or when
  a root falls on a shortened position. Clock-gate or hold the late stages when syndromes are zero, since nearly
  every word is clean: measure the toggling this saves if you can.
- Generate constant tables and XOR equations with a small Python script (`rtl/hbf_ecc/gen_gf.py` writing a
  SystemVerilog package) or with SystemVerilog constant functions; the source of truth must be readable.

## Proof
- Reference decoder in Python (table based, independent of the RTL structure). 0 to 6 errors always corrected
  (random positions, all single positions, bursts, errors only in parity, only in the marker cells); 7 errors always
  flagged (exhaustive reasoning plus a large random sample); 8 and more: measure the miscorrection rate on at least
  200,000 words and compare with theory.
- Erased words with 0..8 zeros flagged; words with programmed data never flagged with up to 6 errors.
- Table: raw bit error rate versus probability of an uncorrectable 64-byte word and of a 4 KiB page, and the largest
  raw error rate that still gives an uncorrectable bit error rate of 1e-15 and 1e-17 (binomial, exact arithmetic),
  checked by simulation where the rate is high enough. -> `results/ecc_strength.json`
- Synthesis of `bch_enc` and `bch_dec` on asap7 at 1,000 ps: cells, area, minimum period. Four decoders and two
  encoders serve one channel, 64 decoders a stack. Report area and estimate the power per corrected gigabyte.
