<!-- Part of docs/npu_hbf_design.md, section 9. tools/filldoc.py puts it in. -->

Place and route was done for blocks that are copied unchanged all over the stack, and is now being done for every block of the HBF base die. Most blocks contain logic only. Two of the base die, `hbf_wr_ctl` and `hbf_blk`, also hold memories, for which the kit has only dummy macros. No whole chip has been laid out yet. One channel of the base die has been placed for the first time, with its long wires, but not routed.

![layout](../../results/layout.png)

{{table.layout}}

- **The FP4 row was laid out twice.** The first version belongs to `rtl/pe_row_fp4.sv`. The macro belongs to today's `rtl/pe_row_fp4.sv`: the clock of its registers is switched off when they have nothing to do, and its pins stand where the next row needs them. Placing 32 of these macros together shows that a tile can be built this way: a group consists of 4 lanes with 8 rows each, and four groups make a tile. The areas and power values of the FP4 units in this document come from the macro.
- **Slow corner.** The typical corner is 0.70 V and 25 °C. Only 7 nm has a slow corner, 0.63 V and 100 °C, and no block reaches there the 1 GHz that all rates in this document assume: the FP4 macro stops at {{fp4.slow}} (first version {{fp4first.slow}}), the read lane at {{lane.slow}}, the FP8 row at {{fp8.slow}}. To carry 192 GB/s, an FP4 tile needs 750 MHz. The first version, which ran in the streaming tests, misses that. The whole base die runs on the clock of the UCIe PHY and needs 1 GHz. Section 10 says what a whole step loses otherwise.
- **HBF base die.** The layout is under way, block by block after a [floor plan of one channel](../hbf_base_die.md#floor-plan-of-a-channel). A block counts as finished only if it meets all of these: no routing violation, 1 GHz in the typical corner, hold time in all three corners, no slow edges, the same circuit as the RTL (proved for all inputs), clean connections, pins where the floor plan wants them. Eight blocks are routed without violations. Four of them meet all criteria; the others are laid out once more:

| Block | State |
|---|---|
| `hbf_rd_dir`, page lookup for a quarter of the planes | **Accepted.** Meets every criterion; the finished netlist is proved equal to the RTL |
| `hbf_rd_port`, read port | **Accepted.** Meets every criterion; the finished netlist is proved equal to the RTL |
| `hbf_wr_dir`, table of open pages | **Accepted.** Meets every criterion; the finished netlist is proved equal to the RTL |
| `hbf_blk`, block table, 15 memories | **Accepted.** Meets every criterion; the finished netlist is proved equal to the RTL |
| `hbf_ecc_dec`, decoder of the error correction | First version routed, after its search for wrong cells was rebuilt with short wires (the older one could not be routed). 7 ps of hold time are missing in the fast corner; the next version is under way |
| `hbf_wr_ctl`, control of the write path, 13 memories, holds `hbf_wr_dir` | Second version: 1,162 MHz, proved equal to the RTL; 11 ps of hold time are missing in the fast corner. The third is under way |
| `hbf_wr_pln`, plane scheduler | its circuit has changed since |
| `hbf_die_aon`, always-on part, its own clock is 200 MHz | 30 signals have slow edges; its circuit has changed since |

- **Reserves.** The clocks in the table above come without reserves. A second set takes 25 ps off the clock period and 10 ps off the hold time, lets the delays of the clock tree differ by 5 % and loads every output with 5 fF (assumed values). It costs 7 to 9 % of the clock, and hold time is then missing in most blocks.
- **The group of 32 FP4 rows** meets 1 GHz in the typical corner, but 13 ps of hold time are missing in the fast corner between neighbouring rows, because the clock reaches them up to 96 ps apart. Row, group and tile are laid out again with a clock tree that is built by hand. In a trial with estimated wires all 32 rows then tick within 9 ps, and hold time is met in all corners.
- **Gap at the pins, repaired.** In the first versions of all ten files in `gds/`, the metal of the pins was missing in the drawing: only the shape that marks a pin covered it. Where a block holds others, up to 16 nm of metal were missing between its wires and the inner pins. The step that writes the GDS file now draws the pins, and all ten files were corrected on 25 December. Nothing else in them changed.
- **Power grid.** The recipe of the kit for the power grid breaks rules of the kit itself. The new grid (`flow/pdn.tcl`, `flow/pdn_post.tcl`) breaks none of the 266 rules, neither on empty blocks nor in `hbf_die_aon`. The voltage drops by at most 11.6 mV on both supplies together, 1.7 % of 0.70 V. This is the worst of the blocks calculated so far, `hbf_blk`, at 1 GHz with random data and with an ideal supply above the block.
- The 2 nm and 3 nm kits have no rules for extracting wires, so the wire delay was estimated from the length. The standard cells of the two kits have the same size, so the areas are almost the same, too. The 3 nm power was left out because the power tables of the library are wrong.
- The power values assume that all data change at random in every cycle. Glitches are left out.
- There are no public rules to compare a layout with its circuit (LVS) for these processes. For the INT4/INT8 row and the read lane, the netlist after routing was simulated and compared with the RTL, without any difference. For the base die, a program of our own (`flow/connect.py`) follows the metal shapes in the GDS file and compares every connection with the netlist: no open and no short inside the blocks. The first version did not see the missing metal at the pins; the present one does. It was tried with 150 planted errors and gave the same answer as KLayout each time.

**Design rule check (DRC).** For ASAP7 there is a public KLayout rule file with 266 rules. It now runs on every layout of the base die, independently of the router; the table shows two of them. **The number of violations is not 0.** The FP4 row of the first version gave 6,009 markers in cells of the kit, 14,784 in vias of the old power grid and 845 at the signal wiring. The FP8 row has not been checked this way yet.

| Where from | INT4/INT8 row | Read lane | `hbf_wr_dir`, grid of the kit | `hbf_die_aon`, new grid | Reference design gcd | Rules |
|---|---|---|---|---|---|---|
| Standard cells of the kit | 3,852 | 16,979 | 28,948 | 17,016 | 68 | GATE.ACTIVE.S.4, GATE.S.1, LIG.LISD.S.7, LIG.S.4-5, LIG.SDT.S.8, V0.S.1, V1.S.4 |
| Vias of the power grid | 13,365 | 11,760 | 33,357 | **0** | 180 | V2.M3.AUX.2, V4.M5.AUX.2, V6.S.1-2-3 |
| Signal wiring | 644 | 1,974 | 4,186 | 497 | 18 | M1.S.2, M1.S.6, M4.S.3, M4.S.4, M4.S.5, M5.S.5, V1.S.4 |

- The first two rows come not from our design but **from the kit**: flip-flops and tie cells that fail even when one cell is checked alone, and vias of the power grid that the platform lays down. Their numbers also match the numbers of such cells and vias in the blocks. The ORFS reference design gcd fails in the same way.
- Most violations of the signal wiring concern rules that are missing in the kit file that the router reads (LEF), or are looser there. For a real tape-out, these rules would have to be added and the routing done again.
- From a transistor to its well tap, the longest distance is 12.5 µm. That is within the latch-up limit of 30 µm.
- The rule files for 3 nm and 2 nm are made for commercial tools, so these layouts could not be checked.
- [gds/README.md](../../gds/README.md) lists the files.
