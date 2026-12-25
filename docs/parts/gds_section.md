<!-- Part of docs/npu_hbf_design.md, section 9. tools/filldoc.py puts it in. -->

Place and route was done for blocks that are copied unchanged all over the stack. They contain logic only, no SRAM. The whole chip was not laid out.

![layout](../../results/layout.png)

{{table.layout}}

- **The FP4 row was laid out twice.** The first version belongs to `rtl/pe_row_fp4.sv`. The macro belongs to `wip/fp4_tile/`: the clock of its registers is switched off when they have nothing to do, and its pins stand where the next row needs them. Placing 32 of these macros together shows that a tile can be built this way: a group consists of 4 lanes with 8 rows each, and four groups make a tile. The areas and power values of the FP4 units in this document come from the macro.
- **Slow corner.** The typical corner is 0.70 V and 25 °C. Only 7 nm has a slow corner, 0.63 V and 100 °C, and no block reaches there the 1 GHz that all rates in this document assume: the FP4 macro stops at {{fp4.slow}} (first version {{fp4first.slow}}), the read lane at {{lane.slow}}, the FP8 row at {{fp8.slow}}. To carry 192 GB/s, an FP4 tile needs 750 MHz and the link circuit {{slow.need}} MHz. Section 10 says what a whole step would lose.
- **HBF base die.** The layout is under way, block by block after a [floor plan of one channel](../hbf_base_die.md#floor-plan-of-a-channel). Six blocks are laid out without routing violations. All six are repeated once more:
  - Page lookup (`hbf_rd_dir`), 27,026 cells, keeps the state of a quarter of the planes of a channel. 103 signals have slow edges, and its circuit has changed since.
  - Read port (`hbf_rd_port`), 38,099 cells: 2 ps of hold time are missing in the fast corner, and its circuit has changed since.
  - Plane scheduler (`hbf_wr_pln`), 26,463 cells: hold time is met in all corners; its circuit has changed since.
  - Table of open pages (`hbf_wr_dir`), 40,782 cells: hold time is met in all corners; 168 signals have slow edges.
  - Control of the write path (`hbf_wr_ctl`), 23,168 cells with 13 memories on 0.046 mm², the first block of the second level: 1,018 MHz in the typical corner. 122 signals have slow edges and 6 ps of hold time are missing in the fast corner.
  - Always-on part (`hbf_die_aon`), 15,214 cells: its own clock is 200 MHz.
  - One block cannot be routed as it is: in the decoder of the error correction (`bch_dec`), the search for the wrong cells sends about 2,300 signals across the whole block. It is being rebuilt with short wires, with the same function.
- **The group of 32 rows** has only been timed by the router itself, in the typical corner, where it meets 1 GHz. The other corners are still to be run.
- The 2 nm and 3 nm kits have no rules for extracting wires, so the wire delay was estimated from the length. The standard cells of the two kits have the same size, so the areas are almost the same, too. The 3 nm power was left out because the power tables of the library are wrong.
- The power values assume that all data change at random in every cycle. Glitches are left out.
- LVS could not be done. There are no public rules for these processes. Instead, the netlist after routing was simulated and compared with the RTL, without any difference (INT4/INT8 row and read lane).

**Design rule check (DRC).** For ASAP7 there is a public KLayout rule file, so the INT4/INT8 row and the read lane were checked once more, independently of the router. **The number of violations is not 0.** The other 7 nm layouts have not been checked this way yet.

| Where from | INT4/INT8 row | Read lane | Reference design gcd | Rules |
|---|---|---|---|---|
| Standard cells of the kit | 3,852 | 16,979 | 68 | GATE.ACTIVE.S.4, GATE.S.1, LIG.LISD.S.7, LIG.S.4-5, LIG.SDT.S.8, V0.S.1, V1.S.4 |
| Vias of the kit's power grid | 13,365 | 11,760 | 180 | V2.M3.AUX.2, V4.M5.AUX.2 |
| Signal wiring | 644 | 1,974 | 18 | M1.S.2, M1.S.6, M4.S.3, M4.S.4, M4.S.5, M5.S.5, V1.S.4 |

- The first two rows come not from our design but **from the kit**: flip-flops and tie cells that fail even when one cell is checked alone, and vias of the power grid that the platform lays down. Their numbers also match the numbers of such cells and vias in the blocks. The ORFS reference design gcd fails in the same way.
- Most violations of the signal wiring concern rules that are missing in the kit file that the router reads (LEF), or are looser there. For a real tape-out, these rules would have to be added and the routing done again.
- From a transistor to its well tap, the longest distance is 12.4 µm. That is within the latch-up limit of 30 µm.
- The rule files for 3 nm and 2 nm are made for commercial tools, so these layouts could not be checked.
- [gds/README.md](../../gds/README.md) lists the files.
