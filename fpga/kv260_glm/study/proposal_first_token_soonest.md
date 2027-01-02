> Study document of 2 January 2027, written by one engineer of the cloud session and kept as written.
> Later findings overturned parts of it: see [PLAN.md](../PLAN.md), section 5. `S` and `<work>` stand for work folders of that session; those files are not in the repository.

# Proposal "first token soonest": GLM-5.3-Flash on KV260 + X31 with our expert path in the loop
2 January 2027. Design repository = main 7511df9, paths relative to it. Reports of the five readers: `S/dbg/fpga/{board_flow,hardware,model,flash_map,fit2}.md`, S = <work>.
Marks: **M** measured or run by me today, **R** from a reader's report, **C** calculated, **E** my estimate, **P** proposed, not built.
"X31" = SK hynix Beetle X31 on the USB port is an assumption of the task.

## 0. The proposal in short
1. **What runs where.** The routed experts (97 % of the weights, 8.46 of 16.74 billion products per token, R) run in our circuits. Everything else (linear and full attention, hyper connections, norms, router, shared expert, dense layers, head) runs as C on the four ARM cores, marked as software. No circuit for most of it exists today (R, model.md section 3).
2. **Two claims, one after the other.**
   - **T1:** a real token of GLM-5.3-Flash in which every routed expert was calculated by our flash reader, staging control, FP4 rows and SwiGLU. Every expert result is checked bit for bit.
   - **T2:** the same token again, but every expert byte has first gone as raw flash cells through our base-die read path (error correction, descrambler, page buffers). Two FPGA images, loaded one after the other, **once each per token**.
3. **Time per token:** about 43 s (range 36 to 65), nearly all of it USB reading. The first token after a 5-token prompt: about 95 s.
4. **Fit:** the cut expert slice is **47.8k LUT (41 %)**, now synthesized as one circuit instead of added up (M). Both dies do not fit together.
5. **The price of speed:** UCIe, mesh, DMA, HBM, controller, dispatcher, attention tiles and base-die housekeeping are NOT in T1 or T2. T1 is a test of arithmetic, format and accuracy on real weights. It is not "our chip runs GLM".

### Three things I tried, because the plan hangs on them
| Question | Result | How |
|---|---|---|
| Does a slice with ONE tile and ONE row work at GLM's real expert shape, scale per 16? | **Yes (M).** 8 experts, one channel's share of 16: 4,096 of 4,096 results exact, 250,000 cycles. With the flash slowed to 4 bytes per cycle (400 MB/s at 100 MHz): 1,775,000 cycles, also exact. One flipped bit in a weight: found | about 10 changed lines in `rtl/m4_slice.sv`; private copy, `slice.diff`, `slice/run1..3.log` |
| How large is it? | **45,332 LUT + 2,496 LUT RAM, 50,189 FF, 32 DSP, 34 BRAM36 (M)**, nothing left out | Yosys flow of fit2, unplaced; `run/cut.stat` |
| Do the small serial BCH decoders need back-pressure in the read path, as fit2.md says? | **No (M, partly repeated).** They take a fixed 88 cycles; it is enough to ask the cells only every 96 cycles. Four lines in `hbf_rd_fill.sv`, one word in `hbf_ecc_dec.sv` | `tb/hbf/run.py read PL_LG=4`, see below |

Decoder trial in detail: 14 of 30 tests passed at once. The other 16 failed: 14 at the bench's limit of 100 us, which a far slower channel cannot keep, and 2 (`independent`, `first_come`) at a fixed number of waiting cycles. With a longer limit I repeated 7 of the 16 (`mixed`, `mixed_fast`, `shared`, `retry_by_base_die`, `repeats_next_to_a_latch`, `codes`, `batch`): all passed. **Nine are open:** `stages_ahead`, `turns`, `same_id`, `writer`, `unfinished_writes`, `gap_for_pieces`, `reset_in_flight`, `independent`, `first_come`. Logs: `dec/read.log`, `read2.log` (stopped by me, machine overloaded), `read3.log`; change: `dec.diff`.

## 1. Architecture
```
 X31 --USB--> Linux on ARM ----------------------------------------------------------------+
   fixed weights 9.1 GB/token --> glm.c: attention, norms, router, shared expert, head      |
   8 chosen experts per layer --> DDR buffer                                                |
                                     | AXI HP port                                          |
 FPGA image "NPU":  page adapter -> 4 x hbf_rd_lane -> weight_stage -> 1 FP4 tile, 1 row     |
                    -> SwiGLU lane + clamp -> activation RAM -> (down) -> BF16 -> DDR -------+ sum, next layer
 FPGA image "base": DDR (raw 4,608-byte pages) -> nand_ssd latches -> hbf_rd_core + 4 x bch_dec_seq -> pages -> DDR
```
### 1.1 One channel plays all 16
The engine needs 8 or more channels for this shape (R: `GD_W`), and `expert_engine.sv` refuses fewer than 2. I go around both. The slice is one channel of 16. It plays channel 0, 1, ... 15 in turn, each with its own 1/16 of the outputs: first gate+up of all 16, collect the 2,048 hidden values, then down of all 16. No width grows, and the image on the SSD is exactly the 16-channel layout of the product (`tb/m4.py` `pack_groups`, `CHANNELS = 16`).

### 1.2 Only the chosen experts
`eng_announce` announces all 288 experts of a layer: 171 GB per token. In the prototype the ARM announces parts itself on `pt_*`/`tk_*` of the slice, only for the 8 chosen. So `eng_announce` and the dispatcher are not tested. The product needs the same mode ("choices first"); put it on its list.

### 1.3 The published NVFP4 numbers, unchanged
The NVFP4 build has one FP32 factor per tensor, for which our engine has no place. Rounding it into the scales costs up to 6 % per scale (R). Better (C, P): with G = kG G', U = kU U', D = kD D' (primes: codes and scales as published)
- quantise x' = FP4(kG x) on the ARM, once per expert. Activations are rounded at run time anyway, so this adds no rounding step;
- then G' x' is the true gate sum; U' x' is the true up sum times kG/kU;
- multiply the expert's gate by kD kU / kG and set the clamp limit of "up" to 10 kG/kU;
- powers of two go into `cfg_exp_i/o/d`, set per expert while nothing is under way.

So all 4-bit codes and scales of the experts stay as published. Costs 2.3 KB per expert. **Prototype only:** in the product all experts share one x, so there the scales must be rounded or the model quantised by ourselves. The exact definition of the factor (multiply or divide) must be read from the files first. The factor 2.5 goes into the gate as well.

### 1.4 The clamp at 10 belongs into the first image
Without it any sum above 10 gives a wrong result. It is planned for the product (step 13 of `docs/design/soc.md`). Two comparisons of BF16 numbers between `vec_fix2f` and `vec_silu`, pipeline unchanged or one stage longer, off by default. Pass: off = today's lane, proven equivalent.

### 1.5 T2 without changing images 84 times
The choices of a token are known after the run T1, and the program is deterministic. So: load image "base" once, send all 336 chosen experts through it as raw pages, write what comes out to a file on the X31. Load image "NPU" once, play the token again **from that file only**. The program stops if a layer chooses an expert that is not in the file. Every weight byte the FP4 rows used has then been through our base-die logic. What it does not show: both working at the same moment.

## 2. Files
| | Files |
|---|---|
| **As they are** | `rtl/hbf_rd_lane*.sv`, `rtl/weight_stage*.sv`, `rtl/mac_tile_fp4.sv`, `rtl/pe_group_fp4.sv`, `rtl/pe_row_fp4.sv`, `rtl/ram_1r1w.sv`, `rtl/vec/{vec_fix2f, vec_silu, fp4_quant, vec_queue}.sv`, `rtl/hbf/hbf_rd_*.sv` except fill, `hbf_scr.sv`, `rtl/hbf_ecc/bch_dec_seq.sv`; references `tb/m4.py`, `tb/vec/ref.py`, `tb/hbf/ref.py`, `tb/hbf_wr/ref_wr.py`, sum rule of `soc_ref.py` / `rtl/engine/eng_reduce.sv` |
| **With parameters** | slice: ROWS 1, BANK_LG 2, SLOT_LG 2, XA_W 9, PART_LG 5, HA_W 13, FIFO_LG 5, `cfg_stage` 0, `cfg_s32` 0; `hbf_rd_core`: PL_LG 4, BLK_LG 4 in the sizes of fit2.md (address width and windows to be settled, R) |
| **Small changes** | `m4_slice.sv` (TILES, row width); `hbf_rd_fill.sv` (GAP), `hbf_ecc_dec.sv` (serial); `swiglu_lane.sv` (clamp); `SYNTHESIS` -> `HARD_MACROS` in four HBF files, **otherwise product sizes come in silently** (R) |
| **New RTL** | `exu_top` (registers, order of channels and parts, counters, sticky errors); `page_axi` (4 lanes of 512 bits to one 128-bit AXI master); `swiglu_one` (one lane used four times, writes activations back); `down_out` (BF16, AXI write); `nand_ssd` (latches, ring to DDR; section 3 of flash_map.md); Verilog wrappers, block design, overlay |
| **New programs, board** | `glm.c` (whole model, reads layer by layer); `xref.c` (bit-exact C twin of the expert path); `exu.c` (driver); `ssdrd.c` (large O_DIRECT reads, CRC, retry, re-open); run script without the 30 s limit that quiets all AXI masters before it unloads |
| **New tools** | image builder and checker (coordinator's task 91, already under way: 4,608-byte pages, CRC per page, canary page per layer); expert reference (task 92, under way); converter for the 9.1 GB of fixed weights into one sequential file per layer; tiny GLM with random weights |
| **Not used at first** | `tools/soc/mktable.py`, `mkchip.py` (stop with an error on GLM, R), `sw/ctl/play.c`. There are **no controller tables in T1/T2**; the ARM gives the orders. Stage 9 brings the Ibex back |

**Deterministic C.** `glm.c` uses fixed sums in 8 lanes, explicit fused multiply-add and its own exp, sigmoid and square root. Then the same program gives the same bits on a PC and on the board, and "same token" is a test on bits, not on tolerance.

## 3. Budget
Part: 117,120 LUT, 234,240 FF, 144 BRAM36, 64 URAM, 1,248 DSP. 70 % = 82.0k LUT, 100 BRAM36 (R).

| Image "NPU" (T1) | LUT + LUT RAM | FF | BRAM36 | DSP | |
|---|---|---|---|---|---|
| slice, 1 tile, 1 row, with its 4 FP4 rows | 47,828 | 50,189 | 34 | 32 | M, one circuit |
| one `swiglu_lane` | 5,344 | 2,032 | 0 | 20 | R |
| `exu_top`, `page_axi`, `swiglu_one`, `down_out` | 7,000 | 8,000 | 16 | 5 | **E, not written** |
| **Sum** | **60k = 51 %** | 60k = 26 % | 50 = 35 % | 57 = 5 % | 6.7k inverters not counted |
| later: Ibex without packet interface + program RAM | + 8.1k = 58 % | + 3.8k | + 32 (8 with 32 KB) | + 1 | R |

| Image "base" (T2) | LUT + LUT RAM | FF | BRAM36 | |
|---|---|---|---|---|
| `hbf_rd_core`, 16 planes | 49,159 | 29,928 | 62 | R |
| 4 x `bch_dec_seq` | 10,236 | 3,852 | 0 | R |
| `nand_ssd`, AXI, compare | 6,000 | 6,000 | 32 (or 32 URAM) | **E** |
| **Sum** | **65k = 56 %** | 40k = 17 % | 94 = 65 % | close to the limit; URAM for the latches brings it to 62 |

**Both in one image: no.** 47.8 + 5.3 + 59.4 = 112.6k = 96 % before any glue. With one FP4 lane used four times (-24.4k) about 88k = 75 % plus glue. Decide that only on Vivado's numbers of the two single images. Both link ends with adapters are 88.9k on their own (R).

Clock: 50 MHz for the first build, 100 MHz as the goal. FP4 rows are guessed at 5.1 ns without wires (R); nobody has closed a fuller chip than 7.4 % on this board.

## 4. Time per token
Bytes (R, C): expert 3,456 pages x 4,096 = 14.156 MB; 42 layers x 8 = 336 experts = **4.756 GB**, as raw pages 5.351 GB. Fixed weights: **9.10 GB**. They do not fit beside Linux in 4 GB, so they are read for every token.

| Step | Arithmetic | 0.24 GB/s | **0.35** | 0.40 |
|---|---|---|---|---|
| Read from the SSD | (9.10 + 4.76) / rate | 57.7 s | **39.6 s** | 34.6 s |
| ARM: 8.3 G products | 4 cores x 4 per cycle x 1.33 GHz = 21 G/s at best (clock not confirmed); 10 to 25 % of it (E) | 2 to 4 s, partly beside the reading | | |
| FPGA calculates | 250,000 cycles x 16 channels x 42 layers = 168 M cycles (M x C) = 1.7 s at 100 MHz, 3.4 s at 50 | beside the reading | | |
| DDR to FPGA, one 128-bit port | 4.76 GB / 1.6 GB/s = 3.0 s at 100 MHz, 5.9 s at 50 | beside the reading | | |
| **Token, T1** | reading + about 3 s that do not overlap (E) | **61 s** | **43 s** | **38 s** |

- All rates of this SSD on this board are estimates (R). Range with caching or a bad driver: 36 to 65 s.
- About 2 GB of fixed weights kept in DDR would save about 6 s (C).
- **First token after N prompt tokens** (one pass, layer by layer). N = 5: about 38 different experts per layer if choices were random, 22.5 GB + 9.1 GB = 31.6 GB = 90 s at 0.35, about 95 s with the rest. Use a short raw prompt; a chat template is longer.
- **T2 adds** the pass through the base die. Decoders: 256 bytes per 96 cycles = 267 MB/s at 100 MHz = 17.8 s (50 MHz: 35.7 s), then 13.6 s to write 4.76 GB back. Together 31 to 49 s, plus the token.
- With today's `eng_announce` (all 288 experts) a token would be 171.2 GB = 489 s for the experts alone.

These seconds say nothing about the product.

## 5. Stages
Every stage ends with one line PASS or FAIL from a program, a list of hashes, and one planted fault that must be found.

### A. In our container (no Vivado, no board)
| Stage | Proves | Pass when |
|---|---|---|
| **A1 Exact expert** | One definition of "right" for GLM's experts, clamp and factors included. `xref.c` on a PC is the same | C and Python agree on all bits for 100 random experts, corner cases and both clamp sides; planted faults found |
| **A2 Expert unit** | Slice + SwiGLU + output + AXI, 8 experts x 16 channels, one layer | all 8 x 4,096 BF16 results = A1, under 3 DDR timings with random pauses; Verilator and later XSim give the same log; flipped weight, swapped channel, lost page found |
| **A3 Base-die path on an SSD** | `hbf_rd_core` + serial decoders + `nand_ssd` with a C model of server and DDR | all 30 read tests (limits in cycles adapted, nothing else); 3,456 pages of one expert exact; 1 to 6 planted wrong cells corrected and counted, 7 reported; window change never gives an old page |
| **A4 The model in C** | `glm.c` is GLM-5.3-Flash | tiny GLM (random weights, both attention kinds, 4 streams, 288 or fewer experts) against transformers 5.27.1: logits within 1e-4 relative, same greedy tokens for 32 steps; prompt in one pass = prompt token by token |
| **A5 Image** | SSD image right before anybody waits for it | read back: each page decodes, descrambles and matches the source tensor; canary and CRC for each layer |
| **A6 Whole flow, small** | tiny GLM with experts through A2 (and A3) in simulation | token sequence = `glm.c` with `xref.c`; results equal in every layer |

### B. With the other agent (Vivado, board)
| Stage | Proves | Pass when |
|---|---|---|
| **B0 Drive** (no FPGA image) | X31, USB speed, hours of reading | ID 152e:7001 (or the owner names the device); 2 h of reading, all CRC right, rate logged; floor 0.20 GB/s or the plan is recalculated |
| **B1 Model in software** | GLM-5.3-Flash on ARM + X31. **Not our system**, but the yardstick for all later stages | tokens and all 42 layer hashes = the same program on a PC that holds the same files; 20 tokens without a read error |
| **B2 Shell** | DDR port, registers, clean stop. Nobody has done this on this board | 1 GB copied by the logic, CRC equal; stopped 100 times in the middle and unloaded without a hang |
| **B3 One real expert** | our circuit on real weights, for the first time anywhere (R) | expert of layer 3: 4,096 results = `xref.c`, bit for bit; planted bit found |
| **B4 One real layer** | 8 experts + sum, real input from B1 | sum = `xref.c`; also reported, no pass rule: error against the unrounded model, how often the clamp acts |
| **B5 = T1: first token** | see section 0 | for every layer and prompt token: every expert result of the FPGA = `xref.c`, run on the ARM beside it; token = software run; counters show 336 experts per token from the FPGA, 0 from software |
| **B6 Text** | endurance | 64 tokens = software run; no sticky error |
| **B7 Base die on real pages** | read path on real data from the X31 | all pages of B5's experts come out with the CRC of the plain data; corrected cells = list of planted ones; a lost page is reported, never wrong |
| **B8 = T2** | both dies' logic, one after the other | token and all hashes = B5, weights only from the file written by B7 |
| **B9 Joined or not** | both at the same time | only if Vivado's numbers of B5 and B7 together allow it: hashes = B5 |

Useful if the next one never comes: A1/A4 define GLM for the whole project; A3 makes a decoder of a tenth of the size usable; B1 tells whether our FP4 activations damage the model **before any RTL is built for it**; B3 is our first circuit on real weights.

**Shortest chain to T1:** A1, A2, A4, A5, B0, B1, B2, B3, B4, B5. A3, B7, B8 run beside it and delay nothing. B0 and B2 need nothing from us but a few files: start there.

### C. What moves from software into circuits, in this order
| | Moves | Exists today | Reason for the place |
|---|---|---|---|
| 1 | sum of 8 experts (`eng_reduce`) | yes | small, reference ready |
| 2 | orders from the Ibex (`ctl_core`, PKT = 0), new small program | core yes, program no | first piece of control; ARM only fills buffers |
| 3 | router choice (`router_top4`, two passes as in `choose.c`) | RTL yes, program untested | 9.5k LUT |
| 4 | pages held in DDR as "HBM" (`cfg_stage` = 1) | yes, needs the second stream on one tile | staging is a core idea and idle in T1 |
| 5 | link adapter and AXI over UCIe, own image, smaller buffers | yes | 88.9k LUT today: only with Vivado's count |
| 6 | q, k, v, o, shared expert, dense matrices (one `fp8_row_core`) | row yes, 15.1k LUT each | matrices need new scales (one exponent per matrix, R) |
| 7 | norms (`norm_rope_q8`) | yes, 12.9k LUT | 16,384-wide norm of the hyper connection does not fit one pass (R) |
| 8 | linear attention state (34 of 45 layers), 512-wide full attention | **no circuit, number format not chosen** | `glm.c` is where the format can be tried out first |
| never here | mesh, several tiles, 16 channels at once | | one full-width mesh node is larger than the FPGA (R) |

## 6. Hard words
### About the other way (real circuits first)
- It cannot give a GLM token soon. 34 of 45 layers use a kind of attention for which there is no circuit, no table record, no reference and no chosen number format (R). Any plan that shows GLM text uses software for that, so the question is only how openly it is said.
- `soc_small` does not fit: one attention tile 154k LUT, one channel 314k, one mesh node 127k, against 117k (R). It exists on a branch, does not elaborate as committed, and no run of it was found (R).
- `mktable.py`, `mkchip.py` and `soc_ref.py` stop on GLM (R). A small random model on real circuits is a good test of control and mesh, but it is not GLM-5.3-Flash.
- It is right about one thing: it tests the parts that carry our integration risk. This plan does not.

### About this way
- **T1 tests what was already the safest part.** FP4 rows, staging control and SwiGLU have exact benches. The FPGA adds real weights, real order of data and real time, no new kind of proof.
- **The faults found so far in controller, mesh, DMA, links and start-up cannot show up here.** None of these blocks is in the image. A green T1 must not calm anybody about them.
- **Half the arithmetic is ordinary C.** If the text is good, that is mostly GLM's merit. The fair statement: our FP4 experts did not spoil it.
- **The ARM does the product's hardest work:** choosing, ordering, buffering, prefetching, in software without a deadline.
- **Staging is switched off and one tile is removed.** The idea of the strip (late tokens pass through HBM) is idle.
- **A hybrid tends to stay one.** So list C has an order, and the run report prints for each token: products in circuits / in software, bytes through base-die logic / past it. Start values: 51 / 49 % of the products; T1 0 %, T2 34 % of the bytes (experts 4.76 of 13.86 GB).

## 7. Not our system
| Point | Product | Prototype |
|---|---|---|
| Speed | 13,391 tok/s per package (step model, R) | about 0.02 tok/s; USB is the limit |
| Flash cells | HBF, tR 2 us, 128 planes | an SSD that corrects its own errors. No statement on error rate, lifetime, read levels, heat. Our decoder sees only errors we plant |
| Link | UCIe PHY, adapter, AXI over UCIe | none; DDR between the two images |
| HBM | 8 stacks, own controller | the board's DDR4 |
| Size | 2 tiles x 32 rows x 16 channels per stack | 1 tile, 1 row, 1 channel that plays 16 |
| Clock, heat, power | product clock in 7 nm | 50 to 100 MHz; the FPGA's power says nothing about the chip |
| Base die | writing, wear, tables, start-up, registers, heat control, 128 planes | read path only, 16 planes, serial decoders |
| Experts | all announced, dispatcher, activation store, network between channels | 8 chosen, order from the ARM |
| Control | Ibex, step tables, mesh, DMA | a C program |
| Load | 128 requests | one request |
| Model | FP8 release or our own quantisation | NVFP4 build, 4-bit activations; x scaled once per expert (1.3) |
| Results | | differ from the original model; agreement is measured, not promised |

**Allowed after T1:** "All routed experts of this GLM-5.3-Flash token were calculated by our RTL (one tile, one row) on a KV260, bit for bit as our reference says; the rest was software." **After T2 add:** "and every expert weight had passed our base-die read path." Nothing about speed, UCIe, the controller or flash cells.

## 8. Risks
| Risk | Effect | Answer |
|---|---|---|
| Nobody has the checkpoint. Our container cannot reach huggingface.co | stops B1 and everything after it | owner or other agent loads it straight onto the X31 (198 GB published + 193 GB image: 391 GB, tight on 512 GB; delete source files piece by piece) |
| `glm.c` is the largest new program; a small mistake still gives plausible text | wrong yardstick | A4 against transformers. PyTorch is missing here; its wheel is 547 MB (PyPI, M), installation not tried. A tiny public GLM-5.3-Flash (0.1B) is named in the llm-compressor example, not reachable here |
| No DDR port has ever been used on this board | blocks B3 | B2 first, alone, without our RTL |
| Vivado 2022.2 refuses our SystemVerilog | delays B3 | send the slice for a trial synthesis now, before A2 is ready |
| Free memory unknown; 4 GB with Linux | fewer buffers | T1 needs about 0.15 GB state + two expert sets of 0.23 GB + one layer of fixed weights |
| `uas` errors of this drive (one user report, R) | read errors | CRC, retry, older driver; measure in B0 |
| Names and factors in the NVFP4 files differ | wrong experts | B3 compares one expert with plain floating point from the same file |
| FP4 activations spoil the text | T1 right but useless text | visible in B1, before any FPGA work; then a finding about the product |
| Base-die image near the BRAM limit | B7 late | latches in URAM; does not touch T1 |

## 9. Ask the owner or the other agent once
1. Is X31 the Beetle X31, what size, may it be erased? 2. Who loads the 198 GB, and is there a PC with the same files for B1? 3. Linux version, free memory, may `cma=` be changed? 4. May a run last an hour, with the starter image absent? 5. A trial synthesis of the slice in Vivado 2022.2 now?

## 10. Not checked
- No Vivado, no board, no real weights. The slice trial used random weights, one channel's share, behaviour models for flash and HBM, `cfg_stage` 0, one seed. A2's glue is not written.
- The slice was synthesized with Yosys only. Estimates in section 3 marked E have no synthesis behind them.
- Decoder trial: 9 tests open (section 0); not run with `hbf_channel`, with one latch per plane, or with very long tR.
- The handling of the NVFP4 factor (1.3) is algebra, not tried in code; the file format was not seen.
- ARM speed: no measurement. SSD rate, clock of the ARM cores: not measured.
- 9.10 GB of fixed weights contains an assumption on which tensors are BF16 (R).
- I give no durations in days: there is no basis for them in the files.
- I did not read the other proposal (`proposal_real_circuits`); section 6 judges the direction, not its text.
