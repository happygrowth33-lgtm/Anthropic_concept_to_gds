# Work in progress: processor, mesh, DMA, HBF side (branch `work/cpu-mesh-dma`)
**Nothing here is finished or accepted.** This branch saves the files of blocks that are being designed and tested right now, so that nothing gets lost and others can read them. Finished blocks go to `main` with their results; use `main` for everything else.
State of 26 December 2026, 11:00 UTC. Each block has a designer (RTL, page) and a checker (bench) who work at the same time.

| Block | Files | State |
|---|---|---|
| Mesh with source-synchronous links | `rtl/soc/{ss_port, gray_port, mesh_router, mesh_node, link_*, own_port, beat_pack}.sv`, `tb/soc/mesh/`, `flow/soc_*`, `flow/{ss_port, gray_port, mesh_*}` | link: first test of the designer passed (phase moves by 1,760 ps, no error in 20 seeds, error found at 1,800 ps). Router, node, mesh: written, tests wait |
| Controller (Ibex, RV32IMC) | `rtl/soc/{ctl_*, pkt_if, csr_chain, reg_cdc, dma_regs}.sv`, `sw/ctl/`, `tb/soc/ctl/`, `docs/design/ctl.md`, `third_party/{ibex, riscv-dbg}` | written, lint clean, not simulated; six findings of the checker from reading are open |
| DMA between flash, HBM and strip (compute die) | `rtl/soc/chan_*.sv`, `rtl/npu/{npu_mid_copy, npu_wr_back}.sv`, changes in nine files of `rtl/npu` and `rtl/engine`, `tb/soc/dma/`, `docs/design/dma.md` | written, lint clean, not simulated |
| Small processor of the HBF base die, no copy engine | `rtl/hbf/hbf_mcu*.sv`, `sw/hbf/`, `tb/soc/hbf/`, `docs/design/hbf_ctl.md`, `wip/hbf/hbf_mcu_die.patch` (the change of the die) | written, tests wait; five findings of the checker from reading are open |
| Speed of a flash channel with real layer shapes | `tb/perf/` | bench written, first runs |
| Speed of the whole package, bus widths | `model/sim/`, `model/bus_widths.py`, `docs/bus_widths.md`, `results/bus_widths.json` | in work |
| Floor plan against state of the layouts | `tools/floorplan_check.py`, `flow/plan/floor_*` | in work |
| Both real dies in one simulation | `tb/two_die/`, changes in `tb/hbf_die/`, `docs/handover/chip_level.md`, `reviews/later_findings/lost_link/` | small sizes: some seeds pass, some fail; causes are being looked for |

Notes on a layout: the changes in `rtl/npu` touch `npu_edge_a`, `npu_edge_b`, `npu_mid_core`, `npu_hbm_end`, `npu_flash_end`, `npu_strip` and `npu_channel`; the processor of the base die touches both bands (`hbf_die_band`). No accepted layout changes, but the layouts of these blocks have to start again from the synthesis when the changes go to `main`.
In scripts `$S` stands for the folder with the tools of the machine on which they ran.
