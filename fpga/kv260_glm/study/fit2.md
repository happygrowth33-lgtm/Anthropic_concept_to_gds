> Study document of 2 January 2027, written by one engineer of the cloud session and kept as written.
> Later findings overturned parts of it: see [PLAN.md](../PLAN.md), section 5. `S` and `<work>` stand for work folders of that session; those files are not in the repository.

# What of our RTL fits into the KV260 (XCK26)? Second pass ("fit2"), 2 January 2027

Part: 117,120 LUT, 234,240 FF, 144 BRAM36, 64 URAM, 1,248 DSP (Vivado report, a run record of the other agent).
70 % = 82.0k LUT, 164.0k FF, 100 BRAM36, 45 URAM, 874 DSP.
Marks: **T** = number of the earlier engineer ("fit"), not repeated. **T=** = theirs, repeated by me. **M** = mine.
S = <work>. Their stat files: S/dbg/fpga/fit/*.stat. Mine: S/dbg/fpga/fit2/run/*.stat, queues j1.out to j4.out, q.out.

## 0. Answer
1. The smallest compute die that is meant to play a model step (soc_small) does not fit, by far. One of its 4 attention tiles (~154k LUT), one of its 2 expert channels (~314k) and one of its 8 full-width mesh nodes (127k) are each larger than the whole FPGA. There is also no evidence that soc_small has ever played a step, and it does not elaborate as committed.
2. What can fit is a cut expert path: ONE FP4 tile with ONE row (512 multipliers), weight staging and flash read lanes, one SwiGLU lane, the Ibex controller: 62.4k LUT (53 %) as a sum of measured parts, BEFORE the glue, which is not written. It needs RTL changes, which are not made or simulated. Attention, routing, norms, mesh, HBM controller, both link ends and the base die stay outside (ARM cores, or other bitstreams).
3. The base-die read path of one channel at 16 planes is 49.2k LUT without decoders. Its four parallel BCH decoders add 98.6k (24.7k each, first size ever obtained). So it fits only with serial decoders (2.6k each) or one shared decoder, and then in a bitstream of its own.
4. Both dies plus the UCIe link together in one bitstream: no. The two link ends with both adapters are 89k LUT alone.
5. All counts are Yosys, unplaced. No Vivado run was possible. Do not read them closer than about +-30 %.

## 1. Smallest complete configurations
| Configuration | Contents | Plays a model step? |
|---|---|---|
| `rtl/soc/soc_small_pkg.sv`, section [demo] of tools/soc/dies.toml (written by mkpkg.py; mkchip.py only makes product-size step tables) | mesh 3x4, 2 HBM ports, 4 attention tiles x 8 rows, 2 vector tiles with 1 cluster and an own Ibex each, expert engine with 2 channels x 2 tiles x 4 rows, 1 controller, 1 half, 1 die; XA_W 9, HA_W 13, ACT_WORDS 2048 | top soc_small.sv exists only on branch work/cpu-mesh-dma. WIP.md: "Being written". I found only lint and elaboration, no run |
| tb/soc/distributed (main) | 2 compute dies, 4 HBF stacks x 16 channels, 2 controllers; per die one 8-row attention tile, norm/rope, routers, HBM slice, 2-channel engine | yes, in simulation (README: demo_a, demo_b, 2/2 runs each); Python still does dispatch, scalar work, sampling |
| tb/soc/connected | 2 controllers, two 2-channel engines, 4 stacks with one active channel each; attention and vector in software | partly |
| tb/soc/die (run_mini) | the blocks one after the other | staged |
| tb/two_die | 2 channels, both dies, PL_LG 4, BLK_LG 4, LB_W 2, SPARES 2: smallest flash configuration | flash path only |
| tb/tb_m4.sv with rtl/m4_slice.sv | one channel: 4 read lanes, staging, 2 FP4 tiles; stored runs with ROWS=2 | expert products only. This is the best starting point for the FPGA |

package.patch and package_sources.py (tb/soc) patch private copies for the package run; they add progress signals and write acknowledgements and do not make anything smaller.

Tree of soc_small (branch):
```
soc_small
 +- mesh_node x8 (2 planes) + node_regs      127.0k LUT each at 2048 bit
 +- mesh_end x2 (2nd plane, x = 0)           not synthesized
 +- ring_link x2 + mem_port x2
 |    +- mem_node, mem_end, hbm_ctrl         28.6k + 2.3k + 10.4k
 +- tile_att x4                              not synthesized as a whole
 |    +- tile_ctl 8.0k, tile_out 8.8k
 |    +- attn_tile (8 rows FP8)              32.8k + 8 x 15.1k
 |    +- operand RAM, lists
 +- vec_tile x2 (own Ibex, router, SwiGLU, norm/rope)   66.9k
 +- soc_eng                                  not synthesized as a whole
 |    +- eng_adapter 10.5k, eng_act_half
 |    +- expert_engine: npu_disp + eng_channel x2
 |         +- npu_rd_core 3.7k (small) .. 12.8k
 |         +- npu_strip: 32 x pe_row_fp4 (8.1k), 4 x swiglu_lane (5.2k), middle 32.3k
 |         +- chan_mem, chan_store
 +- soc_half
 +- ctl_tile: ctl_core (Ibex + debug + packet interface) 18.4k, ctl_mem, reg_cdc, dma_regs, csr_chain
```
Its memory (T, elaboration only): 38.8 Mbit, at least 2,511 BRAM36 by the earlier estimate script, which misses two kinds of RAM. The part has 144. Width, not bits, is the cause: words of 2,048 bits need 29 BRAM36 side by side whatever the depth.

## 2. What is hostile to an FPGA
| Item | Where | What the FPGA build needs |
|---|---|---|
| **`SYNTHESIS` removes parameters** | rtl/hbf: hbf_wr_ctl.sv:8, hbf_channel.sv:24, hbf_rd_core.sv:41, hbf_base_die_ch.sv:17 | The most dangerous item: with SYNTHESIS defined, parameters of inner blocks are dropped silently and product sizes come in. Change these four to `HARD_MACROS`, as rtl/npu, rtl/attn and weight_stage.sv already do. Both engineers did that in copies. Define SYNTHESIS, do not define HARD_MACROS |
| Layout cells | npu_spine.sv:30, attn_spine.sv:13, attn_trunk.sv:34, hbf_die_pins.sv:86 behind NPU_KIT_CELLS / HBF_KIT_CELLS | leave the defines off; leave npu_kit.sv, hbf_die_kit.sv and rtl/lay/*.sv out of the file list |
| Clock gate with latch | vec_core.sv:65 and ibex_top through prim_clock_gating (always_latch); 1 latch in the controller, 2 in the vector tile | own prim_clock_gating with BUFGCE |
| Clock from a register | soc_half.sv:37 `assign clk_h = div` | BUFGCE_DIV, or one clock with an enable |
| Falling-edge registers, clock made by logic | link_word.sv:100-101, hbf_die_aon.sv | drop: on one clock the source-synchronous links are wires or a small FIFO |
| Several clocks | ss_port, gray_port, mem_link, link_word, reg_cdc, soc_sync, hbf_sync*, hbf_die_pins, ucie_logphy_rx | run all on one clock. If crossings stay: ASYNC_REG on soc_sync_ff / hbf_sync and max-delay constraints (no such attribute in rtl/) |
| Memories with one read and one write port, synchronous read | ram_1r1w.sv, vec_ram (vec_mem.sv), mem_fifo (mem_pkg.sv), ctl_mem ROM | infer BRAM as written. Very wide and shallow: set ram_style to distributed or make the words narrower |
| RAM with a write enable per BIT | hbf_ram_bw.sv | becomes LUTRAM (512 x RAM256X1D in hbf_rd_core = most of its 5.1k LUTRAM). It also inverts the word when read and written at once (a trap for tests): write an FPGA version without that |
| Queues with asynchronous read | hbf_fifo.sv (LUTRAM), eng_fifo.sv (packed array: **flip-flops**, one instance in the staging block: 2.1k LUT + 4.1k FF), mesh queues link_word.sv:20 (flip-flops: 68k to 190k FF per node) | one file each with LUTRAM |
| ROM contents | ctl_mem.sv:30 $readmemh(ROM_FILE) | hex file at a path that the tool sees |
| Asynchronous resets | 193 of 261 files | allowed (FDCE/FDPE). Costs packing into DSP and BRAM output registers and SRLs; no change needed at first |
| Kept hierarchy | keep_hierarchy on fp8_dot16, bch_root, soc_sync, link_word, mesh_router, ucie_adapter_tx, hbf_tap | harmless; remove for area, except soc_sync |
| Hand-made gates | `GATES`, `HBM_PIECES`, *_CDC_RANDOM | leave undefined |
| Tri-state, inout, delays | none in synthesizable code; $realtime and $urandom only in checks and random-crossing branches | nothing |

## 3. Sizes
**Tools.** Yosys 0.68 with the slang plugin (S/dbg/fpga/fit/ys/bin/yosys -m slang), synth_xilinx -family xcup, with the endless optimisation loop cut to 3 rounds. Yosys' own Verilog reader fails on 7 of 8 files that I tried. "ns" is an unplaced guess (LUT 0.11 ns, net 0.35 ns). LUT excludes INV (inverters, which Vivado mostly absorbs) and LUTRAM.
"Box" = black box, **not in the count**.

### 3.1 Repeats
| Block | Theirs LUT / FF | Mine LUT / FF | |
|---|---|---|---|
| swiglu_lane (small) | 5,216 / 2,032, 20 DSP | 5,216 / 2,032, 20 DSP | same |
| chan_dma, defaults (medium) | 14,920 / 3,763 | 14,920 / 3,763 | same |
| tile_ctl (changed source: F_W added) | 8,030 / 10,150, 2 DSP | 8,030 / 10,150, 2 DSP | same; repeated from their source |
| directory probe (their calibration) | 8,363 / 3,564 | 8,363 / 3,564 | same |
| hbf_rd_core PL_LG 4, BLK_LG 4, box: 4 bch_dec (changed source) | 44,499 / 30,024, 124 BRAM18 | 44,103 / 29,928, 124 BRAM18 | I used main's hbf_rd_dir; theirs has a patch that is not on main. 0.9 % apart |

Their bookkeeping can be trusted. The method itself is another matter:

### 3.2 How good is the count? (M)
| Block | 3-round flow LUT | stock synth_xilinx LUT (yowasp-yosys 0.72, slang --threads 1) | Vivado 2022.2, routed |
|---|---|---|---|
| swiglu_lane | 5,216 | 3,796 | - |
| directory probe | 8,363 | 7,114 | 6,404 LUT, 4,207 FF, incl. board wrapper |
| ucie_adapter_rx | 5,521 | 3,712 | - (the other agent's probe of a changed receiver: 6,443 incl. test harness, not comparable) |
| pe_row_fp4 | 8,131-8,157 (T) | 8,430 | - |
| fp8_row_core | 15,109 (T) | 17,693 | - |

So the 3-round flow counts up to 1.5 times too much for selection and control logic, but not for the FP4 and FP8 rows, which even grow a little. "Yosys counts 1.3 times too much" is no general rule. I apply no discount below; the controller, the staging and the links may come out smaller. The earlier claim that yowasp 0.72 cannot read our files is wrong: it needs `--threads 1`.

### 3.3 Blocks, in the order asked
| Block | Parameters | Box | LUT | LUTRAM | FF | DSP | BRAM36 | ns | By |
|---|---|---|---|---|---|---|---|---|---|
| ctl_core + Ibex | chip size, NSTK 2 | - | 20,363 | 16 | 7,972 | 1 | 0 | 11.7 | T |
| same, small | NSTK 1, XN=YN=4 | - | 18,425 | 16 | 7,596 | 1 | 0 | 11.3 | T |
| same, no packet interface | PKT=0 | - | 8,090 | 16 | 3,799 | 1 | 0 | 11.4 | T |
| ctl_mem (program RAM 128 KB, ROM, packet RAM) | default | - | 32 | 0 | 0 | 0 | 40.5 | - | **M** |
| mesh_router, 2nd plane | W=634 | - | 7,662 | 0 | 919 | 0 | 0 | 3.5 | T |
| mesh_node | MD=2048 | - | **127,008** | 0 | 189,907 | 0 | 0 | | T |
| mesh_node | MD=256 | - | 49,880 | 0 | 68,051 | 0 | 0 | | T |
| pkt_if | XN=YN=4 | - | 10,247 | 0 | 3,816 | 0 | 0 | 6.8 | T |
| chan_dma | A_W 25, BLK_LG 10, BANK_LG 5 | - | 14,920 | 0 | 3,763 | 0 | 0 | 4.3 | T= |
| chan_port (chan_dma + chan_mem) | default | - | 17,025 | 3,552 | 8,235 | 0 | 1 | | T |
| pe_row_fp4 (128 products) | NOUT 8 | - | 8,131 | 0 | 3,209 | 8 | 0 | 5.1 | T |
| pe_row_fp4 (32 products) | NOUT 2 | - | 2,128 | 0 | 923 | 2 | 0 | 5.1 | T |
| pe_group_fp4, 4 rows x 1 lane | N 4, NL 1 | - | 32,602 | 0 | 12,838 | 32 | 0 | | T |
| **mac_tile_fp4_core, 1 row x 4 lanes** | ROWS 1, XA_W 9 | - | 33,101 | 0 | 18,403 | 32 | 0 | 5.1 | **M** |
| swiglu_lane | default | - | 5,216 | 0 | 2,032 | 20 | 0 | 4.5 | T= |
| router_top4 | EXPERTS 40 | - | 9,561 | 0 | 5,448 | 24 | 0 | 4.6 | T |
| router_top4 | EXPERTS 384 | - | 9,480 | 0 | 5,562 | 24 | 0 | 4.6 | T |
| block_topk | K 16, PORTS 1 | - | 5,325 | 0 | 4,326 | 0 | 0 | 5.1 | T |
| fp8_row_core (64 products) | default | - | 15,109 | 0 | 2,295 | 0 | 0 | 9.0 | T |
| attn_tile | ROWS 8, NR 8 | 8 x fp8_row_core | 32,826 | 80 | 11,721 | 1 | **153** | | T |
| norm_rope_q8 | default | - | 12,895 | 0 | 9,696 | 73 | 0 | 5.8 | T |
| vec_tile | small: NCL 1, EXPERTS 40 | - | 66,924 | 864 | 55,028 | 100 | 37 | | T |
| ucie_adapter_wrap | default | - | 16,355 | 2,328 | 11,215 | 0 | 0 | 5.5 | T |
| of it ucie_adapter_rx | default | - | 5,521 | 0 | 2,131 | 0 | 0 | 5.1 | **M** |
| AXI over UCIe, base-die end (hbf_link_dev) | default | - | 32,324 | 1,280 | 20,250 | 0 | 62.5 | 5.9 | T |
| AXI over UCIe, compute-die end (npu_link_host) | default | - | 17,956 | 0 | 17,166 | 0 | 0 | 4.9 | T |
| weight_stage | PART_LG 5, HA_W 13, FIFO_LG 7, XA_W 9 | its RAMs are outside | 6,831 | 0 | 9,426 | 0 | 0 | | T |
| **m4_slice: 4 read lanes + staging + 2 tiles** | ROWS 2, BANK_LG 2, SLOT_LG 2, XA_W 9, PART_LG 5, HA_W 13, FIFO_LG 5 | 16 x pe_row_fp4 | 12,829 | 3,680 | 45,812 | 0 | 38 | | **M** |
| npu_strip | NCH 2, ROWS 4, ... | 32 x pe_row_fp4, 4 x swiglu_lane | 32,312 | 6,480 | 99,330 | 8 | 60.5 | | T |
| npu_rd_core | BANK_LG 2, SLOT_LG 2 | - | 3,709 | 128 | 16,248 | 0 | 30 | | T |
| npu_rd_core | defaults 5, 6 | - | 12,791 | 256 | 22,424 | 0 | **228** | | T |
| expert_engine shell | NCH 2, TOK_W 10 | 2 x eng_channel | 10,269 | 128 | 5,975 | 1 | **1,040** | | T |
| expert_engine shell | TOK_W 5, E_W 9 (changed source, never simulated) | 2 x eng_channel | 4,154 | 80 | 5,750 | 1 | 34 | | T |
| eng_adapter | NCH 2 | - | 10,501 | 528 | 14,694 | 1 | 0 | | T |
| mem_node | MD 2048 | - | 28,615 | 80 | 8,348 | 0 | 0 | 11.9 | T |
| hbm_ctrl | default | - | 10,359 | 0 | 19,945 | 0 | 0 | 5.1 | T |
| hbf_rd_core | PL_LG 4, BLK_LG 4 | 4 x bch_dec | 44,103 | 5,056 | 29,928 | 0 | 62 | | T= |
| hbf_channel, the rest | PL_LG 4, BLK_LG 4, LB_W 2, SPARES 2 | hbf_rd_core, all BCH, adapter, link | 44,203 | 3,736 | 54,312 | 1 | 67.5 | | T |
| **bch_dec** (a word per cycle) | default | - | **24,662** | 0 | 6,560 | 0 | 0 | | **M** |
| **bch_dec_seq** (a word per 88 cycles) | P 16 | - | 2,559 | 0 | 963 | 0 | 0 | | **M** |
| **bch_enc** | default | - | 3,344 | 0 | 1,103 | 0 | 0 | | **M** |

The three BCH rows use a lighter LUT mapper (`abc -script +strash;dch,-f;if,-K,6;mfs2`), because the normal one did not finish in the earlier engineer's runs (stopped after 334 s and 758 s). The lighter one gives 4,229 LUT for swiglu_lane, between the two other flows.
With its boxes filled in by multiplication: attention tile 32.8k + 8 x 15.1k = 154k; npu_strip 32.3k + 32 x 8.1k + 4 x 5.2k = 314k per channel; m4_slice at ROWS 2 16.5k + 16 x 8.1k = 147k (LUT incl. LUTRAM).

Speed: FP4, SwiGLU, router, links about 5-6 ns: 100 MHz looks possible. The controller (11.3-11.7 ns), mem_node at 2048 bit (11.9 ns) and the FP8 row (9.0 ns) do not look safe at 100 MHz. Plan 50 MHz for the first build; on the KV260, runs with up to 7 % of the LUTs met 100 MHz, nobody has closed a fuller chip here.

**Never synthesized by anyone here:** hbf_base_die_ch and the whole base die, a complete hbf_channel without boxes, hbf_link_host (stopped at 1,200 s), ctl_tile as a whole, mesh_end, ring_link, mem_port as a whole, tile_att as a whole, soc_eng, eng_channel without boxes, the bridge between compute dies, soc_small (elaborated only).

## 4. Budget
### A. Cut expert path (compute side): fits on paper
| Part | LUT + LUTRAM | FF | DSP | BRAM36 | By |
|---|---|---|---|---|---|
| m4_slice without rows (params above; counted with both tile cores) | 16,509 | 45,812 | 0 | 38 | M |
| 4 x pe_row_fp4: one tile, one row | 32,524 | 12,836 | 32 | 0 | T |
| 1 x swiglu_lane | 5,344 (incl. 128 SRL) | 2,032 | 20 | 0 | T= |
| ctl_core PKT=0 | 8,106 | 3,799 | 1 | 0 | T |
| ctl_mem as it is (packet RAM drops out with PKT=0) | 32 | 0 | 0 | ~32 | M |
| **Sum** | **62.5k = 53 %** | 64.5k = 28 % | 53 | 70 = 49 % | |
| Left up to 70 % | 19.5k | 99k | 821 | 30 | |
| Still missing, not written or not sized | AXI master to the DDR, AXI-Lite registers, summing with gates, token dispatch. Yardstick: expert_engine shell at TOK_W 5 = 4.2k LUT and 34 BRAM36 | | | | |

- The inverters (about 10k in these parts) are not in the sum. If Vivado absorbed none, it would be 72.8k = 62 %.
- BRAM is at the limit with the dispatcher of expert_engine: 70 + 34 = 104, over 100. Cut the program RAM from 128 KB to 32 KB (firmware 12,916 bytes, WIP.md), which saves about 24.
- Using our chan_port (20.6k LUT) as DMA does not fit within 70 % (83k).
- **This is a sum of parts, not a synthesized circuit.** m4_slice does not build with ROWS=1 (m4_slice.sv:169, a cast of width 0) and always has two tiles. The flash stream goes to tile A and the staged stream to tile B, so removing one tile means: no staging in HBM, or a small change so that both streams share a tile.
- Without any change of the RTL, m4_slice at its smallest ROWS=2 is 147k LUT = 126 % of the part. mac_tile_fp4_core with ROWS=1 builds unchanged (33.1k).
- Speed does not ask for more: 4 x 128 products take 256 bytes of weights per cycle, 25.6 GB/s at 100 MHz. The DDR peak is 19.2 GB/s and the SSD gives about 0.35 GB/s (both from hardware.md, not measured). One lane (8.1k LUT, 6.4 GB/s) would already be enough, but the lane count is fixed in mac_tile_fp4.sv.

### B. Base-die read path, one channel: a second bitstream
| Variant | LUT + LUTRAM | FF | BRAM36 | Fits 70 %? |
|---|---|---|---|---|
| hbf_rd_core PL_LG 4 with its 4 bch_dec | 49.2k + 98.6k = 147.8k | 56k | 62 | no (126 %) |
| one shared bch_dec | 73.8k | 36.5k | 62 | 63 %; needs an arbiter, no room for much else |
| 4 x bch_dec_seq | 59.4k | 33.8k | 62 | 51 %; needs back-pressure, because the read path expects a fixed latency. 4 x 64 bytes per 88 cycles = 0.29 GB/s at 100 MHz, a little below the SSD estimate |
| plus the rest of hbf_channel (writes, tables, start-up) | + 47.9k | + 54k | + 67.5 | no (over 100k LUT, 130 BRAM36) |

### C. UCIe link
Base-die end 33.6k + adapter 18.7k = 52.3k (45 %). Compute-die end 18.0k + adapter 18.7k = 36.6k (31 %). Both ends in one chip: 88.9k = 76 %, over 70 %. One end per bitstream fits, or smaller receive buffers (RX_AR, RX_AW, RX_W), which I did not measure.

A + B with serial decoders = 122k = 104 %: no. "Small system" on ONE KV260 therefore means: bitstreams one after the other with pages exchanged through the DDR, or the base die / the controller in software on the ARM cores.

### Parameters that must shrink
| Parameter | Product / soc_small | For A or B | Why |
|---|---|---|---|
| FP4 rows | 32 / 4 | 1 | 32.5k LUT per row of a 4-lane tile |
| FP4 tiles per channel | 2 | 1 | same; code change |
| channels | 16 / 2 | 1; for GLM's 4096 x 2048 experts at least 8 unless the group counter GD_W grows (model.md) | channels played one after the other need a code change; expert_engine.sv:167 refuses NCH < 2 |
| attention tiles, vector tiles, mesh nodes | 4, 2, 8 | 0 | each over the part, or 57 % (vec_tile); ARM cores take the work |
| planes PL_LG | 7 | 4 (the smallest allowed) | hbf_rd_core.sv:49 |
| BLK_LG | 10 | 4 | tables |
| BANK_LG, SLOT_LG | 5, 6 | 2, 2 | 228 -> 30 BRAM36 |
| TOK_W (tokens per layer) | 10 | 5 | 1,040 -> 34 BRAM36; not simulated |
| E_W | 7 | 9 for 288 experts in one stack | not simulated |
| MD (mesh, mem_node, mem_end) | 2048 | 256, if used at all | even then 49.9k LUT per node |
| controller PKT | 1 | 0 | -10k LUT |

## 5. Files that Yosys cannot read
| Construct | Where | Who can read it | Smallest change |
|---|---|---|---|
| package import in the module header, struct and array ports, casts | nearly all files | Yosys' built-in reader cannot; slang can; Vivado is expected to | read_slang |
| F_W used, never declared | tile_ctl.sv, tile_att.sv on the branch | nobody | `localparam F_W = 2+17+2048` |
| port so_ready that node_regs does not have | soc_small.sv on the branch | nobody | remove the connections, or bring the matching node_regs |
| two modules of one name | chan_fence (ring_link.sv:234 and chan_fence.sv), soc_eng (soc_eng.sv and soc_eng_stack.sv), branch | nobody, if both are in the list | leave one file out |
| cast of width 0 | m4_slice.sv:169 with ROWS=1 (M) | nobody | `x_row[b] == r` through an int |
| untyped pattern `'{...}` in a comparison | vec_gate.sv:238 | slang refuses; others unknown | `owner_t'{...}` |
| er_go used before its declaration | eng_adapter.sv:370, 401 | slang with --allow-use-before-declare; Vivado not tried | move the declaration up |
| loop over 4,000 steps | hbf_rd_xbar.sv:267 | slang with --unroll-limit | none; Vivado has its own loop limit, not tried |
| AOU_* modules not found | link_host, link_dev, npu_link | everybody, with the files | add third_party/tt-oca-harness-aou/RTL |
| prim_assert include, rom.hex | Ibex, ctl_mem | everybody, with the files | include folders; define SYNTHESIS |
| optimisation loop without end, LUT mapper without end | ctl_core (over 1,000 passes); bch_dec, bch_dec_seq | a Yosys weakness, not a fault of the code | 3 rounds; lighter abc script |

Whether Vivado 2022.2 accepts our SystemVerilog was not tried for anything but the other agent's probes (HBF directory, UCIe receiver, CRC).

## 6. Not checked
- No Vivado, no placement, no routing, no board. "ns" values are guesses without wire lengths.
- Neither candidate A nor B was built as one circuit; the glue, the changes (1 tile, 1 row, serial decoders) and every shrunken parameter set beyond the stored benches were not simulated.
- Rows marked T were read from the earlier engineer's stat files and not run again.
- Smaller settings of chan_dma, hbf_link_dev and the adapter; attention rows with multipliers in DSPs (0 DSP are used today).
- Board facts (DDR, SSD, memory left beside Linux) come from hardware.md and are estimates.
