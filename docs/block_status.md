# State of every block

From the package down to the hard macros. State of 25 December 2026, 21:30 UTC. 🟢 done · 🟡 under way · ⚪ not started · 🔴 failed, being changed · ➖ a model on purpose, or put aside

Planted faults: one fault at a time is put into the circuit on purpose, and the tests have to notice it. A layout counts as done when it has no routing violations, reaches 1 GHz under typical conditions, and keeps its limits for early signals and slow edges;
under slow conditions the blocks laid out so far reach 690 to 841 MHz. [block_status.html](block_status.html) is the same as a page of its own.

| Block | Module | RTL | Tests | Planted faults found | Layout, 7 nm | What is open |
|---|---|---|---|---|---|---|
| **Package, 2.5D** |  |  |  |  | 🟡 floor plan | 4,956 mm² of interposer, 5.8 reticles. 5.5 are made today, larger ones are announced for 2027. For hours, heat allows about 0.6 of the 3.07 TB/s per stack |
| &emsp;**HBF stack ×4** |  |  |  |  |  |  |
| &emsp;&emsp;**NAND core dies** | nand_model | ➖ model | 🟢 6 of 6 |  | ➖ none | A model on purpose: cell timing, wrong cells, failures |
| &emsp;&emsp;**Base die** | `hbf_base_die` | 🟡 one repair | 🟡 one open | ⚪ prepared | 🟡 frame ready | All 16 channels at the same time read 3,509 GB/s through the real link, more than the 3,072 wanted; the flash behind it is a stand-in. The same run showed a real fault: after about one start in 120, a link stays dead because both ends wait for each other. The cause is found, the repair is in test. 28 other tests pass |
| &emsp;&emsp;&emsp;Always-on part, resets, power-up | `hbf_aon` `hbf_rst` `hbf_sbreg` | 🟢 repaired | 🟢 13 of 13 | 🟢 17 of 17 | 🟡 to repeat | Laid out without routing violations; repeated because its ports changed. The planted faults are missing clock crossings |
| &emsp;&emsp;&emsp;One channel ×16 | `hbf_base_die_ch` | 🟢 written | 🟢 33 of 33 | 🟡 62 prepared | 🟡 clock tree | On the frozen circuits, also with failing blocks, power cuts and flash dies that do not answer. The wiring between the blocks reaches 859 MHz in the estimate and now sets the clock of the whole channel |
| &emsp;&emsp;&emsp;&emsp;UCIe adapter | `ucie_adapter` | 🟢 final | 🟢 45 of 45 | 🟢 91 of 91 | 🟡 queued | Formal proof at full size: no flit lost, doubled or out of order. 1.06 GHz in the estimate |
| &emsp;&emsp;&emsp;&emsp;AXI over UCIe | `hbf_link_dev` | 🟡 one repair | 🟡 to repeat | 🟡 to repeat | 🟡 clock tree | The start fault is here: an empty message counted as waiting data. Its layout was stopped for the repair. 18,300 flip-flops and 57 memories, 1.04 GHz in the estimate |
| &emsp;&emsp;&emsp;&emsp;Command routing | `hbf_route` | 🟢 repaired | 🟢 18 of 18 | 🟢 with registers | 🟡 queued | Waiting registers proven never to lose a command. 1.13 GHz in the estimate |
| &emsp;&emsp;&emsp;&emsp;Read path | `hbf_rd_core` | 🟢 repaired | 🟢 28 of 28 | 🟡 19 of 19 so far | 🟡 clock tree | Level above the parts: 12 blocks and 44 memories. Was the slowest block of the die with 444 MHz; a planned clock tree brings it to 886 MHz in the estimate |
| &emsp;&emsp;&emsp;&emsp;&emsp;Read port ×4 | `hbf_rd_port` | 🟢 repaired |  |  | 🟢 1.10 GHz | Accepted: every check passed, the layout is proven equal to the RTL for all inputs |
| &emsp;&emsp;&emsp;&emsp;&emsp;Page lookup ×4 | `hbf_rd_dir` | 🟢 repaired |  |  | 🟢 1.20 GHz | Accepted |
| &emsp;&emsp;&emsp;&emsp;&emsp;Crossbar, sense, fill | `hbf_rd_xbar` `_sense` `_fill` | 🟢 written |  |  | 🟡 with read path |  |
| &emsp;&emsp;&emsp;&emsp;&emsp;ECC decoder ×5 | `bch_dec` | 🟢 rebuilt | 🟢 18 of 18 | 🟢 35 of 36 | 🟡 1.04 GHz | In the fast corner some signals arrive 7 ps too early. The next version is routed without a violation, its checks are running. The missed fault changes only power |
| &emsp;&emsp;&emsp;&emsp;Write path | `hbf_wr_core` | 🟢 repaired | 🟢 46 of 46 | 🟢 55 of 55 | 🟡 two parts | Takes 3.48 GB/s of writes per channel; the program time of the flash allows 3.50 |
| &emsp;&emsp;&emsp;&emsp;&emsp;Control | `hbf_wr_ctl` | 🟢 repaired |  |  | 🟡 1.16 GHz | With 13 memories. Proven equal to the RTL, but in the fast corner some signals arrive 11 ps too early; third version is running |
| &emsp;&emsp;&emsp;&emsp;&emsp;Open-page table | `hbf_wr_dir` | 🟢 repaired |  |  | 🟢 1.26 GHz | Accepted |
| &emsp;&emsp;&emsp;&emsp;&emsp;Data, encoder, command arbiter | `hbf_dat` | 🟢 written |  |  | 🟡 clock tree | 32 memories, the three encoders and the arbiter in one block. 1.07 GHz in the estimate |
| &emsp;&emsp;&emsp;&emsp;Block management | `hbf_blk` | 🟢 repaired | 🟢 75 of 75 | 🟢 73 of 73 | 🟢 1.09 GHz | Accepted: 30,293 cells and 15 memories. In random tests, one rare case could erase a wrong block; repaired |
| &emsp;&emsp;&emsp;&emsp;Registers and error log | `hbf_csr` `hbf_log` | 🟢 repaired | 🟢 62 of 62 | 🟢 117 of 117 | 🟡 queued | One block of the layout together with heat control, 1.19 GHz in the estimate |
| &emsp;&emsp;&emsp;&emsp;Heat control | `hbf_therm` | 🟢 repaired | 🟢 6 of 6 |  | 🟡 with registers | With a model of the stack it settles at 84.5 °C. The old start values would have let the flash get to 88 °C |
| &emsp;&emsp;&emsp;&emsp;Start-up and saved tables | `hbf_boot` | 🟢 repaired | 🟡 last repeats | 🟡 to repeat | 🟡 clock tree | Two faults with flash dies that do not answer are repaired. One known way to wrong data is left; it needs three faults at once and is planned for round two. 0.99 GHz in the estimate |
| &emsp;&emsp;&emsp;&emsp;Pins to the core dies | `hbf_pins` | 🟢 written |  |  | 🟡 routing | Tested inside the channel, 955 MHz in the estimate |
| &emsp;&emsp;&emsp;UCIe PHY ×16 |  | ➖ put aside |  |  | ➖ put aside | Your decision; a model takes its place |
| &emsp;&emsp;&emsp;Test port, self test, spare connections |  | ⚪ round two |  |  |  | Starts when all circuits are merged and tested |
| &emsp;**NPU compute die ×2** |  |  |  |  | 🟡 floor plan | 64 attention tiles have a place on each die; all performance figures use this number now |
| &emsp;&emsp;**Flash end** | `npu_flash_end` | 🟢 written | 🟢 54 of 54 | ⚪ open | 🟡 queued | UCIe adapter, AXI over UCIe and four page readers in one block, 0.65 × 1.35 mm. Reads 191.5 GB/s per channel |
| &emsp;&emsp;&emsp;Page reader ×4 | `hbf_rd_lane` | 🟢 repaired | 🟢 12 of 12 | 🟢 8 of 8 | 🟡 queued | Three findings of the outside review repaired |
| &emsp;&emsp;**Staging ring in HBM** | `weight_stage` | 🟢 repaired | 🟢 20 of 20 | 🟢 23 of 23 | 🟡 placed | 128 instead of 64 slots: with 64, a real layer of V4.1-Flash ran at 176 instead of 192 GB/s. 1.09 GHz in the estimate |
| &emsp;&emsp;**Expert engine** | `expert_engine` | 🟢 written | 🟡 6 pass so far | ⚪ 24 prepared | 🟡 first part | The part that shifts activations into the tiles is placed: 1.17 GHz in the estimate. Whole-engine tests on the merged circuits follow |
| &emsp;&emsp;&emsp;Dispatcher, token lists, sums |  | 🟢 written | 🟢 pass | ⚪ with engine | ⚪ open | 800 random runs of the dispatcher |
| &emsp;&emsp;&emsp;Routing, top-k, norm | `router_top4` `block_topk` `norm_rope_q8` | 🟢 written | 🟢 95 of 95 | 🟢 46 of 46 | 🟡 queued | Counts include SwiGLU |
| &emsp;&emsp;&emsp;SwiGLU lanes | `swiglu_q4` | 🟢 written | 🟢 with routing | 🟢 with routing | 🟡 placed | 1.12 GHz in the estimate |
| &emsp;&emsp;&emsp;FP4 tile, 16,384 MACs | `mac_tile_fp4` | 🟢 written | 🟢 pass | 🟢 5 of 5 | 🟡 after the group | 0.4 × 3.0 mm. A new clock trunk reaches all four groups within 3 ps |
| &emsp;&emsp;&emsp;&emsp;Group of 32 rows ×4 | `pe_group_fp4` | 🟢 written |  |  | 🟡 to repeat | 1.34 GHz without routing violations, but in the fast corner some weights arrive 13 ps too early. A new clock tree cures it in a trial; the layout waits for the new row |
| &emsp;&emsp;&emsp;&emsp;&emsp;Row of 128 MACs ×32 | `pe_row_fp4` | 🟢 written |  |  | 🟡 1.23 GHz | 812 MHz in the slow corner; also in 2 nm. New version with the clean power grid waits for its routing, 1.24 GHz in the estimate |
| &emsp;&emsp;**Attention unit, FP8** | `attn_tile` | 🟢 written | 🟢 18 of 18 | 🟢 36 of 36 | 🟡 queued | Results equal the exact reference bit by bit; cut into groups of 8 rows for the layout |
| &emsp;&emsp;&emsp;FP8 row | `fp8_row` | 🟢 written |  |  | 🟡 1.13 GHz | 739 MHz in the slow corner. No routing violations; new version with the clean power grid queued |
| &emsp;&emsp;&emsp;Exponent, divider, buffers | `attn_exp` `_norm` `_kvbuf` `…` | 🟢 written |  |  | 🟡 queued |  |
| &emsp;&emsp;**HBM4 controller** | `hbm_ctrl` | 🟢 repaired | 🟡 20 of 20 small | ⚪ open | ⚪ open | 192 GB/s per channel together with attention traffic. After two repairs all tests pass with one of the eight pseudo-channels, and 263,307 random commands keep every HBM4 rule; the full width is still to be repeated |
| &emsp;&emsp;**Control processors** |  | ⚪ plan |  |  |  | Plan repaired and calculated for 35 open models: one small RISC-V controller (Ibex) per die |
| &emsp;&emsp;**On-die network and clocks** |  | ⚪ plan |  |  |  | A mesh with two planes, in the same plan; 56 mm² of circuits per die. Nothing is built yet |
| &emsp;**HBM4 stack ×8** | hbm model | ➖ model | 🟢 pass |  | ➖ none | Only a model, as you asked; checked command by command against the HBM4 rules |
