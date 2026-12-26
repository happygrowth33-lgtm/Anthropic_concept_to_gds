# HBF base die

The logic die under the 16 flash dies of one HBF stack, written in SystemVerilog against the OCP specification HBF v0.7.0, speed grade 3. Sixteen
independent channels, each with its own UCIe-A x64 module, give the NPU 16 x 192 GB/s = 3.072 TB/s. The flash dies are a simulation model; everything
on the base die is a circuit, except the UCIe PHY, which is left out for now.

![Block diagram of the base die](img/hbf_base_die.png)

- Requirement by requirement, with the module that should meet it and the state of its tests: [hbf_spec_coverage.md](hbf_spec_coverage.md)
- State of every block, with its tests, planted faults and layout: [block_status.md](block_status.md)
- Source: `rtl/hbf/`, `rtl/hbf_ecc/`, `rtl/link/`, `rtl/ucie/`; tests: `tb/hbf_*`; results: `results/hbf_*.json`

## What happens to a command

**Read, 64 bytes to 4 KiB.** `hbf_rd_port` checks the command and asks the directory of the plane whether one of its two page buffers holds the page.
If not, the plane is sensed (2 µs in the base configuration), the page crosses the vertical connections at 128 bytes per ns, each 64 bytes are corrected, the
scrambling is taken away, and the data leave while the rest of the page is still arriving. Reads of the same page share one sense. A page that cannot be
corrected is read again at other levels, by the base die or by the host; if nothing helps, the answer names the reason and the page number goes to
the log, so that the host can write it again.

**Write.** The host sends the 64 pieces of a 4 KiB page in any order, on any port. `hbf_wr_core` collects them, asks `hbf_blk` where the page goes,
scrambles, encodes and programs it. Every command gets exactly one answer, after the program has ended well. Pages of a block come in ascending order, as
the specification asks. As soon as the write path has taken the command, a read of the page gets the new data or "write pending", never the old data. Before that moment a write can still
wait in the link or in front of the write path, and a read that overtakes it gets the old data. A host that has to be sure waits for the answer to its write.

**Rewrite without a gap.** Weights have to be written again before the retention time ends (24 h at 85 °C) while the NPU keeps reading them. With `KEEP`
set, a rewrite goes to a spare block, and pages that are not rewritten yet are still read from the old one. The old block becomes free with the
last page. Once a day, a channel needs 5 s of programming for this if all its planes work together, 10 s with 64 at a time (calculated: 32 GiB, 75 µs
per page, 3 ms per erase). A read that meets a plane at that moment waits up to 75 µs, or 3 ms during an erase.

**A known fault here:** a page that can only be read at the second or a later read level, while its block is being rewritten, can be answered as lost (status 0x4) although its new copy is good. No wrong data pass unmarked. Until it is repaired, a reader repeats such a page once from the first level before it counts as lost, and the host clears the counted losses of the zone after the rewrite (register CTRL, bit CLEAR). Cause and proposal: [NEW-RD-1](../reviews/2026-12-26_answers_to_the_later_findings.md#new-rd-1-a-page-moves-to-another-block-while-its-read-is-being-repeated).

**Frequent reading makes rewrites necessary, too.** After 500,000 reads (value after reset) the base die asks for a rewrite of the block. A step of M4 reads every page about every 140 ms, one of V4.1-Flash every 36 ms, and a block has 1,024 pages here. So every block would be due again after 68 s with M4 and 17 s with V4.1-Flash (calculated, without the heat limit). With 256 pages per block and 1 million reads it would be 545 s and 140 s. This wears the flash out far too early; blocks with
fewer pages, or a counter for every quarter of a block, are planned for the second round.

**A block fails.** Four spare blocks per plane take the place of blocks that fail while programming or erasing. The one with the fewest erase cycles comes
first, so wear spreads by itself. Without a spare the block of the host is retired and reported once with status 0x8.

## Blocks of a channel

| Module | What it does | Cells, 7 nm | Clock limit |
|---|---|---|---|
| `hbf_rd_core` | reads: four AXI ports, two page buffers per plane, order of the senses, retry | 40,600 µm² | 746 ps |
| `bch_dec` x 4, `bch_enc` x 2 | error correction: up to 6 wrong cells in 576. One more of each sits in `hbf_boot` | 41,400 µm² | 890 ps |
| `hbf_wr_core` | writes: collects 4 KiB, encodes, programs | 13,500 µm² | - |
| `hbf_blk`, `hbf_cmd` | block table with spare blocks, wear, counters; command bus to the flash dies | 5,100 µm² | - |
| `hbf_route` | splits flash and administration commands, keeps the answers in order | 9,795 µm² | 688 ps |
| `hbf_csr` | registers and administration commands | 3,881 µm² | 642 ps |
| `hbf_log` | events, error logs, interrupt | 1,550 µm² | 713 ps |
| `hbf_boot` | start, saved tables | 16,052 µm² | 819 ps |
| `hbf_therm` | heat stages | 305 µm² | 753 ps |
| `hbf_link_dev` | AXI over UCIe, base-die end | see [layout_state.md](layout_state.md) | - |
| `ucie_adapter` | check sums, repeats, state of the link | 7,800 µm² | 825 ps |

ASAP7, typical corner, after synthesis, without wires and without memories. 1,000 ps are needed. 746 ps is the slowest part of `hbf_rd_core`, not the whole core.

**With wires** (layouts where they exist, estimates for the rest): one channel has 0.20 mm² of cells and 0.82 mm² of memories in a strip of 1.60 mm². It needs 0.65 W for the logic and at most 0.36 W for the memories at 1 GHz with random data. The whole die: 10.5 W and at most 5.7 W, without the PHY and the drivers of the vertical connections. Table: [ppa.md](../results/ppa.md).

**1 GHz has been reached in single blocks, not yet in a whole channel.** With the real pins of all nine blocks, a whole channel with its clock tree reaches 795 MHz in the typical corner and 538 MHz in the slow one (estimated wires): two connections between blocks need a register stage each. The read path (`hbf_rd_core`), whose signals have to pass 1.7 mm of page buffers, reaches about 1.02 GHz on its own in the newest estimate; before its clock tree was planned, it was 444 MHz. Whether it can be routed as it is, is open.

## Floor plan of a channel

One channel is a strip of 643.68 × 2,488.32 µm, with the UCIe side at the top and the flash dies at the bottom. The 16 strips stand in four groups of four behind the
UCIe modules. This is version 2 of 25 December 2026. The sizes of `hbf_wr_ctl` and `hbf_blk` come from finished layouts and that of `hbf_dat` from a trial placement. The others are plans from synthesis and from the outlines of the memories.

<img src="img/hbf_channel_floorplan.svg" alt="Floor plan of one channel: UCIe adapter, link and command routing at the top, the read path as a tall column on the left, write control, registers, block management, start-up and write data on the right" width="560">

- The read path (`hbf_rd_core`) fills the left column. The write path is cut in two: its control (`hbf_wr_ctl`) sits at the top, its data (`hbf_dat`) at the bottom, where they go to the flash dies.
- `hbf_mgt` holds registers, logs and heat control in one block, so that their 1,100 wires stay inside.
- No other wire can pass over a finished block, and only 1.7 µm are left between the two columns. So all long ways run down the right edge, and the zone at the bottom holds only wires and repeaters.
- At the tightest place, beside `hbf_wr_ctl`, 57 % of the wire tracks are used. The limit of the plan is 60 %.

Twelve blocks are finished layouts that meet every criterion: page lookup (`hbf_rd_dir`), read port (`hbf_rd_port`), decoder (`hbf_ecc_dec`), table of open pages (`hbf_wr_dir`), control of the write path (`hbf_wr_ctl`), block table (`hbf_blk`),
command unit (`hbf_cmd`), sideband registers (`hbf_sbreg`), the keeper of the link (`hbf_base_die_fdi`), the registers with log and heat control (`hbf_mgt`), start-up and saved tables (`hbf_boot`) and the always-on part of the die (`hbf_die_aon`), which has a clock of 200 MHz. All others are placed. The registers on the way to the flash dies (`hbf_die_pins`) are routed as well, but their supply voltage drops too far at the upper edge; a copy with more supply straps there is being checked. The link has finished its global routing. The block with the write data (`hbf_dat`) is too crowded between its memories and needs a change before it can be routed ([hand-over](handover/write.md), last section).
A whole channel was placed with real pins for all nine blocks. It would run at 795 MHz in the typical corner and is not routed yet: two connections between blocks need a register stage first ([hand-over](handover/chan.md)).
[layout_state.md](layout_state.md) shows every block as a picture with its violations; [npu_hbf_design.md](npu_hbf_design.md), section 9, lists the clocks.

## Start, stop and loss of power

1. The host raises the voltages in the order of the specification and says so in a register. The base die starts all channels at the same time.
2. Each channel resets its flash dies and looks for the newest whole copy of its tables. A new device has none: then the marks of the factory are read
   from every block and new tables are built.
3. The channel reports ready. `READY` rises when all 16 are ready or have given up.
4. `BUCC.EN` = 0 stops a channel in order: open pages are finished, the tables are saved with the mark "stopped", and the data are still valid at the next
   start. After any other loss of power all data count as lost, as the specification allows. Wear counts and the list of bad blocks survive as long as one copy of the
   tables can be read; if none can, the start says so, and the host has to use its own list.
5. A reset without loss of power keeps the data. The other 15 channels go on at full rate.

## Results

**Not final: tests are still under way.** The whole channel has passed all 35 tests on the final files, but at a small size and with one random start each. Only 2 of its 62 planted faults have been tried on these files; both were found. One channel runs with all its real parts: it starts a new device, takes data on all four ports and returns them, stops, starts again after a power cut, and reads
**192.0 GB/s** with 128 planes at tR 2 µs, the full rate. With reads of registers and logs beside it, the rate stays at 191.9 GB/s. A random mixture of all commands passes too, as do failing planes and the exchange of zones under reads ([tests](../results/hbf_top_tests.json), [rates](../results/hbf_top_rates.json)).
What is measured on the parts, all in RTL simulation with a model of the NAND dies and at a clock of 1 GHz:

- **Reading, one channel** with the NPU's real flash readers at its ports: 192.0 GB/s at tR 2 µs, 174.6 GB/s at 3 µs. Sixteen channels are independent of each other, so a stack gives 3.07 or
  2.79 TB/s (calculated). The other documents give 2.80 TB/s at 3 µs: that value comes from the NPU's tests, in which one simple model stands for the whole flash side and the experts are stored in the order in which they are read. Besides tR a page needs 46 ns until its first and 109 ns until its last data if the host repeats damaged reads, 77 and 140 ns if the base die does it. From a buffer it is 18 and 81 ns.
- **Error correction:** one lost bit in 10^16 as long as no page has more than 7.5 x 10^-5 wrong cells before correction (calculated from the exact strength of the code, which was confirmed in simulation). If pages differ as much as
  in [measured flash with 2 bits per cell](https://arxiv.org/abs/1808.04016), that is about 3 x 10^-5 on average. "Not built, and assumptions" says what this asks of the flash.
- **Heat control:** a stack of 16 dies gets to 85 °C within about 30 ms at full speed. The control then spaces the reads out until the hottest place stays at 84.5 °C. In a simulation of the circuit with a model of the stack that follows [heat.md](heat.md), it lets 0.60 TB/s through where 0.61 would be allowed. Each time the stack warms up under full traffic, at the start and again after a time with little traffic, it stays above 85 °C for 13 ms and gets up to 86 °C ([results](../results/hbf_boot_heat_loop.json), [step by step](../results/hbf_boot_therm.json)). For this, the registers got new values after a reset; with the old ones, the flash would have settled at 88 °C.
  The temperature must be taken at the hottest place, the lowest flash die 2 to 3 mm behind the edge that faces the compute die, and at least every millisecond (2 ms would just be enough). How fast a stack can be read for hours is a question of the package, not of this circuit: about 0.6 TB/s with 16 dies and 1.2 with 8.

Files and stored results of every block: [REVIEW.md](../REVIEW.md), section 2.

## Not built, and assumptions

- **UCIe PHY.** The adapter ends at the interface to the PHY (RDI). The simulation uses a behavioral PHY with adjustable delay.
- **Vertical connections.** 2,810 signals per channel at 1 Gb/s each. No area is published for such a large number; at 40 µm pitch it would be 72 mm² per
  die, against 12 mm² in a published design. A product needs 4 Gb/s or more per line, that is a serializer that we do not have.
- **Number of planes.** The address map knows powers of two. 128 planes of the only published size (1.43 mm²) do not fit on a flash die; about 114 do. With 64 planes a stack gives 2.10 TB/s. A map for 96 or 112 planes is planned.
- **Flash.** 2 µs read, 75 µs program, 3 ms erase, 128 planes per channel. No vendor has published these values for flash made for HBF. The 75 µs are from [arXiv 2607.10186](https://arxiv.org/abs/2607.10186),
  which takes them, together with a read time of 4 µs, from a published chip with 1 bit per cell. The 3 ms are our own assumption. Sources of the read time and of the number of planes:
  [npu_hbf_design.md](npu_hbf_design.md), section 4.
- **Error rate of the flash.** The code of this base die needs flash that stays below 7.5 x 10^-5 wrong cells in every page, at the end of its rated rewrites, after 24 h at 85 °C and 500,000 reads of the block. The usual fast 1-bit mode of chips made for
  3 bits per cell does not: [1.2 x 10^-4 to 3.0 x 10^-3 were measured](https://arxiv.org/abs/2209.05566). The same chips showed no wrong bit in 4.8 x 10^11 when each page was programmed 1.9 times as long (380 µs), which leaves a wide gap between the two states.
  Nobody has shown that at our 75 µs, and no error rate of flash with 1 bit per cell is published beyond 10,000 rewrites, while our lifetime counts on 100,000. The 512 spare bytes per 4 KiB for check cells are our assumption too.
- **Memories.** The open 7 nm kit has no memory with two ports. Areas use 1.5 times its placeholder with one port.
- **Optional parts of the specification** that are left out: scratchpad, security (chapter 12).
- **Second round:** test port (IEEE 1500), self test, spare vertical connections.
