> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Layout engineer `dec`: a decoder that can be routed

You take over ONE block from the layout engineer `read`: **`hbf_ecc_dec`** (= `bch_dec` + a thin wrapper), the error-correction decoder of the HBF base die. Four stand side by side in every channel,
64 on the die, so it is the logic block that counts most. Read first: `docs/design/layout.md` (rules, levels, what "finished" means), the last 25 lines of `docs/design/layout_news.md`, `$S/lay/flow/README.md` if it
exists, `docs/design/verify.md` for the way we test. `S=$S`, repository `M=this repository` (do not switch branches there, do not change files there).

## State
* RTL `$M/rtl/hbf_ecc/{bch_code_pkg,bch_dec}.sv`, `$M/rtl/hbf/hbf_ecc_dec.sv`; the layout copy `$S/lay/rtl_read/rtl/{hbf_ecc,hbf}` is the same. Tests `$M/tb/hbf_ecc` (18 tests, three settings; planted bugs in
  `mutate` runs, see `docs/notes/notes_ecc*.md` and `$M/results/ecc_*.json`). An independent verifier is working on the present version in `$S/build/ecc_v`; leave their files alone.
* One word of 576 cells per cycle, latency 9 cycles, 65,353 cells, 9,615 um2, 790 ps (7 nm, typical).
* Pins: `$S/lay/flow/pins/hbf_ecc_dec.txt`: code word at the bottom (M5), data at the top (M5), 105.84 um wide. As a level-1 macro it may use M2 to M5 only.
* **Both layouts failed or will fail in global routing** (105.84 x 302.4 um: stopped; 105.84 x 237.6 um: after 15 extra rounds still 27,000 tracks too few, all VERTICAL, over the whole width between y = 140 and
  180 um, and it does not get better from round to round). Reports: `$S/lay/runs/hbf_ecc_dec_asap7_900_TAG_W7_cg_hard*/reports/asap7/hbf_ecc_dec/base/congestion-*.rpt`; `python3 $S/dbg/congest.py <run> 20` sums them up.
* An older run with M6 and M7 allowed (flat, square, 61 % full, `$S/pnr15/bch_dec_asap7_900_TAG_W7_cg`) did pass global routing after 15 minutes of processor time. It was stopped in detailed routing, for no fault of its own.

## Why (my measurement on the placed block)
Sum of the vertical spans of all nets: 689 mm; 4,059 nets run more than 50 um up or down. The data pipeline needs 512 of about 3,800 tracks, that is fine. The rest is **stage 8, the root search**: its tables are shared by all
572 positions: `bank5` 1,024 nets, `a_lo/a_hi` 640, `l3_lo/l3_hi` 640, `l3` 3,410 nets that each serve two positions 341 places apart. Few gates, but some 2,300 nets that each visit the whole block: by my estimate 800 of 1,200 mm.

## What to do
1. **Make the wires local; a few more gates are welcome, wires are what is scarce.** Ideas, not orders:
   * Position k is a root when A(x) + L3(x^3) + L5 x^5 = 0 at x = a^-k. A - Lambda_0, L3 and L5 are linear, so along the positions they obey the same linear relations as the powers of a. With x^10 + x^3 + 1:
     value(k) = value(k-3) + value(k-10) = value(k-6) + value(k-20) = value(k-12) + value(k-40) for A - Lambda_0: ten XOR gates per position, from near neighbours. For x^3 the three-term relations are (23,48), (27,86), (12,91), for x^5
     (24,49), (31,65), (5,77) (my calculation, `$S/dbg/chien.py`; more terms give shorter distances; the minimal polynomials are in `bch_code_pkg.sv`). In the dual basis the ten bits of L5 x^5 are ten neighbours of one bit sequence.
   * Cut the 572 positions into slices (8 to 16) that stand along x under their own data bits. Each slice gets only the 70 coefficient bits, or its own start values, and does the rest inside. No signal between slices except the root count.
   * One more pipeline stage (start values of all slices in one cycle, search in the next) is allowed: latency 10 instead of 9, `DEC_LAT` in the package. Look first at who relies on the 9 (`hbf_rd_fill`, `hbf_rd_core`, the bench) and tell `read` in the news.
   * Look at the other stages too once this one is solved: the syndromes (60 XOR trees over the whole width), the Berlekamp-Massey steps, the data pipeline (3,584 flip-flops), the enable nets.
   * The other way out is M6 and M7 inside the macro. Then its power has to come from M7/M8 of the level above; that has to be agreed with `read` (core) and `chan` (strip). Take it only if the first way does not reach 237.6 um of height.
2. Work in your own copy `$S/lay/rtl_dec` (rtl, tb, results). Same ports, same function, same behaviour of `HOLD` (clean words must not switch the late stages: nearly every word is clean, that is where the power is).
3. **Prove that the function is the same**, not only by the 18 tests: the sum for every position is linear in the 70 coefficient bits, so 71 patterns (each bit alone, and none) compared with a reference calculated from powers of a prove it for all.
   Rerun all tests in the three settings, the planted bugs of the decoder, and add two planted bugs in the new structure.
4. Synthesis, then the layout through the queue (`python3 $S/lay/flow/lay.py add ...`, priority 90; see how `read` started its runs in `$S/lay/jobs/hbf_ecc_dec*.json`), with `src` = your copy. Look at the first global routing after one or
   two extra rounds (`congest.py`): when it does not shrink quickly, stop the run and change the design instead of waiting. Target: 105.84 um wide, at most 237.6 um high (lower is better: the read core gets the room), 0 routing
   violations, 1.0 GHz typical with 200 ps left at the pins, hold met at TT, SS and FF, slews clean, gate-level run passes.
5. Tell `read` and `chan` the final height in the news as soon as you are sure of it (one line, with the time). Write `docs/notes/notes_lay_dec.md` (half a page: structure, numbers before and after, what was proven and how, open points).
The machine has 4 processors for everybody: one heavy job of yours at a time, `echo -4 > /proc/self/autogroup` first, build folder `$S/build/lay_dec` (tests there get a good share), at most 2 GB. Disk is nearly full: delete your own
intermediate files. Write simple English. Stop only programs that you started.
