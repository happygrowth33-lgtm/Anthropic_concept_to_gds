> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Layout of the decoder: hbf_ecc_dec (bch_dec with a new root search)

Files: RTL copy `lay/rtl_dec2` = version 3, the final one (layout d2); `lay/rtl_dec` = version 1 (layout d1). New `rtl/hbf_ecc/bch_root.sv`, written by
`rtl/hbf_ecc/gen_root.py`; changed `bch_dec.sv`, `tb/hbf_ecc/run.py`, `tb/hbf_ecc/mutate.py`; new benches `tb_root.sv` and `check_root.py` (root search
alone), `ring_eq.v` (proof of the data ring), `gates_ind.py` (second bench on a finished netlist), `tb_power.sv`, `power_layout.py`, `power_layout.tcl`
(power in read traffic), all in `tb/hbf_ecc`. Flow `lay/flow/hbf_ecc_dec.mk`, pins `lay/flow/pins/hbf_ecc_dec.txt`.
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
