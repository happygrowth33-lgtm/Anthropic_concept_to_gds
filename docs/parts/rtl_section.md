<!-- Part of docs/npu_hbf_design.md, section 7. tools/filldoc.py puts it in. -->

One channel was written in synthesizable SystemVerilog. A stack consists of 16 such channels, the package of 4 stacks. The sign ═ marks a model.

```
 compute die                                                             HBF base die                       core dies
 router → expert lists → activations
                            ↓
 sums ← SwiGLU ← FP4 tiles A, B ← staging ← 4 read lanes ← UCIe module ═ UCIe module ← page buffers ← ECC ═ NAND cells
                                     ↕
         FP8 attention tile ← HBM4 controller ═ HBM4
```

**Compute die and link.** Area and maximum clock are for 7 nm in the typical corner. They were taken after synthesis, without wires and without RAM, unless “layout” stands behind them. A dash means that there is no value yet.

| Block | What it does | Folder | Area | Maximum clock |
|---|---|---|---|---|
| Read lane | Keeps 64 commands for 4 KiB pages in flight and puts the answers, which arrive out of order, in their place. Repeats reads that failed, and asks again later for pages that the base die cannot give yet | `rtl/hbf_rd_lane.sv` | {{lane.area}} (layout) | {{lane.clock}} (layout) |
| Weight staging circuit | Sends weights straight to the tile if their tokens are ready, and to the HBM ring if not. Weights that are used several times and experts pinned in HBM are also fetched here | `rtl/weight_stage.sv` | – | – |
| FP4 tile | Multiplies the weights by 32 tokens while they stream past. The sums are integers without any rounding. A tile has 4 lanes with 32 rows each; one row serves one token | `rtl/mac_tile_fp4.sv`, `rtl/pe_group_fp4.sv`, `rtl/pe_row_fp4.sv` | {{fp4.area}} per row (layout) | {{fp4.clock}} (row, layout) |
| Expert engine | Turns the choices of the router into a list for each expert, hands the activations out to the channels, and does everything up to SwiGLU and the sum per token. Runs with 4 channels if stand-ins without arithmetic take the place of the tiles, and with 2 channels of 4 rows with the real ones | `rtl/engine/` | – | – |
| SwiGLU, norm, block choice, routing | Five separate units for everything around the matrix products | `rtl/vec/` | {{vec.area}} per unit | {{vec.clock}} (slowest unit) |
| FP8 attention tile | 128 rows with 64 multipliers each. The same rows do matrix products and sparse attention (scores, softmax, sum of the values) | `rtl/attn/` | {{fp8.area}} per row (layout), {{attn.area}} for the logic of a whole tile | {{fp8.clock}} (row, layout), {{attn.clock}} (slowest part of the tile) |
| HBM4 controller | Drives 8 pseudo channels as a group and mixes writes and reads of the ring, reads for attention, and refresh | `rtl/hbm/` | – | – |
| UCIe protocol layer | Packs the AXI channels into flits and adds the ID and user bits that HBF requires. Our own circuit, with an end of its own for each die; only the start of the link and its registers use parts of the [open AXI over UCIe core](https://github.com/tenstorrent/tt-oca-harness-aou). Both ends must be ours | `rtl/link/` | – | – |
| UCIe adapter | Fills in the header and CRC of every 256-byte flit, and sends damaged flits again | `rtl/ucie/ucie_adapter*.sv` | {{adapter.area}} | {{adapter.clock}} |

The 7 nm layout of the read lane comes from the outside review and belongs to the circuit of 25 December, 05:34 UTC. Since then the lane has been cut into control and data path, and its rules for repeated reads were repaired.

**HBF base die.** It has grown far beyond the read path. [hbf_base_die.md](../hbf_base_die.md) explains what happens to a command and gives area and clock of the blocks. They are in `rtl/hbf/` and `rtl/hbf_ecc/`:

- **Read path** (`hbf_rd_*`): 4 AXI ports, 2 page buffers per plane, order of the NAND reads, reading again with shifted levels when a page cannot be corrected.
- **Error correction** (`bch_dec`, `bch_enc`): a BCH code for every 512 bits. It corrects up to 6 wrong bits and detects 7.
- **Write path** (`hbf_wr_*`): collects the pieces of a 4 KiB page, scrambles them, encodes them and has them programmed. The circuit is frozen, and its 46 tests pass.
- **Block management** (`hbf_blk*`, `hbf_cmd`): table of all blocks with 4 spare ones per plane, wear, count of the reads, and the command bus to the NAND dies.
- **Commands and registers** (`hbf_route*`, `hbf_csr*`, `hbf_log`): keeps data and administration commands apart, holds the registers and logs of the specification, raises the interrupt.
- **Start-up** (`hbf_boot*`): resets the NAND dies, finds bad blocks, and saves and restores the tables, also after a loss of power.
- **Heat** (`hbf_therm`): lets fewer reads through as the temperature rises.
- **Die level** (`hbf_base_die*`, `hbf_aon`, `hbf_rst`, `hbf_sbreg*`, `hbf_sync*`): 16 channels with a clock of their own each, the part that is always on, resets, registers over the UCIe sideband.

**The compute die and HBF are connected only through UCIe modules.** There is one module per channel, 16 per stack. A module consists of protocol layer, adapter and PHY, and both dies have the same number of them. [hbf_sg3_plan.md](../hbf_sg3_plan.md), section 5, describes the link.

Three things are models. The NAND cells imitate read time and bit errors, the HBM4 device the banks and timing rules, and the PHY of UCIe delay and bit errors. A PHY of our own was started and put aside; its unfinished files are in `rtl/ucie/`.

The on-die network and the control processors of the compute die are not started. Section 11 says what is planned.
