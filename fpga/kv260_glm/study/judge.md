> Study document of 2 January 2027, written by one engineer of the cloud session and kept as written.
> Later findings overturned parts of it: see [PLAN.md](../PLAN.md), section 5. `S` and `<work>` stand for work folders of that session; those files are not in the repository.

# Decision: our system on KV260 + X31 with GLM-5.3-Flash
2 January 2027. S = <work>. Repository S/push_new, now at 7cfd89c (since 7511df9 only six memory files in rtl/soc changed, none used here).
Proposal R = `proposal_real_circuits.md`, proposal F = `proposal_first_token_soonest.md`, both in S/dbg/fpga.
Marks: **run** = I ran it, **read** = I opened the file, **calc** = calculated, **theirs** = their result, not repeated, **est** = estimate.

## 1. Verdict
**A mix. F's small single-clock circuits and serial decoders, R's order of proof (one real layer before the whole model), and the controller plus both dies much earlier than either plans.**

1. The first real goal is one real expert layer (layer 3), not a token. It needs about 6 GB of the checkpoint instead of 198 GB (calc; depends on how the files are cut) and no program for the whole model.
2. The second goal is our small system on that same layer: flash cells from the X31 -> real base-die read path -> real compute path, ordered by our program on our Ibex core. This needs only two bitstream loads. F never has the controller in T1 or T2; R brings it at stage 7, after the full 193 GB image.
3. Only then the token with software for the rest of the model. As the first goal it would make our circuits half of a C program; as the third it is a fair demonstration.
4. Base-die image: F's serial decoders. They need 10.2k LUT and one clock; R's shared decoder needs 24.7k + 0.6k LUT, 15.8k extra flip-flops and a second clock.
5. Compute image: first F's cut slice (one tile, one row, one clock). R's folded slice has the same size and keeps both tiles and the staging through HBM, so it is the next step, after Vivado has judged it.
6. Both dies at work in the same moment stay a goal with a gate: Vivado's counts of the two single images decide.

The plan shows something after every stage, and the two things most likely to stop it (Vivado with our SystemVerilog, a DDR port for the logic) are tried first.

## 2. Holes

### In both proposals
| # | Hole | How checked | Consequence |
|---|---|---|---|
| 1 | **The 9.1 GB of fixed weights per token may be 16.6 GB.** 9.1 assumes FP8 matrices. Both plan to take the published 4-bit build, where only the routed experts have 4 bits; if its rest is 16-bit, that is 8.29 billion numbers x 2 bytes | read model/count.py (comment "not known: assumption"), model.md lines 49 and 126, image README ("4-bit build with 16-bit rest about 189 GB"); calc | a token takes about 61-63 s instead of 40-41 s of reading at 0.35 GB/s. Either we convert the rest to FP8 or we accept it. The index file of the checkpoint (a few MB) settles it |
| 2 | **The gate has a limit only from above.** Both write "+-10"; F's stage A1 tests "both clamp sides" | read transformers v5.27.1 `modeling_glm5_next.py` lines 103-104 and 145-146: `gate.clamp(min=None, max=limit)`, `up.clamp(min=-limit, max=limit)` | a symmetric circuit would not match the reference. The new reference (fpga_wp/ref) has it right |
| 3 | **The layout of the disk image is not the one they need.** Both let one channel play all 16, so the image must be spread over 16 channels. The image tool's default is 1 channel. Page numbers go into the scrambler and the word order, so a wrong choice means building 193 GB again | read mkimage.py line 539; run `pages.Layout`: 16 channels give 216 pages per expert and channel and at most 16 layers per window (48 windows); with `--block-bits 9` all 42 layers fit (16 windows, one per channel) | fix `--channels 16` before anyone builds the image. R's "6 windows of 8 layers" belongs to the 1-channel layout and is refused by the tool unless `--block-bits 9` |
| 4 | With that layout an expert is 16 separate pieces of 995,328 bytes on the disk, 5,376 reads per token. Both assume the rate of large sequential reads | calc | the board measurement must include random 1 MB reads |
| 5 | "One channel plays all 16" was simulated by neither. Each ran channel 0's share, with random weights and behaviour models for flash and HBM | read both diffs, tb/m4.py line 88 (`parts` = 1/16), logs | low risk (the slice has no channel number), but it is the first cloud stage |
| 6 | Work they plan is already done: image tool with decoder test on RTL, reference with limit, recorder for layer 3 | read S/dbg/fpga_wp/image.report.md, ref.report.md; both under independent check now | not in the work packages below, only finishing and merging |
| 7 | Nobody has shown a DDR port, a load of a second bitstream with DDR contents kept, or a build above 7.4 % of the LUTs on this board | board_flow.md | stage B1 alone, before our circuits |

### In F (first token soonest)
| # | Hole | How checked | Consequence |
|---|---|---|---|
| 8 | **Its compute image holds little of our system:** slice and one SwiGLU lane. `eng_gather`, `eng_out`, `eng_reduce` and the controller are replaced by new glue or C. 0 % of T1's bytes pass base-die logic | its own section 5 and table C | close to "circuits as decoration"; I move `eng_reduce` and the Ibex into the first images |
| 9 | Real layer 3 (B4) waits for the whole model in software (B1) and 198 GB. Not needed: layers 0-2 and layer 3 give the input | model.md (about 1.0 B parameters before layer 3); record_layer.py builds only layers 0..3 | moved forward |
| 10 | The scaling of x per expert (its 1.3) keeps the published scales exact, but in the product all 8 experts share one x. It tests a way of working that our chip does not have | F says so itself; image README: rounding raises the weight error from 9.32 to 9.69 %, reference: 16.3 to 16.8 % on other made-up weights | use `--scale round`. Its formula also gets simpler than written: gate and up of an expert have the same factor in llm-compressor (ref README), so the limit of "up" would stay 10 |
| 11 | 43 s leaves out the second calculation of all experts on the ARM cores (`xref.c`, 8.46 billion products per token, bit-exact), although B5 demands it | calc: 0.4 to 1.6 s at 1 to 4 products per cycle and core, unmeasured, and FP4 without dot-product instructions may be slower | check against hashes from a PC, not on the board |
| 12 | The pass rule "token equals the software run" is empty once every expert equals xref: then the FPGA results could be thrown away | reading | added: a planted error in one FPGA result must change the token's hash |
| 13 | "No back-pressure needed" stood on 21 of 30 tests | I ran the other nine: 8 pass (one needs a longer wait), `first_come` fails | data stay right, one order rule is lost; section 6, package W3 |

### In R (real circuits)
| # | Hole | How checked | Consequence |
|---|---|---|---|
| 14 | Two clocks 8:1 and a netlist written by Yosys in the very first board image, with silent wrong data if the phase slips. Gain in LUT over F's slice: 2.3k of 117k | read pe_group_fold.sv, cslow_map.v; 45.5k against 47.8k | second step, not first |
| 15 | N2 is 69 % without the Ibex, 76 % with it, and the SwiGLU folding in that sum was never tried. F's slice with one SwiGLU lane, `eng_reduce`, Ibex and 8k glue is about 75k = 64 % | calc: 47.8 + 5.3 + 5.9 + 8.1 + 8 | controller possible from the start |
| 16 | Its base-die image is 71 % and needs the 15,750 extra flip-flops and the second clock only to keep a fixed latency of 9 cycles, which the read path does not need | read bchpool.stat, hbf_rd_fill diff | serial decoders: 59.4k + 9k glue = 58 % |
| 17 | Both dies in turn come at stage 7, behind the whole image and all 42 layers, though layer 3 is enough for them | its stage table | moved forward |
| 18 | Text run not priced: a 32-token prompt touches about 171 experts per layer = 114 GB = 5.5 minutes, then 32 tokens; about half an hour | calc | needs permission for long runs |

What I tried to break and could not: the folded and the unfolded slice give the same result file (compared byte for byte, run); the edits to our RTL in R's copy are only the ports and the group (diff, run); F's slice edit is as small as it says and its planted bit does fail (log); 4.756 and 5.351 GB of experts, 41.8 million pages, 267 MB/s through four serial decoders (calc); the `SYNTHESIS` trap in the four HBF files is real (read).

## 3. Architecture decided
```
 X31 --USB--> Linux: flash server, buffers, logs, later the software part of the model
                |                                   DDR: raw pages | plain pages | results
 image F   nand_ssd (new) -> hbf_rd_core, 16 planes -> 4 x bch_dec_seq -> descrambler -> page sink with CRC
 image N   page reader (new) -> 4 hbf_rd_lane -> weight_stage -> FP4 tile -> swiglu_lane with limit -> down -> BF16 -> eng_reduce
           ordered by: Ibex ctl_core (PKT = 0) with our program; AXI-Lite can drive the same registers
```
| Image | Sum (Yosys, unplaced, separate blocks added) |
|---|---|
| F | 49.2k + 10.2k + about 9k (est) = 68k LUT, 58 %; 94 BRAM36, or 62 with the page latches in UltraRAM |
| N, first build without Ibex | 47.8k + 5.3k + 5.9k + about 8k (est) = 67k, 57 % |
| N with Ibex | about 75k, 64 %; about 60 BRAM36 with 32 KB program RAM |
| N2, two tiles and staging (R) | about 81k, 69 %; 89k, 76 % with Ibex |
| F + N in one image | with one FP4 lane used four times about 90k + 13k glue (est) = 88 %: only if Vivado counts clearly less than Yosys |

First clock 50 MHz. At 50 MHz the base-die image passes 133 MB/s, enough for one layer (127 MB, about 1 s); 100 MHz is wanted before all 42 layers.

**Contract, to be fixed first so that the packages are independent** (one page, `fpga/kv260_glm/IF.md`):
- Image: 16 channels, 1 stack, 16 planes, 1,024 pages per block, scale per 16, `--scale round`. An expert has 216 pages per channel: 144 gate+up, 72 down.
- Registers: the register bus of `ctl_core` (`reg_valid/ready/write/addr/wdata/strb/rdata`), reached by the Ibex or through an AXI-Lite bridge.
- Memory: AXI4, 128 bits, bursts up to 256 bytes, aligned; every master has "stop" and "nothing under way" bits.
- Plain page 4,096 bytes, raw page 4,608 bytes as in the image README. CRC per page.
- Right result: `glm_moe_ref.py`, `ours(limit=10)`, 2.5 in the gate words.

## 4. Plan
C = cloud simulation, B = board (the other agent, Vivado). Every stage ends with one line PASS or FAIL from a program and has one planted fault that must be found. Boards are judged by data, never by cycle counts.

| Stage | Deliverables | Pass when | Depends on |
|---|---|---|---|
| **C0** contract, image tool, reference | IF.md; both tools checked and merged, default 16 channels | tests of both pass from a clean checkout; a 16-channel image of made-up experts decodes back to every source byte; 1,000 planted faults found | checks under way |
| **C1** Vivado trial kit | slice (F), folded slice (R), hbf_rd_core with serial decoders, ctl_core, each with Tcl, and each also as plain Verilog written by Yosys | package builds from a clean folder; plain-Verilog form gives the same results as the source in simulation | none |
| **B0** measure | log of measure_board.sh plus random 1 MB reads | 120 minutes, no read error, at least 0.24 GB/s; else the times are recalculated | board, X31 |
| **B0v** trial synthesis | utilization and timing reports | no error for each block; counts noted; decides rows N2 and F+N | C1 |
| **C2 / B1** shell | top that copies and checks DDR, block design, overlay, run script without 30 s limit | C: 10,000 random copies with stalls exact. B: 1 GB, CRC equal; 100 stops in the middle without a hang; DDR pattern intact after 10 image loads; starter image back | none / C2, B0 |
| **C3** expert unit | image N in simulation | 8 experts x 16 channels: all 8 x 4,096 BF16 values and all FP32 sums equal the reference, 20 seeds, 3 memory timings; flipped weight, swapped channel, lost page found | C0 |
| **B2** N on the board, random weights | result files | equal to C3; timing met; one flipped bit fails | B0v, B1, C3 |
| **B3 = milestone 1: one real layer** | layer-3 image (4.6 GB), recorded input, report | sums of 16 tokens equal the reference bit for bit; all CRC right. Reported without pass rule: error against the original, share of limited values | B2, C0, layer 3 from the owner's machine |
| **C4 / B4** base-die path | image F; server for the raw pages | C: 29 read tests with only time limits changed, `first_come` settled (section 6); one expert exact; 1-6 wrong cells corrected with exact counts, 7 reported; no old page after a window change. B: same on the 62,208 x 16 pages of layer 3 | C0 / B1, C4 |
| **C5 / B5 = milestone 2: our small system** | Ibex program; F then N on layer 3, weights only from F's output | C: program's order of parts equals the expected list; results equal C3. B: sums equal B3; counters: every weight byte through F, every order from the Ibex; a page lost in F stops N | C3 / B3, B4, C5 |
| **C6** the model in software | glm.c, same bits on PC and ARM | small random GLM against transformers 5.27.1: logits within 1e-4, same 32 greedy tokens; prompt at once = token by token | none |
| **B6** all 42 expert layers | full image (193 GB), recorded inputs from glm.c on a PC | 42 x 4,096 sums x 4 tokens equal the reference; no CRC error; whole image once through F, all CRC right | B5, C6, full checkpoint |
| **B7 = milestone 3: text** | 32 prompt + 32 new tokens, experts in N, rest in C | layer hashes and tokens equal the PC run; counters 336 experts per token from the FPGA, 0 in software; a planted error in one result changes the hash | B6 |
| **C7 / B8** closer to the product | N2: two tiles, staging through DDR, eng_gather, eng_out | results equal B3; weights through the "HBM" ring > 0 | B0v, B5 |
| **B9** both dies at once | joined image | only if B0v: F + N at most 80 %. Results equal B5 | B5 |
| **C8 / later** | FP8 matrices on the attention tile; linear attention with state; UCIe adapter ends in an own image | each bit-exact against its reference, then tokens equal B7 | B7 |

**Stop rules.** If B0v refuses the code, the plain-Verilog form is used. If B3 shows an error far above the 22 % that the formats alone cost on made-up weights, no work on text before the cause is known. If B0 is below 0.24 GB/s, B3 to B5 stay as they are and only the text stage is reconsidered.

**What may be said.** After B3: "Our FP4 tile, SwiGLU and sum compute a real GLM expert layer exactly as our reference." After B5: "Flash format, base-die read path, compute path and controller, at small size and one die after the other, compute it." After B7: "GLM-5.3-Flash produces text with all routed experts in our circuits; about half of the arithmetic is software." Never: speed, UCIe, flash cells, mesh, DMA, attention tiles, heat, power.

## 5. Seconds per token (B7)
| Fixed weights | Bytes read | 0.24 | **0.35** | 0.40 GB/s |
|---|---|---|---|---|
| FP8 (9.1 GB) | 13.9 GB plain, 14.5 raw | 58-60 s | **40-41 s** | 35-36 s |
| 16 bits (16.6 GB) | 21.3 GB plain, 21.9 raw | 89-91 s | **61-63 s** | 53-55 s |

Add about 3 s (est) that do not overlap. So about 43 s or about 65 s, range 36 to 95 s. The FPGA needs 1.7 s at 100 MHz or 3.4 s at 50 MHz for calculating, and 3.0 or 5.9 s to fetch the pages over one port; both run beside the reading. One layer of one token (B3): 127 MB, under a second. No rate is measured.

## 6. The nine open decoder tests
F left nine of the 30 read tests open. I ran them on a private copy of its change (run; logs judge/dec9.log, dec3.log, fc.log; 16 planes, one seed):
- **Pass: 7** with F's change as it is: `stages_ahead`, `turns`, `same_id`, `writer`, `unfinished_writes`, `gap_for_pieces`, and `reset_in_flight` (the last in a second run, the first was cut off by my time limit).
- **Pass: `independent`**, after its fixed wait went from 12,000 to 150,000 cycles.
- **Fails: `first_come`**, also with a 40,000-cycle wait. All 16 pages had been sensed in the order of the commands, one every 81 cycles, but they left in another order (planes 15, 14, 11, 10, 13, 12, 7, ... instead of 15, 11, 7, 3, 13, ...). Cause as I read it in `hbf_rd_fill.sv`: a page now takes about 3,072 cycles to transfer, so pages queue in front of the decoders, and there two groups of planes are served in turn. Inside each group of planes the order is kept (seen in the log).
- Meaning: no wrong data, but the rule "pages for one port leave in the order in which they came from the array" is lost when a port reads from several groups. In our layout lane, port and group of planes are the same, so the compute path is not affected (by reading; the join was not simulated).
- So 29 of 30 pass with longer limits, and F's "only the time limits need adapting" is not fully right. W3 has to settle this test: change the rule in writing for the slow decoder, or serve the pages in order.

## 7. First work packages (cloud, Verilator and Python, one engineer each)
| Package | Files | Done when |
|---|---|---|
| **W1 Weights to raw sums** | fpga/kv260_glm/rtl/{xu_seq, xu_pages}.sv, `m4_slice.sv` with TILES; bench with a DDR model | 8 experts x 16 channels, both parts: all 58-bit sums equal tb/m4.py, 20 seeds, 3 memory timings; 3 planted faults found; unchanged results of tb/test_m4.py with TILES = 2 |
| **W2 Raw sums to result** | rtl/vec/swiglu_lane.sv with limit (gate above only, up both sides, off by default), xu_tail.sv, eng_reduce as it is | fed with sums from glm_moe_ref.py: activations, BF16 values and FP32 sums equal the reference for 100 random experts and the corner cases at the limit; limit off = today's lane, proven or 10^6 random words |
| **W3 Base die on an SSD** | nand_ssd.sv, page sink, hbf_rd_fill GAP, serial decoder by parameter, `SYNTHESIS` -> `HARD_MACROS` in four files | 29 read tests pass with only time limits changed, `first_come` passes or is replaced by a written rule (order inside a group of planes) that is tested; one expert from a 16-channel image exact; planted cells counted right; default build gives the old results |
| **W4 Shell** | AXI master with stop, AXI-Lite to register bus, CRC copy top, block design Tcl, overlay, run script | 10,000 random copies exact under stalls and errors; a stop at any cycle ends with nothing under way; script tried against a stand-in for xmutil |
| **W5 Trial kit for Vivado** | Tcl and file lists for four blocks, plain-Verilog forms by Yosys | builds from a clean folder; plain form of each block passes that block's bench; expected counts listed |
| **W6 Controller program** | sw/kv260/play_glm.c, bench with ctl_core PKT = 0 and a register model | the order list for 8 experts x 16 channels equals Python's list; a missing "done" ends in an error code, not a hang; program and data within 32 KB |
| **W7 Board program** | xkd.c: O_DIRECT reads with CRC, retry and re-open, buffers, register driver | against a file and a software model of the registers: 10 GB-equivalent of reads, planted short reads, wrong CRC and vanished device handled; same source builds for ARM (compiler to be found) |
| **W8 The model in C** | glm.c, small random model, comparison with transformers | logits within 1e-4, 32 equal greedy tokens, prompt at once = token by token |

W1 to W5 first; they carry milestone 1 and the two largest risks. W3, W6, W7 carry milestone 2. W8 is only needed for milestone 3. The coordinator writes IF.md before W1, W2, W3, W6, W7 start and finishes C0 with the two engineers already on it. torch 2.16.0 is offered by PyPI from here (queried; not installed; 11 GB of disk free).

## 8. Questions for the owner
1. Is "X31" the SK hynix Beetle X31 USB drive? Which size: 512 GB, 1 TB or 2 TB? May it be erased? 
2. Who downloads the model, on which machine? First step only: config.json and the index file (a few MB), then the files with layers 0 to 3. The whole 4-bit build is about 198 GB, the FP8 build 329 GB.
3. Is the 4-bit build (RedHatAI NVFP4) acceptable as "GLM-5.3-Flash"? Our experts only take 4-bit weights and activations.
4. Does the other agent build the bitstreams and run them on its KV260, and is the X31 attached to that board?
5. May a run last an hour or more, may the starter image be absent during it, and may boot settings (memory reserved for the logic) change?
6. Is milestone 2 (our small system computes a real layer, no text) a result you want to see first, or only text?
7. Is there a PC with a few hundred GB of free disk for the reference run?

## 9. Not checked
- No Vivado, no board, no real weights, no SSD. All sizes are Yosys counts; sums add separate blocks; glue is an estimate.
- I did not repeat the syntheses or the simulations of the two slices; I read their logs, files and diffs.
- F's slice with its real neighbours (`eng_reduce`, Ibex) was never built or simulated together.
- Only one seed for the decoder tests. Serial decoders with long read times, with one latch per plane, or inside `hbf_channel`.
- What the published 4-bit build holds besides the experts, how its files are cut, and that gate and up share a factor in it.
- ARM speed, time to load a bitstream, rate of random 1 MB reads.
- The reference and the image tool are under check by others; I read their reports and ran only the layout class.
