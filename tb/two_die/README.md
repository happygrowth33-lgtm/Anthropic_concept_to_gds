# Both dies of one flash stack in one simulation

```
python tb/two_die/run.py small                                  # all tests with small core dies and real arithmetic
TESTCASE=cold_start_and_layers SEED=3 REUSE=1 python tb/two_die/run.py small
python tb/two_die/run.py faults                                 # 22 planted faults; number 12 is not found yet, see below
EXPERTS=6 LAYERS=3 SKIP=1 python tb/two_die/run.py speed        # 128 planes, 2,000 ns for a page, no arithmetic
python tb/two_die/run.py lint speed NCH=4 BLK_LG=10 LB_W=6 SPARES=4 STAGES=4        # both dies in the size of the product: do the widths fit?
```
What passed, and what the tests said: `results/two_die_tests.json`, `results/two_die_faults.json`.

**Fault 12 is not found**, and the run of `faults` ends as failed until it is. It lets a flit pass whose second half has a wrong check sum. The model of the PHY
(`tb/hbf_die/phy_model.sv`) damages the first half of every flit that it damages, so the check of the first half always refuses the flit already. The circuit is not in
doubt: `tb/ucie/adapter` turns each of the 2,048 bits of a flit once and finds the same fault. The model has to choose any quarter of a flit to begin with.
The other 21 are found. Numbers 20 and 21 have no row in `results/two_die_faults.json`: they were played before the results were kept in a file; `FAULT=20-21` adds them.

**`speed`, 26 December 2026: 217.0 GB/s per channel through both dies**, 107.0 µs per layer (M4, 3 layers of 6 experts, layers 1 and 2 count; 98.9 % of the 219.4 GB/s that the link carries).
1,095,532 words per channel compared, none wrong, no page lost; one random start. The second engineer ran it with the order of `test_two_speed.py` as it stands now: layers only after both dies are up. Before, the bench
ordered them while the compute die left its reset, and the run stood still for ever: the end of the link says "ready" in its reset and forgets what it takes. Tiles, SwiGLU and HBM are stand-ins with the timing of the originals,
so no sum is compared; no wrong cells, no damaged flits. The contents of the flash repeat every 256 pages: a page from a wrong block would not be noticed.
Do not compare it with the 191 GB/s of the same load in `results/engine_speed.json`: the flash model there is set to 192 GB/s.

| Part | Here |
|---|---|
| compute die | real: `expert_engine` (dispatcher, sums) with a strip per channel. The strip is `npu_flash_end` and `npu_strip`, joined as in `npu_channel`: read lanes, end of the link, adapter, registers of the link and their chain, staging through HBM, tiles, SwiGLU |
| base die | real: `hbf_base_die`, everything from the pins of the PHYs to the pins of the core dies |
| between them | a model of the PHYs and the wires (`phy_two.sv`, made from `tb/hbf_die/phy_model.sv`). Each die has its own clock: same frequency, any phase, jitter |
| core dies, HBM | models: `tb/hbf_boot/nand_full.sv`, `tb/hbm_model.sv` |
| control processor, host | the test: chain of the link's registers of the compute die, the sideband behind it, pins and supplies of the base die |
| activations, choices, sums | `tb/engine/tb_engine.sv`, as in the tests of the engine alone |

`strip.sv` takes the place of `eng_channel` in `expert_engine`, with the same ports. The way to HBM and the chains go through it, the AXI port of the flash is dead, and `tb_two.sv`
reaches the wires to the PHY by name, because no circuit in `rtl/` holds `npu_channel` or has its ports.

## How the weights get into the flash
The compute die cannot write: `npu_rd_core` holds the write wires of its four lanes at 0, and no port of `npu_channel` leads to them. `flash_side.sv` drives these four bundles from the
bench, in the form that `npu_host_wr` expects. From there on all is real: packing, credits, link, order of the pages, error correction, programming, answers. A sender is missing, not a way.

## Tests
| Test | What happens |
|---|---|
| `cold_start_and_layers` | no supply on either die; both come up in any order; links; READY; the firmware's settings over the sideband; 360 pages per channel written; three layers of six experts, each fed with the sums of the one before; every sum and every word from the lanes compared |
| `layers_with_errors` | the same with one flit of a hundred damaged both ways, wrong cells, moved read levels, waits at every door, links trained anew |
| `link_lost_under_reads` | a LinkError on one channel in the middle of a layer. The interrupt comes at both ends; the link comes back; the lanes wait for ever (HANDOVER.md, section 6); after a reset of the whole engine the layers are repeated and right. With `PATCH=reviews/later_findings/lost_link/proposal.patch` the layer ought to go on by itself; that patch has been tried in `tb/npu` and `reviews/later_findings/lost_link` only, not yet with both dies |
| `channel_reset_under_reads` | the same after a BUCR of type 10 for one channel |
| `faults` | one cold start, then the simulation forks itself for every fault of `faults.py`; the scenes of the other tests have to see it. Each scene has to pass without a fault first. What has been played is saved after every fault |
| `speed` | the load of `tb/engine/test_speed.py` with both dies in the place of its flash model |

## Sizes
| | small | speed | product | Why it does no harm, or what it hides |
|---|---|---|---|---|
| channels, `NCH` | 2 | 2 | 16 | in the base die the channels share the always-on part only; on the compute die the chains are 8 times shorter: `tb/engine` runs them with 16 |
| planes, `PL_LG` | 4 | 7 | 7 | the lanes always count 32 planes each (`npu_flash_end` does not hand `BANK_LG` on). With 4 real ones they ask for more than two pages of a plane at a time; the base die lets them wait |
| pages of a block, blocks of a plane | 16, 4 | 256, 4 | 1024, 64 | of the 35 address bits of a channel 21 change in the small test and 27 in the speed test (the sizes would allow 22 and 29), and 21 and 20 of them are checked: a fault in the upper ones is not seen here |
| spare blocks, `SPARES` | 2 | 1 | 4 | no block becomes bad here: `tb/hbf_boot`, `tb/hbf_blk` |
| registers to the core dies, `STAGES` | 0 | 0 | 4 | 8 ns more for a page: `tb/hbf_die/run.py whole` |
| limits of `hbf_rst`, `hbf_aon`, sideband | shorter | shorter | full | a limit ends only a wait for something that has got lost. The times after a lost link hold only if no message of the sideband gets lost |
| rows of a tile, `ROWS` | 4 | 32 | 32 | full tiles: `tb/run.py`, `tb/npu` |
| HBM ring `HA_W`, its latency store `HAD_W` | 13, 15 | 20, 24 | 20, 24 | |
| `XA_W`, `PART_LG`, `FIFO_LG`, `BUF_LG` | 9, 5, 7, 3 | 12, 7, 9, 5 | 12, 7, 9, 5 | |
| arithmetic | real | none | real | speed runs compare every word from the flash, not the sums |

## What it takes
| | Processor time | Memory |
|---|---|---|
| build of `small` | 11 to 12 minutes | 1.3 GB; 330 MB of disk, 20 MB of them stay |
| build of `faults` | 12 minutes | the same |
| one test with one seed | 3 to 4 minutes | 170 MB |
| build of `speed` | 6 minutes, after a first try that had been cut off half way with the same compiler cache | the same |
| a run of `speed` | 8 minutes | 90 MB |
| a run of `faults` | about 20 minutes | 170 MB, and as much again for each fault at a time (`JOBS`) |

## What no test here shows
`npu_channel` itself (its two parts are joined here as they are there), 16 channels on both dies, the registers to the core dies, the upper address bits, the limits in the size of the
product, blocks that become bad, full tiles with real arithmetic, a real PHY.
