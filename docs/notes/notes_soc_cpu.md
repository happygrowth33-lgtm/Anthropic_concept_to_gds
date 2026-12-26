> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Control processors, firmware and open source blocks (study, 2026-12-25)

S = $S, W = $S/work_soc_cpu. Every number carries a label: (M) measured, (P) published, (C) calculated by `$W/calc/rates.py` (output `rates.txt`), (A) assumed,
(mem) known from memory only. Two values "a / b" are MiniMax M4 / DeepSeek-V4.1-Flash with 128 requests and 294K tokens of context. "Controller" = small RISC-V processor with its RAM.

## 1. Answer
- Yes, the chip needs processors, but none of them may touch the data path. Whatever happens more than about a million times per second in one place stays in circuits. Processors read tables and post jobs.
- One kind of controller everywhere: Ibex (32 bit, Apache-2.0), hardened once as one macro. Nine per compute die: 1 system, 2 expert engine and flash, 6 attention clusters of 15 tiles. 18 per package.
- Cost: 1.27 mm2 per die = 0.15 % of 858 mm2 (C), about 1.0 W per package = 0.09 % of 1,140 W (C). The cost of control is not silicon, it is verification and firmware.
- The host (a server processor over PCIe) sends requests and models. It never stands in the loop of a layer: 12 waits of 3 us would cost 1.8 % / 5.5 % of the time (C from A).
- A model is a table of 5 to 6 KB (C) plus a few operator lists. Another model inside the limits of section 5 needs a new table, not a new circuit. What the table cannot express goes to a programmable vector
  unit: Spatz clusters, 16 per die, 5.9 mm2 = 0.7 % of a die (C). Both tools of the project read the complete Spatz cluster without a change (M).
- Six gaps in today's circuits stand in the way (section 8). The two that matter: the page number of a lost flash page is thrown away, and no block can be replaced by a copy.

## 2. Who decides what, how often, how fast
HW = state machine, EC = engine controller, CC = cluster controller, SC = system controller, VU = programmable vector unit. Rates and reaction times are (C) unless marked.

| Event | Rate, M4 / V4.1F | Allowed reaction | Who, and why |
|---|---|---|---|
| Start of an expert layer (`ly_page`, `ly_res`) | 490 / 1,520 per s and stack | record 8.5 us before the last weights of the running layer; posted one layer (2,039 / 658 us) ahead | EC writes records into a queue of 4 (8.2 / 2.6 ms of work), HW takes them (`ly_ready`) |
| Choices of the experts (`c_*`) | 2.0 / 7.0 M per s | one per cycle in bursts | HW: `router_top4` for M4, VU for other routers; far too fast for a controller |
| Activations to the experts (`xw_*`) | 56 / 93 M lines per s | one per cycle | HW (network, one line per cycle) |
| Experts and lots to the FP4 tiles | 47K / 146K experts per s and stack | below 1 us | HW, exists (`eng_dispatch`) |
| End of a layer (`layer_done`) | 490 / 1,520 per s and stack | 0.1 us wanted, 1 us costs 0.05 / 0.15 % | HW adds to a counter; EC only logs |
| Index scan of attention | M4: 18.4K blocks x 1,024 queries per layer | one block per cycle | HW (`block_topk`) |
| Block lists to the tiles (`blk_*`) | M4: 131,072 per layer, 64 M per s | 112 cycles per block | HW path; software would need 8 cores (C from A) |
| Jobs of the attention tiles (`job_*`) | up to 2,644 per layer, 1.3 / 4.0 M per s | tile queue of 4 jobs = 57 us | CC expands them, HW starts them when their counter is ready |
| Norm, rotation, sums, router commands | about 14 operators per layer (A) | 0.1 to 1 us | CC posts, HW starts |
| LM head and sampling | 7.7 / 38 steps per s | 0.1 ms = 0.08 / 0.4 % of a step | tiles compute, VU samples, SC collects 1,024 / 768 tokens. Logits to the host would be 3.1 / 7.6 GB/s |
| Draft tokens | M4: 35 short layers in 4.4 ms after the last layer | 1 us per layer = 1 % of that time | same path as layers, sampled on the chip |
| Accept or reject drafts, table of the next step | 7.7 / 38 per s | 0.1 ms, overlaps with the draft model | SC; a trip to the host is 1 to 3 us (mem) but its software jitter is not bounded |
| New request, end of a request | 8 / 34 per s at 500 output tokens (A) | one step, 130 / 26 ms | host decides who and when, SC places context memory |
| Prompt processing | as admitted | one step | SC fills free rows of the token table with prompt tokens; the layer loop does not know the difference |
| Save / restore a context in flash | 188 / 63 blocks of 4 MiB | save 58-246 / 19-83 ms (A rates), restore 64 / 22 us of all stacks | EC posts DMA records; HW moves |
| Load a model | 1.57 TB | 2 to 8 minutes at 0.8 to 3.4 GB/s per stack (A) | host streams, EC writes blocks, SC checks sums |
| Boot | once | below 1 s (A) | ROM of SC, then images for the others by DMA |
| UCIe training, retraining | at boot, after faults | ms | HW, exists (`ucie_logphy_ltsm`, `hbf_link_cfg`); EC sets limits, watches time-outs, logs |
| HBM4 start and training | at boot, on drift | ms | EC: sequences differ per vendor and change late, so software. HBM is a model here |
| HBF start (four link stages, spec 5.1.1.6, then ready bit) | at boot | 0.5 s and more (time-out register counts in 0.5 s, P, table 16) | base die does it, EC waits for BUCSTS.RDY and sets BUCC |
| Too hot | ms | severe or CATTRIP: at once; light: 1 to 10 ms (A) | HW stops (`thr_severe`), EC polls TTTEMP and sets `cfg_thr_gap`, SC admits fewer requests |
| Flash refresh (host duty, spec 11.5) | 24 h retention alone: 1.5 blocks per s and stack. Read disturb (1,024 pages per block, 500,000 reads): 1,350 with M4 and 1,100 with V4.1-Flash at full speed, 290 and 250 at the speed that heat allows for hours (C; corrected on 26 December, before: at most 810 = 3.4 GB/s, A) | hours; read counters say when | EC: read, write a fresh copy to a spare block, swap, erase later. At full speed 5.3 % (M4) and 4.3 % (V4.1-Flash) of the planes are always programming or erasing (C) |
| Wear | daily | days | EC reads AVGPEC and MAXPEC, host keeps the history |
| Corrected errors, link replays | many | none | HW counts, controllers sample once per s |
| Lost flash page (UBER 1e-16, P) | one per 107 / 113 s and package | no hurry | HW marks step as bad, EC rewrites the block from the host's copy, step runs again: 0.22 / 0.11 % (C from A) |
| Link down | rare | ms | EC retrains, SC repeats the step |
| Performance counters | per layer and step | none | HW counts, CC and EC copy into a ring in RAM, SC sends to host |
| Debugging | on demand | none | JTAG, one debug module per die for nine cores |

Rule that makes errors cheap: a step changes nothing that the same step would not write again. The batch table moves on only after a good step. Then "do the step again" is the one answer to every rare fault.

## 3. Command interface
Three levels. **A** host to SC: ring of 64-byte commands and ring of 64-byte answers, doorbell register, message interrupt. **B** SC to EC and CC: one 64-byte step record and a batch table of 8 bytes per token
(request, position 20 bits, context blocks 16 bits) = 8 KB per step. **C** controllers to circuits: the records below. A record starts when a counter has reached a value, and adds to a counter at its end.
64 counters of 16 bits per cluster, compared as signed difference, never reset. A wait costs about 0.1 us in hardware against 0.7 us in firmware (A): 0.06 / 0.18 % against 0.41 / 1.28 % of a layer (C). So firmware
alone is good enough for the demonstrator (the package model already allows 10 us per layer); counters come second.

How early must a record be there so that no cycle is lost?
- Expert engine: 8.5 us before the last weights of the running layer (C: 1 MiB of page buffers at 192 GB/s = 5.5 us, tR 3 us, link 44 cycles). The announcer is done 1,293 / 390 us before the stream (C), so the room is large.
- Attention tile: in the queue one memory latency before the running job ends. The multipliers stay 100 % busy up to a latency of 600 cycles for attention and 400 for matrix products (M: `attn_performance.json`), so 600
  cycles ahead is early enough. Operands of 128 tokens take 14,336 cycles to load (M) and hide behind the running job because a tile has two banks.
- Bytes per layer: 128 cross the chip (64-byte layer record to all, four engine records of 16) (C). Inside the clusters 41 KiB of tile records (C), 524 KB of block lists on the hardware path for M4 (C).

Record formats in bits, "w" = 32-bit word. The same as C structures with sizes checked by the compiler: `$W/fw/records.h`.

| Record | Bytes | Content |
|---|---|---|
| Host command | 64 | opcode 8 (load model, admit, cancel, save, restore, policy, counters, firmware, debug), flags 8, tag 16, request 32, host address 64, length 32, token limit 32, model 16, priority 8, sampling 8, temperature and top-p BF16 |
| Step | 64 | step 32, batch table address 48, tokens 16, first and last layer 8+8, model table address 48, counter base 16, flags (again, last, stop) |
| Layer (model table) | 64 | w0 program 8, engine set 8, flags 16; w1 layer number 16, tokens per tile group 16; w2 `ly_page` 22; w3 `ly_res` 24; w4 base of the fixed matrices (4 KiB blocks, 27); w5 place in the context of a request; w6 index base; w7 index mode 8, blocks to choose 8, window 16; w8 gains 16, binary points 2x8; rest free |
| Operator (program) | 32 | operation 8, tile group 8, wait counter 8, add counter 8; wait value 16, add 16; matrix block 32; beats 16, outputs 16; tag, destination and two arguments of 32 |
| Engine constants | 64 | the 332 bits of `cfg_*` of `expert_engine`: nf 8, nr 8, first 9, ktop 3, s32 1, grps 12, units 14, pad 12, pages 32, exp 18, ring 21, rwords 24, rdown 24, qmask 16, smask 8, lead 2, qa 80, sa 40 |
| Engine layer | 16 | w0 `ly_page` 22, layer 10; w1 `ly_res` 24, interrupt 1, set 2; w2 wait counter 6, value 16; w3 add counter 6, add 8, step tag 16 |
| Tile job | 16 | w0 `job_tok` 8, `job_tag` 8, `job_beats` 8, `job_bank` 1, `job_psum` 1, `job_att` 1, list from memory 1, format 4; w1 `job_addr` 27 (for attention: base of the context); w2 `job_outs` 16, add counter 6, destination 8; w3 wait counter 6, value 16 |
| Block list entry | 4 | block in the context 16, `blk_len` 5, `blk_last` 1; an adder makes the HBM address |
| Vector job | 16 | fixed units: the 80 bits of the `norm_rope_q8` command; programmable: program address 32, data block 32, count 16; both: unit 8, wait 6+16, add 6 |
| DMA | 32 | source 48, target 48, bytes 24, strides 2x24, repeats 16, tiles that listen 16, wait 6+16, add 6+8. "Tiles that listen": 918 kB of operands go to 22.5 tiles at once (C), so multicast is a must for the network |

Model table: header 64 + engine constants 64 + 64 per layer (73 / 45 with dense and draft layers) + 32 per operator (3 / 5 programs of 14, A) = 6,144 / 5,248 bytes (C).

Memory map of a controller (32 bits, same for all, so one firmware image; global addresses have 48 bits and are reached by DMA and a window):

| Address | What | Address | What |
|---|---|---|---|
| 0x0000_0000 | debug module, 4 KiB | 0x2003_0000 | registers of the HBF base die (TTTEMP, AVGPEC, ...) |
| 0x0200_0000 | boot ROM, 4 KiB | 0x2100_0000 + 4 KiB t | attention tile t: job record 0x00-0x0F (last word = doorbell), room 0x10, `x_busy` 0x14, events 0x18 |
| 0x0204_0000 | timer and software interrupts | 0x2200_0000 | vector units |
| 0x0300_0000 | system control, UART, DMA | 0x2300_0000 | 64 dependency counters |
| 0x1000_0000 | own RAM, 128 KiB | 0x3000_0000 | mailboxes to the other 17 controllers |
| 0x2000_0000 | expert engine: layer queue, constants (two sets) | 0x8000_0000 | movable 2 GiB window into HBM |
| 0x2001_0000 | link registers (`csr_addr`, 64 KiB) | | |

Interrupts: Ibex has 15 fast lines (M), enough without a platform interrupt controller: 0 queue nearly empty, 1 engine underrun, 2 lost page, 3 refresh asked, 4 link error or down, 5 heat, 6 DMA, 7 mailbox, 8 counter value,
9 tile error, 10 HBM, 11 to 14 free.

Firmware load: a draft of the job loop (`$W/fw/cluster.c`, compiled only, clang 18.1.3, rv32imc_zba_zbb) needs 28 instructions per matrix job and 29 per attention job, five of them accesses to the tile; the code is 800 bytes (M).
With slow register accesses about 110 ns per job at 600 MHz (C from A). A cluster of 15 tiles then loads its controller to 4 / 10 % inside the attention window; one controller for a whole die would be at 25 / 62 %; with 300
instructions per job (reserve for log and faults) the cluster is at 22 / 54 % (C). This is the reason for 15 tiles per controller.

## 4. Open source cores and blocks, repositories opened on 2026-12-25
"12 months" = commits / authors in the last year (M, git log). kGE = thousand NAND2 areas. Verilator = 5.054 `--lint-only`, slang = Yosys 0.72 `read_slang`; "read" results are (M), section 7.

| Block, commit, date | 12 months | Licence, language | Size, speed (P) | Verification, use | Verdict |
|---|---|---|---|---|---|
| Ibex 35c95d7, 2026-12-24 | 233 / 18 | Apache-2.0, SV | 32.5 kGE "maxperf", 66.0 with memory protection and bit manipulation; 3.13 CoreMark/MHz | lockstep configuration at stage V2S with nightly runs, several tape-outs; asap7 design of the layout flow used here (900 ps goal, 1,468 ps with slack) | **take** |
| CVE2 48e6c27, 2026-12-06 | 39 / 6 | Apache-2.0, SV | fork of Ibex, smaller scope | core of Croc | spare |
| CV32E40P b353438, 2026-10-12 | 5 / 2 | Solderpad, SV | ancestor RI5CY 47-54 kGE, 357 MHz in 65 nm (1608.08376) | verified, frozen | no: hardly maintained |
| CV32E40X / 40S, 2024-11-06 / 10-31 | 0 | Solderpad, SV | - | - | no: stale |
| CVA6 bc70d82, 2026-12-18 | 731 / 78 | Solderpad, SV | 64 bit, Linux; 210 kGE without caches, 1.7 GHz in 22 nm (1904.05442), about 900 kGE with caches (2311.07493) | wide use, asap7 design in the flow (910 ps goal) | later, if Linux is wanted on the chip |
| Snitch cluster 8142c0f, 2026-10-02 | 41 / 11 | Solderpad, SV | core 9-21 kGE; 8 cores 0.89 mm2, 1.06 GHz in 22 nm (2002.10143) | silicon (Occamy, 432 cores, 2501.07330); upstream synthesises it with Yosys and slang | only inside the vector unit |
| Spatz 2972061, 2026-11-05 | 81 / 21 | Solderpad, SV | 2 cores x 4 FPUs, 128 KiB: 0.74 mm2, 950 MHz worst, 15.7 GFLOPS FP64 at 95.7 GFLOPS/W, 12 nm (2309.10137) | simulated with Verilator upstream; read by both our tools | **base of the vector unit** |
| Ara 56f1008, 2026-12-04 | 15 / 5 | Solderpad, SV | complete RVV 1.0; 4 lanes 3.7 MGE, 0.95 mm2, 1.35 GHz in 22 nm (2311.07493) | needs CVA6 | no: bigger, needs a 64-bit core per unit |
| VexiiRiscv f80fcdc, 2026-12-25 | 426 / 17 | MIT, Scala, makes Verilog | up to 5.24 CoreMark/MHz | "work in progress" | no: Scala tools, generated text is hard to review |
| VeeR EL2 072538a, 2026-12-23 | 389 / 26 | Apache-2.0, SV | 600 MHz goal, 16 nm | used in Caliptra (mem) | second choice |
| Hazard3 8af9929, 2026-03-12 | 1 / 1 | Apache-2.0, Verilog | 4.15 CoreMark/MHz | in the RP2350 chip | third choice, one author |
| axi 5210dd4 + common_cells 1adcbe9 | 69 / 24, 107 / 20 | Solderpad, SV | crossbars tens to 100 kGE, up to 2.5 GHz, 22 nm (2009.05334) | silicon in many chips (mem) | **take**: `axi_xbar`, `axi_cdc`, mailbox |
| register_interface 0b1f7ee, 2026-11-18 | 1 / 1 | Solderpad, SV | - | - | take the generator idea only; OBI and own registers are enough |
| riscv-dbg 7ae1ceb, 2026-12-17 | 101 / 9 | Solderpad, SV | - | debug spec 0.13.2, no triggers, no login | **take**, commit pinned by Croc |
| Croc 76a7693, 2026-12-17 (OBI, UART, timer, CLINT, ROM) | 63 / 12 | Solderpad, SV | 350 kGE, 80 MHz in 130 nm (2502.05090) | silicon works since early 2026; Yosys-OpenROAD flow | **take** as frame of the controller |
| iDMA a6b1d66, 2026-10-06 | 136 / 11 | Solderpad, SV | below 25 kGE, 2 cycles to start, over 1 GHz in 12 nm (2305.05240) | "silicon-proven" (same paper) | **take** |
| FlooNoC 3623659, 2026-11-02 | 76 / 7 | Solderpad, SV | 645 Gb/s per link, 0.15 pJ/B/hop, 1.26 GHz (2409.17606) | see the network study | network study decides |
| clic, rv_plic | 2026-08-06, 2022-02-09 | Solderpad | - | clic needs a changed core; rv_plic stale | no |

Two warnings. (1) common_cells 2.0 renames all modules (`cc_*`): axi, iDMA, FlooNoC and Snitch follow it, Croc, OBI, riscv-dbg, Cheshire and Spatz still ask for 1.x (M, Bender.yml). Fix one list of commits for the chip.
(2) The FPU of Spatz has an 8-bit format with 4 exponent bits, but reads exponent 15 as infinity or NaN (M: `fpnew_classifier.sv` l. 56-60). Our tiles use E4M3 where these codes are the numbers 256 to 448.
Load through our own converters or change that classifier.
Sources: github.com/ lowRISC/ibex, openhwgroup/{cve2, cv32e40p, cva6, cvfpu}, pulp-platform/{snitch_cluster, spatz, spatz_vpu, ara, axi, common_cells, register_interface, riscv-dbg, croc, obi, clint, iDMA, FlooNoC, cheshire, clic, rv_plic},
SpinalHDL/VexiiRiscv, chipsalliance/Cores-VeeR-EL2, Wren6991/Hazard3, The-OpenROAD-Project/OpenROAD-flow-scripts (flow/designs/asap7); numbers like 2309.10137 are arXiv papers.

## 5. Open to other models: what a new model needs

| New model has | Needs |
|---|---|
| other number, order or kind of layers, dense and draft layers, other matrix sizes (inputs a multiple of 64, longer ones in slices) | table and operator lists only |
| up to 512 experts per layer (128 per stack), up to 8 choices, sizes up to 8,192 in steps of 256 / 512, scale per 16 or 32 weights | engine constants only |
| two kinds of expert layers in one model | second set of the 332 constants and a set number in the layer record: small circuit change, the engine must run empty at the seam |
| other router (V4.1F already: 6 choices, `router_top4` makes 4) | vector unit: 393K / 295K logits per layer, 0.2 / 0.45 G per s (C): easy |
| other activation than SwiGLU | way around `swiglu_q4`: 47 / 74 GB/s and 0.10 / 0.16 TFLOPS in the vector units (C from A) |
| other norm, residual scheme, sampling | vector unit: norm and rotation 0.6 / 0.8 TFLOPS inside the attention window if the fixed units were gone (C from A) |
| other attention | the hard limit. 32 clusters reach 31K softmax scores per token and layer (C from A), M4 needs 262K: the softmax of the tiles stays necessary. Making it accept other head shapes is a job for the tile, not for firmware |
| weights other than FP4 E2M1 / FP8 E4M3, blocks other than 16 tokens | new circuits |

For exploring architectures: write the model table from one description, and let three users read it: the firmware, the RTL benches and the package model. Counters of the RTL then correct the model. A new idea is first a new
table for the package model, then the same table for the RTL.

## 6. Recommendation
- **Controller macro** (one layout, used 18 times): Ibex in its best verified configuration ("opentitan": two cores in lockstep, memory protection, small cache; without scrambling); 128 KiB RAM with error correction; timer, debug access, DMA, mailbox, 64 counters. 282 kGE (132 P, 150 A) + RAM = 0.093 mm2 in
  7 nm (C: NAND2 0.0875 um2 M, 65.6 % density of our `hbf_rd_lane` M, RAM 0.043 um2 per bit A). Lockstep and error correction cost 0.24 mm2 per die: worth it, a wrong job address spoils all 128 requests.
- **Per compute die**: SC = macro + 1 MiB shared RAM; EC per HBF stack; CC per 15 attention tiles. Both dies are equal, a strap pins which SC leads. Precedent: Occamy, one managing core per die, a small DMA core per cluster (P, 2501.07330).
- **HBF base die**: the specification expects a controller with firmware there (IEEE 1500 download into its flash, spec 8.8; temperature polling, 4.5.2). Our RTL does without. A product would get the same macro, one per stack.
- **Clock**: 600 MHz for control (A). The flow's own Ibex settings give slack at 1,468 ps = 681 MHz (P). Crossings with `axi_cdc` and queues; the tiles keep 1 GHz.
- **Power**: 55 mW per macro without RAM and without clock gating (C: scaled from `hbf_rd_lane`, 16.76 mW busy, M). The 1,140 W are memories, links and FP4 tiles (`dev7/results/explore.json`); attention tiles come on top.
- **Host**: external. Text to tokens, order of requests, model files, logs. Host port = AXI on one more UCIe module to an I/O chiplet; PCIe itself is not available as open RTL (mem) and stays a model.
- **Vector unit**: clusters of 2 Snitch + 2 Spatz with 4 FPUs each and 128 KiB, FP32, BF16, FP8. 0.37 mm2 each in 7 nm (C). Reserve room for 16 per die; build one first. 32 clusters = 1.0 TFLOPS FP32, 2.0 BF16, at most 5.2 W (C from P, 12 nm).
  Limits: no vector masks yet by its README (the decoder already knows compares and merge), no `vrgather`, loads only from its own RAM.

**Smallest demonstrator** (no layout, one Verilator bench):
1. Croc frame with Ibex, 64 KiB RAM, UART, timer, debug module; 32 counters; two adapters: `ctl_eng_if` (constants, queue of 4 layer records, `layer_done`, events with page numbers) and `ctl_tile_if` (job record, block list from RAM, `x_busy`, done).
2. Firmware in C, compiled with the clang 18 and lld that are on the machine (M). It reads a model table from RAM, sets the constants, posts two layers, runs one layer of one small attention tile (attention and one matrix product).
3. Shapes and reference: those of `tb/engine` and `tb/attn` (few rows, few channels), so results are compared bit by bit with the existing models.
4. Passed when: same results as without processor; **the same firmware binary runs a second table** in the shape of V4.1F (6 choices, scale per 32, other sizes); no idle cycle between two layers when records are early; a late record
   only waits, never breaks a result; a planted lost page ends in a log entry with the right page number and a repeated step.

## 7. Checks run (light, in `$W/check`, logs there)

| Read | Verilator | Yosys + slang |
|---|---|---|
| Ibex, small configuration (`ctl_ibex`) | pass, 3 warnings | 3 errors at one line (`ibex_top.sv` 732); pass after splitting that line in a private copy: 0 errors, 11,947 cells |
| Ibex, lockstep + cache + protection (`ctl_ibex_sec`) | pass, 3 warnings | pass with the same copy, 44,196 cells |
| Croc, complete | pass | pass unchanged, 17,514 cells |
| PULP `axi_xbar` 2x4, `axi_cdc`, mailbox | pass | pass unchanged, 12,410 cells |
| riscv-dbg newest, 8 cores | pass | refused at `dm_mem.sv` 551; the commit pinned by Croc passes |
| Spatz cluster, 2 cores x 4 FPUs, pinned dependencies | pass (157 s) | pass unchanged, 651,626 cells, 37,408 latches, 2.17 Mbit RAM |

Command: `cd $W; yowasp-yosys -q check/<name>.ys` (relative paths, `-j 1`), `verilator --lint-only -f check/<name>.f`. File lists of Spatz come from `$W/scripts/flist.py`, which reads Bender.yml. Options: use before declaration allowed,
assertions and `initial` blocks ignored. Cells are word-level, not gates. "Unchanged" = sources as published, generic RAM and clock cells of `tech_cells_generic`.

## 8. Gaps found in today's circuits
1. `hbf_rd_lane` knows page and code of a lost page (`ev_page`, `ev_code`), but `m4_slice.sv` 119 and `npu_hbf_slice.sv` 68 leave them open and `expert_engine` passes only flags. Needed: one event queue per channel {lane, page 22, code 4}.
2. `eng_announce` counts pages upwards from `ly_page`. After an uncorrectable error the specification says: do not read this block, use a copy (11.5.1.4). Needed: a block map, 8,192 x 6 bits per channel (0.002 mm2, C), one spare of 64
   blocks per plane (1.6 % of the capacity; M4 fills 71 %, C). Best place: the block map planned in `hbf_csr` of the base die, per NAND block instead of per zone, as a product-specific remap type (spec 5.2.4.6 leaves 0x01-0xFF free).
3. `attn_tile` addresses 21 bits of 4 KiB = one HBM port (4.5 GB). The package has 64 ports: set `HA_W` to 27 (parameter).
4. Tile jobs and layer records have no wait and add fields: small wrapper, section 3.
5. The link core gives no way for the interrupt of the base die; the writing side of the flash is not in RTL yet, so refresh and context save cannot be shown.
6. `cfg_*` of the engine must stay constant: two sets are needed to change models without a reset.

## 9. Not known
- Area and speed of Ibex and Spatz in ASAP7: not synthesised here; published numbers scaled. GT3 and GT2N not looked at. RAM density and 150 kGE around the core are assumed. Whether a die edge has room for a host port: not checked.
- 12 waits per layer, 0.1 / 0.7 / 3 us per wait, 20-cycle register reads, 500 output tokens, tPROG 100 us: assumed. Job counts of V4.1F taken from M4.
- FlooNoC, CV32E40P, CVA6 and VexiiRiscv were not run through our tools here. No RTL was simulated.
- Whether 37,408 latches of Spatz pass our layout flow. Flip-flop register files exist as an option for Ibex; for Spatz not checked.
