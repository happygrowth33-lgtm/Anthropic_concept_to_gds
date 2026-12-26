# Debug module and JTAG

RISC-V debug module of the PULP platform (ETH Zurich and University of Bologna), Solderpad Hardware License 0.51 (`LICENSE`), debug ROM partly from SiFive, Apache-2.0 (`LICENSE.SiFive`). Taken from Croc, https://github.com/pulp-platform/croc, commit `76a7693c3e3abbc258d88d06946af5549c982a4a` (17 December 2026),
which holds https://github.com/pulp-platform/riscv-dbg, commit `13835b1d45f013a0760ecebd744fee6cf2e3b96a` (branch `verilator-phsauter`) and small patches of Croc.

- `src/`, `debug_rom/`: debug module, its memory, JTAG port with its clock crossing.
- `common_cells/`: what they need from https://github.com/pulp-platform/common_cells (Solderpad 0.51, `common_cells/LICENSE`) and `tc_clk.sv` from tech_cells_generic (Solderpad 0.51), as they lie in Croc.

Used by `rtl/soc/ctl_core.sv`. Changes: none.
