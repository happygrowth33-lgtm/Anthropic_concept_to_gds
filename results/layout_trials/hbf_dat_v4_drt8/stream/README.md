# hbf_dat V4 physical trial

This trial starts with the routed database identified by the SHA-256 value in [the eight-net repair](../measured/seventh.json). It leaves the reference build and project acceptance state unchanged. The top cell is hbf_dat, with a 209.952 µm by 803.520 µm die.

| Check | Measured result |
| --- | --- |
| [Placement and fill](measured/fill.json) | 100,181 pre-existing placements retained and 126,130 fillers or decaps added. Signal routes, supply metal, I/O pins and Verilog retained. |
| [Pin plan](measured/sides.json) | All 4,421 signal ports match the required edge and layer. Two supply pins add 97 shapes on M7. |
| [GDS readback](measured/geometry.json) | Exact match to the filled DEF across 226,311 instances and 1,749,585 via references. Master names, orientations and positions checked with multiplicity. |
| [Connectivity](measured/connect.json) | 95,133 nets, 728,179 pins and 4,421 signal ports. No connectivity faults. VDD and VSS each form one connected piece. All 22 macro supply contacts have metal. |
| [Independent pieces of metal](measured/patches.json) | Two isolated 84 nm pieces on M4 and M5. The longest individual rectangle spans 75 nm. Both net route records are byte-identical in the original, repaired and filled DEF. |
| [Synthesis to route equivalence](measured/lec.json) | 41,837 functions match. Both test faults detected. |

## Reproduction

1. Use the same ASAP7 RVT platform as the routed checkpoint. Run [fill.tcl](fill.tcl) in OpenROAD with the selected database at /tmp/routed.odb and a writable /work. [inspect_fill.py](inspect_fill.py) compares the pre-fill and filled DEF and removes only empty tap cell instances from the logical Verilog.
2. Build the ASAP7 stream with the ORFS def2stream utility, standard-cell GDS, the four macro LEFs and [tech.py](tech.py). Draw top-level pins using the project metal pin step. The SRAM masters are deliberately empty cells.
3. Run the following commands from the verification archive with the companion GDS and DEF decompressed. KLayout Python bindings and the project connectivity engine are required.

    python3 stream/geometry.py filled.def merged.gds lef/asap7sc7p5t_28_R_1x_220121a.lef lef readback.json

    python3 flow/connect.py merged.gds netlist/logic.v connected.json lef/hbf_dat.lef lef/ram2p_2048x128.lef lef/ram2p_256x14.lef lef/ram2p_256x29.lef lef/ram2p_64x64m.lef

    python3 stream/plots.py merged.gds routing/original.rpt stream/measured/geometry.json plots

The plots show M2 through M7 in the overview and M2 through the marked layer in each crop. The annotated coordinates come from the eight original markers.

## Scope

The design has eight ram2p_2048x128 instances and one each of ram2p_256x14, ram2p_256x29 and ram2p_64x64m. The connection test uses SRAM boundary pins and does not check internal bit cells. The GDS grid is 0.25 nm. All checked placement and via origins fall exactly on the 1 nm DEF grid.

The zero-marker result covers the modified 12 µm by 116 µm region. The connection test spans the full trial stream. The project still needs its complete DRC, timing and acceptance checks. Review the [ASAP7 license](ASAP7-LICENSE.txt) alongside the standard-cell data.
