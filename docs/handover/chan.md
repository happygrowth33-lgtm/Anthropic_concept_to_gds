# chan: the channel strip, module hbf_base_die_ch (16 of them make the base die)

All times UTC, 25 December 2026. Corners: TT 0.70 V 25 C, SS 0.63 V 100 C, FF 0.77 V 0 C. Aim: 1,000 ps at TT, hold met in all three.
"Trial" below = strip with models of cores, most of them not routed yet. **No strip has been routed, no strip has passed a sign-off, the channel does not reach 1 GHz yet.**

## 1. What I own
Circuits (equal to the common set, frozen since 20:40): `rtl/hbf/hbf_base_die_ch.sv` 561fb0ad, `rtl/hbf/hbf_channel.sv` 4172ebd8, `rtl/hbf/hbf_way.sv` f948a0b1.
Only for the layout: `rtl/lay/strip_boxes.sv` a68a0cc0 (the nine cores as empty modules, made by `lay/chan/stubs.sh` and `boxes.sh`).
Floor plan `lay/plan/channel.py` (source) -> channel.json, channel.md, channel.svg/.png, `lay/plan/pins/<core>.txt` (windows of pins every core has to keep).
Flow files `lay/flow/hbf_base_die_ch.*` and `hbf_base_die_ch_*`, `clock_plan.tcl`, `way_plan.tcl`, `dp_bands.tcl`, `sync_rules.tcl`, `sync_pairs.tcl`, `long_wires_rc.tcl`,
`pins/hbf_base_die_ch.txt`. Scripts `lay/chan/*.sh, *.py, *.tcl`, looks into a run `lay/chan/see/`, bench `lay/chan/bench/hbf_strip/`. Longer notes: `notes_lay_chan.md`.

## 2. How the channel is put together
Strip 643.68 x 2,488.32 um, core dies at the bottom, UCIe at the top, all cores unturned, x and y of the lower left corner in um:

| core | x | y | width x height | model at hand (`models/cores_2200.tar.gz`) | newer than the model |
|---|---|---|---|---|---|
| ucie_adapter_wrap | 0.864 | 2395.008 | 435.456 x 86.4 | clock tree, not routed | |
| hbf_link_dev | 0.864 | 2092.608 | 627.264 x 293.76 | clock tree (d19), not routed | |
| hbf_route | 0.864 | 2039.04 | 627.264 x 45.36 | clock tree, not routed | |
| hbf_rd_core | 0.864 | 129.6 | 430.272 x 1900.8 | clock tree (c2), not routed | c3, in global routing at 22:43, not measured |
| hbf_wr_ctl | 432.864 | 1788.48 | 190.08 x 241.92 | routed (v2), hold -11.3 ps at FF | v2_e1 routed, hold >= +6.8 ps in all corners; v3 routed, hold -2.4 at FF |
| hbf_mgt | 432.864 | 1641.6 | 146.88 x 95.04 | clock tree, not routed | |
| hbf_blk | 432.864 | 1114.56 | 146.88 x 518.4 | routed (v3), criteria of the timing met | |
| hbf_boot | 432.864 | 941.76 | 146.88 x 164.16 | clock tree, not routed | |
| hbf_dat | 432.864 | 129.6 | 209.952 x 803.52 | clock tree (v4), not routed | |

Between the cores stand only flat cells (75,346 in t5): sideband registers, crossings to refclk and reset chains at the top right; the "spine" at the right edge (x 580 to 643)
with the registers of the long ways and the trunk of the clock; the bottom zone (y 0 to 129.6) with wires and repeaters only, because no clock can get there except through
hbf_dat (ck_th -> pins_clk). Fullest cut 57 % of the tracks (limit 60 %). Power: M8 straps every 2.16 um feed the M7 stripes of the cores.
A core enters as LEF (outline, pins) + Liberty (timing with its own clock tree); its circuit is an empty box in the synthesis of the strip. The clock tree of the strip
(`clock_plan.tcl`) gives every core its edge so much earlier as its own tree is deep (`hbf_base_die_ch_depths.txt`, from `libsum.py -d`): registers tick about 1,783 ps after the pin.
`lay/chan/trial.sh <name>` picks for each core the best model there is: `chan/real` (routed, `freeze.sh`), else `chan/early` (clock tree, `early.sh`), else `chan/outl2` (outline).

## 3. State
**Best strip there is, also for the picture: run hbf_base_die_ch_asap7_1000_STAGES0_t5, stage clock tree (4_1_cts), not routed.** Trial t6 has no placement and no tree.
**Finished:** floor plan version 2, all checks of channel.py pass. Power grid of the strip alone: 266 KLayout rules, 0 violations. Synthesised netlist = RTL (yosys, sources of
12:33, not repeated since): 3,310 registers, 41,137 points proven, planted fault found. Netlist of trial t4 beside the RTL, cores as boxes with random outputs: 3 of 3 tests,
457 registers, 59,999 clocks, 0 differences; the sideband bus never moved in that run. The bench was extended for it at 21:18 and passes on the plain RTL; on a netlist it has
not run since: the step "read" of t5 ended "undecided", 0 tests, because it misses models of the hbf_sync_ff modules that the synthesis keeps. No fault planted with this bench yet.
**Trial t5** (hbf_dat, hbf_rd_core, hbf_boot were still older models or outlines): 0 placement violations, 33.8 mW (cells of the strip, TT, estimate).
*The 859 MHz path:* the flow measured 880 MHz at TT after the clock tree (set-up -136.6 ps); the table of `lay.py quick` multiplies by 0.977, the median loss of the finished blocks
from there to the end, and prints 859. The path is the reset register u_rst_link -> u_link/rst_n: it stands at the pin, but the reset tree inside hbf_link_dev needs about 925 ps.
It is no real limit: the link's own constraints allow the reset four cycles, the strip did not. Second: cd_v into hbf_dat, -7.3 ps.
**The clock of the complete channel, measured on t5's cells with the real pins of all nine cores, nothing repaired for them** (estimated wires; `see/out/t5r_TT.txt`, `_SS`, `_FF`):

| way between cores | TT ps | SS ps | FF ps |
|---|---|---|---|
| hbf_blk tb_ready -> hbf_boot | -257.1 | -857.4 | +83.7 |
| hbf_dat rc_ready -> hbf_rd_core nc_ready | -224.5 | -547.5 | -21.4 |
| hbf_rd_core nc_valid -> hbf_dat rc_valid | -199.6 | -596.0 | +11.6 |
| hbf_route f_r_ready -> hbf_rd_core r_ready | -79.8 | -639.5 | +225.4 |
| worst hold | -107.7 nq_data | -255.3 pe_page | -73.7 nq_data |

That is **795 MHz TT / 538 MHz SS / 979 MHz FF**; at TT and SS tb_ready sets it, at FF rc_ready. Between their own registers the cores reach 907 / 658 / 1,144 MHz, set by hbf_rd_core c2.
**What the next version (t6) changes,** all written: (1) the link's reset gets its four cycles; (2) all nine cores with their real pins; (3) hbf_rd_core counted with 850 ps depth;
(4) 60 / 40 ps more hold asked for at hbf_mgt, hbf_blk / hbf_rd_core; (5) load of the pins to the core dies 3 fF instead of 30 fF.
**t6 stopped at 22:00** right after the synthesis, while reading `hbf_base_die_ch.sdc` (exceptions inside a procedure, see traps). Repaired at 22:14; tested at 22:32 on t5's floor plan
with the flow's own read_sdc: the old file stops with the same message, the new one is read, both core resets have their four cycles (`see/out/sdc_try.txt`). t6 has NOT been run again.
**Open:** placement to sign-off of the strip with real cores, rule check with cells, LEF and Liberty of the strip for the die (`write_timing_model` stops with ORD-2018 on the strip,
cause not found; `see/model_why.tcl` + `model_gdb.sh` were meant to find it and have not run successfully), slew at the output ports (not checked), power of the whole strip.

## 4. Next steps in order
Measured cost of one trial to the clock tree: about 7 processor minutes, 1.6 GB (30 minutes on the shared machine). Global routing: not measured, 2.4 GB asked for.
0. On a new machine: put the root folder in place of @ROOT@ in my scripts (`grep -rl @ROOT@ lay/chan | xargs sed -i "s|@ROOT@|<folder that holds lay/>|g"`), copy the three circuits of
   section 1 to `lay/chan/rtl/`, unpack `models/cores_2200.tar.gz` into `lay/chan/early/` (the folders of hbf_blk and hbf_wr_ctl too; the GDS of the finished cores is not in it, `outl2/` holds empty boxes in its place).
1. From `lay/chan`: `./sync.sh; ./trial.sh t6 IO_LATENCY=1850 STOP=DETAIL_ROUTE QUICK_MEM=1600 -- --steps "synth finish" --prio 87 --mem 2400 --tag t6 --fresh`.
   STOP=DETAIL_ROUTE ends after global routing on purpose, the queue then shows failed:finish. Passed: 0 placement violations, set-up at TT >= 0, hold >= 0, `see/cong.py` without overflow.
2. `lay/chan/after.sh hbf_base_die_ch_asap7_1000_STAGES0_t6`: ways between the cores at TT, SS, FF and one number for the whole channel (1 GB, about 6 minutes; new, never used).
3. Decide the two handshakes, no repair of wires can close them. tb_ready is a sum over all requests of hbf_blk_eng (line 344): a register stage hbf_way_vr on tb_* costs one cycle in the
   start-up tables only. nc_valid/nc_ready needs about 1,210 ps per cycle whatever the clock skew: a stage hbf_way_vr between hbf_rd_core and hbf_dat costs one cycle of latency and no
   bandwidth (estimate, not simulated). Both change `hbf_channel.sv`, which is frozen: proposals, NOT built, NOT tested. Afterwards repeat the 33 channel tests.
4. When a core is routed and accepted: `lay/chan/freeze.sh` (its files to chan/real), then a new trial. When it has only a new clock tree (hbf_rd_core c3 next): `early.sh <core> <run> <TT|SS|FF>` (1 GB).
5. When all nine are routed: the same trial without STOP, prio 95, CLK_PORT=lclk, steps "synth finish abstract signoff gates picture"; then rule check, connectivity, `power.py <run>`.
6. Bench `tb/hbf_strip`: run on the newest netlist (queue step "read"), plant faults, only then into the common set.

## 5. Traps
- Never let a block's .sdc set short global names (`r`, `c`): the sign-off kept its folder in `r` and silently lost the extracted wires. A procedure is no way out: read_sdc stops at
  set_false_path / set_multicycle_path with braces inside one ("list element in braces followed by ]"). So: long names, here ch_*.
- The queue copies sources and flow files at `add`; models named by absolute path are read live. Do not replace `chan/trials/<name>` while its run works.
- The clock tree step skips nets behind a cell with source type TIMING and nets with a single sink: name them with `-clk_nets`.
- Repeaters: BUFx12f every 90 to 140 um is best (0.45 ps/um TT). The kit's wire resistance is 60 % too high for long wires: `long_wires_rc.tcl`, also in every look at timing.
- Hold loses 17 to 20 ps from global routing to extraction and 11 to 21 ps more at FF: HOLD_SLACK_MARGIN 40.
- The hold repair works at TT only. At SS delay cells slow down more (1.36) than the tree inside hbf_rd_core (1.30).
- Outlines hide what real pins need: they assumed 200 ps, real pins take up to 836 ps. Never quote the clock of a trial with outlines as the clock of the channel.
- Placement of the flat cells in one piece ran out of memory: 8 bands (`DP_BANDS`). `set_clock_groups` hides the data of clock crossings: `sync_rules.tcl` checks them.
- State machines are recoded by the synthesis unless `-nofsm`; the comparison with the RTL then fails.
- Registers behind an asynchronous reset chain see a reset only as an edge: benches must give one. Every channel test needs a simulation of its own.
- hbf_rd_core: look-up answers exactly 4 cycles after lk_valid; nq_data has to stay until 1,096 ps after its clock pin, so every one of the 2,304 wires needs delay.

FINAL 22:50 UTC
