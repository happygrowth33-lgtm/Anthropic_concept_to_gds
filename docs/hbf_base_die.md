# HBF base die

The logic die under the 16 flash dies of one HBF stack, written in SystemVerilog against the OCP specification HBF v0.7.0, speed grade 3. Sixteen
independent channels, each with its own UCIe-A x64 module, give the NPU 16 x 192 GB/s = 3.072 TB/s. The flash dies are a simulation model; everything
on the base die is a circuit, except the UCIe PHY, which is left out for now.

![Block diagram of the base die](img/hbf_base_die.png)

- Requirement by requirement, with the module that meets it and the test that shows it: [hbf_spec_coverage.md](hbf_spec_coverage.md)
- Source: `rtl/hbf/`, `rtl/hbf_ecc/`, `rtl/link/`, `rtl/ucie/`; tests: `tb/hbf_*`; results: `results/hbf_*.json`

## What happens to a command

**Read, 64 bytes to 4 KiB.** `hbf_rd_port` checks the command and asks the directory of the plane whether one of its two page buffers holds the page.
If not, the plane is sensed (2 us in our main case), the page crosses the vertical connections at 128 bytes per ns, each 64 bytes are corrected, the
scrambling is taken away, and the data leave while the rest of the page is still arriving. Reads of the same page share one sense. A page that cannot be
corrected is read again at other levels, by the base die or by the host; if nothing helps, the answer names the reason and the page number goes to
the log, so that the host can write it again.

**Write.** The host sends the 64 pieces of a 4 KiB page in any order, on any port. `hbf_wr_core` collects them, asks `hbf_blk` where the page goes,
scrambles, encodes and programs it. Every command gets exactly one answer, after the program has ended well. Pages of a block come in ascending order, as
the specification asks. A read of a page that is still being written gets the new data or "write pending", never the old data.

**Rewrite without a gap.** Weights have to be written again before the retention time ends (24 h at 85 °C) while the NPU keeps reading them. With `KEEP`
set, a rewrite goes to a spare block, and pages that are not rewritten yet are still read from the old one. The old block becomes free with the
last page. Once a day, a channel needs 5 s of programming for this if all its planes work together, 10 s with 64 at a time (calculated: 32 GiB, 75 us
per page, 3 ms per erase). A read that meets a plane at that moment waits up to 75 us, or 3 ms during an erase.

**A block fails.** Four spare blocks per plane take the place of blocks that fail while programming or erasing. The one with the fewest erase cycles comes
first, so wear spreads by itself. Without a spare the block of the host is retired and reported once with status 0x8.

## Blocks of a channel

| Module | What it does | Cells, 7 nm | Clock limit |
|---|---|---|---|
| `hbf_rd_core` | reads: four AXI ports, two page buffers per plane, order of the senses, retry | 40,600 µm² | 746 ps |
| `bch_dec` x 4, `bch_enc` x 2 | error correction: up to 6 wrong cells in 576 | 46,600 µm² | 790 ps |
| `hbf_wr_core` | writes: collects 4 KiB, encodes, programs | **being written** | - |
| `hbf_blk`, `hbf_cmd` | block table with spare blocks, wear, counters; command bus to the flash dies | not synthesised yet | - |
| `hbf_route` | splits flash and administration commands, keeps the answers in order | 9,580 µm² | 833 ps |
| `hbf_csr` | registers and administration commands | 3,740 µm² | 607 ps |
| `hbf_log` | events, error logs, interrupt | 1,550 µm² | 713 ps |
| `hbf_boot`, `hbf_therm` | start, saved tables; heat stages | not synthesised yet | - |
| `hbf_link_dev` | AXI over UCIe, base-die end | synthesis is running | - |
| `ucie_adapter` | check sums, repeats, state of the link | 7,810 µm² | 824 ps |

ASAP7, typical corner, after synthesis, without wires and without memories. 1,000 ps are needed. 746 ps is the slowest part of `hbf_rd_core`, not the whole core.

## Start, stop and loss of power

1. The host raises the voltages in the order of the specification and says so in a register. The base die starts all channels at the same time.
2. Each channel resets its flash dies and looks for the newest whole copy of its tables. A new device has none: then the marks of the factory are read
   from every block and new tables are built.
3. The channel reports ready. `READY` rises when all 16 are ready or have given up.
4. `BUCC.EN` = 0 stops a channel in order: open pages are finished, the tables are saved with the mark "stopped", and the data are still valid at the next
   start. After any other loss of power all data count as lost, as the specification allows; wear counts and bad blocks survive.
5. A reset without loss of power keeps the data. The other 15 channels go on at full rate.

## Results

**Not final: the write path is missing, so the assembled channel has only run with a stand-in for it.** What is measured on the parts, all in RTL simulation:

- **Reading, one channel** with the NPU's real flash readers at its ports: 192.0 GB/s at tR 2 us, 174.6 GB/s at 3 us. Sixteen channels are independent of each other, so a stack gives 3.07 or
  2.79 TB/s (calculated). Besides tR a page needs 46 ns until its first and 109 ns until its last data if the host repeats damaged reads, 77 and 140 ns if the base die does it. From a buffer it is 18 and 81 ns.
- **Error correction:** one lost bit in 10^16 up to a raw error rate of 7.5 x 10^-5 per cell (calculated from the exact strength of the code, which was confirmed in simulation).
- **Heat:** with a model of the stack at 8 pJ per bit, the control holds the die between 85.3 and 86.7 C and lets 0.95 TB/s through. Without a better heat path or cheaper reads, heat and not the circuit sets the
  long-term speed.
- **Start:** a new device comes up, takes its first data and returns them.

Which tests pass and which fail today: [REVIEW.md](../REVIEW.md), section 2.

## Not built, and assumptions

- **UCIe PHY.** The adapter ends at the interface to the PHY (RDI). The simulation uses a behavioural PHY with adjustable delay.
- **Vertical connections.** 2,810 signals per channel at 1 Gb/s each. No area is published for such a large number; at 40 um pitch it would be 72 mm² per
  die, against 12 mm² in a published design. A product needs 4 Gb/s or more per line, that is a serialiser that we do not have.
- **Flash.** 2 us read, 75 us program, 3 ms erase, 128 planes per channel. SK hynix has published none of these; sources and other values are in
  [npu_hbf_design.md](npu_hbf_design.md).
- **Memories.** The open 7 nm kit has no memory with two ports. Areas use 1.5 times its placeholder with one port.
- **Optional parts of the specification** that are left out: scratchpad, security (chapter 12).
- **Second round:** test port (IEEE 1500), self test, spare vertical connections.
