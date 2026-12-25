# Hand-over: decoder of the error correction (hbf_ecc_dec), 25 December 2026, 22:50 UTC

BCH code over GF(2^10), t = 6, 572 cells + parity cell + 3 marker cells = 576 cells per word, 512 of them data. One word per cycle, latency 9 clock
edges. 4 decoders per channel, 64 on the base die. The block of the layout is `hbf_ecc_dec` (thin wrapper around `bch_dec`, 7 tag bits, HOLD=1).

## 1. What I own
| file (common set `merge/repo`) | md5 | content |
|---|---|---|
| rtl/hbf_ecc/bch_dec.sv | 2d9fc2ab | decoder, version 3: data line is a ring of 7 words, no shift register |
| rtl/hbf_ecc/bch_root.sv | 5410d1d3 | root search with neighbour steps, written by gen_root.py; never change it by hand |
| rtl/hbf_ecc/gen_root.py | 04c69074 | the generator (`--check` tells whether bch_root.sv is up to date) |
| rtl/hbf_ecc/bch_code_pkg.sv, bch_enc.sv | 280aef4a, 6d23ecbb | tables and encoder, unchanged |
| rtl/hbf/hbf_ecc_dec.sv | 4e6f1f5f | the block of the layout |
| tb/hbf_ecc: tb_ecc_ind.sv, ind_bench.cpp, run.py, mutate.py, tb_root.sv, check_root.py, ring_eq.v, power_layout.* | same as in the common set | benches |
| lay/flow/hbf_ecc_dec.mk, lay/flow/pins/hbf_ecc_dec.txt | | settings and pin places of the layout |
The serial decoder rtl/hbf_ecc/bch_dec_seq.sv (83bf85da, for the start-up unit) belongs to `host`; I was asked to test it.
Structure, reasons and proofs of the circuit: `notes_lay_dec.md`.

## 2. State
**Layout d2 (version 3), run `hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2`: finished 21:50.** 105.84 x 237.6 um, 83,780 cells, no memories, 0 routing violations
(16,546 / 3,500 / 2,374 / 25 / 1 / 1 / 0 from round to round), wire 733.3 mm, 6,551 registers, clock tree 183..273 ps at TT. At a clock of 1,000 ps with 200 ps
of the neighbour at every pin:

| corner | set-up | highest clock | hold, register to register | slews over the limit | power, random words every cycle | idle |
|---|---|---|---|---|---|---|
| TT | +37.2 ps | 1,039 MHz | +23.9 ps | 0 | 52.9 mW | 3.1 mW |
| SS | -449.4 ps | 690 MHz | +47.0 ps | 59 (worst 15 % over) | 41.6 mW | 2.7 mW |
| FF | +296.2 ps | 1,421 MHz | +7.1 ps | 0 | 71.7 mW | 4.2 mW |

Load limits kept in all three. With the extra margins that `signoff.tcl` assumes ("strict"): TT set-up -42.1 ps (960 MHz), hold +0.6; FF hold -13.2.
Checks of d2 (`lay/runs/<run>.check/*.json`): connect clean; sides: all 1,111 pins on their places; lec: finished netlist = netlist of the synthesis for all inputs and
states (15,459 functions, 2 of 2 planted faults found); **rtl: "undecided"** (26,737 functions, no difference found; see below); drc: the rule deck of the kit gives 23,295 markers, 16,850 of them inside the cells of the kit and
6,445 at wires (5,810 of rule M4.S.5; the other finished blocks have 1,577 to 4,937, for the same rules); nobody has judged them yet. Voltage drop at TT 0.70 V, random words in every cycle: 2.9 mV on VDD
and 2.9 mV on VSS at worst (35 mV allowed).
I have looked at the picture: five dense clouds (four slices of the root search, syndromes) around the lines of Lambda, no detours, nothing outside the outline.
Layout d1 (version 1) is finished too, but d2 replaces it (d1 missed hold at FF by 7.4 ps).

**Tests of version 3** (made before the bench files changed at 18:39, so they have to run once more on the common set): cocotb bench 18 of 18 with HOLD=1, HOLD=0 and
TAG_W=3; second bench in C++ with its own reference 1,718,011 cycles, no wrong answer; 41 of 42 planted bugs caught, number 16 changes nothing that a test
could see (known, listed in mutate.py). Root search: 71 patterns prove it (it is linear), 15,000 random ones besides. Data ring = shift register: proved by induction.
RTL against the design as the synthesis tool has read it: 153,100 clocks, 5 of 5 tests, 0 differences.

**NOT proven: RTL = netlist of the synthesis.** The step `rtl` of d2 says only "undecided". Which functions stay open was looked at on d1 (26,709 functions):
* A solver alone (`same` in lay/flow/lec_rtl.py) leaves **426 open**: 204 in `st` (state of the Berlekamp-Massey steps, stages 3 to 7: Lambda, B, gamma, L), 107 in
  `m4_in` and 25 in `pc` (root counters), 50 in `lam` (Lambda on its way into the root search), 25 in `rt` (root bits), 15 in `z2 z3 z4` (zero counters).
* My program `xor_eq.py` closes z2, z3, z4 completely, 67 of 70 in lam (5 of its 8 left overs with SAT, 3 not tried), and leaves 61 in m4_in + pc + rt
  (36 + 18 + 7) and 306 in st. **Open in both programs: 265 functions** (204 in st, 36 in m4_in, 18 in pc, 7 in rt) and at most 3 of lam.
  The 204 of st: 72 / 16 / 113 / 3 in the stages 4 / 5 / 6 / 7; 91 bits of B, 85 of Lambda, 20 of gamma, 8 of L. All names in `work/dec/log/open_functions_d1.txt`. No comparison has ever found a difference.
* Why they stay open: st holds sums of products of two field elements that are long XOR sums themselves, the counters products of ten such sums; the synthesis groups them in
  another way, so the two networks have no equal inner places that a solver could use, and written out the products do not fit into memory.

**In place of that proof** (condition of the exception for the step rtl): netlists of d2 beside the RTL, all outputs compared in every clock, answers also against a second reference
(`gate_pairs`, words with 0 to 8 wrong cells equally often, idle cycles with garbage, resets). Netlist of the synthesis: **219,507 words with 0 to 8 wrong cells** and 24,620 of other kinds,
320,000 clocks, 416 resets, 0 wrong answers. One clock differed, the first after power-up in one stream, still inside the reset: the model of the RTL had not seen a falling edge of the
reset yet. With such an edge the first half of the same words (109,811 with 0 to 8 wrong cells, 160,000 clocks) runs with 0 differences. 193 of 200 planted faults were seen; the other seven
sit where random words come too rarely (4 in the zero counters, 1 in Lambda_5 of stage 5, 1 in the number of corrected cells, 1 at a net without a name). The finished netlist after routing (6_final.v, 592 clock gates) in the same way: 109,998 words with 0 to 8 wrong cells and 12,183 others, 160,000 clocks, 179 resets, 0 differences, 0 wrong answers, 37 of 40 planted faults seen.

**Serial decoder bch_dec_seq.sv:** tested only by tb_dec_seq.sv (200,000 words beside bch_dec, 0 different). Its own runs in the two benches do not exist yet; the
benches need a setting for it (see 3.4). In the count in which bch_dec has 9, its latency is 87 clock edges by reading the code (not measured yet).

## 3. Next steps, in this order
1. **Judge d2**: all steps of its check have ended (22:48). To judge: the 6,445 markers of the rule deck at wires, and the exception for the step rtl (section 2). `lay/plan/ready.md` names d2 already.
2. **Netlist beside RTL again, if the circuit changes** (times here at a load of 38: 24 min to build at 0.9 GB, 2 min for 160,000 clocks at 0.1 GB):
   `net2gates.py <1_2_yosys.v> hbf_ecc_dec functions.txt x.gates; build.sh <copy of the repository> <folder>; <folder>/gate_pairs x.gates CLOCKS=2500 BLOCKS=2 SEED=2 FAULTS=200`.
   Passed: "0 different, 0 wrong against the reference", exit code 0, nearly all planted faults seen.
3. **Runs on the common set, bch_dec: not started** (0.9 GB, one compiler): `python tb/hbf_ecc/run.py ind TAG_W=7`, `ind HOLD=0`, `func`, `func HOLD=0`, `func TAG_W=3` (each 7 to 15 min here at the noon load,
   build and run together), then `python tb/hbf_ecc/mutate.py` (42 bugs; 24 of them took 107 min here). Passed: "all answers right", "TESTS=18 PASS=18", 41 caught + number 16.
4. **bch_dec_seq in the same benches: prepared, neither built nor run**: `work/dec/seq_bench.patch` (apply in the repository with -p1) adds SEQ=1 to func and ind, for example
   `python tb/hbf_ecc/run.py ind SEQ=1 TAG_W=1`. Planted bugs for mutate.py are not written. What it does: parameter for the decoder in tb_ecc_ind.sv and tb_ecc.sv; latency 87 in place of 9; a new word only when the last answer is out (assertion
   `a_one`); test_hold_toggles does not apply; the reset test needs up to 90 idle clocks in front of the reset; a list of its own planted bugs for mutate.py. The model is small
   (seconds to build), about 130 million clocks for the full word lists (estimate).
5. **Power in read traffic** (`tb/hbf_ecc/power_layout.py`, new form never tried): its build of the netlist needs 1.3 GB, the power step 2 GB. The number of register bits that change is
   known already: 619 per cycle at a raw error rate of 1e-4 (1,766 with the old shift register).

## 4. Traps
- The four slices of bch_root.sv need `(* keep_hierarchy *)`: it keeps the synthesis from sharing sums across the whole block, which is what made the old circuit miss 27,332 tracks in
  global routing. Not tried without it.
- Detailed routing of this block looks stuck after its third round (2,374 violations) and is clean four rounds later: do not stop it. 41 min of processor time, 1.9 GB; the report step needs 2.5 GB.
- The step rtl: 2.7 GB measured on d1, 1.2 GB by its own count on d2, 28 min; Verilator on the gate netlist 1.3 GB (use gate_pairs instead).
- `flow/gate_test.py` gives the reset to a finished netlist only at the next falling clock edge, so the test `reset` of the second bench fails there although the netlist is right. Better:
  `logic r = 1'b0; always_ff @(negedge clk) r <= 1'b1; wire rst_n_g = rst_n | ~r;`.
- Own gate simulators: an edge must do nothing while an asynchronous reset is low. Models of Verilator reset at a falling edge of rst_n, not at a level: give them one at power-up.
- `xor_eq.py` works register group by group; the whole block at once needs more than 3.4 GB.
- mutate.py: the patterns for bch_root.sv contain line numbers of the generator's output; after a new run of gen_root.py other lines have to be chosen.
- A container without `--cpu-shares` gets about 1 % of a processor beside running layouts.

FINAL 22:57 UTC

FINAL 22:57 UTC
