<!-- Made by tools/filldoc.py from docs/parts/hbf_sg3_plan.in.md. Change the text there. -->

# HBF speed grade 3 (SG3): the specification in short, state of the implementation, open questions

Updated 2026-12-25 · Based on the OCP HBF High-Level Base Die Specification v0.7.0 (2026-08-03, 130 pages). The design of the NPU and of the whole package is described in [npu_hbf_design.md](npu_hbf_design.md).

## 1. Conclusion

- The top grade is **SG3**: one UCIe-A x64 link at 32 GT/s per channel, 16 channels, an effective **3.072 TB/s** per stack (specification, Tables 2 and 4).
- **The NAND decides the actual speed.** Planes per channel × 4 KiB ÷ read time (tR) must exceed 192 GB/s. That takes 94 planes at a tR of 2 µs and 141 at 3 µs. The table in the specification has only 16 banks per channel, so each bank must contain several planes.
- tR and the number of planes are not in the specification, and no vendor has published them. **Getting these two values from the vendors is the first hurdle.** Until then, the base configuration assumes 2 µs and 128 planes per channel, and the cautious case 3 µs ([npu_hbf_design.md](npu_hbf_design.md), section 4).
- **Heat limits how fast a stack can be read for hours.** At full SG3 speed, reading takes 197 W per stack at 8 pJ/bit. That energy was measured on another flash chip; other papers use 3 to 30 pJ/bit, which means 74 to 737 W. For hours, a stack of 16 dies can be read at only about 0.6 TB/s ([heat.md](heat.md)).

## 2. The specification in short

| Item | Value | Where |
|---|---|---|
| Line rate / width | 32 GT/s, x64, full duplex | Tables 2, 4 |
| Raw / effective rate per channel | 256 GB/s / 192 GB/s (75 %) | Table 2 |
| Stack | 16 channels, up to 16 dies high, 512 GiB | Tables 3, 4 |
| Protocol | HBF Profile of AXI over UCIe (AoU) v0.8, UCIe Format 6 with 256B flits | 5.1.1, chapter 6 |
| AXI | 1, 2 or 4 ports. Data 512b, ID 14b, address 36b, USER 9b | 5.1.2.3, Table 10 |
| Reads | 64 B to 4 KiB, must not cross a 4 KiB page boundary | 4.1 |
| Writes | In units of 4 KiB, only in sequence within a NAND block | 5.4.1 |
| Banks | 2 cache buffers each. Reads of the same bank are served in order | 5.3.1 |
| Outstanding commands | At most 16,384 per channel (largest value of the register) | 5.9.2.1 |
| Data retention | 24 hours at 85 °C with the power on. Rewriting is the job of the host | Table 33, 11.5 |
| Temperature | Tj 0 to 105 °C. IO stops in the Severe stage | 9.1, 9.2 |
| Bumps / size | 45 µm in the UCIe area, about 16 × 10.975 mm (tolerance TBD) | chapter 10 |

**Not in the specification:** tR, program time (tPROG), erase time (tERASE), power, write endurance, NAND block size, channel bandwidth of the core dies (the NAND dies of the stack).

## 3. What this means for the design

| Item | Calculation | Design decision |
|---|---|---|
| Data on the way | 6.5 MB per stack at tR 2 µs, 12.6 MB at 4 µs | 16 MiB of page buffers per stack on the NPU side |
| 64 B commands | 16,384 of them keep the top speed only up to a latency of 5.46 µs | Use **4 KiB bursts** |
| Random pages | If the queue of a channel is short, reads meet at the same bank and slow down | Send at most 2 pages to each plane, and read in a fixed order |
| Rewriting every 24 hours | 6.4 MB/s per stack on average | A small load for the read bandwidth. 10 years make 3,650 rewrites, which must be compared with the write endurance |
| Read disturb | If every step reads all experts, blocks must be rewritten far more often than every 24 hours | Count the reads of every block, and take turns among the blocks when rewriting ([npu_hbf_design.md](npu_hbf_design.md), section 10) |
| Read power at full speed | 197 W at 8 pJ/bit, 74 to 737 W at the 3 to 30 pJ/bit that other papers use | A function that slows down with rising temperature is built in from the start |

## 4. State of the implementation

The host side is the read lane of the compute die ([npu_hbf_design.md](npu_hbf_design.md), section 7). The base die is a circuit of our own, too. On 26 December 2026 it stands like this:

- **Written in RTL:** 16 channels with read path, error correction, write path, block management, registers and logs, start-up and heat control, the part that is always on, and the UCIe link down to the adapter (section 5).
- **Passed on 26 December:** the complete base die with all 16 real channels at once, at small sizes and with short flash times. 55.7 MB were written, 47.3 MB read back and compared, none wrong, while three channels were reset. A generator of traffic plays the compute die.
- **Under way:** most of the planted faults, a register stage each for the two connections between blocks that are too slow for 1 GHz, and the layouts. The circuits of a channel are frozen: only wrong data or a dead channel may change them.
- **Not started:** test port (IEEE 1500), self test, spare vertical connections.
- **Put aside:** the UCIe PHY. A model takes its place.

Where to read on:

- [block_status.md](../docs/block_status.md) shows the state of every block, from the package down to the hard macros.
- [hbf_base_die.md](hbf_base_die.md) explains what the blocks do, and gives their area and clock.
- [hbf_spec_coverage.md](hbf_spec_coverage.md) lists 50 requirements of the specification, each with the module that should meet it and the state of its tests.
- [REVIEW.md](../REVIEW.md), section 2, names the files and the stored results of every block, on the NPU side as well.

## 5. The UCIe link

NPU and HBF are connected only through UCIe. To reach the speed of SG3, **one stack needs 16 UCIe-A x64 modules** (specification, Table 4, 5.1.2.1 to 5.1.2.3).

| Grade | Modules | Lane rate | Raw / effective per module | Effective per stack |
|---|---|---|---|---|
| SG1 | 8 | 8 GT/s | 64 / 48 GB/s | 0.384 TB/s |
| SG2 | 16 | 16 GT/s | 128 / 96 GB/s | 1.536 TB/s |
| **SG3** | **16** | **32 GT/s** | **256 / 192 GB/s** | **3.072 TB/s** |

- One module serves one host channel, and every channel owns a fixed 1/16 of the capacity (5.1.1, 4.2). Fewer modules therefore mean not only less speed but also less capacity that can be read.
- The NPU side has the same number of modules, facing those of HBF: 64 for 4 HBF stacks.
- A module is 388.8 µm wide ([2510.06513](https://arxiv.org/abs/2510.06513)). The bump map of the specification (chapter 10) puts the 16 in four groups of four along one 10.975 mm edge of the base die, where they take 9.4 mm. The modules of the compute die must stand opposite. The bumps on both sides must be no more than 2 mm apart (5.1.1), so HBF sits right beside the compute die.

**Measured with 16 modules running together.** Every module had 4 read lanes and a link circuit on the NPU side and a link circuit on the base die side, and all of them read at the same time. The circuits are RTL. The NAND (128 planes per channel) is a model and, in this run, so are the adapter and the PHY of UCIe. All values read were compared.

| Modules | Lane rate | tR | Stack read (measured) | Effective rate of the specification | One module: slowest to fastest |
|---|---|---|---|---|---|
| 16 (SG3) | 32 GT/s | 2 µs | **3.48 TB/s** | 3.07 TB/s | 217 to 218 GB/s |
| 16 (SG3) | 32 GT/s | 3 µs | **2.79 TB/s** | 3.07 TB/s | 174 to 174 GB/s |
| 12 | 32 GT/s | 2 µs | **2.61 TB/s** | 2.30 TB/s | 217 to 218 GB/s |
| 8 | 32 GT/s | 2 µs | **1.74 TB/s** | 1.54 TB/s | 217 to 218 GB/s |
| 16 (SG2) | 16 GT/s | 2 µs | **1.76 TB/s** | 1.54 TB/s | 110 to 110 GB/s |
| 8 (SG1) | 8 GT/s | 2 µs | **0.39 TB/s** | 0.38 TB/s | 48 to 49 GB/s |

- A link that only reads can carry 219.4 of the raw 256 GB/s. That is 85.7 %, more than the effective 75 % of the specification. So the stack exceeds the specified speed at tR 2 µs, and at 3 µs the NAND sets the speed.
- The other calculations in this repository stay within the effective rate of the specification, 192 GB/s per module.

### The link circuit

A module has three layers. The adapter is the same circuit on both dies. The protocol layer has an end of its own on each: `hbf_link_dev` on the base die, `npu_link_host` on the compute die.

| Layer | What it does | Implementation |
|---|---|---|
| Protocol | Packs the 5 AXI channels into units of 256 bytes (flits) | Our own circuit, `rtl/link/`; only the start of the link uses parts of [Tenstorrent's open AoU core](https://github.com/tenstorrent/tt-oca-harness-aou) (Apache-2.0) |
| Adapter | Fills in the header and CRC of every flit, and sends damaged flits again | Our own circuit, `rtl/ucie/ucie_adapter*.sv` |
| PHY | Spreads the bytes over 64 lanes, scrambles them and drives the wires. Link training, lane alignment, replacement of faulty lanes | A model with delay, bit errors and lost flits |

**Read speed of one module** with protocol layer and adapter as circuits (1 GHz, 11 cycles one way from protocol layer to protocol layer, no limit from the NAND, `results/ucie_adapter_link_bandwidth.json`; measured with the first version, which had the open core on both dies. Without the adapter, today's end on the base die gives the same 219.4 GB/s, `results/link_bw.json`)

| Condition | Read |
|---|---|
| 4 KiB bursts, 4 AXI ports | 219.4 GB/s (85.7 % of raw) |
| Single reads of 64 bytes | 128.0 GB/s |
| 2 / 5 / 10 % writes mixed in | 219.4 GB/s plus 5.2 / 13.0 / 23.4 GB/s of writes |
| One flit in 1,000 / in 200 damaged or lost | 210.0 / 181.0 GB/s, no data lost |
| 20 / 30 / 40 cycles one way instead of 11 | 219.4 / 212.8 / 159.7 GB/s |

- Reads must always go out as 4 KiB bursts. With reads of 64 bytes, the link does not reach the specified speed.
- On an idle link, a read takes 44 cycles longer than without the link. 22 of these are the way between the dies and back. That is little compared with the 2,000 to 3,000 cycles of a NAND read.
- Longer ways need larger buffers. The adapter holds 64 flits for repeats, which is enough up to 27 cycles one way. In the protocol layer, every port needs room for `24 × delay one way + 158` units of 5 bytes for the data it reads.

**Differences from the specification.** Like the open core, our protocol layer follows the Basic Profile of AoU. It lacks what the HBF Profile adds: synchronization messages, error messages and forwarding of `irq`. The 14-bit ID and the 9-bit USER travel in unused bits of the flits. So the present circuit works only if both ends are ours. Connecting it to another company's base die takes Appendix D of AoU 0.8, which could not be found in public sources.

### The adapter

The adapter stands between the protocol layer and the PHY. It makes sure that every flit reaches the other die exactly once, undamaged and in order.

- **Check sums.** Of the 256 bytes of a flit, 250 belong to the protocol layer. The adapter fills in the other six: a header of 2 bytes, and a check sum (CRC) of 2 bytes for each half.
- **Numbers.** Flits are numbered from 1 to 255, over and over. The header has room for one number only: that of the flit itself, or that of the last good flit from the other side. A flit that vanishes without a trace could therefore go unnoticed. That is why our adapter also includes the number of each flit in its check sums. This is our own addition to UCIe, and the two dies agree on it when the link starts. With plain UCIe flits, all 20 test runs with lost flits and all 20 with doubled flits let wrong data through; with the added number, none did.
- **Repeats.** The receiver passes a flit on at once and takes it back one cycle later if a check sum or the number is wrong. Then it asks for a repeat. The sender keeps up to 64 flits and sends everything after the last good one again. If this request is lost as well, a timer starts the repeat. If repeating does not help, the link is trained once more, and after that it reports an error.
- **Speed.** The two adapters add 3 cycles to the delay from one die to the other. One flit gets through in every cycle as long as PHY and wires take no more than 24 cycles one way. Beyond that, the buffer of 64 flits is too small.
- **How often.** At a bit error rate of 10⁻¹⁵, a module has to repeat flits about once every 8 minutes in each direction (calculated).

**Tests.** 93 tests pass: 45 with two adapters facing each other, 36 with the protocol layer on top, 12 for the speed. They damage, lose and double flits, and reset or retrain the link at any moment. The tests found 91 of 91 planted faults. With other random start values of the registers (`SEED=1` to `7`), one or two of the 45 fail in each run (repeat of 2 January 2027); the cause is being looked for, see [HANDOVER.md](HANDOVER.md), section 6.

**Area and clock.** After synthesis for 7 nm, without wires, an adapter takes 7,871 µm² and reaches 1,277 MHz in the typical corner. The buffer for repeats, a RAM of 130 kbit, comes on top.

**Not checked yet.** The layout of the header, the rules for the numbers and the polynomial of the CRC were written from memory and have not been compared with the text of the UCIe specification. They all stand in one file, `rtl/ucie/ucie_adapter_pkg.sv`, where they can be corrected. The power-saving states L1 and L2, LinkReset, LinkDisable and tests of the link during operation are not built.

### The PHY

The PHY is put aside for now. In all runs, a model takes its place: it delays the flits and damages or loses some of them. Its digital part was begun (spreading the bytes over 64 lanes, scrambling, link training, replacing faulty lanes); the unfinished files are `ucie_logphy*.sv`, `ucie_phy_pkg.sv` and `ucie_sideband_*.sv` in `rtl/ucie/`. The analog transceivers are not designed.

## 6. Open questions

**For the vendors (in order of priority)**
1. Typical and maximum tR, the number of planes per channel that can be read at the same time, and the time it takes to read on within the same block
2. Power during sustained reads at SG3, and the throttling temperature
3. Channel bandwidth of the core dies: whether they sustain 192 GB/s at SG3, and whether they accept overlapping commands
4. tPROG, tERASE, block size, write endurance, read disturb limit
5. Support for burst reads (BCS), and whether a burst counts as one in the maximum number of outstanding commands (MOCS)
6. Whether the 36-bit ARADDR counts in bytes or in units of 64 bytes. The RTL assumes bytes

**Where the specification disagrees with itself**

| What | Where |
|---|---|
| Effective bandwidth per channel of 192 GB/s and of 188 GB/s (3,072 and 3,008 per stack) | Table 2, 5.1.2.3 |
| 16 banks per channel and 64 (16 banks × 4 dies) | Table 3, 4.6 |
| 3.072 TiB/s and 3.072 TB/s | 4.1, Table 4 |
| The Batch Read bit is ARUSER[2] and "user bit 0". ARUSER[5:2] is also marked as Reserved | Table 8, 5.3.2.2 |
| The text refers to BUCC.SNAU, a field for the number of AXI ports, but BUCC does not define it | 5.9.2.8, 5.9.2.3 |
| 3 interleaving options and 4 | 4.6.1 |

The specification says that v1.0 will settle the tolerances of the dimensions and that the next revision will also change the bump map (chapter 10). Until then, the bump layout stays open.

## Sources

- [OCP HBF specification v0.7.0](https://www.opencompute.org/documents/ocp-hbf-architecture-specification-v0-7-0-final-pdf/)
- [Tenstorrent AoU RTL](https://github.com/tenstorrent/tt-oca-harness-aou): an open implementation of AXI over UCIe
- [SK hynix America, 2612.04793](https://arxiv.org/abs/2612.04793) · [HyPAIC, 2611.04144](https://arxiv.org/abs/2611.04144) · [HBFound, 2612.39128](https://arxiv.org/abs/2612.39128) · [KFC, 2612.15049](https://arxiv.org/abs/2612.15049) · [HBFetch, 2612.17137](https://arxiv.org/abs/2612.17137): read times and numbers of planes, assumed or measured
- [FlashAccel, 2607.10186](https://arxiv.org/abs/2607.10186): read energy of 8 pJ/bit, measured on another flash chip. The papers behind 3 to 30 pJ/bit are in [heat.md](heat.md)
