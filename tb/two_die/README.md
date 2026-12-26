# Both dies of one flash stack in one simulation

```
python tb/two_die/run.py small                                  # all tests with small core dies
TESTCASE=cold_start_and_layers SEED=3 REUSE=1 python tb/two_die/run.py small
python tb/two_die/run.py faults                                 # 22 planted faults, each has to be found
EXPERTS=6 LAYERS=3 SKIP=1 python tb/two_die/run.py speed        # 128 planes, 2,000 ns for a page
```
What passed is kept in `results/two_die_tests.json` and `results/two_die_faults.json`.

| Part | Here |
|---|---|
| compute die | real: `expert_engine` (dispatcher, sums) with two strips `npu_flash_end` + `npu_strip`, which is what `npu_channel` is made of: read lanes, `npu_link_host`, adapter, registers of the link and their chain, staging through HBM, tiles, SwiGLU |
| base die | real: `hbf_base_die`, everything from the pins of the PHY to the pins of the core dies |
| between them | a model of the two PHYs and the wires (`phy_two.sv`, made from `tb/hbf_die/phy_model.sv`); each die has its own clock, same frequency, any phase, jitter |
| core dies, HBM | models: `tb/hbf_boot/nand_full.sv`, `tb/hbm_model.sv` |
| control processor, host | the test: chain of the link's registers of the compute die, sideband behind it, pins and supplies of the base die |
| activations, choices, pick-up of the sums | `tb/engine/tb_engine.sv`, as in the tests of the engine alone |

`strip.sv` takes the place of `eng_channel` in `expert_engine` and has its port list; the way to HBM and the chains go through, the AXI port of the flash ends in nothing, and the
wires to the PHY are reached from `tb_two.sv`. No circuit in `rtl/` holds `npu_channel`.

## How the weights get into the flash
The compute die cannot write: `npu_rd_core` holds the write wires of the four lanes at 0, and no port of `npu_channel` leads to them. `flash_side.sv` drives these four bundles of wires from the bench, with the
format of `npu_host_wr`. From there on all is real: packing, credits, link, error correction, programming, answers. So the way through both dies is tested, a sender is missing.

## Sizes
| | small | speed | product | Why it does no harm, or what it hides |
|---|---|---|---|---|
| channels, `NCH` | 2 | 2 | 16 | the channels of the base die share only the always-on part; on the compute die the chains are 8 times shorter: that is `tb/engine` with 16 channels |
| planes, `PL_LG` | 4 | 7 | 7 | the lanes always count 32 planes each (`BANK_LG` cannot be set from `npu_flash_end`): with 4 real ones they ask for more than two pages of a plane at a time, the base die holds the rest back |
| pages of a block, blocks of a plane | 16, 4 | 256, 2 | 1024, 64 | of the 35 address bits of a channel 22 are used in the small test, 28 in the speed test: a fault in the upper ones is not seen here |
| spare blocks, `SPARES` | 2 | 1 | 4 | no block becomes bad here: `tb/hbf_boot`, `tb/hbf_blk` |
| registers to the core dies, `STAGES` | 0 | 0 | 4 | 8 ns more for a page: `tb/hbf_die/run.py whole` |
| time limits (`T_ANSWER`, `T_DRAIN`, `SB_*`, `BOOT_LIMIT`) | shorter | shorter | full | they end waits that do not come up here, except the four `SB_*` after a lost link: the times after a loss are too good by them |
| rows of a tile, `ROWS` | 4 | 32 | 32 | arithmetic of the full tile: `tb/run.py`, `tb/npu` |
| HBM ring, `HA_W`; its latency store `HAD_W` | 13, 15 | 20, 24 | 20, 24 | |
| spaces and FIFOs of the engine | small | product | product | |
| arithmetic | real | none | real | speed runs look at the time and at every word from the flash, not at the sums |
