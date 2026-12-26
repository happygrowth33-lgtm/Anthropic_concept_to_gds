# State of every block

From the package down to the hard macros. State of 26 December 2026, 03:47 UTC. 🟢 done · 🟡 under way · ⚪ not started · 🔴 failed, being changed · ➖ a model on purpose, or put aside

Planted faults: one fault at a time is put into the circuit on purpose, and the tests have to notice it. A layout counts as done when it has no routing violations, reaches 1 GHz under typical conditions, and keeps its limits for early signals and slow edges;
under slow conditions most finished blocks reach 690 to 870 MHz. [block_status.html](block_status.html) is the same as a page of its own.

| Block | Module | RTL | Tests | Planted faults found | Layout, 7 nm | What is open |
|---|---|---|---|---|---|---|
| **Package, 2.5D** |  |  |  |  | 🟡 floor plan | 4,956 mm² of interposer, 5.8 reticles. 5.5 are made today, larger ones are announced for 2027. For hours, heat allows about 0.6 of the 3.07 TB/s per stack |
| &emsp;**HBF stack ×4** |  |  |  |  |  |  |
| &emsp;&emsp;**NAND core dies** | nand_model | ➖ model | 🟢 6 of 6 |  | ➖ none | A model on purpose: cell timing, wrong cells, failures |
| &emsp;&emsp;**Base die** | `hbf_base_die` | 🟢 repaired | 🟡 16 channels pass | 🟡 90 to run | 🟡 frame drawn | All 16 channels together read 3,509 GB/s through the real link on today's circuits; 3,072 are wanted. The flash behind them is a stand-in in this run. A run with everything real has not been built yet |
| &emsp;&emsp;&emsp;Always-on part, resets, power-up | `hbf_aon` `hbf_rst` `hbf_sbreg` | 🟢 repaired | 🟢 14 of 14 | 🟢 21 of 21 | 🟢 all accepted | The always-on part reaches 1.15 GHz where 200 MHz are needed, the sideband registers 1.63 GHz. The planted faults are missing clock crossings |
| &emsp;&emsp;&emsp;One channel ×16 | `hbf_base_die_ch` | 🟢 frozen | 🟢 35 of 35 | 🟡 2 of 62 so far | 🟡 clock tree | One seed at the small size, also with failing blocks, power cuts and flash dies that do not answer. 795 MHz in the estimate with the real pins of all nine blocks, 538 under slow conditions: two connections between blocks need a register stage each |
| &emsp;&emsp;&emsp;&emsp;UCIe adapter | `ucie_adapter` | 🟢 final | 🟢 45 of 45 | 🟢 91 of 91 | 🟡 clock tree | Formal proof at full size: no flit lost, doubled or out of order. 1.06 GHz in the estimate, 44 slow edges to repair |
| &emsp;&emsp;&emsp;&emsp;AXI over UCIe | `hbf_link_dev` | 🟢 repaired | 🟢 36 of 36 | 🟢 50 of 50 | 🟡 in routing | About one start in 120 stayed dead for ever. Repaired at both ends; 1,280 starts since then, none dead. 1.05 GHz in the estimate |
| &emsp;&emsp;&emsp;&emsp;Command routing | `hbf_route` | 🟢 frozen | 🟢 18 of 18 | 🟢 with registers | 🟡 clock tree | 1.13 GHz in the estimate, no violation at this stage. Its formal proof has to be adapted to the rebuilt files |
| &emsp;&emsp;&emsp;&emsp;Read path | `hbf_rd_core` | 🟢 frozen | 🟢 30 of 30 | 🟡 19 of 60 so far | 🟡 clock tree | Level above the parts: 12 blocks, 44 memories, 157,703 cells. 1.02 GHz in the estimate, 444 MHz before its clock tree was planned. Whether it can be routed as it is, is open |
| &emsp;&emsp;&emsp;&emsp;&emsp;Read port ×4 | `hbf_rd_port` | 🟢 frozen |  |  | 🟢 1.10 GHz | Accepted: every check passed, the layout is proven equal to the RTL for all inputs |
| &emsp;&emsp;&emsp;&emsp;&emsp;Page lookup ×4 | `hbf_rd_dir` | 🟢 frozen |  |  | 🟢 1.20 GHz | Accepted |
| &emsp;&emsp;&emsp;&emsp;&emsp;Crossbar, sense, fill | `hbf_rd_xbar` `_sense` `_fill` | 🟢 frozen |  |  | 🟡 with read path |  |
| &emsp;&emsp;&emsp;&emsp;&emsp;ECC decoder ×5 | `hbf_ecc_dec` | 🟢 frozen | 🟢 18 of 18 | 🟢 41 of 42 | 🟢 1.04 GHz | Accepted. The missed fault changes only power. Layout and RTL decoded 219,507 words without a difference; the formal comparison stays undecided for 426 of 26,709 functions |
| &emsp;&emsp;&emsp;&emsp;Write path | `hbf_wr_core` | 🟢 frozen | 🟢 46 of 46 | 🟢 55 of 55 | 🟡 two of three | Takes 3.48 GB/s of writes per channel; the program time of the flash allows 3.50 |
| &emsp;&emsp;&emsp;&emsp;&emsp;Control | `hbf_wr_ctl` | 🟢 frozen |  |  | 🟢 1.16 GHz | Accepted, with 13 memories. The hold miss of the version before is repaired |
| &emsp;&emsp;&emsp;&emsp;&emsp;Waiting pages | `hbf_wr_dir` | 🟢 frozen |  |  | 🟢 1.26 GHz | Accepted |
| &emsp;&emsp;&emsp;&emsp;&emsp;Data, encoder, command arbiter | `hbf_dat` | 🟢 frozen | 🟢 8 of 8 |  | 🟡 one of two | The only part that talks to the flash dies, hbf_cmd, is accepted with 1.83 GHz. Data and encoder: 98,004 cells, 1.08 GHz in the estimate, 415 slow edges to repair. The tests are those of the arbiter |
| &emsp;&emsp;&emsp;&emsp;Block management | `hbf_blk` | 🟢 frozen | 🟢 28 of 28 | 🟢 73 of 73 | 🟢 1.09 GHz | Accepted: 30,293 cells and 15 memories |
| &emsp;&emsp;&emsp;&emsp;Registers and error log | `hbf_csr` `hbf_log` | 🟢 frozen | 🟢 63 of 63 | 🟢 117 of 117 | 🟡 in routing | One layout together with heat control (hbf_mgt), 1.20 GHz in the estimate, no violation at this stage |
| &emsp;&emsp;&emsp;&emsp;Heat control | `hbf_therm` | 🟢 frozen | 🟢 10 of 10 | 🟢 35 of 35 | 🟡 with registers | With a model of the stack it settles at 84.5 °C |
| &emsp;&emsp;&emsp;&emsp;Start-up and saved tables | `hbf_boot` | 🟢 frozen | 🟡 22 to repeat | 🟡 64 to run | 🟡 clock tree | First start, service, warm start and power cuts pass on the frozen files. One known way to wrong data is left; it needs three faults at once and is planned for round two. 1.00 GHz in the estimate |
| &emsp;&emsp;&emsp;&emsp;Pins to the core dies | `hbf_pins` | 🟢 frozen |  |  | 🟡 roughly routed | Tested inside the channel, 982 MHz in the estimate |
| &emsp;&emsp;&emsp;UCIe PHY ×16 |  | ➖ put aside |  |  | ➖ put aside | Put aside for now; a model takes its place |
| &emsp;&emsp;&emsp;Test port, self test, spare connections |  | ⚪ round two |  |  |  | Not started |
| &emsp;**NPU compute die ×2** |  |  |  |  | 🟡 floor plan | 64 attention tiles have a place on each die; all performance figures use this number |
| &emsp;&emsp;**Flash end** | `npu_flash_end` | 🟢 written | 🟢 6 of 6 | ⚪ open | 🟡 clock tree | UCIe adapter, link, registers and four page readers, 0.65 × 1.35 mm. 1.23 GHz in the estimate |
| &emsp;&emsp;&emsp;Page reader ×4 | `npu_rd_lane` | 🟢 repaired | 🟢 12 of 12 | 🟢 8 of 8 | 🟡 placed | The clock step stopped: two cells find no legal place. 0.92 GHz in the estimate after placement |
| &emsp;&emsp;&emsp;AXI over UCIe, NPU side | `npu_link_host` | 🟢 repaired | 🟢 36 of 36 |  | 🟡 clock tree | 219.4 GB/s of read data per link. 1.05 GHz in the estimate, 282 slow edges |
| &emsp;&emsp;**Staging ring in HBM** | `weight_stage` | 🟢 repaired | 🟢 20 of 20 | 🟢 23 of 23 | 🟡 clock tree | 1.09 GHz in the estimate, 25 slow edges. Its formal proof has to be adapted to the rebuilt files |
| &emsp;&emsp;**Expert engine** | `expert_engine` | 🟢 written | 🟢 10 of 10 | ⚪ 24 prepared | 🟡 clock tree | 191.5 GB/s of weights per channel. The slowest part is npu_mid_core with 949 MHz in the estimate; npu_hbm_end and npu_edge_a stopped in the clock step because their memories get data too early |
| &emsp;&emsp;&emsp;Dispatcher, token lists, sums | `npu_disp` `eng_reduce` | 🟢 written | 🟢 pass | ⚪ with engine | 🟡 clock tree | 1.17 and 1.24 GHz in the estimate |
| &emsp;&emsp;&emsp;Routing, top-k, norm | `router_top4` `block_topk` `norm_rope_unit` | 🟢 written | 🟢 95 of 95 | 🟢 46 of 46 | 🟡 clock tree | 1.10, 1.17 and 0.99 GHz in the estimate; the router with its token lists and five memories 1.07 GHz, as reported by another agent. Counts include SwiGLU |
| &emsp;&emsp;&emsp;SwiGLU lanes | `swiglu_lane` | 🟢 written | 🟢 with routing | 🟢 with routing | 🟢 1.12 GHz | Accepted, the first compute block of the NPU; 748 MHz under slow conditions |
| &emsp;&emsp;&emsp;FP4 tile, 16,384 MACs | `mac_tile_fp4` | 🟢 written | 🟢 8 of 8 | 🟢 5 of 5 | 🟡 floor plan | 0.4 × 3.0 mm. Macros, power grid and pins have their places, as reported by another agent. Waits for its group and row |
| &emsp;&emsp;&emsp;&emsp;Group of 32 rows ×4 | `pe_group_fp4` | 🟢 written |  |  | 🟡 to repeat | The first version was routed; in the fast corner some weights arrive 13 ps too early. A new clock tree cures it in a trial |
| &emsp;&emsp;&emsp;&emsp;&emsp;Row of 128 MACs ×32 | `pe_row_fp4` | 🟢 written |  |  | 🟡 clock tree | The first version was routed: 1,232 MHz, 812 under slow conditions, also in 2 nm. New version with a clean power grid: 1.23 GHz in the estimate, 116 slow edges |
| &emsp;&emsp;**Attention unit, FP8** | `attn_tile` | 🟢 written | 🟢 18 of 18 | 🟢 36 of 36 | 🟡 wires drawn | Equal to the exact reference bit by bit; the version for the layout passes with 8, 16 and 32 rows. Another agent has drawn the wires between its 34 blocks: every signal is connected, both supplies still lie in four pieces, and its clock has not been checked |
| &emsp;&emsp;&emsp;FP8 row | `fp8_row_core` | 🟢 written |  |  | 🟢 1.09 GHz | Accepted, the first block of the attention unit; 720 MHz under slow conditions. A tile holds many of these rows side by side |
| &emsp;&emsp;&emsp;Groups of rows, head, wires | `attn_group` `attn_head` `attn_turn` | 🟢 written |  |  | 🟡 clock tree | 1.01 and 1.04 GHz in the estimate |
| &emsp;&emsp;**HBM4 controller** | `hbm_ctrl` | 🟢 repaired | 🟡 20 of 20 small | ⚪ open | 🟡 clock tree | 192 GB/s per channel together with attention traffic. All tests pass with one of the eight pseudo-channels, and 263,307 random commands keep every HBM4 rule; the full width is still to be repeated. Layout by another agent, as reported: 131,958 cells, 96 memories, 1.06 GHz in the estimate |
| &emsp;&emsp;**Control processors** |  | ⚪ plan |  |  |  | Plan repaired and calculated for 35 open models: one small RISC-V controller (Ibex) per die |
| &emsp;&emsp;**On-die network and clocks** |  | ⚪ plan |  |  |  | A mesh with two planes, in the same plan; 56 mm² of circuits per die. Nothing is built yet |
| &emsp;**HBM4 stack ×8** | hbm model | ➖ model | 🟢 pass |  | ➖ none | A model on purpose, checked command by command against the HBM4 rules |
