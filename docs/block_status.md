# State of every block

From the package down to the hard macros. State of 25 December 2026, 09:20 UTC. 🟢 done · 🟡 under way · ⚪ not started · 🔴 failed, being changed · ➖ a model on purpose, or put aside

Planted faults: one fault at a time is put into the circuit on purpose, and the tests have to notice it. A layout counts as done when it has no routing violations and holds its timing at 1 GHz under typical conditions;
under slow conditions the finished blocks reach about 740 to 810 MHz. "Size known" means that the block is translated into gates. [block_status.html](block_status.html) is the same as a page of its own.

| Block | Module | RTL | Tests | Planted faults found | Layout, 7 nm | What is open |
|---|---|---|---|---|---|---|
| **Package, 2.5D** |  |  |  |  | 🟡 floor plan | Interposer needs 4,956 mm², the limit taken is 4,719 |
| &emsp;**HBF stack ×4** |  |  |  |  |  |  |
| &emsp;&emsp;**NAND core dies** | nand_model | ➖ model | 🟢 6 of 6 |  | ➖ none | A model on purpose: cell timing, wrong cells, failures |
| &emsp;&emsp;**Base die** | `hbf_base_die` | 🟢 written | 🟢 18 of 18 | ⚪ prepared | 🟡 floor plan | Tested with 3 channels; 16 together come next |
| &emsp;&emsp;&emsp;Always-on part, resets, power-up | `hbf_aon` `hbf_rst` `hbf_sbreg` | 🟡 last fixes | 🟢 36 of 36 | ⚪ prepared | 🟡 to repeat | Laid out for its own clock of 200 MHz, without routing violations. Repeated because some edges are slow |
| &emsp;&emsp;&emsp;One channel ×16 | `hbf_base_die_ch` | 🟢 written | 🟢 24 of 24 | ⚪ prepared | 🟡 first trial | All real parts together read 192.0 GB/s with 128 planes, and a random mixture of all commands passes. Repeated on the final files |
| &emsp;&emsp;&emsp;&emsp;UCIe adapter | `ucie_adapter` | 🟡 one fix | 🟢 67 of 67 | 🟡 run again | 🟡 timing repair | The outside review found a stale answer after a restart of the link. In the layout, 300 ps of clock delay were not planned for |
| &emsp;&emsp;&emsp;&emsp;AXI over UCIe | `hbf_link_dev` | 🟡 rebuilt | 🟢 27 of 27 | 🟢 19 of 19 | 🟡 placement | Buffers move from flip-flops into memories for the layout; the counts are for the version before |
| &emsp;&emsp;&emsp;&emsp;Command routing | `hbf_route` | 🟡 one fix | 🟢 16 of 16 | 🟡 with registers | 🟡 queued | A read that has waited too long behind a write is refused instead of answered with old data (finding of the outside review) |
| &emsp;&emsp;&emsp;&emsp;Read path | `hbf_rd_core` | 🟡 one fix | 🟢 28 of 28 | 🟢 47 of 47 | 🟡 parts first | If the host repeats damaged reads, a page is from now on judged as a whole (finding of the outside review) |
| &emsp;&emsp;&emsp;&emsp;&emsp;Read port ×4 | `hbf_rd_port` | 🟡 one fix |  |  | 🟡 1.15 GHz | Laid out without routing violations; repeated with the fix and more reserve for hold time |
| &emsp;&emsp;&emsp;&emsp;&emsp;Page lookup | `hbf_rd_dir` | 🟡 one fix |  |  | 🟡 1.18 GHz | Laid out without routing violations; repeated with the fix and faster edges |
| &emsp;&emsp;&emsp;&emsp;&emsp;Crossbar, sense, fill | `hbf_rd_xbar` `_sense` `_fill` | 🟢 written |  |  | ⚪ size known |  |
| &emsp;&emsp;&emsp;&emsp;&emsp;ECC decoder ×4 | `bch_dec` | 🟢 written | 🟢 18 of 18 | 🟡 49 of 58 | 🔴 too many wires | The search for the wrong cells sends 2,300 signals across the block. An engineer of its own rebuilds it with short wires |
| &emsp;&emsp;&emsp;&emsp;Write path | `hbf_wr_core` | 🟡 last fixes | 🟢 76 of 76 | 🟢 48 of 49 | 🟡 control 1.02 GHz | Control part with 13 memories routed without violations, slow edges to repair; data part next. The missed fault only costs speed |
| &emsp;&emsp;&emsp;&emsp;&emsp;Open-page table | `hbf_wr_dir` | 🟢 written |  |  | 🟡 1.17 GHz | Laid out without routing violations; 168 signals with slow edges |
| &emsp;&emsp;&emsp;&emsp;&emsp;Plane scheduler | `hbf_wr_pln` | 🟢 written |  |  | 🟡 1.09 GHz | Laid out without routing violations, hold time met in all corners. Repeated, because the circuit has changed since |
| &emsp;&emsp;&emsp;&emsp;&emsp;Data loader | `hbf_wr_ld` | 🟢 written |  |  | 🟡 inside the data core | Alone it was too dense; now it is laid out together with the memories of the write data |
| &emsp;&emsp;&emsp;&emsp;&emsp;Input, answers, forwarding | `hbf_wr_in` `_ans` `_fw` | 🟢 written |  |  | ⚪ size known |  |
| &emsp;&emsp;&emsp;&emsp;&emsp;ECC encoder ×2 | `bch_enc` | 🟢 written | 🟢 18 of 18 | 🟡 with decoder | ⚪ size known |  |
| &emsp;&emsp;&emsp;&emsp;Block management | `hbf_blk` | 🟡 last fixes | 🟢 110 of 110 | 🟢 66 of 66 | 🟡 routing | Spare blocks, wear levelling, refresh. A lost page read twice no longer costs its whole block |
| &emsp;&emsp;&emsp;&emsp;Command arbiter | `hbf_cmd` | 🟢 written | 🟢 80 of 80 |  | 🟡 queued |  |
| &emsp;&emsp;&emsp;&emsp;Registers and error log | `hbf_csr` `hbf_log` | 🟡 last fixes | 🟢 59 of 59 | 🟡 83 of 92 | 🟡 queued | Tests for the missed faults added, being tried again. Registers, log and heat control become one block of the layout |
| &emsp;&emsp;&emsp;&emsp;Heat control | `hbf_therm` | 🟡 one fix | 🟢 5 of 5 |  | 🟡 with registers | The heat alarm has to outlast a shutdown (finding of the outside review) |
| &emsp;&emsp;&emsp;&emsp;Start-up and saved tables | `hbf_boot` | 🟡 one fix | 🟢 22 of 22 | 🟡 9 of 12 | 🟡 queued | Tables that were lost and rebuilt must not be believed after a reset in between (finding of the outside review) |
| &emsp;&emsp;&emsp;&emsp;Pins to the core dies | `hbf_pins` | 🟢 written |  |  | 🟡 queued | Tested inside the channel |
| &emsp;&emsp;&emsp;UCIe PHY ×16 |  | ➖ put aside |  |  | ➖ put aside | Your decision; a model takes its place |
| &emsp;&emsp;&emsp;Test port, self test, spare connections |  | ⚪ round two |  |  |  | Starts when the channel is finished |
| &emsp;**NPU compute die ×2** |  |  |  |  | 🟡 floor plan |  |
| &emsp;&emsp;**Page reader** | `hbf_rd_lane` | 🟢 repaired | 🟢 12 of 12 | 🟢 8 of 8 | 🟢 1.16 GHz | Layout is of the version before the repair, also in 2 nm (1.14 GHz) |
| &emsp;&emsp;**Staging ring in HBM** | `weight_stage` | 🟢 repaired | 🟡 9 of 10 | 🟢 23 of 23 | 🟡 queued | Repair passes with the real HBM4 controller. One test still fails: a slot number can be reused too early. The version in the expert engine solves it |
| &emsp;&emsp;**UCIe end** | `hbf_link_host` `ucie_adapter` | 🟡 rebuilt | 🟡 27 of 27 |  | ⚪ waits | Same circuits as in the base die |
| &emsp;&emsp;**Expert engine** | `expert_engine` | 🟢 written | 🟡 6 pass so far | ⚪ 24 prepared |  | Whole-engine tests on the final version; speed runs with 16 channels follow |
| &emsp;&emsp;&emsp;Dispatcher, token lists, sums |  | 🟢 written | 🟢 pass | ⚪ with engine | ⚪ open | 800 random runs of the dispatcher |
| &emsp;&emsp;&emsp;Routing, top-k, norm | `router_top4` `block_topk` `norm_rope_q8` | 🟢 written | 🟢 95 of 95 | 🟢 46 of 46 | ⚪ size known | Counts include SwiGLU |
| &emsp;&emsp;&emsp;SwiGLU lanes | `swiglu_q4` | 🟢 written | 🟢 with routing | 🟢 with routing | 🟡 queued |  |
| &emsp;&emsp;&emsp;FP4 tile, 16,384 MACs | `mac_tile_fp4` | 🟢 written | 🟢 pass | 🟢 5 of 5 | 🟡 routing | 0.4 × 3.0 mm. Clock tree finished with 152 ps of margin at 1 GHz; the first try could not be routed at one edge |
| &emsp;&emsp;&emsp;&emsp;Group of 32 rows ×4 | `pe_group_fp4` | 🟢 written |  |  | 🟢 1 GHz | No routing violations, 255 ps of margin; other corners not run yet |
| &emsp;&emsp;&emsp;&emsp;&emsp;Row of 128 MACs ×32 | `pe_row_fp4` | 🟢 written |  |  | 🟢 1.23 GHz | 812 MHz in the slow corner; also in 2 nm |
| &emsp;&emsp;**Attention unit, FP8** | `attn_tile` | 🟢 written | 🟢 18 of 18 | 🟢 36 of 36 | 🟡 row first | Results equal the exact reference bit by bit; multipliers busy in every cycle |
| &emsp;&emsp;&emsp;FP8 row | `fp8_row` | 🟢 written |  |  | 🟢 1.13 GHz | 739 MHz in the slow corner. No routing violations; rule check still to be done |
| &emsp;&emsp;&emsp;Exponent, divider, buffers | `attn_exp` `_norm` `_kvbuf` `…` | 🟢 written |  |  | ⚪ size known |  |
| &emsp;&emsp;**HBM4 controller** | `hbm_ctrl` | 🟡 last fixes | 🟡 run again | ⚪ open | ⚪ open | 192 GB/s per channel together with attention traffic |
| &emsp;&emsp;**Control processors** |  | ⚪ plan |  |  |  | Plan written, being checked: small RISC-V controllers (Ibex), one per die |
| &emsp;&emsp;**On-die network and clocks** |  | ⚪ plan |  |  |  | Plan written, being checked: a mesh over all tiles. Two bus strips laid out to measure delay and energy |
| &emsp;**HBM4 stack ×8** | hbm model | ➖ model | 🟢 pass |  | ➖ none | Only a model, as you asked; checked command by command against the HBM4 rules |
