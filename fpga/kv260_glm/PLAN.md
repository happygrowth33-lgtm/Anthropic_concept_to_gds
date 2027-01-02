# Plan: our system on a KV260 board with an X31 SSD and GLM-5.3-Flash

State of 2 January 2027. Decided by the coordinator of this repository on the report of a judge engineer
over two independent proposals ([study/](study/README.md)). **Nothing of it has been on Vivado or on a board,
and no real weight of the model has been seen.** All sizes are Yosys counts of single blocks, unplaced.
The owner has not yet said what "X31" is; the plan reads it as the SK hynix Beetle X31 USB SSD.

## 1. What was decided

1. **The first goal is one real expert layer (layer 3), not a token.** It needs about 6 GB of the model's
   files instead of 198 GB (calculated; depends on how the files are cut) and no program for the whole model.
2. **The second goal is our small system on that same layer:** raw flash pages from the SSD, our base-die read
   path, our compute path, ordered by our program on our RISC-V core (Ibex). Two FPGA images, loaded one after
   the other, with the board's memory between them.
3. **Only then text,** with software on the board's ARM cores for what has no circuit yet (all attention,
   norms, router, shared expert, head). About half of the arithmetic of a token is then software.
4. **Small single-clock circuits first:** the expert slice cut to one tile and one row, and four small serial
   BCH decoders in the read path. A version of the slice that shares one multiplier row between eight at eight
   times the clock keeps both tiles and the staging through HBM at the same size; it is the second step,
   after Vivado has judged it.
5. **Both dies at work at the same moment** stay a goal with a gate: Vivado's counts of the two single images
   decide whether they fit together.
6. **No existing file of this repository changes for the board.** A circuit that must differ is a patch file
   under `patches/`, applied to a copy by `tools/prep.py`; every patch keeps the default build as it is, and
   a test shows that. (59 files of the flash channel are frozen, and other circuits have accepted layouts
   and stored test results that a change would void.)

## 2. The two images

```
 X31 --USB--> Linux: flash server, buffers, logs, later the software part of the model
                |                                   memory: raw pages | plain pages | results
 image F   nand_ssd (new) -> hbf_rd_core, 16 planes -> 4 x bch_dec_seq -> descrambler -> page sink with CRC
 image N   page reader (new) -> 4 hbf_rd_lane -> weight_stage -> FP4 tile -> swiglu_lane with limit -> down -> BF16 -> eng_reduce
           ordered by: Ibex ctl_core (PKT = 0) with our program; AXI-Lite can drive the same registers
```

| Image | Look-up tables (Yosys, unplaced, single blocks added up; the FPGA has 117,120) |
|---|---|
| F | 49.2k + 10.2k + about 9k of new glue (estimate) = 68k, 58 %; 94 of 144 block RAMs, or 62 with the page latches in UltraRAM |
| N, first build without the Ibex | 47.8k + 5.3k + 5.9k + about 8k of new glue (estimate) = 67k, 57 % |
| N with the Ibex | about 75k, 64 % |
| N, second step: two tiles and staging | about 81k, 69 %; 89k, 76 % with the Ibex |
| F and N in one image | about 88 %: only if Vivado counts clearly less than Yosys |

In the one case where both exist, Yosys counted 1.3 times what Vivado routed (8,363 against 6,404).
The largest design the other agent has had on this board used 7.4 % of the look-up tables.

Points of the contract between the parts (the full contract is being written as `IF.md`):

- **Disk image:** 16 channels, 1 stack, 16 planes, one scale per 16 weights, the published 4-bit build with
  its global factor rounded into the scales. An expert is 3,456 pages of 4,096 bytes, 216 per channel
  (144 gate and up, 72 down); a raw page with our check bits is 4,608 bytes. One real channel plays all 16
  channels in turn, so the image keeps the layout of the product.
- **Limit:** the model limits the gate sum only from above (at 10) and the up sum on both sides; the routing
  weight times 2.5 is written into the gate words by software.
- **Right result:** the reference in `ref/` (float64 original beside our arithmetic), bit for bit.
- **Memory between Linux and the logic:** lists of 2 MiB huge pages that a program pins; the logic translates
  through a small table. This needs no change of the boot files. AXI4 with 128 data bits, bursts of 16 beats;
  every master can be stopped cleanly before an image is unloaded.
- **Clock:** 50 MHz for the first builds, one clock per image.

## 3. Stages

C = simulation in the cloud session (Verilator, Python), B = Vivado and board (the owner's other agent).
Every stage ends with one line PASS or FAIL from a program and has one planted fault that must be found.
On the board, results are judged by data, never by cycle counts.

| Stage | Delivers | Passes when | Needs |
|---|---|---|---|
| **C0** contract, image tool, reference | `IF.md`; both tools checked and merged, 16 channels as default | tests of both pass from a clean checkout; a 16-channel image of made-up experts decodes back to every source byte; 1,000 planted faults found | |
| **C1** trial kit for Vivado | cut slice, folded slice, read core with serial decoders, controller: each with Tcl, and as plain Verilog written by Yosys | builds from a clean folder; the plain form gives the same results as the source in simulation | |
| **B0** measure | log of [board/measure_board.sh](board/measure_board.sh) plus random 1 MB reads | 120 minutes, no read error, at least 0.24 GB/s; otherwise the times are calculated again | board, X31 |
| **B0v** trial synthesis | utilization and timing reports | no error for any block; the counts decide the second step of N and the joined image | C1 |
| **C2 / B1** shell | top that copies and checks memory, block design, overlay, run script without a 30 s limit | C: 10,000 random copies exact under stalls. B: 1 GB copied, CRC equal; 100 stops in the middle without a hang; memory pattern intact after 10 image loads; starter image back | B0 |
| **C3** expert unit | image N in simulation | 8 experts x 16 channels: all 8 x 4,096 BF16 values and all FP32 sums equal the reference, 20 seeds, 3 memory timings; flipped weight, swapped channel, lost page found | C0 |
| **B2** N on the board, random weights | result files | equal to C3; timing met; one flipped bit fails | B0v, B1, C3 |
| **B3 = milestone 1: one real layer** | image of layer 3 (4.6 GB), recorded input, report | sums of 16 tokens equal the reference bit for bit; all CRC right. Reported without a pass rule: error against the original model, share of limited values | B2, layer 3 from the owner's machine |
| **C4 / B4** base-die path | image F; server for the raw pages | C: the read tests at board size; one expert exact; 1 to 6 wrong cells corrected with exact counts, 7 reported; no old page after a window change. B: the same on the 62,208 x 16 pages of layer 3 | B1 |
| **C5 / B5 = milestone 2: our small system** | Ibex program; F, then N, on layer 3, weights only from F's output | C: the program's order of parts equals the expected list. B: sums equal B3; counters show every weight byte through F and every order from the Ibex; a page lost in F stops N | B3, B4 |
| **C6** the model in software | `glm.c`, same bits on a PC and on ARM | small random GLM against transformers 5.27.1: logits within 1e-4, same 32 greedy tokens; prompt at once = token by token | |
| **B6** all 42 expert layers | full image (193 GB) | 42 x 4,096 sums x 4 tokens equal the reference; the whole image once through F, all CRC right | B5, C6, whole model |
| **B7 = milestone 3: text** | 32 prompt and 32 new tokens, experts in N, the rest in C | layer hashes and tokens equal the PC run; 336 experts per token from the FPGA, 0 in software; a planted error in one result changes the hash | B6 |
| **C7 / B8** closer to the product | two tiles, staging through memory, eng_gather, eng_out | results equal B3; weights through the "HBM" ring above 0 | B0v, B5 |
| **B9** both dies at once | joined image | only if B0v gives F + N at most 80 %; results equal B5 | B5 |
| later | FP8 matrices on the attention tile; linear attention with state; the UCIe adapter ends in an image of their own | each bit-exact against its reference | B7 |

**Stop rules.** If Vivado refuses our SystemVerilog, the plain-Verilog form is used. If milestone 1 shows an
error far above the 22 % that the number formats alone cost on made-up weights, no work on text before the
cause is known. If the SSD reads below 0.24 GB/s, the stages up to milestone 2 stay and only text is
reconsidered.

**What may be said.** After milestone 1: "Our FP4 tile, SwiGLU and sum compute a real GLM expert layer
exactly as our reference." After milestone 2: "Flash format, base-die read path, compute path and controller,
at small size and one die after the other, compute it." After milestone 3: "GLM-5.3-Flash produces text with
all routed experts in our circuits; about half of the arithmetic is software." Never: speed, UCIe, flash
cells, mesh, DMA, attention tiles, heat, power.

## 4. Seconds per token (milestone 3)

| Weights outside the experts | Bytes read per token | at 0.24 | **at 0.35** | at 0.40 GB/s |
|---|---|---|---|---|
| FP8 (9.1 GB) | 13.9 GB plain, 14.5 raw | 58-60 s | **40-41 s** | 35-36 s |
| 16 bits (16.6 GB) | 21.3 GB plain, 21.9 raw | 89-91 s | **61-63 s** | 53-55 s |

Add about 3 s that do not overlap (estimate): about 43 s or about 65 s, range 36 to 95 s. The logic needs
1.7 s at 100 MHz or 3.4 s at 50 MHz per token and runs beside the reading; USB sets the time. No rate is
measured. Which row holds depends on what the published 4-bit build stores outside the experts; the index
file of the model (a few MB) settles it. One layer of one token (milestone 1) reads 127 MB, under a second.
These seconds say nothing about the product.

## 5. What the judge found wrong in the two proposals, and what follows

| Found | Consequence |
|---|---|
| Both wrote a limit of ±10 on gate and up. The model limits the gate only from above (transformers v5.27.1, `modeling_glm5_next.py`) | the limit circuit is not symmetric; the reference in `ref/` has it right |
| Both let one channel play 16, but the image tool's default was 1 channel. Page numbers go into the scrambler, so a wrong choice means building 193 GB again | 16 channels are fixed before anybody builds an image |
| With 16 channels an expert is 16 pieces of 995,328 bytes on the disk: 5,376 reads per token. Both used rates of large sequential reads | the board measurement includes random 1 MB reads |
| The 9.1 GB outside the experts assume FP8; the published 4-bit build may keep them in 16 bits (16.6 GB) | second row of the table above |
| Nobody has shown a memory port for the logic, a second image load with memory contents kept, or a build above 7.4 % on this board | the shell is tried alone, before our circuits |
| With the slow serial decoders one of the 30 read tests fails (`first_come`): pages of two plane groups leave in another order. No wrong data; in our layout a lane reads one group | the base-die package settles it: keep the order, or change the rule in writing |
| "First token soonest" had neither controller nor base die in its token; "real circuits" brought both only after the whole 193 GB image | both come at milestone 2, on one layer |

What the judge tried to break and could not: the folded and the unfolded slice give the same result file,
byte for byte; the edits both proposals made to our circuits are as small as they say; 4.756 and 5.351 GB of
experts per token; 267 MB/s through four serial decoders at 100 MHz.

## 6. Work packages

| Package | Files under `fpga/kv260_glm/` | State on 2 January 2027 |
|---|---|---|
| Image tool | [`image/`](image/README.md) | built, attacked, repaired, on main. Its default is still 1 channel: the contract gives the full command lines (16 channels, 9 block bits), and the default follows when the contract is on main |
| Reference for an expert layer | [`ref/`](ref/README.md) | built, attacked, repaired, on main |
| Contract | `IF.md`, `if_ports.sv`, `if_check.py` | version 2: written, attacked by a second engineer (nine points), repaired; its checker passes. On the branch `work/kv260` until kit and shell are checked, because the checker reads their files. Its stop and reset rules are checked with small models only, not with circuits |
| Patches and trial kit for Vivado | `patches/`, `tools/prep.py`, `lists/`, `tb/patches/`, `vivado/trial/` | patches, lists and their tests are built and lie on `work/kv260`; the trial kit is being built; no second look yet |
| Shell | `rtl/shell/`, `tb/shell/`, `vivado/shell/`, `board/` | built and simulated, on `work/kv260`; a second engineer is attacking it. Vivado never ran it |
| Memory port for several users, common registers, image loading | `rtl/shell/kv_mem.sv`, `kv_common.sv`, `tb/shell2/`, `board/kv_image.sh`, `vivado/image/` | being built |
| Weights to raw sums | `rtl/xu_regs.sv`, `xu_seq.sv`, `xu_pages.sv`, `top_n.sv`, `tb/n1/` | being built |
| Raw sums to result | `rtl/xu_tail.sv`, the limit as a patch of the SwiGLU lane, `tb/n2/` | being built |
| Base die on an SSD | `rtl/nand_ssd.sv`, `page_sink.sv`, `f_regs.sv`, `top_f.sv`, `tb/f/` | next |
| Controller processor and its program | `rtl/xu_cpu.sv`, `tb/c/`, `sw/kv260/` | next |
| Board program | `board/kvrun.c`, `mkcase.py`, `mkcrc.py`, `verdict.py` | being built; its test runs it against software models of both images |
| The model in C | `glm.c` against transformers | needed only for milestone 3 |

## 7. Questions for the owner

1. Is "X31" the SK hynix Beetle X31 USB drive? Which size: 512 GB, 1 TB or 2 TB? May it be erased?
2. Who downloads the model, on which machine? First only `config.json` and the index file (a few MB), then
   the files with layers 0 to 3. The whole 4-bit build is about 198 GB, the FP8 build 329 GB.
3. Is the published 4-bit build (RedHatAI NVFP4) acceptable as "GLM-5.3-Flash"? Our expert circuits take
   only 4-bit weights and activations.
4. Does the other agent build the bitstreams and run them on its KV260, and is the X31 attached to that board?
5. May a run last an hour or more, may the starter image be absent during it, and may boot settings change
   (only needed if huge pages are not to be had)?
6. Is milestone 2 (our small system computes a real layer, no text) a result you want to see first, or does
   only text count?
7. Is there a PC with a few hundred GB of free disk for the reference run of the whole model?

## 8. Not checked

- No Vivado, no board, no real weights, no SSD. Sums of look-up tables add single blocks; the new glue is an
  estimate.
- The cut slice with its real neighbours (sum, Ibex) was never built or simulated together. "One channel
  plays all 16" was simulated for one channel's share only.
- The serial decoders with long read times, with one latch per plane, or inside the whole flash channel.
- What the published 4-bit build holds besides the experts, how its files are cut, and that gate and up share
  a factor in it.
- Speed of the ARM cores, time to load an image, rate of random 1 MB reads, whether huge pages can be had on
  the board's Linux.
