# State of every block

From the package down to the hard macros. State of 25 December 2026, 16:18 UTC. 🟢 done · 🟡 under way · ⚪ not started · 🔴 failed, being changed · ➖ a model on purpose, or put aside

Planted faults: one fault at a time is put into the circuit on purpose, and the tests have to notice it. A layout counts as done when it has no routing violations, reaches 1 GHz under typical conditions, and keeps its limits for early signals and slow edges;
under slow conditions the blocks laid out so far reach 670 to 812 MHz. [block_status.html](block_status.html) is the same as a page of its own.

| Block | Module | RTL | Tests | Planted faults found | Layout, 7 nm | What is open |
|---|---|---|---|---|---|---|
| **Package, 2.5D** |  |  |  |  | 🟡 floor plan | Interposer needs 4,956 mm², the limit taken is 4,719 |
| &emsp;**HBF stack ×4** |  |  |  |  |  |  |
| &emsp;&emsp;**NAND core dies** | nand_model | ➖ model | 🟢 6 of 6 |  | ➖ none | A model on purpose: cell timing, wrong cells, failures |
| &emsp;&emsp;**Base die** | `hbf_base_die` | 🟢 written | 🟢 20 of 20 | ⚪ prepared | 🟡 frame ready | Tested with 3 channels; 16 together have not been simulated. A script puts the die together, the 16 strips are still outlines in it |
| &emsp;&emsp;&emsp;Always-on part, resets, power-up | `hbf_aon` `hbf_rst` `hbf_sbreg` | 🟢 repaired | 🟢 13 of 13 | 🟢 17 of 17 | 🟡 to repeat | Laid out without routing violations; repeated because its ports changed. The planted faults are missing clock crossings |
| &emsp;&emsp;&emsp;One channel ×16 | `hbf_base_die_ch` | 🟢 written | 🟡 27 of 28 | ⚪ prepared | 🟡 clock tree | Placed for the first time, with its clock tree and most blocks as outlines. The circuit between the blocks reaches 738 MHz; one slow path sets this and is being repaired, without it 895 MHz. The last test stopped at a mistake of its own and runs again. The files before read 192.0 GB/s with 128 planes |
| &emsp;&emsp;&emsp;&emsp;UCIe adapter | `ucie_adapter` | 🟢 repaired | 🟡 40 of 40 | 🟡 17 of 17 so far | 🟡 queued | Formal proof: no flit lost or doubled. Two more rare faults repaired since noon; tests run again on the final files |
| &emsp;&emsp;&emsp;&emsp;AXI over UCIe | `hbf_link_dev` | 🟢 rebuilt | 🟡 run again | 🟡 run again | 🟡 routing | Buffers moved from 260,000 flip-flops into 57 memories; 18,300 flip-flops are left |
| &emsp;&emsp;&emsp;&emsp;Command routing | `hbf_route` | 🟢 repaired | 🟢 18 of 18 | 🟡 with registers | 🟡 queued | Waiting registers proven never to lose a command |
| &emsp;&emsp;&emsp;&emsp;Read path | `hbf_rd_core` | 🟢 repaired | 🟢 28 of 28 | 🟡 18 of 18 so far | 🟡 placement | Level above the parts: 12 blocks and 44 memories. The first placement reaches 444 MHz, because some control signals run past 1.7 mm of buffers; a better one is being worked on |
| &emsp;&emsp;&emsp;&emsp;&emsp;Read port ×4 | `hbf_rd_port` | 🟢 repaired |  |  | 🟢 1.10 GHz | Second block that is accepted: every check passed, the layout is proven equal to the RTL for all inputs |
| &emsp;&emsp;&emsp;&emsp;&emsp;Page lookup ×4 | `hbf_rd_dir` | 🟢 repaired |  |  | 🟢 1.20 GHz | First block that is accepted: the layout is proven equal to the RTL for all inputs |
| &emsp;&emsp;&emsp;&emsp;&emsp;Crossbar, sense, fill | `hbf_rd_xbar` `_sense` `_fill` | 🟢 written |  |  | 🟡 with read path |  |
| &emsp;&emsp;&emsp;&emsp;&emsp;ECC decoder ×5 | `bch_dec` | 🟢 rebuilt | 🟢 18 of 18 | 🟢 35 of 36 | 🟡 1.04 GHz | Routed without violations at the second try, 754 instead of 962 mm of wire. In the fast corner some signals arrive 7 ps too early; a better version waits for its routing. The missed fault changes only power |
| &emsp;&emsp;&emsp;&emsp;Write path | `hbf_wr_core` | 🟢 repaired | 🟢 45 of 45 | 🟢 55 of 55 | 🟡 two parts |  |
| &emsp;&emsp;&emsp;&emsp;&emsp;Control | `hbf_wr_ctl` | 🟢 repaired |  |  | 🟡 0.99 GHz | With 13 memories. Misses 1 GHz by 7 ps with its pins; second version queued |
| &emsp;&emsp;&emsp;&emsp;&emsp;Open-page table | `hbf_wr_dir` | 🟢 repaired |  |  | 🟡 1.26 GHz | Fourth version: no violation left; the comparison with the RTL is running |
| &emsp;&emsp;&emsp;&emsp;&emsp;Data, encoder, command arbiter | `hbf_dat` | 🟢 written |  |  | 🟡 routing | 32 memories, the three encoders and the arbiter in one block |
| &emsp;&emsp;&emsp;&emsp;Block management | `hbf_blk` | 🟢 repaired | 🟢 75 of 75 | 🟢 73 of 73 | 🟡 1.14 GHz | Second layout with 15 memories, proven equal to the RTL. 13 signals have slow edges; third version queued |
| &emsp;&emsp;&emsp;&emsp;Registers and error log | `hbf_csr` `hbf_log` | 🟢 repaired | 🟢 62 of 62 | 🟢 110 of 112 | 🟡 clock tree | One block of the layout together with heat control, 1.2 GHz in the estimate |
| &emsp;&emsp;&emsp;&emsp;Heat control | `hbf_therm` | 🟢 repaired | 🟢 6 of 6 |  | 🟡 with registers | The alarm now outlasts a shutdown |
| &emsp;&emsp;&emsp;&emsp;Start-up and saved tables | `hbf_boot` | 🟡 one fix | 🟢 22 of 22 | 🟡 9 of 12 | 🟡 queued | A rare case is open: after two starts with a silent table block, an old copy could be believed |
| &emsp;&emsp;&emsp;&emsp;Pins to the core dies | `hbf_pins` | 🟢 written |  |  | 🟡 clock tree | Tested inside the channel |
| &emsp;&emsp;&emsp;UCIe PHY ×16 |  | ➖ put aside |  |  | ➖ put aside | Your decision; a model takes its place |
| &emsp;&emsp;&emsp;Test port, self test, spare connections |  | ⚪ round two |  |  |  | Starts when the channel is finished |
| &emsp;**NPU compute die ×2** |  |  |  |  | 🟡 floor plan | 64 attention tiles have a place on each die, not the 90 that the performance figures assumed |
| &emsp;&emsp;**Flash end** | `npu_flash_end` | 🟢 written | 🟢 54 of 54 | ⚪ open | 🟡 queued | UCIe adapter, AXI over UCIe and four page readers in one block, 0.65 × 1.35 mm. Reads 191.5 GB/s per channel |
| &emsp;&emsp;&emsp;Page reader ×4 | `hbf_rd_lane` | 🟡 last fixes | 🟢 12 of 12 | 🟢 8 of 8 | 🟡 1.16 GHz | Three findings of the outside review are being repaired; the layout is of the version before |
| &emsp;&emsp;**Staging ring in HBM** | `weight_stage` | 🟢 repaired | 🟡 run again | 🟢 23 of 23 | 🟡 queued | 128 instead of 64 slots: with 64, a real layer of V4.1-Flash ran at 176 instead of 192 GB/s |
| &emsp;&emsp;**Expert engine** | `expert_engine` | 🟢 written | 🟡 6 pass so far | ⚪ 24 prepared |  | Whole-engine tests on the final version; speed runs with 16 channels follow |
| &emsp;&emsp;&emsp;Dispatcher, token lists, sums |  | 🟢 written | 🟢 pass | ⚪ with engine | ⚪ open | 800 random runs of the dispatcher |
| &emsp;&emsp;&emsp;Routing, top-k, norm | `router_top4` `block_topk` `norm_rope_q8` | 🟢 written | 🟢 95 of 95 | 🟢 46 of 46 | 🟡 queued | Counts include SwiGLU |
| &emsp;&emsp;&emsp;SwiGLU lanes | `swiglu_q4` | 🟢 written | 🟢 with routing | 🟢 with routing | 🟡 queued |  |
| &emsp;&emsp;&emsp;FP4 tile, 16,384 MACs | `mac_tile_fp4` | 🟢 written | 🟢 pass | 🟢 5 of 5 | 🟡 after the group | 0.4 × 3.0 mm. A new clock trunk reaches all four groups within 3 ps |
| &emsp;&emsp;&emsp;&emsp;Group of 32 rows ×4 | `pe_group_fp4` | 🟢 written |  |  | 🟡 to repeat | 1.34 GHz without routing violations, but in the fast corner some weights arrive 13 ps too early. A new clock tree cures it in a trial; the layout waits for the new row |
| &emsp;&emsp;&emsp;&emsp;&emsp;Row of 128 MACs ×32 | `pe_row_fp4` | 🟢 written |  |  | 🟡 1.23 GHz | 812 MHz in the slow corner; also in 2 nm. New version with the clean power grid waits for its routing |
| &emsp;&emsp;**Attention unit, FP8** | `attn_tile` | 🟢 written | 🟢 18 of 18 | 🟢 36 of 36 | 🟡 queued | Results equal the exact reference bit by bit; cut into groups of 8 rows for the layout |
| &emsp;&emsp;&emsp;FP8 row | `fp8_row` | 🟢 written |  |  | 🟡 1.13 GHz | 739 MHz in the slow corner. No routing violations; new version with the clean power grid queued |
| &emsp;&emsp;&emsp;Exponent, divider, buffers | `attn_exp` `_norm` `_kvbuf` `…` | 🟢 written |  |  | 🟡 queued |  |
| &emsp;&emsp;**HBM4 controller** | `hbm_ctrl` | 🟡 last fixes | 🟡 run again | ⚪ open | ⚪ open | 192 GB/s per channel together with attention traffic; two findings of the outside review are being repaired |
| &emsp;&emsp;**Control processors** |  | ⚪ plan |  |  |  | Plan repaired and calculated for 35 open models: one small RISC-V controller (Ibex) per die |
| &emsp;&emsp;**On-die network and clocks** |  | ⚪ plan |  |  |  | A mesh with two planes, in the same plan; 56 mm² of circuits per die. Nothing is built yet |
| &emsp;**HBM4 stack ×8** | hbm model | ➖ model | 🟢 pass |  | ➖ none | Only a model, as you asked; checked command by command against the HBM4 rules |
