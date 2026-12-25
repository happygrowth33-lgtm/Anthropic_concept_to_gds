# Channel strip of the HBF base die: floor plan version 2

`channel.py` is the source; it writes `channel.json`, `pins/<block>.txt`, `channel.svg/.png` and the tables below and checks overlaps, windows of pins and cuts
(limit 60 %). Strip = `hbf_base_die_ch` with STAGES = 0, 643.68 x 2,488.32 um, origin at the lower left corner, core dies at the bottom, UCIe at the top. All blocks
stand unturned (R0) on multiples of 0.432 um. State: sizes of the blocks are plans from synthesis and memory outlines, not finished layouts.

<!-- blocks -->
| block | x | y | width x height | level | engineer | what |
|---|---|---|---|---|---|---|
| ucie_adapter_wrap | 0.864 | 2395.008 | 435.456 x 86.4 | 2 | host | UCIe adapter with its retry memories |
| hbf_link_dev | 0.864 | 2092.608 | 627.264 x 293.76 | 2 | link | AXI over UCIe |
| hbf_route | 0.864 | 2039.04 | 627.264 x 45.36 | 1 | host | distributes the four AXI ports |
| hbf_rd_core | 0.864 | 129.6 | 430.272 x 1900.8 | 2 | read | read path with page buffers and error correction |
| hbf_wr_ctl | 432.864 | 1788.48 | 190.08 x 241.92 | 2 | write | write path: wr_in, wr_dir, wr_ans and their tables |
| hbf_mgt | 432.864 | 1641.6 | 146.88 x 95.04 | 2 | host | csr + log + memory of the log + therm |
| hbf_blk | 432.864 | 1114.56 | 146.88 x 518.4 | 2 | write | block management with its tables |
| hbf_boot | 432.864 | 941.76 | 146.88 x 164.16 | 1 | host | start-up and saved tables, bch_dec_seq (folded), bch_enc |
| hbf_dat | 432.864 | 129.6 | 209.952 x 803.52 | 2 | write | hbf_wr_dat (data memories, wr_ld, wr_fw, wr_pln) + hbf_cmd + hbf_boot_dat; a clock passes through |
<!-- /blocks -->

Between them flat cells: top right beside the adapter (hbf_sbreg, hbf_base_die_fdi, crossings to refclk, link events, gate), the **spine** at the right edge
(x 580 to 643: registers of the long ways, trunk of the clock; it goes on beside hbf_wr_ctl, hbf_route and hbf_link_dev, 15 to 20 um wide). The zone at the
bottom, 129.6 um high, holds only wires and repeaters: no clock wire can pass hbf_rd_core and hbf_dat, so no flip-flop may stand there.

**Why this way.** Only 1.7 um remain between the two columns, and over a finished core no other wire can pass. So (1) reads leave hbf_link_dev and hbf_route on the left,
writes on the right, straight down into hbf_rd_core and hbf_wr_ctl; (2) the write path is cut into control at the top and data at the bottom, where its data go to the
read path (fw_*, 1,041 wires) and to the core dies (1,152), together with hbf_cmd and the wide register of hbf_boot in one core, hbf_dat; (3) csr, log and heat control are one block, their 1,100 wires stay inside; (4) hbf_boot
sends its data through a narrow link and reads through the registers of hbf_rd_core, 72 bits at a time.

**Pins.** Top and bottom edges on M5 (part of the write data on M3), left and right on M4, nothing on M6 or M7. Two blocks that face each other use the same window and the
same order, so the wires run straight. `pins/<block>.txt` holds the windows in the format of `flow/pins_window.tcl`
(edge, layer, from, to, ports; put it with the final names into `flow/pins/<block>.txt`, set `IO_CONSTRAINTS =` and `POST_PDN_TCL = /proj/flow/pins_window.tcl`).

**Power.** Pins of the strip: M8 straps, horizontal, 0.48 um wide, one every 2.16 um (VDD, VSS in turns); they feed the M7 stripes of the level-2 blocks, and through
M7 and M6 the M5 stripes of the level-1 blocks and the flat cells. Straps of the die on M9 cross them. (Plan, the trial of the strip fixes it.)

**Clock.** lclk enters at the top edge at x = 634, runs down the spine and reaches every block at its edge towards the spine; hbf_rd_core gets it in the middle of its right edge
(M6, y = 980.6 of the block) through the gap between hbf_boot and hbf_blk. The clock for the registers below the strip passes hbf_dat as an ordinary wire (ck_th) and leaves as
`pins_clk`, early enough for the tree of the block below; `pins_rst_n` comes out of a register of hbf_dat. refclk stays in the top zone.

## Wires through the narrow places
Usable tracks per um (assumption: pitch less power straps): M3 22, M4 and M5 19, M6 and M7 13.

<!-- cuts -->
| cut | um | layers | wires | used |
|---|---|---|---|---|
| adapter / link, over the width of the adapter | 436 | M5 | 4,119 | 49% |
| link / route | 627 | M3 M5 | 4,888 | 19% |
| route / hbf_rd_core | 430 | M5 | 2,440 | 30% |
| route / hbf_wr_ctl | 190 | M3 M5 | 2,448 | 31% |
| spine beside link and route (x 628.6 .. 643.2) | 15 | M5 M7 | 236 | 50% |
| spine beside hbf_wr_ctl (x 623.4 .. 643.2) | 20 | M5 M7 | 366 | 57% |
| turn under hbf_wr_ctl (y 1737 .. 1788) | 51 | M4 M6 | 800 | 49% |
| spine beside hbf_mgt (x 580.2 .. 643.2) | 63 | M5 M7 | 743 | 37% |
| spine beside hbf_blk | 63 | M5 M7 | 906 | 45% |
| spine beside hbf_boot | 63 | M5 M7 | 872 | 43% |
| hbf_rd_core / hbf_dat (y 140 .. 380) | 240 | M4 | 1,426 | 31% |
| bottom zone at x = 432 (y 3 .. 127) | 124 | M4 M6 | 1,850 | 46% |
| bottom zone, left half, up and down | 320 | M5 | 2,560 | 42% |
| bottom zone, right half, up and down | 320 | M5 | 2,560 | 42% |
<!-- /cuts -->

## Long ways
<!-- ways -->
| from | to | um | registers between the two at the pins | what |
|---|---|---|---|---|
| hbf_sbreg (top zone) | hbf_mgt | 830 | 1 | sb_*, ao_*, lk_*, single bits |
| hbf_route | hbf_mgt | 480 | 0 | serial link of the registers (any number of registers may be added) |
| hbf_wr_ctl | hbf_dat | 915 | 1 | cd_*, dc_* (hbf_wr_way) |
| hbf_rd_core | hbf_mgt | 150 | 0 | cfg_*, pe_* |
| hbf_rd_core | hbf_blk | 350 | 0 | ue_* |
| hbf_rd_core | hbf_blk and back | 350 | 3 | look-ups lk_*: 1 for the question, 2 for the answer, which hbf_rd_core awaits after 4 cycles at its pins |
| hbf_rd_core | hbf_wr_ctl and back | 30 | 0 | look-ups pw_*: the same 4 cycles, its three registers are inside hbf_wr_ctl |
| gate of the strip | pins of the ports | 630 | 0 | 8 copies of the gate register, one at every group of pins between hbf_link_dev and hbf_route |
| hbf_mgt | hbf_boot | 640 | 1 | settings, state, events |
| hbf_mgt | hbf_dat | 790 | 1 | we_*, st_*, cfg_max_* |
| hbf_blk | hbf_dat | 360 | 0 | mp_*, mr_phys, ev_*, er_*, ed_* |
| hbf_boot | hbf_dat | 50 | 0 | narrow link, lp_* |
| hbf_dat, bottom | pins of channel 0 | 540 | 0 | ni_data, nc_*, nd_*: repeaters, no register possible |
| pins of channel 1 | hbf_rd_core, bottom | 250 | 0 | read data: repeaters |
| hbf_rd_core, bottom | hbf_dat, bottom | 330 | 0 | commands of the reads, np_idle_o |
<!-- /ways -->

Every signal of a level-2 block comes from a register and goes into one at its pins (200 ps are left for the way outside).
