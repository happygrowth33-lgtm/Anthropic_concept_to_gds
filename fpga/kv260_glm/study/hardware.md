> Study document of 2 January 2027, written by one engineer of the cloud session and kept as written.
> Later findings overturned parts of it: see [PLAN.md](../PLAN.md), section 5. `S` and `<work>` stand for work folders of that session; those files are not in the repository.

# What the KV260 and the X31 can do (agent "hardware", 2 January 2027)

Marks: **[L]** seen in a local file; **[F]** file or page opened by me on the net; **[S]** only the text of a web search result, page not opened (vendor and review sites are blocked here); **[C]** calculated here; **[K]** general knowledge, no source found; **[E]** my estimate.
No board and no SSD was touched. Every transfer rate for this exact pair is an estimate until measured.

## Short answer
- The logic has 117,120 LUTs, 1,248 DSPs and 3.0 MB of RAM. Its only large memory is the 4 GB DDR4 shared with Linux.
- The SSD hangs on one USB 3.0 port of the processor, behind a hub shared by all four sockets. Plan with 0.33 to 0.37 GB/s, range 0.24 to 0.40. The drive could do 1.05.
- GLM-5.3-Flash reads about 14 GB of weights per token (experts in FP4, rest FP8), 18 GB if all FP8. Alone that is 36 to 58 s per token (FP4). USB is the bottleneck by more than a factor of 10 over the DDR.
- All weights that every token needs (about 9.5 GB) do not fit in the 4 GB, so even these come from the SSD in every step.
- Use the FP4 build, about 177 GB [C]. The FP8 checkpoint (329 GB) also fits on a 512 GB drive.

## 1. Board
| Item | Value | Source |
|---|---|---|
| Part | xck26-sfvc784-2LV-c | [L] a run record of the other agent |
| LUT / of these usable as RAM / FF | 117,120 / 57,600 / 234,240 | same |
| Block RAM 36 Kb / UltraRAM 288 Kb / DSP48E2 | 144 / 64 / 1,248 | same |
| On-chip RAM | 5.31 + 18.87 = 24.2 Mb = 3.0 MB | [C] |
| Core voltage | 0.72 V (LV part) | [S] Kria K26 document, mm.digikey.com SM-K26-XCL2GI.pdf |
| Processor | 4 x Cortex-A53; Linux table up to 1.2 GHz; 1.33 GHz on K26 is [K], not confirmed | [F] torvalds/linux zynqmp.dtsi |
| DDR4 | 4 GB, 64 bit, 2400 Mb/s = 19.2 GB/s peak | [F] arXiv 2502.10659 |
| DDR address map | two pieces of 2 GB: 0x0 and 0x8_0000_0000 | [F] linux zynqmp-sm-k26-revA.dts l. 50-53 |
| USB | one controller (usb0, "super-speed" = 5 Gb/s), one USB5744 hub, four sockets | [F] linux zynqmp-sck-kv-g-revB.dtso; sockets [S] UG1089 |
| USB power | 900 mA per socket, 2.1 A for all four | [S] DS986, UG1089 |
| Other | microSD, 1 Gb/s Ethernet, one 12-pin Pmod; camera connectors (IAS, Raspberry Pi) | [S]; cameras [K] |
| Serial transceivers of the logic | 4 GTH up to 12.5 Gb/s on the module; whether the carrier brings any to a usable connector: not confirmed | [S] DS987 copies |

**Ports between processor side and logic.** Memory side: 4 HP and 2 HPC ports of 128 bit, 1 ACP of 128 bit [S: Manchester FPT'19 paper]. Registers: two HPM masters to the logic in the full-power domain and one in the low-power domain [K]. AXI at most 333 MHz per DS925 text, column for our speed grade not readable [S].

| Path | Rate | Source |
|---|---|---|
| One 128-bit port at 300 / 200 / 100 MHz | 4.8 / 3.2 / 1.6 GB/s per direction | [C] |
| One HP port with AXI DMA, ZCU106 | clean at 5.0 GB/s, fails at 5.25 | [S] fpgadeveloper.com |
| Several ports, ZCU102 | 11.6 to 13.7 GB/s | [S] Manchester |
| Four ports at 300 MHz on the **KV260** | 84.5 % of 19.2 GB/s (bare metal) | [F] arXiv 2502.10659 |
| The same, other design | 93 to 94 % | [F] arXiv 2507.03308 |
| AXI DMA from Linux user space, ZCU102 | 0.53, 0.81 GB/s (dma-proxy); 1.5 GB/s per direction (xilinx-axidma) | [S] Xilinx wiki, GitHub rustyqt/zcu102 |

The Linux figures depend on small transfers and program overhead. An own AXI master in the logic that gets a pointer to a big buffer avoids them.

**Pinned memory.** A PYNQ forum user reports a CMA pool of about 1,000 MB on the KV260 [S]. More needs `cma=` or a reserved-memory node. About 2.5 to 3 GB for the logic is plausible [E], in at least two pieces, because no single piece can exceed 2 GB. The LLaMA2 design used 93.3 % of the memory only by running without Linux [F]; we cannot, we need the USB driver.

**Memory and storage of the logic.** No DDR of its own: the 4 GB hang on the processor side [F arXiv 2507.03308]. USB also hangs there, so the logic cannot reach the SSD directly. It does not need a processor copy: Linux can read with O_DIRECT straight into a buffer the logic reads.

## 2. "X31"
Two searches for other products named X31 (SSD, enclosure, FPGA board, accelerator) gave only the SK hynix Beetle X31 [S]. Likelihood: Beetle X31 very high, about 95 % [E]; an unknown board or a misspelling the rest. Cheap check: `lsusb` must show `152e:7001`, "Hynix PSSD X31".

| Beetle X31 | Value | Source |
|---|---|---|
| Sizes | 512 GB, 1 TB; later 2 TB | [S] ssd.skhynix.com; Tom's Hardware, ServeTheHome |
| Interface | USB 3.2 Gen 2, 10 Gb/s | [S] Micro Center, Newegg |
| Sequential read | claimed 1,050 MB/s; measured 969 to 1,055 | [S] PCWorld, AndroidGuys, Notebookcheck |
| Random 4 KiB read | 41 MB/s at depth 1; 434 MB/s at Q32T16 | [S] ssd-tester.com.au |
| Random 4 KiB, IOMeter | 9,068 IOPS, 41,697 with 4 threads | [S] StorageReview |
| Long write (2 TB) | 1,040 MB/s for about 7 min (430 GB), then below 150 | [S] Tom's Hardware |
| Heat | pad and metal shields inside; "no throttling", "cool to the touch" in short tests | [S] StorageReview, Tech-critter, Pocketables |
| Inside | 128-layer TLC and DRAM | [S] TechPowerUp, Tom's Hardware |
| Inside, not confirmed | SSD BC711 (a reader's comment), bridge ASM2362 (guess from the specification) | [S] |

No test on a 5 Gb/s port and no long-read heat test was found. At a third of its rated speed heat should be mild [E].

**UASP.** A Manjaro user's X31 (152e:7001) ran with the Linux driver `uas`, reported "uas" errors, and was moved to the older driver with `usb-storage.quirks=152e:7001:u` [S forum.manjaro.org/t/185768; final outcome not seen]. The current kernel list has no entry for 152e [F unusual_uas.h, unusual_devs.h]. Raw reads (`/dev/sda`, O_DIRECT) are ordinary for this class of drive [K]; `/dev/disk/by-id` avoids name changes.

## 3. End-to-end rates
| Step | Low | Plan | High | Reason |
|---|---|---|---|---|
| SSD to DDR | 0.24 GB/s | 0.33-0.37 | 0.40 | Xilinx wiki, mass storage on its USB controller: 237 without clear setup, 327 and 368-381 MB/s in UASP tests [S]. Rock64 (also A53): about 380-390 with UASP, forum claims [S]. Practical bus limit about 450 [S] |
| DDR to logic, Linux, standard DMA | 0.5 | 1.5 | 3 | table above; high is [E] |
| DDR to logic, own AXI masters | 1.6 (one port, 100 MHz) | 6-10 [E] | 16-18 (4 ports, 300 MHz) | table above |

The wiki also lists one SuperSpeed run at 127 MB/s; a bad pairing can be that slow. A blog on the KV260 itself shows fio with 69 and 101 MB/s for mixed 50/50 traffic with unclear columns, so it says nothing about pure reads [S aaron.pm].

### What that means for GLM-5.3-Flash [C, from model/step/models/glm-5.3-flash.toml]
- An expert is 3 x 4,096 x 2,048 = 25.2 M weights: 13.4 MB in FP4 with a scale per 32, 25.2 MB in FP8. These are long reads, so random access is no problem.
- 42 expert layers x 8 choices: 8.46 G weights = 4.5 GB (FP4) per token. The rest of the 18 G active weights, 9.5 G, is fixed and FP8.

| Rate | FP4 experts, 14.0 GB | all FP8, 18 GB | read the 177 to 180 GB file once | 329 GB once |
|---|---|---|---|---|
| 0.24 GB/s | 58 s | 75 s | 12 min | 23 min |
| 0.33 | 43 s | 55 s | 9 min | 17 min |
| 0.39 | 36 s | 46 s | 8 min | 14 min |

One token per pass, no reuse, no time for the sums. Several tokens per pass (long input, several requests) share the 9.5 GB of fixed weights and some experts.

### Reading for hours
Probably fine, with a caveat; no such test was found.
- 0.33 GB/s is 28.5 TB a day, about 160 passes over 177 GB [C].
- Read disturb: a study of 3D TLC found the worst word line safe for 403,000 reads of its block [S arXiv 2501.02517]. With an assumed 2,000 pages per block, 160 passes make about 320,000 reads per block a day. The drive's controller must therefore rewrite blocks about daily. That is normal housekeeping and little wear (order of one cycle a day), but short pauses are possible.
- Larger practical risks: UAS resets, a weak 12 V supply or cable, the 2.1 A budget, Linux renaming the disk after a reset. The reader needs checksums per piece, retry and re-open.
- Filling the 2 TB drive below 430 GB stays in its fast zone. Over 5 Gb/s the copy is slower anyway. Other sizes were not tested.

## 4. Software
- **System:** Ubuntu 24.04 works on and is certified for the KV260; 22.04 is the older usual one; PetaLinux / "Kria starter kit Linux" is the alternative [S ubuntu.com, Xilinx wiki]. Boot is from SD card. Update boot firmware **before** `apt upgrade`; the wiki warns that `xmutil bootfw_*` fails afterwards [S].
- **Loading:** `/lib/firmware/xilinx/<name>/` holds `<name>.bit.bin`, `<name>.dtbo`, `shell.json`; then `xmutil unloadapp`, `xmutil loadapp <name>` (dfx-mgr below it); `fpgautil -b -o` is the direct way through fpga-manager [S kria-apps-docs, controlpaths].
- **Proven here:** the other agent loads exactly this set on a KV260 revB with Vivado 2022.2, replaces `k26-starter-kits` and restores it [L a run record of the other agent]. Its tests use only AXI GPIO through the Linux gpio device at 100 MHz (one at 50) [L test_directory.c, build.tcl, wiki/FPGA.md]. **No DMA, DDR port or USB storage has been shown on that board in the files I searched.**
- **Registers:** a `generic-uio` node and mmap of `/dev/uioN`; `/dev/mem` for first tests.
- **Data:** u-dma-buf (github.com/ikwzm/udmabuf) gives a user program a fixed-address buffer. Its manual describes the mode `quirk-mmap-page`, in which O_DIRECT into the buffer gives no error [F Readme l. 556-557]. That is the setting for SSD-to-logic without a copy.

Proposed path: io_uring or several threads, 1 to 4 MB O_DIRECT reads, two or more u-dma-bufs in turn, own AXI read masters on HP ports, registers over HPM0.

## 5. Limits for our design
**Clock.** Data-sheet limits at 0.72 V, -2: DSP 644 MHz with all registers, 323 without pipeline; UltraRAM 500; global clock 725 [S DS925, columns read from flattened tables]. Block RAM value not found. Published KV260 accelerators reach 300 MHz with 78K LUTs (67 %), 291 DSPs, 6.57 W [F arXiv 2502.10659]. The other agent's probes with our base-die blocks close at 100 MHz with 2.0 to 5.5 ns to spare [L wiki/FPGA.md]. Estimate: 100 MHz safe, 150 to 200 after some work, 250 to 300 only with arithmetic rewritten around DSPs [E]. Our rows pass long LUT shifters and adders in one cycle.

**DSP.** DSP48E2 = 27 x 18 multiplier, 48-bit accumulator. Four 4-bit products per DSP are possible if they are all pairs of two weights and two inputs [S arXiv 2203.11028]; at most 4,992 products per cycle.
- FP8 (E4M3): significands are 4 x 4 bit, so they fit with the sign outside. The shift by 0 to 30 places before the sum (`rtl/attn/fp8_dot16.sv` l. 5-6) stays in LUTs.
- FP4 (E2M1): doubled numbers reach 12 (`rtl/pe_row_fp4.sv` l. 5), so they are 5-bit signed and do not fit the 4-bit packing directly. LUTs are natural.
- The FP4 sums need 58 bits (`ACC_W`), more than the 48-bit accumulator of a DSP.

**Arithmetic is not the bottleneck.** One `pe_row_fp4` makes 128 products per cycle, 12.8 G/s at 100 MHz. The SSD brings 0.33 GB/s = 0.62 G FP4 weights per second. One row can therefore serve about 20 tokens per pass [C].

**RAM** (36 Kb blocks as 512 x 72 or 1,024 x 36; UltraRAM 4,096 x 72) [C from the RTL defaults]:

| Buffer | Size | Needs | Of the chip |
|---|---|---|---|
| Activation store `u_act`, rtl/engine/expert_engine.sv l. 129 | 131,072 x 288 = 37.7 Mb | more than all on-chip RAM | 156 % of 24.2 Mb |
| Lane buffer `u_buf`, rtl/npu/npu_rd_lane.sv l. 77 | 4,096 x 512 per lane | 8 UltraRAM; 32 for 4 lanes | 50 % of UltraRAM |
| Activation RAM of a row, rtl/npu/npu_act_seg.sv l. 95 | 4 x 1,024 x 72 | 8 block RAM; 256 for 32 rows | 178 % |
| FIFO behind HBM, rtl/npu/npu_edge_b.sv l. 122 | 512 x 2,048 | 29 block RAM | 20 % |
| Operand RAMs of an FP8 row, attn_pkg XA_W = 7 | 2 x 128 x 512 | 16 block RAM, mostly empty | 11 % per row; LUT RAM is better |

So: 1 flash channel, 2 to 4 token rows, `u_act` moved to DDR or cut to a few tokens, 1 to 4 FP8 rows. I did not synthesize anything; another agent (folder fpga/fit) was doing that.

## Not checked
- The owner's actual "X31", its size, and whether the other agent's KV260 is the same board and free.
- Any rate on the real pair; X31 on a 5 Gb/s port; hours of reading; current draw of the X31.
- DS987, DS986, DS925, UG1089, UG1085 and all reviews in full: only search texts.
- Block RAM clock limit at 0.72 V; AXI limit for our grade; KV260 wiring of the 4 GTH.
- CMA default of today's Ubuntu image; kernel version; whether quirk-mmap-page is available there.
- Buffers of the base die, mesh and controller.

## First measurements to make (under an hour, no bitstream)
1. `lsusb -t` (5000M? uas?), `lsblk -b`, `dmesg`.
2. `fio --filename=/dev/disk/by-id/... --readonly --direct=1 --rw=read --bs=1M --iodepth=8 --ioengine=libaio --runtime=60`, with `uas` and with the quirk; then `--bs=4M --rw=randread`; then 2 hours with a log of rate and `dmesg`.
3. `grep -i cma /proc/meminfo; cat /proc/cmdline; uname -a; xmutil listapps`.

## Links
- https://arxiv.org/abs/2502.10659 , https://arxiv.org/abs/2507.03308 , https://arxiv.org/abs/2203.11028 , https://arxiv.org/abs/2501.02517
- https://github.com/torvalds/linux/tree/master/arch/arm64/boot/dts/xilinx , https://github.com/ikwzm/udmabuf
- https://pure.manchester.ac.uk/ws/files/137731499/FPT19_paper_14.pdf , https://www.fpgadeveloper.com/fpga-drive-recorder/
- https://xilinx-wiki.atlassian.net/wiki/spaces/A/pages/18841729 (USB), .../1027702787 (DMA from user space)
- https://forum.manjaro.org/t/usb-connected-external-ssd-uas-errors-and-possible-quirks-fix/185768
- https://www.tomshardware.com/pc-components/external-ssds/sk-hynix-beetle-x31-2tb-review , https://www.storagereview.com/review/sk-hynix-tube-t31-and-beetle-x31-portable-ssd-review , https://ssd-tester.com.au/sk_hynix_beetle_x31_1tb.html , https://ssd.skhynix.com/beetle_x31
- https://www.farnell.com/datasheets/2629384.pdf (DS925), https://www.mouser.com/datasheet/2/903/ds987_k26_som-2329045.pdf (DS987)
- https://forum.pine64.org/showthread.php?tid=4663 (Rock64), https://discuss.pynq.io/t/issue-with-memory-allocation/5184 (CMA)
