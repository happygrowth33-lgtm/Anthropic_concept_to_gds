# Source lists of the board

Each list names files of the repository. `tools/prep.py OUT NAME [NAME ...]` copies them into a folder, applies
the patches of `patches/` to the copies and writes `OUT/files.f`, the reading order for the tool.

```bash
python fpga/kv260_glm/tools/prep.py /some/empty/folder n_slice ctl
python fpga/kv260_glm/tools/prep.py --check        # do all patches still fit?
```

| List | Top | Parameters for the board | Macros |
|---|---|---|---|
| `n_slice.f` | `m4_slice` | `ROWS=1 TILES=1 BANK_LG=2 SLOT_LG=2 XA_W=9 PART_LG=5 HA_W=13 FIFO_LG=5 TAG_W=8` | |
| `f_read.f` | `hbf_rd_core` | `PL_LG=4 BLK_LG=10 DEC_GAP=96 FPGA=1`, the rest as it is (`SCR=1`) | |
| `ctl.f` | `ctl_core` | `PKT=0 NSTK=1 RAM_LG=15 BANK_LG=2` | `FPGA_CLOCK_GATE` |
| | `ctl_mem` | `PKT=0 RAM_LG=15 ROM_FILE="<path>"` | |

`SYNTHESIS` has to be defined (Vivado does that by itself): it takes the assertions out. `HARD_MACROS`, `GATES`
and the `*_KIT_CELLS` macros must not be defined.

What a user of these blocks has to know:

- **`m4_slice`, `TILES=1`**: there is no tile B, so nothing may pass through HBM: `cfg_stage = 0`, `rj_valid = 0`.
  The tokens of a part (`tk_*`) may still come after its weights; the stream from flash then waits.
  In simulation an assertion reports a part that wants tile B; on the board it would wait for ever.
  With one row `x_row` is one bit wide and has to be 0.
- **`hbf_rd_core`, `DEC_GAP=96`**: the cells are asked for 128 bytes every 96 cycles at the earliest, per core-die
  channel, because a serial decoder takes 88 cycles and cannot hold the stream back. So **`nq_valid` has to
  follow `nd_valid` after a fixed number of cycles**, as the core dies of the product do. A bridge that plays the
  cells from DDR has to have the whole page in its latch before it reports `np_data`.
- **Order of pages with serial decoders**: pages for one port that lie in two groups of planes (`plane[1:0]`) can
  leave in another order than they came from the array (bench test `first_come`). The bytes are right. Inside one
  group of planes the order is kept.
- **`BLK_LG=10`** goes with the disk image (1,024 pages per block): the scrambler uses the page number in the block.
- **`FPGA=1`** of `hbf_rd_core` puts the tables of AXI IDs into block RAM and the four queues of answers into LUT RAM
  (`hbf_ram_bw`, `hbf_rd_port`). Timing at the ports is the same with 0 and 1, only the size differs.
- **`FPGA_CLOCK_GATE`**: the clock gate of the Ibex becomes the clock buffer `BUFGCE`. Its output is a second clock
  net of the same clock; Vivado has to time paths between the two (no false path). Without the macro a latch
  and a gate stand in the clock.

## Tests

Each ends with an exit code that is not 0 when something is wrong. `KIT_WORK` is the folder for builds and logs,
`verilator` and cocotb have to be in `PATH`.

| Command (`python fpga/kv260_glm/tb/patches/...`) | What it shows |
|---|---|
| `slice.py default`, `read.py default`, `ctl.py` | with default parameters a patched copy gives what the original gives |
| `sizes.py` | `SYNTHESIS` does not change the sizes of the read core any more, `HARD_MACROS` does |
| `ram_bw.py` | the block-RAM form of `hbf_ram_bw` against the original, random ports |
| `slice.py board` | one tile, one row: 8 experts of GLM-5.3-Flash, 1/16 each, bit-exact; one flipped weight bit is found |
| `read.py board`, `read.py board all` | 16 planes, serial decoders, `FPGA=1`: eight tests, or all 30 with longer limits (`first_come` has to fail) |
| `YOSYS=<yosys with slang> counts.py` | size of all lists; fails on a latch, on a memory in flip-flops, or when a size moves by more than 5 % |
