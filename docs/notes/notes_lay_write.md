> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Write path and block management (key write): notes on the layout

**Blocks.** Three level-2 cores (signals up to M7, M7 stripes as power pins) and one level-1 macro (M2 .. M5) inside hbf_wr_ctl:

| block | what is in it | outline um | memories |
|---|---|---|---|
| hbf_wr_ctl | hbf_wr_in, hbf_wr_ans, hbf_wr_dir as macro 130.896 x 70.2: collects pages, answers every command | 190.08 x 241.92 | 12 |
| hbf_dat | hbf_wr_dat (planes, loader with two encoders, forwarding, 8 data memories), hbf_cmd, hbf_boot_dat: stands above the core dies | 209.952 x 803.52 | 11 |
| hbf_blk | hbf_blk as in the repository, plus one register for the four settings | 146.88 x 518.4 | 15 |

**Commands** (`cd lay/write`)
- `python3 go.py sync` own copy of the RTL (`lay/rtl_write`) = repository + `patches/*.patch` + newest files of host and chan; a patch that no longer fits stops it.
  `mkpatch.sh` writes the patches against `base/`, the repository's files at the last sync: against the newest ones it would take back what an owner has changed since
- `python3 go.py all` sync, macro, cores: queues every layout whose sources, flow files or settings have changed; `--force` for everything
- `python3 go.py cores --early hbf_wr_ctl`: does not wait for hbf_wr_dir. The pins of the macro stand once for all in `flow/hbf_wr_dir_pins.tcl`, its model comes from the global
  routing of an earlier version (`early/`); placement and clock tree go on beside the routing of the macro. `python3 go.py swap` puts the finished macro in, then the core is routed
- `python3 go.py gates [core]` the tests of the RTL on the finished netlists at full size, RTL beside them, three planted faults (flow/gate_test.py)
- `python3 go.py synth` / `table`: every logic unit by itself, area and clock limit
- `sh wr_test.sh <log> write PL_LG=4 BLK_LG=3 LB_W=3` tests of the write path; `DAT=1` in front takes the parts of the layout (hbf_wr_ctl, hbf_dat)
- `python3 gl_pair.py <block> <run> <folder>`, then `DAT=1 GL=<folder> sh wr_test.sh ... PL_LG=7 BLK_LG=10 LB_W=6`: finished netlist beside its RTL, every output compared in every cycle
- `python3 place.py <block> <w> <h>` checks a placement of memories (`flow/<block>_place.txt`): overlaps, pins blocked, channels without a pair of power stripes
- `python3 try.py <run> cts <file>` / `cts_row.py <run>`: other arguments of the clock tree on a placement that is there, one line per trial
- `python3 queue.py` what the queue waits for: free and promised memory, next runs in line; `late.tcl`, `where.tcl`, `cross.tcl`, `slow_nets.tcl` (by `try.py <run> tcl`): late ends in groups,
  where cells stand, nets across a line, nets with slow edges on the routed layout
- `python3 stage2.py <run>` one line per step of a run (slack, skew, cells, wire); `sh paths.sh` the late paths of a step

**Changes of the RTL** (patches 10, 15, 20; files in `lay/rtl_write`): hbf_wr_core is cut in two parts that stand 1 mm apart: hbf_wr_ctl beside the ports, hbf_wr_dat above the core dies, with
registers on all ways between them (`hbf_wr_way.sv`). hbf_dat puts hbf_wr_dat, hbf_cmd and hbf_boot_dat (upper half of hbf_boot's data path) together. Cycles taken out of long paths: limit of
programs at a time one cycle earlier (hbf_wr_pln), pattern of the scrambler one cycle earlier (hbf_wr_ld), data memories read in three cycles, settings of hbf_blk through a register
(both the limit and the settings are in the repository now). Look-ups of the read path (pw_*): one register behind the pins of hbf_wr_ctl, two before the answer; the answer stands at the pins
4 cycles after the question (request of chan). hbf_dat: a second register for the answer of hbf_blk to a read of the host.
Longer answers cost no throughput: queues are as deep as the ways are long.

**Clock tree** (`flow/hbf_wr_cores_tree.mk`, `flow/hbf_wr_cores_pre_cts.tcl`). TritonCTS balances the number of ends, not the place: with registers at one end of a long core the last buffers of
empty corners get ends 100 to 400 um away over chains of repeaters. After the tree the hook (1) gives every end to the nearest last buffer, (2) cuts nets with slews over 100 ps into
groups, (3) gives each copied clock gate its own tie cell, (4) sets the latency of the neighbours' clock to the middle of the real tree, so that no IO_LATENCY has to be guessed.
Skew before any repair: hbf_dat 337 -> 162 ps, hbf_blk 175 -> 103, hbf_wr_ctl 113 -> 92; no clock pin above 160 ps.

**Registers at planned places** (`flow/hbf_wr_cores_regs.tcl`, `flow/hbf_dat_regs.txt`). The chain edge - register - register - logic is as long wherever the registers stand, so the placer left
the lower ends of queues half way up, between the memories 450 um above the logic that asks them in the same cycle (first try: 21 late ends in 7 groups, worst -278 ps). Those registers get fixed
places beside the logic during global placement; afterwards legaliser and repair may move them again.

**Traps**
- The sign-off sees routed wires up to 60 ps slower than global routing: SETUP_SLACK_MARGIN 60. Hold at FF is 20 ps worse than at TT: HOLD_SLACK_MARGIN 30.
- Slews: 13 pins of hbf_blk were over 320 ps after routing (worst 391), all on wires of 100 to 170 um without a repeater that global routing had taken for shorter than
  240 ps: SLEW_MARGIN 45 instead of 25.
- Global routing of hbf_dat: 712 wires fw_data come down over the first left memory to the left edge. With 25 % of the tracks held back 878 wires too many after 5 rounds, 416 after 10, stuck
  at 168 in one place of 20 x 20 um; with 15 % on M5 .. M7 (`flow/hbf_dat_pre_grt.tcl`, nothing but wires stands there) 72 after 5 rounds. `python3 cong.py <run>` prints this table.
- A yosys or OpenROAD container of our own gets no processor beside the queue unless it is started with --cpu-shares 16384.
- Channels of 4.3 um between memories: cells find no legal place there (DPL-0701); 8.6 um work.
- No second OpenROAD in the container of a run: it is killed at 1.5 times the memory asked for.
- Netlist in the simulator: registers behind a clock gate see the first reset only if it has an edge.
