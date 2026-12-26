# DMA of a flash channel: copies between flash and HBM on the compute die

One DMA stands under every channel strip and copies between the flash channel and the HBM port of the same strip, so copies never cross the mesh. It loads the model and pinned experts, brings keys
and values in and out, and writes worn blocks again. Commands come from the controller ([ctl.md](ctl.md)); it plans, the DMA carries out and reports.

Marks: **C** calculated, the formula stands beside it; **M** measured in simulation, the command stands beside it; **open** neither of the two yet.

| File | What it is |
|---|---|
| `rtl/soc/chan_port.sv` | everything between a strip and its HBM port: DMA, port order, memories |
| `rtl/soc/chan_dma.sv` | commands, windows, messages from the flash end, who may use buffer and wires |
| `rtl/soc/chan_dma_ctx.sv` | one command at work: limits, list, answer; four of them, one per kind {write, win} |
| `rtl/soc/chan_dma_rd.sv` | flash to HBM: orders of groups, words into their place, lost pages |
| `rtl/soc/chan_dma_wr.sv` | HBM to flash: one page per plane, four lanes, answers, pages that are sent again |
| `rtl/soc/chan_mem.sv` | one order for the strip and the copies at the HBM port |
| `rtl/npu/npu_mid_copy.sv` | middle of the strip: puts orders of copies between those of the weights and knows whose word comes |
| `rtl/npu/npu_wr_back.sv` | flash end: answers, free places and lost pages on their way to the DMA |

## 1. Decisions

### Where it sits: at the HBM end of the strip
Lists and data lie in HBM, and the pins of the HBM port are there. The flash end needs only a decoder and a collector. In the middle it would stand beside `npu_mid_core`, the most critical block of the
strip; at the flash end all data for the flash would need the 2,048 wires of the down link, which nobody drives, for a rate that 7 bytes a cycle can carry.

### Reads: whole groups of four pages with a mark, between the weights
| | group of 16 KiB in the order of the weights (chosen) | port for single pages in `hbf_rd_lane` (plan in [soc.md](soc.md), 6.5) |
|---|---|---|
| change of the readers | none | a new port and a second source in the scheduler of `hbf_rd_lane_ctl.sv`, which is frozen because `npu_rd_lane` is in layout |
| order of the words | the order of the weights; the middle counts groups | words of single pages come out of order beside the stream: a second way out of each lane, or a wait in the 64 slots |
| loading, whole runs | 4 of 4 pages are wanted | the same |
| keys and values of M4, 12 single pages per channel and layer (205.9 MB a step, soc.md 6.5) | at worst 4 times as much: 0.054 % of the stream in place of 0.013 % (C: 4 x 205.9 MB / (4 stacks x 2.76 TB/s x 138 ms)) | 0.013 % |
| lists of scattered pages, alone | one page of four arrives, so at most a quarter of the rate | full rate |

The price of the simple way is 0.04 % of the stream with the only model that needs single pages. A list item may also name whole groups, then nothing is lost.

### Writes: over the wires of the down results
- The planes of a channel take at most 128 x 4 KiB / 75 us = **6.99 GB/s** (C), 7 bytes a cycle at 1 GHz. The 128 wires of the down results (`pd_d`) carry 16 GB/s and are used only while an expert starts. The
  words of the store go first, copies take the cycles between them.
- The far end (`npu_host_wr`) has two places for beats per lane; a place comes back after about 41 cycles (18 registers up, 17 down, the rest in the link; C). So a lane carries 2 x 64 bytes / 41 ns = 3.1 GB/s and a channel
  12.5 GB/s (C), 1.8 times what the planes take. A page is on its way for about 1.3 us.
- The 2,048 wires `dl_*` towards the flash stay unused.

### One page per plane
A page starts only when its plane has no other one under way. So pages of a block arrive in the order that the flash demands without any bookkeeping per block, and a run over many blocks programs on all planes at the same time.

**Rewriting a worn row of blocks.** Page numbers count planes first, then pages of a block. So one run of 128 x 1,024 pages from {block, page 0, plane 0} on is a row of 128 blocks, one per plane, page after page. With `BLKCFG.KEEP` = 1 in the
base die (the program sets it once) every page 0 goes to a spare block and the old one stays readable for all pages that have not come yet. It takes one spare block per plane, so one row at a time. The run has to go on to the last page of the row, in any
number of windows, or the program ends it with `CTRL.RELEASE` (`docs/notes/notes_hbf_csr.md`).

### The HBM port: the strip first, pages of a window soon
The strip takes its places first, and a copy that has waited 256 cycles gets the next one. Inside a window that would not do. There the stream of weights stands still, the tiles live on the ring, and they may want the port in every cycle: the 2,048 words
for the pages of 128 planes would take 2,048 x 256 cycles = 524 us (C), and pages that began in time would be programmed behind the window. So while a page of a window waits for words, a copy's read waits at most 16 cycles. The planes take
6.99 GB/s at most, 3.4 % of the 205 GB/s of the port (C); only that much the strip gives away, and never more than one place in 17.

## 2. Wires

All of them were free before. A = flash end to middle, B = middle to HBM end.

| Wires | Carry |
|---|---|
| B up `um[135:133]`, with `pd_d` | kind: 1 address, 2 order of groups, 3 question, 4 to 7 a quarter of a beat for lane 0 to 3 |
| A down `dm[42:40]`, `dm[170:43]` | the same, on to the flash end; orders stay in the middle |
| A `um[11:4]`, B `dm[326:319]` | `cs`: 4 bits "a beat has left its place", 4 bits messages: places, answers, lost pages, replies (head of `npu_wr_back.sv`) |
| B `dm[327]` | this word for HBM belongs to a copy |

**A lost page** is told before its words leave the lane. After the last word of an order the DMA sends a question up the strip; the reply cannot pass an event, so an order is closed only when everything about it is known.

## 3. Commands
The fields are those of the controller's interface: `cp_d` = {tag 8, win, list, write, page 22, lane 2, word 25, count 16}.

- A run counts pages lane first: {page, lane} + 0, 1, 2 ... go to word + 16 x 0, 1, 2 ... (a page is 16 words of 256 bytes).
- A list has items of 8 bytes: page [21:0], lane [23:22], n [30:24], groups [31], word [56:32]. The item is a run of 1 + n pages; with bit 31 it is 1 + n groups of 16 KiB in the form in which experts lie in HBM, only
  from flash and only from lane 0. All ones ends the list. `count` is the largest number of items.
- `dn_err`: 0 good, 1 pages have failed, 2 refused and nothing was done. Every failed page is told on `er_*` before the answer, with the status of the base die; 15 = this item was refused here. `count` 0 is good.
  One exception: if a lane loses more pages behind each other than there is room to tell (more than 16 in a channel), every read under way answers 1, also without a page of its own on `er_*`. Then the program reads these pages again one by one.
- Data and lists must lie in `cfg_lo` <= word < `cfg_hi`. A command outside is refused (2). An item outside is refused alone (1). A list whose first word is outside is refused (2), one that runs out of the range later ends there (1).
- The words of a lost page are written with whatever came, and the page is reported.
- A page that the flash refuses for the moment, because there is no room (4) or it is too hot (9), is no error: it is sent again, up to 255 times with at least 1,024 cycles between two pages that start. Only then it is told with its status.
- **Between commands under way at the same time there is no order.** Who needs one waits for the answer.
- **A copy from flash cannot pass weights that were ordered before it**, because the lanes give their words in one order. If the ring is full and its tokens wait for this copy (keys and values), nothing moves any more. So the program gives a copy that a layer
  waits for before the parts of the experts that may not fit into the ring any more: the keys and values of a layer go out before the weights of the layer in front of it.

**Settings** (`chan_port`): `cfg_t_prog` and `cfg_t_erase` in units of 64 cycles: a page starts if the window stays open for longer than `cfg_t_prog`, page 0 of a block needs both. The reserve in `cfg_t_prog` must hold the way of a page
(1,300 cycles, 2,600 with another page in front of it in its lane), the wait for its words at the HBM port and one read of the flash. `cfg_t_read` is the same for orders of groups. `cfg_open`: pages without an answer, at most 128; not more than the base die has room for (64).
`cfg_erases`: pages 0 among them, at least 1. The base die lets 16 planes erase at a time (`WRCFG` [23:16]); one page 0 more would wait there for a whole erase and end 3 ms behind the window. A page 0 that has to wait holds up what
stands behind it in its command.

**Share.** Beside the weights (`win` = 0) copies from flash get share/256 of what the wires carry and at most ceil(share/4) groups under way; share = 1 is 1 GB/s. Copies to flash keep at most ceil(share/2) planes busy. 0 stops both.

**Windows.** With `win` = 1 share does not count, only the window does. If the firmware shuts it early nothing new starts; at most the pages that have passed the check, one per lane, still leave.
A page on its way that is caught by a stop of the link ends that much later. Nobody can foresee that, so the program must not count on the last microseconds of a window.

## 4. Changes in the strip, and why
With no command given every wire does what it did before; section 5 says how that was tested.

| File | Change | Why |
|---|---|---|
| `npu_mid_core.sv` | instance of `npu_mid_copy`; `pt_ready` waits while an order of a copy stands (`co_v`); `fc` takes page and length from either | orders of copies and of weights share one order for the lanes, that is what lets the frozen readers stay |
| | `c_hold`, `c_go`, `ch_v`, `hw_c`; `i_valid` of `weight_stage` is held back for words of a copy | such a word goes to the HBM end through the same register as a word of the ring, not into the ring |
| | registers for `cu`, `cs` | the middle is one of the joints of the strip |
| `npu_edge_a.sv`, `npu_edge_b.sv` | registers for `cu`, `cs` and the mark; `um` of edge A 12 wires in place of 4 | same |
| `npu_hbm_end.sv` | a bit "copy" for each of the 16 places of the FIFO; `hw_valid` or `fw_valid` | the word stands at `hw_data` for both, so 2,048 pins are saved |
| | `n` and `first` count only words of the ring | a read of the ring waits for writes of the ring, not for copies |
| | `pd_d` takes `cu_d` when no word of the store leaves | writes share the wires of the down results |
| `npu_rd_core.sv` | register `npu_wr_reg` per lane, `npu_wr_back`; the write pins of the lanes are connected | they were tied to 0 |
| `npu_strip.sv`, `npu_channel.sv`, `npu_flash_end.sv` | wires and ports; the port `fw_data` of the strip is gone | |
| `eng_channel.sv` | ports tied off | the bench of the expert engine has no copies |
| `tb/npu/run.py`, `tb/npu/tb_flash_end.sv` | the new file in the list; `cu_k`, `cu_d` tied to 0 | the flash end has a new file and two new inputs |

Lists outside `rtl/` that need the new files before the next layout: `lay/jobs/npu_mid_core_*` (`npu_mid_copy.sv`), `lay/jobs/npu_flash_end_*` (`npu_wr_back.sv`, `eng_fifo.sv`), and the pin files of `flow/` for the new ports of `npu_strip`, `npu_mid_core`,
`npu_hbm_end`, `npu_edge_a`, `npu_edge_b`. Other benches that hold `npu_strip` or `npu_flash_end` tie off `cu_k`, `cu_d` = 0 and `fw_valid` = 0.

No file of an accepted layout is touched. Seven blocks that were in layout but not accepted start again from synthesis: `npu_edge_a`, `npu_edge_b`, `npu_mid_core`, `npu_hbm_end`, `npu_strip`, `npu_flash_end`, `npu_channel`.

## 5. Numbers
Product size unless something else is said: 128 planes, 1,024 pages per block, sense 2 us, program 75 us, link 192 GB/s, HBM port 205 GB/s with 150 cycles; real `npu_strip` with `npu_rd_core` and `npu_wr_back`, flash and HBM are models (`tb/soc/dma`).

| What | Needed | Reached |
|---|---|---|
| DMA idle: strip as before | the same in every cycle | open |
| flash to HBM alone | 180 GB/s | open |
| HBM to flash | 90 % of the planes, 6.29 GB/s | open |
| weights beside copies of 1 GB/s | 99 % of their rate | open |
| clock, typical corner, without wires | 1.15 GHz | open |
| area of the cells | 0.0077 mm2 are planned for DMA and store of the down results together, up to 0.0151 mm2 fit (place under the strip: 649.7 x 110 um at 65 %) | open |

**Weights while worn blocks are written again.** w = pages written for 100 pages of weights that are read; the wear of the flash asks for w = 0.2 (finding 2). GB/s of the 192 that the link carries.

| w | in windows, one page per plane | C | in windows, four pages per plane | C | at random times | C |
|---|---|---|---|---|---|---|
| 0.2 | open | 176.6 | open | 180.4 | open | 41.0 |
| 1 | open | 133.7 | open | 145.4 | open | 13.9 |
| 2 | open | 102.6 | open | 117.0 | open | 8.3 |
| 4 | open | 70.0 | open | 84.2 | open | 4.9 |

C, windows: 128 / w pages of weights at 192 GB/s, then a window of 42 us (way of 128 pages) + 77 us for each page of a plane. C, random times: x = exp(-w R T x) of 192 GB/s, R = 46,875 pages/ms, T = 77 us (`unplanned` in `model/step/flash.py`).

Memories of a channel: 4 x (64 x 512), 4 x (16 x 512), 128 x 51 bits = 20.8 KiB in 33 macros, 0.01242 mm2 (C, `flow/ram_macro.py`). The store of the down results (soc.md 11.2, 2 x 16 KiB)
stands in the same place and is not part of this block.

## 6. Findings
1. **The base die limits writes, not the DMA.** Its write path holds 64 pages (`UN_LG` = 6 in `hbf_channel.sv`). A page keeps its place until its program ends, so at most 64 planes program together: 64 x 4 KiB / 75 us = **3.50 GB/s** (C), half of
   what 128 planes take. One page more gets status 4. For 6.29 GB/s it needs `UN_LG` = 7.
2. **Rewrites are not small.** Blocks of 1,024 pages that are written again after 500,000 reads cost 1,024 / 500,000 = 0.2 % of what is read: 353 MB/s per channel at 2.76 TB/s per stack, 5.1 % of the time of all planes (C, `duties` in
   `model/step/flash.py`).
3. **An erase does not fit into short pauses.** A block costs its plane 3 ms and 1,024 x 75 us = 76.8 ms of programs (C). Page 0 starts only in a window longer than both. And only 16 planes erase at a time: the pages 0
   of 128 blocks take 8 x 3.08 = 24.6 ms (C) if nothing else is done meanwhile. The program should therefore start the blocks of a row in groups of 16, one group later than the other, with pages of the other planes behind each
   group in the list (40 rounds of 75 us fit into an erase).
4. **A program outside a window stops the stream.** The lanes hold 1 MiB = 5.5 us of the stream (C), a program lasts 75 us, and the stream goes over all planes in order.
5. **Few long windows are better than many short ones.** The pages for 128 planes need 42 us on their way (128 x 4 KiB / 12.5 GB/s, C) before the last plane starts. A second page per plane in the same window leaves as soon as the first
   one has ended, so this is paid once per window: 1 page per plane costs 42 + 77 us, 4 pages cost 42 + 4 x 77 us = 88 us each (C).
6. **A page that is read while its block is written again can come back as lost (status 4) although it is healthy**, if the move happens between two read levels (NEW-RD-1 of the base die, not repaired yet). The DMA reports the page with its status;
   the program reads it once more before it calls it lost.

## 7. Open
- Everything that says "open" in section 5.
- The store of the down results (`pw`, `pr`, `pd`) is not a client of `chan_mem` yet; soc.md 11.2 wants it between ring and copies.
- Administration commands of the base die (`AxUSER` = 10b). The address word up the strip has the 9 user bits already and the write ports take them, so Secure Erase (0x03) needs one more kind of command in `chan_dma_wr`, about 25 lines. Commands
  that answer with data (logs, the bitmap of retired blocks) need the read port, and its user bits are fixed in `hbf_rd_lane_ctl.sv`, which is frozen. What the program needs for the care of blocks comes without them: a retired block answers 8 once and 1 from then on.
- Reset: `chan_port` and its strip are reset together, also when only the link of the channel was lost: pages under way would wait for their answers for ever. The program gives the commands again that had no answer, writes from page 0 of their
  blocks. The DMA relies on the base die to throw old answers away when the link starts again. It ignores an answer for a plane without a page under way, but cannot tell an old answer from a new one on a plane that has one.
