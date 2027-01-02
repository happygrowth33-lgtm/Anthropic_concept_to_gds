> Study document of 2 January 2027, written by one engineer of the cloud session and kept as written.
> Later findings overturned parts of it: see [PLAN.md](../PLAN.md), section 5. `S` and `<work>` stand for work folders of that session; those files are not in the repository.

# Proposal "real circuits": our RTL on the KV260, GLM-5.3-Flash from the X31

2 January 2027. Repository `push_new`, now at 9838741 (main moved on from 7511df9; none of the files used here changed between the two).
Marks: **[run]** run by me today, **[fit]** fit2.md, **[calc]** calculated, **[est]** estimate, **[hw] [map] [model] [flow]** the other reports in this folder.
Work folder: <work>/dbg/fpga/proposal_real_circuits/ (below: `W/`).

## 1. The proposal in short

1. **Our weight-to-result circuit fits, without cutting it.** `m4_slice` (four flash read lanes, staging through HBM, two FP4 tiles, 2 token rows each) needs 147k LUT as written, 126 % of the part. Its 16 multiplier rows are equal and share no state. So eight of them can take turns on one physical row, which runs at 8 times the clock of the rest. Built and measured today: **45.5k LUT (39 %)**, the same results bit for bit, in the same order.
2. **The same idea fits the base-die read path:** its four BCH decoders become one at 4 times the clock. About 74.5k LUT (64 %) instead of 147.8k.
3. **The two dies do not fit together.** So there are two main bitstreams, loaded one after the other, which hand over pages in DDR: **F** (flash side) and **N** (compute side). Later a third, **T** (FP8 tile).
4. **First real result:** the experts of one real GLM layer, read from the SSD, calculated by our FP4 tiles, equal to our reference bit for bit. Then all 42 expert layers of a real token. Then real text, with the ARM cores doing what has no circuit yet.
5. **Time per token about 40 s** (36 to 60), set by the USB port, not by our circuits.
6. Today's circuits compute the routed experts only: 97 % of the weights, about half of the arithmetic. The rest needs new RTL (section 7). Until then any text is produced by our experts **plus software**, and every report has to say so.

## 2. What I built and ran today to support this

The rule: a circuit copied n times becomes one circuit in which every register is a chain of n registers, run n times as fast. Copy c works in phase c. For the rest of the chip nothing changes, cycle by cycle. Yosys makes the folded row from the real `pe_row_fp4.sv`; nobody rewrites arithmetic by hand.

| Test [run] | Result |
|---|---|
| `pe_group_fold` against `pe_group_fp4` (2 rows x 4 lanes), all outputs compared in every slow cycle, random groups, random resets | 12 seeds x 40,000 cycles: 0 differences. 2 of 2 planted faults found |
| `m4_slice` **unchanged**, at the small sizes ROWS 2, BANK_LG 2, SLOT_LG 2, XA_W 9, PART_LG 5, HA_W 13, FIFO_LG 5, bench tb/test_m4.py, GLM's expert shape 4,096 x 2,048, scale per 16 | 2 of 2 pass, 8,192 results each, 0 wrong |
| The same slice, **folded** | 2 of 2 pass, 0 wrong. Result file identical byte for byte to the unfolded one |
| Folded, two layers, tokens late, so that weights pass through the HBM ring (4.2 % of them) | scale per 16: pass; scale per 32: pass; 16,384 results each, 0 wrong |
| One `bch_dec` for four against four `bch_dec`: clean, corrected, lost and erased words | 3 seeds, 179,473 words, 0 differences |
| Size of the folded slice as one circuit (Yosys) | 36,581 LUT + 3,680 LUTRAM + 5,250 shift registers, 54,364 FF, 16 DSP, 38 BRAM36 |

Limits of this evidence:
- The bench computes the share of ONE of 16 channels (256 outputs of gate+up, 256 of down), with two different random experts. No real weights.
- The only edits to our RTL are two more ports (`clk_f`, `ph`) on `m4_slice` and `mac_tile_fp4_core`, and the folded group in place of `pe_group_fp4`.
- Sizes are unplaced Yosys counts. Vivado has seen nothing.
- In simulation the slow clock comes from a counter. The clock circuit for the FPGA is not written.
- The folding of `swiglu_lane` and `fp8_row_core` is planned, not tried.

Side finding for the engineer on the 15 failing repeats: `a_held` of `pe_row_fp4` also fired at time 0 in my bench, when `rst_n` was 0 from the start and therefore had no falling edge. With an edge it was gone. This may be the cause of failure (c) in HANDOVER.md; I did not check that bench.

## 3. Architecture

```
 X31 --USB--> Linux on the ARM cores: plays the flash cells, HBM and the operator
                 |  raw pages 4,608 B (scrambled, with check bits)             ^ sums, state
 ================ DDR: page cache | "HBM" area | stores | state ================
      |                                             |
 [bitstream F]  flash side                     [bitstream N]  compute side
  nand_ssd (new: page latches, planted errors)  xk_pages (new: plays the AXI read side)
  hbf_rd_core, 16 planes        REAL            m4_slice: 4 hbf_rd_lane, weight_stage,
   scrambler, directory, retry  REAL              2 mac_tile_fp4_core x 2 rows    REAL, rows folded 8:1
  bch_dec x 4                   REAL, folded    npu_results, eng_gather, swiglu   REAL
  xf_sink (new: pages to DDR, CRC)              eng_out, eng_reduce               REAL
                                                xk_hbm, xk_seq (new)
 [bitstream T, later]  attn_tile, 8 rows FP8, rows folded 8:1       Ibex ctl_core  REAL, from stage 7
```

**Why two bitstreams.** F 74.5k + the slice alone 45.5k = 120k LUT = 102 %. DDR keeps the pages while the logic is replaced [est; to be measured in stage 3].

**Selective reading costs no RTL.** `expert_engine` reads all 288 experts of a layer. `m4_slice` reads only the parts it is told (`pt_*`). So `xk_seq` announces the 8 chosen experts and nothing else. This is the interface our engine was first built on. The price: the dispatcher of `expert_engine` is not in the test.

**One real channel plays all 16.** An expert is spread over 16 channels. The slice computes channel 0's share, then channel 1's, and so on: first gate+up of all 16, then down of all 16. Thus the limits GD_W (16 groups) and E_W (128 experts) are not touched, and the page layout is the product's. Activation memory: 256 words for the input + 2 x 128 for two experts' down inputs = 512 words = XA_W 9 exactly [calc].

**Address windows in F.** The read core always has 23 page bits (`hbf_pkg.sv`: PAGE_W), 32 GiB, also with 16 planes. The 4 GiB of flash_map.md come from the block tables, which are not in F. One layer has 995,328 pages, so 8 layers fit one window and the 42 layers need 6 windows.

**Clocks.** Fast 100 MHz for the folded rows, slow 12.5 MHz for everything else in N; fast 100, slow 25 MHz in F. The slow paths of our controller (11.7 ns [fit]) then have 80 ns. Only the folded blocks (about 5 ns unplaced) must be fast. Crossings between the clocks have one fast period in the worst case.

**Who plays what**

| Real thing | In the test |
|---|---|
| Flash cells | SSD file of raw pages; a Linux program fills the page latches |
| HBM | the board's DDR behind `xk_hbm` (256-byte words) |
| Fixed weights, in HBM in the product | read from the SSD again for every token, because 9.1 GB do not fit in 4 GB |
| UCIe and mesh | not there; pages and records pass through DDR and registers |
| Parts of GLM without a circuit | software on the ARM cores, replaced one after the other (stages 9, 10) |

## 4. Files

**Used as they are, sizes by parameter**

| Files | Setting |
|---|---|
| `rtl/hbf_rd_lane*.sv`, `weight_stage*.sv`, `ram_1r1w.sv`, `rtl/engine/eng_fifo.sv`, `rtl/npu_ramfifo.sv` | as in section 2 |
| `rtl/npu/npu_results.sv`, `rtl/engine/{eng_gather, eng_out, eng_reduce, eng_ramq, eng_fadd, eng_pkg}.sv`, `rtl/vec/{swiglu_q4, vec_fix2f, vec_silu, vec_queue, ...}.sv` | ROWS 2, NCH 16 (numbering of 16 logical channels) |
| `rtl/hbf/hbf_rd_*.sv`, `hbf_scr.sv`, `rtl/hbf_ecc/*` | PL_LG 4, BLK_LG 10. In the read core BLK_LG only splits the row for comparisons and the scrambler (`hbf_rd_fill.sv:202`), so the product's 1,024 pages per block can stay; the size was measured with 4 |
| `rtl/soc/ctl_core.sv`, `ctl_mem.sv`, Ibex | PKT 0, RAM cut from 128 to 32 KB |
| `rtl/attn/*` (stage 9) | ROWS 8, NR 8 |
| `tb/m4.py`, `tb/vec/ref.py`, `tb/hbf/ref.py`, `tools/soc/soc_ref.py` | packing, code, scrambler, exact arithmetic |
| `fpga/kv260_glm/board/measure_board.sh` | stage 0 |

**Needed changes to our RTL (small, each with its own test)**
1. `m4_slice`, `mac_tile_fp4_core`: two ports and the folded group (done in `W/src/`).
2. `hbf_rd_core.sv:41`, `hbf_channel.sv:24`, `hbf_wr_ctl.sv:8`, `hbf_base_die_ch.sv:17`: `SYNTHESIS` -> `HARD_MACROS`. Otherwise Vivado silently builds product sizes [fit].
3. `hbf_rd_core`: the four decoders brought out to one pool.
4. `hbf_ram_bw.sv`, `prim_clock_gating`: FPGA versions.
5. Clamp at +-10 in `swiglu_lane` (section 7).

**New RTL** (proposed folder `fpga/kv260_glm/rtl/`)

| File | Job |
|---|---|
| `cslow_ff.sv`, `cslow_map.v`, `pe_group_fold.sv`, `bch_pool.sv` | folding: exist in `W/fold`, `W/bch` |
| `swiglu_fold.sv`, `fp8_fold.sv` | the same for SwiGLU and FP8 rows |
| `xk_clk.sv` | BUFGCE and BUFGCE_DIV from one source, phase counter locked to the slow clock |
| `xk_pages.sv` | answers the four AXI read ports of the slice from the page cache in DDR |
| `xk_hbm.sv` | HBM ring and store of down results in DDR |
| `xk_seq.sv` | order of parts, tokens and terms; 16 channels one after the other; registers |
| `nand_ssd.sv` | flash cells for the base die (design in flash_map.md, section 3) |
| `xf_sink.sv` | reads pages through the AXI ports of `hbf_rd_core`, writes them to DDR, CRC per page |
| `xk_top_{f,n,t}.v` | plain Verilog tops: AXI-Lite slave, AXI masters on S_AXI_HP ports, interrupt |

**New programs**

| Program | Job |
|---|---|
| Image builder and checker (another engineer has started it) | checkpoint -> raw pages in our layout, CRC and hash list. Scale per 16 (`fp4_16`) |
| Expert reference (started as well) | defines the right result of one expert layer, with clamp, factor 2.5 and rounding of the scales |
| `glm_stream.py` | the whole model on a PC, layer by layer from disk. Gives the recorded inputs of all 42 expert layers and the reference tokens. **The largest software item** |
| `xkd` (C, Linux) | SSD reads with CRC, retry and re-open; page cache; loads bitstreams; starts F/N/T; stops all AXI masters before unloading |
| `glm_arm` (C) | everything without a circuit; the same source runs on the PC |
| `sw/kv260/play_glm.c` (Ibex) | plays a list of expert layers over the register bus. `crt0.S`, `hal.h`, `irq.c` are reused. **`sw/ctl/play.c` cannot be used:** it sends mesh packets and needs PKT 1 |
| Table writer | `mktable.py`, `mkchip.py` and `soc_ref.py` all stop on GLM [model]. An experts-only path that uses the functions `experts()` and `engine()` comes first |
| Kit: `build.tcl`, overlay, run script, runner entry | own versions; today's kit has no DDR port and stops after 30 s [flow] |

## 5. Budget

The part: 117,120 LUT, 234,240 FF, 144 BRAM36, 1,248 DSP. Aim: at most 70 % of the LUTs = 82.0k. "LUT" includes LUTRAM and shift registers.

**N, compute side**

| Block | LUT | FF | DSP | BRAM36 | |
|---|---|---|---|---|---|
| `m4_slice`, folded | 45.5k | 54.4k | 16 | 38 | [run] |
| 2 x `npu_results` | 2.2k | 3.8k | 0 | 0 | [run] |
| `eng_gather` without SwiGLU lanes | 8.5k | 3.5k | 0 | 0 | [run] |
| SwiGLU, 4 lanes on one | 6.3k | 3k | 20 | 0 | lane 5.3k [fit] + 1k [est] |
| `eng_out` | 5.8k | 4.4k | 0 | 0 | [run] |
| `eng_reduce` | 5.9k | 6.0k | 8 | 0 | [run] |
| **Sum of our circuits** | **74.2k = 63 %** | 75k = 32 % | 44 | 38 | |
| New glue: DDR masters, sequencer, registers | 6 to 8k | 8k | 0 | 8 | [est] |
| **Together (N2)** | **about 81k = 69 %** | 36 % | | 46 | |
| + Ibex without packets, 32 KB RAM (N3) | about 89k = 76 % | | 1 | 54 | over the aim |

- **N1** = slice and glue only: about 53k = 45 %. This is the first build.
- N3 is over the aim. Ways out: (a) both tiles on ONE physical group (16:1, slow clock 6.25 MHz), saves about 12k [est]; (b) Vivado counts less for control logic: 6,404 against Yosys' 8,363 for the directory probe [fit]. If neither is enough, the ARM program keeps the controller's job.

**F, flash side**

| Block | LUT | FF | BRAM36 | |
|---|---|---|---|---|
| `hbf_rd_core`, 16 planes, without decoders | 49.2k | 29.9k | 62 | [fit] |
| one `bch_dec` | 24.7k | 6.6k | 0 | [fit] |
| pool around it | 0.6k | 15.8k | 0 | [run] |
| **Sum of our circuits** | **74.5k = 64 %** | 52k = 22 % | 62 | |
| `nand_ssd`, `xf_sink`, DDR master | 8 to 10k | 8k | 32 | [est] |
| **Together** | **about 84k = 71 %** | 26 % | 94 = 65 % | tight |

The other half of a channel (writes, tables, start-up: +47.9k LUT) does not fit beside it. So start-up, writing and block management of the base die stay in simulation.

**T, FP8 side (stage 9):** 32.8k + one row 15.1k + folding about 4k = 52k LUT = 44 % [est]. Its 153 BRAM36 exceed the 144, so about 50 have to move to UltraRAM; untested.

## 6. Time per token

One token, one request, scale per 16:

| Step | Data or work | At 0.35 GB/s (0.24 to 0.40) |
|---|---|---|
| Chosen experts, raw pages with check bits | 336 x 3,456 x 4,608 B = 5.35 GB | 15.3 s (22.3 to 13.4) |
| Fixed weights (FP8, no check bits) | 9.1 GB [model] | 26.0 s (37.9 to 22.8) |
| **Reading** | **14.45 GB** | **41 s (60 to 36)** |
| Experts in the slice | 14.16 MB / 256 B = 55,296 slow cycles = 4.4 ms; x 336 | 1.5 s, while the SSD reads |
| DDR needed by the slice | 256 B x 12.5 MHz = 3.2 GB/s; four 128-bit ports at 100 MHz have 6.4 | fits [calc] |
| FP8 part on the ARM cores, or on tile T | 8.28 G products; T: / 64 per cycle / 12.5 MHz = 10.4 s | while the SSD reads; ARM rate not measured |
| Loading bitstreams | stages 5 to 7 run F or N for a whole stage. One swap per layer: 84 loads per token | time of one load unknown, to be measured |

- **Only the experts of a token (stage 6): about 15 s. One layer (stage 4): 127 MB, 0.36 s.**
- The SSD is the limit by a factor of 10 over the slice. More rows or a faster clock bring nothing.
- Several texts at once share the fixed weights: with 8 texts (26 + 8 x 15.3) / 8 = 18.6 s per token [calc, no expert shared].
- Reading the whole 192.6 GB image once through F: 9 to 13 minutes.

## 7. What GLM needs and our circuits lack

| Gap | Build | When |
|---|---|---|
| Clamp of gate and up at +-10 | compare in `swiglu_lane` after `vec_fix2f`, two constants; the reference gets the same | before stage 4, because it changes results |
| Factor 2.5 | gates times 2.5 before they become BF16; no RTL; the reference defines the rounding | stage 4 |
| Matrices q, k, v, o, router, shared expert, dense layers, head | `attn_tile` in matrix mode, after the weights are quantised again to one exponent per matrix | stage 9 |
| KDA: linear attention with state, 34 of 45 layers | new circuit (soc.md, step 19). Order: number format on real states, exact reference, RTL | stage 10 |
| Attention with 512/512, 11 layers | products in matrix mode, softmax on the ARM cores; RTL later (soc.md, step 14) | stages 9, 10 |
| Index scan | not needed below 2,064 tokens [model] | never here |
| Hyper connections, norms, convolution, gates, sampling | programs for the vector tile. That tile alone is 66.9k LUT, a bitstream of its own | ARM; only if wanted |

## 8. Stages

"Cloud" = our container (Verilator). "Board" = the other agent with Vivado 2022.2 and the KV260. Each board stage has a cloud half that must pass first with the same top, the same program and the same expected files. Board results are compared by data, never by cycle count, because DDR and USB vary.

| # | Stage | Pass when | Useful even if we stop here |
|---|---|---|---|
| 0 | **Board:** `measure_board.sh`, 120 minutes; X31 identified; memory and boot settings | all RESULT lines there, no read error, sustained rate at least 0.24 GB/s. Below that the plan goes back to section 6 | real rate of this pair |
| 1 | **Cloud:** image of one layer and reference with clamp. Real weights need a machine that reaches the model files | image -> our decoder and unpacker -> the source codes, every byte; 1,000 planted faults in the image all found | first check of our format on a real checkpoint |
| 2 | **Cloud:** top N1 with AXI models of DDR, random delays, all 16 channels of 8 random experts | all 8 x 16 x 2 parts exact against `tb/m4.py`, 20 seeds; each planted fault in the glue found | a complete expert on one channel in simulation |
| 3 | **Board:** N1, pages from DDR, random weights of GLM's shape. Also: DDR copy test, ten loads of the bitstream with a DDR pattern kept | results file equal to stage 2; one flipped weight bit must fail; pattern intact; timing met; rates and load time logged | **first compute-die circuit on real hardware** |
| 4 | **Board:** N2 with SwiGLU, output, sum. **Real layer 3, its real input, 8 chosen experts from the X31** | FP32 sums of 16 tokens equal the reference bit for bit; every page CRC right. Also reported: error against the original model, number of clamped values | **first real GLM result of our circuits** |
| 5 | **Board:** F. The whole image (41.8 M pages) through the real base-die read path; then planted errors | every page CRC right; 1 to 6 wrong cells per word corrected with exact counts; 7 reported as lost; pages readable at one level only found by retry | 2.7 billion decoded words on hardware |
| 6 | **Board:** N2, all 42 expert layers of recorded tokens | 42 x 4,096 sums x 4 tokens bit for bit equal to the reference; no CRC error; time logged | 97 % of the model's weights usable on our format and tiles |
| 7 | **Board:** both dies in turn: F decodes a layer's pages into DDR, N computes them. Ibex plays the list (N3, if it fits) | sums equal to stage 6; the controller's log equals the simulation | cells -> base die -> compute die, real data |
| 8 | **Board:** free text: `glm_arm` + experts in N. 32 prompt tokens, 32 greedy tokens | tokens and the router input of every layer equal to `glm_stream` in the same arithmetic. Apart from that: agreement with the original model is reported, no pass rule | GLM-5.3-Flash speaks, about half of its arithmetic in our circuits |
| 9 | **Cloud, then board:** T does the FP8 matrices; loaded in turn with N, or for recorded inputs | each matrix product equal to `tile_mat` in `soc_ref.py`; tokens equal to stage 8 with the same re-quantised weights | attention tile on hardware |
| 10 | **Cloud, then board:** KDA circuit | bit-exact against its new reference over 2,000 tokens of real state; then tokens as in stage 8 | closes the largest gap of the design for eight models |
| 11 | **Optional, board:** link bitstream: both UCIe ends back to back with planted bit errors | 10^9 words, none lost, doubled or changed. 88.9k LUT = 76 %: may not fit | adapter and AXI over UCIe on hardware |

Notes:
- Stages 5 and 6 do not depend on each other. Up to stage 6, N gets pages that the ARM program has decoded in software (or the plain copy of them) with CRC.
- Stage 8 is bit-exact only if PC and ARM round alike: one C source, no fused multiply-add by the compiler, own exp and softmax. If the order of sums in the reference is changed, both change.
- The layer inputs for stage 6 come from `glm_stream`, which needs a PC with disk space for the checkpoint, not one with 200 GB of memory.
- **Every board stage has one planted fault that must be caught** (custom of the other agent's board jobs).

**Work in the cloud container:** folding, glue RTL, tops, AXI models, `nand_ssd` with its server as a C model, all stage benches, clamp, references, image builder on random weights, `glm_arm` against `glm_stream` on a small made-up model, KDA.
**Work that needs others:** real checkpoint files (huggingface.co is not reachable from here); Vivado builds; everything on the board.

**First three steps now:** (1) stage 0 on the board, which needs no bitstream. (2) Give `W/fold`, `W/src` and the slice to the other agent for one out-of-context Vivado run: does 2022.2 take the code, and what are the real LUTs and ns? (3) `xk_seq` and `xk_pages` for stage 2.

## 9. Risks

| Risk | What we do |
|---|---|
| Vivado refuses our SystemVerilog, or timing fails at 60 to 75 % fill. The largest build so far filled 7.4 % [flow] | step (2) above before the glue is written. Fallback: fast clock 50 MHz; the slice then needs 3.0 s per token, still far below the SSD |
| Slow and fast clock not aligned: wrong data without a sign | both clocks from one source; phase locked to a toggling slow register; self-test with a known group after every load |
| F at 71 %, N3 at 76 % | see section 5 |
| SSD slower than planned, or `uas` errors on this drive [hw] | stage 0; CRC, retry, re-open; the older USB driver |
| Loading a bitstream while DDR is in use | stop and check all AXI masters first; stage 3 tests it ten times |
| Published 4-bit weights carry an extra FP32 scale per tensor, which our engine cannot hold [map] | round it into the E4M3 scales, or quantise the FP8 release ourselves; report the loss in stage 4 |
| 4-bit activations or changed rounding spoil the text | stage 4 shows it for one layer, stage 6 for all, before anybody works on stage 8 |
| A window switch in F delivers pages of the old layer | canary page per window, flush, CRC [map] |
| Known read-path failures with the stand-in decoder (HANDOVER.md) | F uses the real decoder; cause to be settled before stage 5 |
| X31 is something else | ask the owner; only `xkd` and stage 0 depend on it |

## 10. Where this is not our system

A pass must not be read as more than this:
- **Speed:** seconds per token here. Nothing about the calculated 13,391 tokens per second of the package, 3.07 TB/s per stack, or 500 MHz and more.
- **Size:** 1 of 16 channels played 16 times, 2 rows instead of 32, 16 planes instead of 128, queues and tables at their smallest. Faults that show only at full size or with 16 channels at once stay hidden.
- **Folding:** the multiplier rows and decoders take turns on one circuit. Their function is the same, their wiring, clock and timing are not. Yosys rewrites the row.
- **Not in any bitstream:** mesh, memory nodes, real HBM controller, DMA, `expert_engine` dispatcher, `npu_strip` and its joints, vector tile; on the base die writes, start-up tables, wear, heat control, sideband, its own processor.
- **Selective reading:** our engine reads all experts of a layer. The test reads 8 of 288 and does not show that `expert_engine` can.
- **Flash cells:** none. The SSD corrects its own errors. Ours are planted. Nothing about error rate, read voltage, 2 us read time, wear or retention. A drive made by SK hynix says nothing about HBF.
- **HBM:** DDR4 through Linux-managed memory; no HBM timing.
- **UCIe:** no PHY, and no link at all before stage 11.
- **Heat and power:** nothing about our chip.
- **Fixed weights** come from the SSD; in the product they are in HBM.
- **The model:** up to stage 8 linear attention, attention, residual streams, norms, router, shared experts and head are ARM software. 4-bit activations and scales differ from the release.

Allowed sentence after stage 6: "Our flash format, read path, FP4 tiles and expert sums, at small size, compute the routed experts of GLM-5.3-Flash on real hardware exactly as our reference." Not allowed: "GLM-5.3-Flash runs on our chip."

## 11. Not checked
- No Vivado, no placement, no board, no SSD. All sizes are Yosys counts; ns values come from fit2.md.
- N2, N3, F and T were not built as whole circuits; their sums add separate blocks. All glue sizes are estimates.
- `eng_gather` with a changing channel number, and `eng_out`/`eng_reduce` without the dispatcher, were sized, not simulated. `eng_gather` expects `ch` to stand still while work is under way, so `xk_seq` must wait between channels.
- `hbf_rd_core` at a quarter clock with the pool inside was not run; only the decoders were compared. Its size with BLK_LG 10 was not measured (BLK_LG 4 was). The six windows follow from reading the code, not from a run.
- Time to load a bitstream, survival of DDR contents, ARM speed on FP8 matrices, and how often the clamp acts.
- I read the other reports' numbers and did not repeat them, except `m4_slice`, whose unfolded size comes from fit2.md.
- No web search of my own; web facts are those of the other reports, with their sources there.
- Real weights, file names and sizes of the checkpoint.
