> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Layout of the decoder: hbf_ecc_dec (bch_dec with a new root search)

Files: RTL copy `lay/rtl_dec2` = version 3, the final one (layout d2); `lay/rtl_dec` = version 1 (layout d1). New `rtl/hbf_ecc/bch_root.sv`, written by
`rtl/hbf_ecc/gen_root.py`; changed `bch_dec.sv`, `tb/hbf_ecc/run.py`, `tb/hbf_ecc/mutate.py`; new benches `tb_root.sv` and `check_root.py` (root search
alone), `ring_eq.v` (proof of the data ring), `tb_power.sv`, `power_layout.py`, `power_layout.tcl` (power in read traffic, not used yet), all in
`tb/hbf_ecc`. Programs for the comparison of netlists: `work/dec/pairs` (netlist beside RTL) and `work/dec/lec` (formal, for long XOR sums). Flow `lay/flow/hbf_ecc_dec.mk`, pins `lay/flow/pins/hbf_ecc_dec.txt`.
Ports, latency (9) and the behaviour of HOLD are the ones of the repository.

## Why the old one could not be routed, and what is different now
The old root search multiplied Lambda by constants in tables that all 572 positions shared: 2,300 nets ran over the whole block, 27,000 vertical tracks
were missing after 15 extra rounds of global routing. Now each position gets its value from two neighbours:

* The value of Lambda at position k is written in the basis dual to {1, y, y^2 ..}: bit j is Tr(a^-15j * Lambda(a^-k)). In this form the parts of
  Lambda_5, Lambda_3 and Lambda_6 are single bits of periodic sequences (periods 1023, 341, 341), and the bit j of position k is the bit 0 of position k + 3j (or 5j).
* The part U = Lambda_1 y + Lambda_2 y^2 + Lambda_4 y^4 is a 10-bit word. For words and bits alike: value(k) = value(k + a) + value(k + b) for every
  a, b with 1 + x^a + x^b = 0, so one XOR of two values nearby gives the next one.
* Four slices of 143 positions in the order of the data pins, each a module of its own that synthesis may not merge with the others. Only the 70 bits
  of Lambda go to all four. A slice makes a few start values from Lambda and every other value with at most 5 steps.

## The data line (version 3)
The 512 data bits wait 7 cycles for the decision. The shift register (7 x 512 flip-flops that all change with every word) is now a ring of 7 words: a
one-hot place walks on in every cycle in which a word is on the way, the new word is written there and the oldest one read from there. A word is
written once and never moved, so 204 instead of 1,351 register bits change per cycle in read traffic (all registers 619 instead of 1,766), and
3,072 short paths from register to register, the hard ones for hold, are gone.

## Proof that the function is the same
* Root search: the network is linear in the 70 bits of Lambda (only XOR gates), so 71 patterns (all zero, and each bit alone) prove it for all values.
  `check_root.py` does this on the text of bch_root.sv against its own tables, `tb_root.sv` in the simulator against the old formula of the repository,
  with 15,000 random Lambda (27,147 roots) besides: nothing wrong. That ten zero coordinates mean Lambda = 0 follows from a^15 having degree 10.
* Data ring: `ring_eq.v`, proved by induction (7 steps) for all inputs, valid patterns and resets; with a planted bug the proof fails.
* Tests on version 3: 18 of 18 with HOLD=1, HOLD=0 and TAG_W=3; second bench (C++, own reference) 1,718,011 cycles without a wrong answer, and
  1,718,932 cycles on the design as the synthesis reads it (slang), with 7 tag bits.
* Planted bugs: 41 of 42 caught, two of them in the data ring and five in the root search; number 16 changes no output and no register (listed in `mutate.py`).
* These runs were made before the bench files changed at 18:39 on 25 December. **They have to run once more on the common set** (`func`, `ind`, `mutate.py`).

## Numbers of the layouts (ASAP7, 105.84 x 237.6 um, clock 1,000 ps, 200 ps of the neighbour at every pin)
| | old circuit | d1: new root search | d2: root search and data ring, **final** |
|---|---|---|---|
| overflow of the global routing | 27,332 tracks after 15 extra rounds, stopped | 0 after 3 extra rounds | 0 |
| routing violations | not routed | 0 | 0 |
| area of the cells after synthesis | 9,655 um2 | 11,251 um2 | 11,184 um2 |
| cells | 65,721 | 84,863 | 83,780 |
| wire | - | 753.7 mm | 733.3 mm |
| highest clock TT / SS / FF | - | 1,036 / 690 / 1,425 MHz | 1,039 / 690 / 1,421 MHz |
| set-up at 1,000 ps, TT | - | +34.4 ps | +37.2 ps |
| hold TT / SS / FF | - | +8.1 / +21.8 / **-7.4** ps | +23.9 / +47.0 / +7.1 ps |
| slews over the limit TT / SS / FF | - | 2 / 1,089 / 1 | 0 / 59 / 0 |
| power, random words in every cycle, TT | - | 52.9 mW | 52.9 mW |
| power, clock only, TT | - | 2.3 mW | 3.1 mW |
| voltage drop, worst place, VDD + VSS | - | not measured | 2.9 + 2.9 mV |

At SS the block reaches 690 MHz, not 1,000. With the extra margins that `signoff.tcl` assumes for a real chip ("strict") d2 reaches 960 MHz at TT and misses hold at FF by 13.2 ps.
The gain of the data ring in read traffic (619 instead of 1,766 register bits change per cycle at a raw error rate of 1e-4) is not in the power numbers: they are for random words.

## Is the netlist the same as the RTL?
* RTL = design as the synthesis tool has read it: 153,100 clocks, 5 of 5 tests, 0 differences (d2).
* Netlist of the synthesis = finished netlist after routing: proved for all inputs and states, 15,459 functions, 2 of 2 planted faults found (d2).
* RTL = netlist of the synthesis: **not proved completely.** The step `rtl` of d2 ends "undecided" (26,737 functions, no difference found, 28 min). Which functions stay open was
  looked at on d1 (26,709 functions): a solver alone leaves 426 open (204 in the state of the
  Berlekamp-Massey steps, 132 in the root counters, 50 in Lambda, 25 root bits, 15 in the zero counters). With my program for long XOR sums 265 of them stay
  open (54 in the root counters, 7 root bits, the 204 of the Berlekamp-Massey state) and at most 3 of Lambda; names in `work/dec/log/open_functions_d1.txt`. Reason: sums of products of factors that are long XOR sums themselves;
  the synthesis groups them in another way, so there are no equal inner places for a solver, and written out they do not fit into memory.
* In place of that proof the netlist of the synthesis of d2 ran beside the RTL, all outputs compared in every clock (`work/dec/pairs/gate_pairs.cpp`): 219,507 words with 0 to 8
  wrong cells (each number equally often) and 24,620 of other kinds, 320,000 clocks, 416 resets, no wrong answer against a second reference. One clock differed, the first one after power-up:
  the model of the RTL had not seen a falling edge of the reset yet. With such an edge the first half of the same words (109,811 with 0 to 8 wrong cells, 160,000 clocks) runs without a difference.
  193 of 200 planted faults (one gate inverted) were seen. Four of the other seven sit in the zero counters of the erased test, one in Lambda_5 of stage 5, one in the number of corrected
  cells, one at a net without a name: random words reach them too rarely.
* The finished netlist after routing in the same way: 109,998 words with 0 to 8 wrong cells, 160,000 clocks, 0 differences, 37 of 40 planted faults seen.

## Open
* The three runs on the common set, the same for the serial decoder `bch_dec_seq.sv` (its latency is 87 in the count in which `bch_dec` has 9; the setting for the benches is prepared but not tried,
  `work/dec/seq_bench.patch`).
* Power in read traffic from the finished netlist.
* Design rules of d2: the deck of the kit gives 23,295 markers, 16,850 inside the cells of the kit and 6,445 at wires (5,810 of rule M4.S.5; the other finished blocks have
  1,577 to 4,937 for the same rules). Not judged yet.
