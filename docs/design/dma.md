# DMA of a flash channel: copies between flash and HBM on the compute die

One DMA stands under every channel strip and copies between the flash channel and the HBM port of the same strip, so copies never cross the mesh. It loads the model and pinned experts, brings keys
and values in and out, and writes worn blocks again. Commands come from the controller ([ctl.md](ctl.md)); it plans, the DMA carries out and reports.

Marks: **C** calculated, the formula stands beside it; **M** measured in simulation, the command stands beside it. Bold numbers in section 5 are measured.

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
for the pages of 128 planes would take 2,048 x 256 cycles = 524 us (C), and pages that began in time would be programmed behind the window. So while a page of a window waits for words, a copy's read waits at most 16 cycles, and the reads behind it follow
at once until the buffers are full (32 words). The strip gives away one place per word of a page: 6.99 GB/s of the 205 GB/s of the port while pages move (3.4 %, C), 12.5 GB/s for the 42 us in which the pages of all planes leave.

**How long a page is on its way.** In front of its last word lie at most 24 words of its lane, its own 16 and 8 of the page before. A lane carries a word in 82 cycles (two beats in 41), so that is 1,970 cycles (C); a page that nothing holds up needs 1,980 (M).
Longer ways come only from HBM. Measured with 512 pages in windows, 32 planes, blocks of 8 pages
(M, `python tb/soc/dma/run.py way PL_LG=5 BLK_LG=3` with SEEDS=1 for the first three rows, `run.py rewrite` with SEEDS=2 for the others), cycles from the start of a page to its program, one read of the flash of 200 cycles included:

| At the HBM port | longest way | middle |
|---|---|---|
| nothing but the pages | 1,986 | 1,983 |
| weights go into the ring at the full rate | 2,167 | 1,984 |
| nothing comes from the flash, the tiles read the ring without end (so it is in a window of the product) | 2,785 | 1,971 |
| both together; HBM takes a read after 64 cycles at the latest | 3,056 | 1,983 |
| both; after 256 cycles at the latest | 3,805 | 1,984 |
| both; HBM lets writes go first without end | 3,558 | 1,983 |

So the reserve is **4,000 cycles and one read of the flash**. It costs 1,000 cycles more per window than the 3,000 of the first plan: 0.3 % of the weights at w = 1.

**The reserve holds only if the window opens when the flash has nothing left to read for the weights.** That is how the controller opens it (QUIET in [ctl.md](ctl.md)). Here the window opens with the last word of the weights, the tiles read the ring
as fast as the port lets them (for at least 64 % of the pages), and a copy from the flash goes on beside with share 4 to 16 (M, seeds 1 and 2, `KIND=quiet python tb/soc/dma/run.py reserve PL_LG=5 BLK_LG=3`):

| Flash and reserve | HBM takes a read after at most | longest way of a page, cycles | allowed | pages behind their window |
|---|---|---|---|---|
| real times (sense 2 us, program 75 us), `cfg_t_prog` = 1,266 | 256 cycles | 3,442 | 6,000 | 0 of 192 |
| | all writes that wait | 3,442 | 6,000 | 0 of 192 |
| short times (200 and 600 cycles) | 1 cycle | 2,168 | 4,200 | 0 of 320 |
| | 256 cycles | 1,987 | 4,200 | 0 of 320 |
| | all writes that wait | 1,987 | 4,200 | 0 of 320 |

So in the windows of the product HBM need not promise anything: nobody writes weights into the ring there, and a page waits only for the reads of the copy beside.

While weights still come in the window the way gets longer. With the short times it stays inside the reserve: 2,150, 2,596, 2,825, 2,899 and 2,913 cycles if HBM takes a read after 1, 128, 256, 400 cycles or after all writes (5 seeds, 160 pages each, none late);
2,165, 3,171 and 3,205 cycles after 1, 256 and 400 cycles in windows in which the stream never ends (`KIND=stream`, seed 2, 512 pages each, none late).
With the real times it does **not**: finding 9.

## 2. Wires

All of them were free before. A = flash end to middle, B = middle to HBM end.

| Wires | Carry |
|---|---|
| B up `um[135:133]`, with `pd_d` | kind: 1 address, 2 order of groups, 3 question, 4 to 7 a quarter of a beat for lane 0 to 3 |
| A down `dm[42:40]`, `dm[170:43]` | the same, on to the flash end; orders stay in the middle |
| A `um[11:4]`, B `dm[326:319]` | `cs`: 4 bits "a beat has left its place", 4 bits messages: places, answers, lost pages, replies (head of `npu_wr_back.sv`) |
| B `dm[327]` | this word for HBM belongs to a copy |

**A lost page** is told before its words leave the lane. After the last word of an order the DMA sends a question up the strip; the reply cannot pass an event, so an order is closed only when everything about it is known.
The answer to a command waits 11 cycles more after the reply: the DMA looks through its table of 8 orders to find whose page was lost, one order a cycle, and at the flash end answers to written pages go before lost pages, so an event can stand right in
front of the reply. Without this wait commands end with too few lost pages (`tb/soc/dma/reply.py`).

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

**No command before the link of the channel is up** (bit 16 of register 0x04 in `npu_link_csr`), and none under way when the program resets the link. The DMA does not see the link: nothing in `chan_dma` waits for it, and it has no time limit.
What happens otherwise (from the text of the circuits, not simulated; an erase is no command of its own, it comes with page 0 of a block):

| Link of the channel | copy from flash | copy to flash, erase |
|---|---|---|
| in reset: 16 cycles after the reset of the die, and as long as bit 1 of register 0x00 in `npu_link_csr` is 0 | **hangs without an error.** The end of the link says ready and forgets the order (`npu_host.sv` line 93, `hbf_link_slice.sv` line 22). The lanes give their words in order, so everything behind it stands too, also the weights | **hangs without an error.** The address and up to two beats are lost and their places never come back (`npu_host_wr.sv` line 34; the DMA counts on two of each per lane from its reset on, `chan_dma_wr.sv` line 214). The other 62 beats of the page have no address: 12 find a place in the link of the base die (`RX_W` in `hbf_base_die.sv`), two at this end, then the lane stands |
| out of reset, not connected yet (`link_ready` = 0) | waits and goes on when the link comes up: a lane keeps its order, two more stand in the link. If it never comes up, it hangs | the same, two addresses and two beats of each lane stand in the link. A page of a window may end behind it |
| lost or reset while commands are under way | hangs, see "Reset" in section 8 | hangs; **or wrong words with a good answer.** If only the last 14 beats of a page or fewer are left when the link starts again, they find places without their address, the DMA goes on, and they become the first beats of the next page of this lane: the base die counts beats and does not look at the last one (`hbf_wr_core.sv` line 85). So strip, link end and DMA are always reset together |

A command right after a common reset of strip, link and DMA is late enough by itself: its first order passes about 24 registers on its way to the lanes (C), the first data for the flash a read of HBM on top. Nobody guarantees that, so the rule stands. The orders of the
weights have a shorter way and run into this hole.

**Settings** (`chan_port`): `cfg_t_prog` and `cfg_t_erase` in units of 64 cycles: a page starts if the window stays open for longer than `cfg_t_prog`, page 0 of a block needs both. `cfg_t_prog` must hold the program, 4,000 cycles for
the way of a page (section 1) and one read of the flash for a copy that goes on beside: (75,000 + 4,000) / 64 = 1,235 units, with the read 1,266. The window must open only when no weights are read any more (finding 9). `cfg_t_read` is the same for orders of groups. `cfg_open`: pages without an answer, at most 128; not more than the base die has room for (64).
`cfg_erases`: pages 0 among them, at least 1. The base die lets 16 planes erase at a time (`WRCFG` [23:16]); one page 0 more would wait there for a whole erase and end 3 ms behind the window. A page 0 that has to wait holds up what
stands behind it in its command.

**Share.** Beside the weights (`win` = 0) copies from flash get share/256 of what the wires carry and at most ceil(share/4) groups under way; share = 1 is 1 GB/s. Copies to flash keep at most ceil(share/2) planes busy. 0 stops both.

**Windows.** With `win` = 1 share does not count, only the window does. If the firmware shuts it early nothing new starts; at most the pages that have passed the check, one per lane, still leave.
A page on its way that is caught by a stop of the link ends that much later. Nobody can foresee that, so the program must not count on the last microseconds of a window.

## 4. Changes in the strip, and why
With no command given every wire does what it did before; section 7 says how that was tested.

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

**For the next layout** the pins of the new ports are planned and the lists of files are complete: `flow/{npu_edge_a, npu_edge_b, npu_mid_core, npu_hbm_end, npu_flash_end}_pins.tcl`, the clock constraints of the first three and of the flash end, `lay/npu/queue.sh`,
`lay/jobs/{npu_mid_core, npu_flash_end}_asap7_1000_cg.json`. OpenROAD has placed the pins of the five blocks without an error (ports, supplies and pins only, in the way of `lay/npu/pins_all.sh`), and `lay/npu/joints.py` finds a partner for every wire of the strip:

| Joint | Wires | Joined by |
|---|---|---|
| segments with each other, with both edges and the HBM end; edges with the middle | 6 x 4,917; 4,914; 4,793; 4,565; 4,702; 4,500 | straight metal, all |
| FP4 tiles with their segments | 8 x 680 | straight metal, all |
| FP4 tiles with the edges | 2 x 3,970 | weights and sums (3,904) stand exactly at the places of the tile's pins in `flow/npu_tile_x.txt`, 66 control wires change the layer; as before |
| flash end with the uppermost segment | 2,359 | M5 (307, all copies among them) straight; of M7 354 straight, 1,698 up to 0.832 um aside, `flow/npu_channel_wires.tcl` leads them over M6; as before |

`joints.py` did not see the wires to the flash end until now: the netlist gives a wire that is only passed on a second number. It follows them now and says so if it finds none.
`npu_strip` and `npu_channel` need no change of their flow, their new ports stand on the pins of the blocks at the edge.

Other benches that hold `npu_strip` or `npu_flash_end` tie off `cu_k`, `cu_d` = 0 and `fw_ready` = 1; `tb/two_die/strip.sv` and `tb/perf/tb_perf.sv` do.

No file of an accepted layout is touched. Seven blocks that were in layout but not accepted start again from synthesis: `npu_edge_a`, `npu_edge_b`, `npu_mid_core`, `npu_hbm_end`, `npu_strip`, `npu_flash_end`, `npu_channel`.

## 5. Numbers
Product size unless something else is said: 128 planes, 1,024 pages per block, sense 2 us, program 75 us, link 192 GB/s, HBM port 205 GB/s with 150 cycles; real `npu_strip` with `npu_rd_core` and `npu_wr_back`, flash and HBM are models (`tb/soc/dma`).

| What | Needed | Reached |
|---|---|---|
| DMA idle: strip as before | the same in every cycle | the same (section 7) |
| flash to HBM alone, one run of 8,192 pages | 180 GB/s | **189.5 GB/s**; 191.8 without the sense of the first page |
| the same, list of 64 experts, each in parts of 23 and 12 groups | - | **149.0 GB/s**; the same pages as weights 190.7 (finding 10) |
| the same, list of 1,024 scattered groups of four pages; of 1,024 scattered single pages | - | 36.2 GB/s; 9.1 GB/s |
| the same without a window, share 1, 4, 16, 64 | share x 1 GB/s | 1.06, 4.02, 16.1, 63.6 GB/s |
| keys and values of a layer, 12 scattered pages in one list | - | alone 7.1 us. Beside the weights 143.8, 44.4, 24.1, 20.5 us with share 4, 16, 64, 255; the weights then come at 189.2, 176.7, 163.6, 164.6 GB/s (three lists while 4,800 pages are read) |
| HBM to flash alone, 2,048 pages, base die with 128 places (planned) | 90 % of the planes, 6.29 GB/s | **6.63 GB/s**, 94.9 % |
| the same with the 64 places of today, 640 pages | - | 3.34 GB/s, 47.8 % of all planes |
| weights beside copies of 1.03 GB/s (share 1), 9,600 pages of weights as far as the staging | 99 % of their rate | **99.50 %**, 191.07 of 192.02 GB/s |
| the same, all weights go into the ring in HBM | 99 % | **99.14 %**, 190.37 of 192.02 GB/s |
| clock, typical corner, without wires | 1.15 GHz | `chan_dma` **1,461 MHz**, `chan_mem` **1,525 MHz**; in the strip `npu_mid_copy` **2,440 MHz**, `npu_wr_back` **2,006 MHz** |
| area of the cells | 0.0077 mm2 are planned for DMA and store of the down results together, up to 0.0151 mm2 fit (place under the strip: 649.7 x 110 um at 65 %) | 5,297 + 912 um2 = **0.0062 mm2** for `chan_port` (49,450 and 10,133 cells), the memories stand beside them; in the strip 1,222 um2 |

**Weights while worn blocks are written again.** w = pages written for 100 pages of weights that are read; the wear of the flash asks for w = 0.2 (finding 2). GB/s of the 192 that the link carries.

| w | in windows, one page per plane, M | the same, C | four pages per plane, C | pages at random times that overlap, C |
|---|---|---|---|---|
| 0.2 | **178.9** | 176.6 | 180.4 | 41.0 |
| 1 | **140.7** | 133.7 | 145.4; **148.9** M | 13.9 |
| 2 | **111.0** | 102.6 | 117.0 | 8.3 |
| 4 | **77.6** | 70.0 | 84.2 | 4.9 |

- M: `run.py rates PL_LG=7 BLK_LG=10` with ONLY=window UNITS=128 and W: one or two windows, 26 to 262 MB of weights, base die with 128 places, no page 0 among the pages. Nobody stops the stream for a window here; it goes on until it meets a plane that programs, so a
  window of 117 us costs the weights 100 us only. **The controller opens the window only when nothing is left to read (finding 9). Then the window costs all of its time, and the column C beside it is the one that counts;** the measured one is the upper limit. With the 64 places of today a window takes 174 us
  and costs 151 us; w = 1 leaves **123.7** GB/s, w = 0.2 **172.9** (M, UNITS=64).
- Four pages per plane in one window (M, `W=1 ROUNDS=4 UNITS=128 python tb/soc/dma/rounds.py windows`): 210 MB of weights, 512 pages, the window took 364 us, 91 us for each page of a plane.
- **What a scattered page costs the weights:** up to 0.5 us (C from the line of the keys and values above: 36 pages in 102 us of weights, 120 us with share 64), because the lanes give everything in one order and the page may want a plane that the weights need. With share 16 it is 0.25 us.
- C, windows: 128 / w pages of weights at 192 GB/s, then a window of 42 us (way of 128 pages) + 77 us for each page of a plane. C, random times: x = exp(-w R T x) of 192 GB/s, R = 46,875 pages/ms, T = 77 us (`unplanned` in `model/step/flash.py`).
- **Without a window** single commands cannot reach the last column: the DMA works on one command of a kind at a time, so pages that come one by one are written one after the other. While that goes on the weights run at **25.7 GB/s** (M, `N=12 python tb/soc/dma/rounds.py singles`: 12 pages written while 6,020 were read, w = 0.2; programs that overlap by chance would leave 41 there, C).
  A list writes on all planes at once, also without a window; that is a window that nobody has announced.

**M, clock and area:** synthesis with clock gates, `GATE=1 flow/run_orfs.sh <block> asap7 850 60 synth`, then `flow/synth_sta.sh <block> asap7 850_cg`; inputs come and outputs leave at 20 % of the cycle, the memories stand outside of `chan_dma`. `chan_port` holds nothing but these
two blocks and the memories. All four in the state of today.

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

7. **A page that began in time could end behind its window** (found by the independent test, repaired). The window is checked when a page starts, and its words are read after that. With tiles that read the ring in every cycle a copy got a place at the
   HBM port only every 256 cycles, so 4 of 512 pages ended up to 4,131 cycles behind the window, and all rewriting in windows would have come down to 1/256 of the port. Now `chan_dma_wr` tells `soon` while words for a window are missing, and `chan_mem` gives them
   the next places (section 1). The same run has no late page any more.
8. **HBM has to promise something only if weights stream in the window:** then a read must be taken after 256 cycles at the latest, also when writes wait all the time. In the windows of the product nobody writes much, and the pages come in time with any order
   at the port (section 1).
9. **A window for writes must not open over a running stream of weights.** With the real times of the flash (sense 2 us, program 75 us, `cfg_t_prog` = 1,266, HBM takes a read after 256 cycles) 21 of 256 pages ended up to 16.8 us behind their window; the longest
   way was 25,793 cycles (M, `KIND=stream FLASH=real FAIR=256 SEEDS=2 python tb/soc/dma/run.py reserve PL_LG=5 BLK_LG=3`). The model of the flash does every read that waits for a plane before its program, up to 12 of 2 us came one after the other; the reserve holds one.
   No word was wrong or lost, only the time was overrun. In the second half of the same run no weights came any more: 256 pages, 1,986 cycles at most, none late. The base die behaves differently there, but not better: it takes at most four planes at a time away from the
   read path and waits for the read that runs on each of them (`TAKE` = 4 in `rtl/hbf/hbf_wr_pln.sv`), so the last of 64 pages waits for up to 16 such turns (C, from the text of the circuit; not measured).
   Neither the DMA nor a larger reserve can repair this, because nobody knows how many reads a plane still has. The controller opens the window at QUIET, so in the product it does not happen.
10. **A list of experts comes at 149 GB/s, a long run at 189.5.** An order of the DMA holds at most 8 groups, and at most 8 orders are under way. Parts of 23 and 12 groups become orders of 8, 8, 7, 8 and 4 groups, so 56 groups at most, and the order that waits for its last words and its
   reply still holds its place. When two parts want the same planes, too few groups are ahead; the lanes could take 64, and with the same pages the weights reach 190.7 GB/s (M). So 64 experts (36.7 MB per channel) take 246 us in place of 192 us. More orders under way would repair it
   (table in `chan_dma_rd.sv`, `CO_LG` in `npu_mid_copy.sv`, and the 11 cycles of section 2 grow with the table); not built.

## 7. How it was tested
The bench stands in `tb/soc/dma` and was written independently of the circuit (`reserve` and `reply.py` came later from the designer). What a command means is written down a second time there (`ref_dma.py`), models of flash and HBM check the rules of the NAND (order of the pages of a block, one page per
plane, windows) and compare the contents of both memories at the end.

Small size: 32 planes, blocks of 8 pages, PL_LG=5 BLK_LG=3, short times of the flash unless something else is said. All seeds of the table ran with the circuit as it stands here unless the line says something else.
"Before" is the circuit without the repair of finding 7, which changed only writes in windows.

| Test (`python tb/soc/dma/run.py <name>`) | What it does | Seeds |
|---|---|---|
| `copies` | random runs and lists in both directions beside a stream of weights; back-pressure and stops at every port, pages that are lost, refused or read again; calm and hard, with and without windows | 1, 2 |
| `rewrite` | 512 pages of worn blocks out to HBM and back into the same blocks, two times, while the weights are read out of these blocks (KEEP) and the tiles read the ring; in windows and at any moment | 1 to 5; the longest way of a page in a window was 3,870 cycles |
| `reserve` | pages in windows as the controller opens them, with the real times of the flash and different habits of HBM (section 1); over a stream that still runs (finding 9) | 1, 2 |
| `windows`, `limits` | page 0 of blocks and reads in windows that hardly fit; numbers of pages under way | 1 |
| `shares` | a share that changes all the time, also to 0 | 1, 2 |
| `lost` | 5, 16 and 100 lost pages behind each other, lost pages behind a bunch of answers | 1, 2 |
| `resets` | a reset of strip, link end and DMA at any moment, then everything again | 1, 2 |
| `port` | all weights go through the ring, reads of HBM stand now and then, copies may take all of the port | 1, 2 |
| `way` | how long a page of a window is on its way at worst (section 1) | 1 |
| `reply.py` | `chan_port` alone, the flash end is played by hand: lost pages that are told right in front of the reply | 1 to 5; its planted fault is found |
| `port.py` | `chan_mem` alone with two random clients and an HBM that stops when it likes | NOTYET |
| `join` | `PL_LG=5 BLK_LG=4`: strip and DMA with the real channel of the base die and the model of its core dies; only the error decoder is replaced by a light one | 2 with half the plan (`SMALL=1`), before: 7 commands of 7 without an error, 384 programs and 96 erases, all inside of their windows, 33,600 words of weights right; every written page was read back by copies and every word of HBM is right |
| `mutate.py` | 26 planted faults in eight files, one at a time | all 26 are found, 24 of them with the circuit "before"; `reply` (the wait between the reply and the answer, section 2) only by `reply.py` |

**With the DMA idle the strip is as before.**
- **Proof.** Old and new file stand in one circuit with the same inputs, `cu_k` = 0 for the new one, everything else free, at product size. yosys and abc prove for `npu_edge_a`, `npu_edge_b`, `npu_hbm_end`, `npu_mid_core` and `npu_rd_core` that every output is the
  same in every cycle for every input (8,516, 527, 2,465, 823 and 1,366 registers; `python tb/soc/dma/same.py`). A planted leak in each of them is found. The other changed files hold only wires and instances.
- **Proof for the DMA itself.** `chan_port` that gets no command is compared with plain wires in the same way (`same.py chan_port`): from a reset on every signal of the strip's HBM port passes in the same cycle, and nothing goes up the strip or to the
  controller (2,869 registers in both circuits together). So `cu_k` = 0 is what the strip gets. Its planted fault has not run yet.
- **Side by side.** The old strip and the new one with its idle DMA get the same inputs in one simulation (`run.py lock`): 10 runs, weights at 192.1 GB/s, no difference in any cycle; the tiles did not read the ring in these runs.
- **Old tests with the new files.** NOTYET

## 8. Open
@OPEN@
- The store of the down results (`pw`, `pr`, `pd`) is not a client of `chan_mem` yet; soc.md 11.2 wants it between ring and copies.
- Administration commands of the base die (`AxUSER` = 10b). The address word up the strip has the 9 user bits already and the write ports take them, so Secure Erase (0x03) needs one more kind of command in `chan_dma_wr`, about 25 lines. Commands
  that answer with data (logs, the bitmap of retired blocks) need the read port, and its user bits are fixed in `hbf_rd_lane_ctl.sv`, which is frozen. What the program needs for the care of blocks comes without them: a retired block answers 8 once and 1 from then on.
- Reset: `chan_port` and its strip are reset together, also when only the link of the channel was lost: pages under way would wait for their answers for ever. The program gives the commands again that had no answer, writes from page 0 of their
  blocks. The DMA relies on the base die to throw old answers away when the link starts again. It ignores an answer for a plane without a page under way, but cannot tell an old answer from a new one on a plane that has one.
- **The link is not seen** (table in section 3). What the DMA could wait for is `link_ready` of its channel; it stands in `npu_flash_end.sv` (line 58) and goes only to `npu_link_csr`. No new wire is needed: message 0011 of `npu_wr_back.sv` is free, the flash end can send it when
  the link comes up, and `chan_dma` lets no order and no page go before (one flip-flop). For the weights, and for copies from flash as well, `npu_flash_end.sv` has to hold back `ar_ready` while `link_rst_n` = 0, one gate per lane. Neither is built.
- **Reserve and HBM.** The reset value of `DMA_T_PROG` in the controller (`dma_regs.sv`) was 1,220, 15 units too small for the reserve of section 1; its designer changes it to 1,266. A reserve that does not depend on HBM would need `chan_mem` to hold back the next write of the strip while a read for a
  window stands at the port for more than 16 cycles; a patch for that exists but is not tested.
- **Not simulated:** a channel with its DMA in the benches of both dies (`tb/two_die`, `tb/perf`; their copies of today have the new ports, nothing is copied there); the DMA behind the real link (the bench has the switch `-DLINK`, only its lint has run); the real error
  decoder in `join`; more than one real channel. With commands from the real controller the DMA has run in the bench of the controller (`tb/soc/ctl`, [ctl.md](ctl.md)): 256 pages to the flash and back; worn blocks written again beside the stream (this one with the circuit before the repair of finding 7); 0 words wrong.
- **Layout:** none of the changed blocks has been routed with the new wires, and `chan_port` has no floor plan of its own yet. The clock in section 5 is without wires.
