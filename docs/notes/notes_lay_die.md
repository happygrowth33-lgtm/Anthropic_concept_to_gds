> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Whole base die (key die): notes

**Where things are.** RTL of the die: `lay/rtl_die` (copy of the repository; `lay/die/update.sh` takes over what changed there, three-way merge, last 19:10 UTC); mine there: `rtl/hbf/hbf_base_die.sv` (parts as they lie on the die), `hbf_die_pkg.sv`,
`hbf_die_aon.sv` (hbf_aon + hbf_rst + registers for the 16 strips), `hbf_die_band.sv` (wires between two PHYs and two strips), `hbf_die_pins.sv`, `hbf_die_chain.sv` (registers on the way to the core
dies), `hbf_die_kit.sv`; `hbf_base_die_ch.sv` has two more outputs, `pins_clk`, `pins_rst_n`. Flow: `lay/flow/hbf_die_*`. The die itself: `lay/die/`. `runs.json` there says which layout every macro comes from.

**Commands** (in `lay/die`; `c.sh` runs a script with the KLayout module of the kit's container)
- die: `./c.sh build.py` -> `out/hbf_base_die.gds.gz`, `out/die.json`; pictures `./c.sh picture.py`, `label.py`
- netlist of the RTL: `./netlist.sh`; against the drawing: `MEM=3000m ./c.sh check.py` (shorts, opens, loose wires), `./c.sh check_power.py`, rule windows at every kind of joint `./c.sh rules.py`
- timing between the parts: `./sta.sh "TT SS FF"`; areas and power: `python3 table.py`; voltage drop: `ir.py <channel>`
- tests: `./tests.sh rst aon chain func real`; finished netlists: `lay/rtl_die/tb/hbf_die_parts/run.sh aon|band|chain <netlist>`; netlists of the synthesis, with the marks for `lay/plan/synth_tests.json`:
  `./synth_test.sh hbf_die_pins hbf_die_band_0 hbf_die_band_1 hbf_die_aon`
- timing between the parts before they are routed: `./early.sh <cell> "TT SS FF"` (models after the clock tree, estimated wires), then `EARLY=1 ./sta.sh "TT SS FF"`
- into the queue: `add_pins.sh`, `add_band.sh <ODD> <prio>`, `add_aon.sh` (options of lay.py behind them, e.g. `--fresh`); after a change of the pins of the strip: `pinmap.py [<strip.lef>]` first
- the die with wires that take time: `way.sh 6700` (all function tests, every wire of the always-on part 6.7 ns long)
- the finished strip: add `"hbf_base_die_ch": "<run>"` to `runs.json`, then build, check, sta, table

**Places.** x = 0 in the middle. From the top: PHY frames 388.8 x 1,043 (y 6,099.84), band 198.72, field of straight wires 8.64, strips 643.68 x 2,488.32 at a pitch of 648, field 8.64, four rows of hbf_die_pins of
604.8, field of vertical connections 1,235.52 high in the middle of the die. The always-on part stands in the corridor of 30.24 um in the middle, between the bands. Half of the strips are mirrored.
Signals of the die M4 to M7 inside the macros, straight wires between them; M8 straps on every macro, M9 over everything, thick metal (layer Pad) as bars between the rows of bumps.

**Choices, all of them assumptions of ours**
- The vertical connections stay in the middle of the die, as in the published stacks. 2,810 signals per channel at 1 Gb/s would need 28 / 72 / 136 mm2 per stack at a pitch of 25 / 40 / 55 um, so four signals share one
  connection at 4 Gb/s: 758 connections per channel (703 signals, 32 strobes, 23 spares) and as many for the supply at 22.464 um: 12.7 mm2 per stack. Serialisers and their clock are left out.
- The logic hangs on rail VCCT (0.75 V): the only rail of the bump map that ends in the base die.
- Thick metal 0.02 ohm per square (the kit gives no value); places of the global bumps, seal ring.

**Found**
- The power grid of the kit's flow breaks three of its own rules (1,728 markers on 30 x 27 um); cure: M5 stripes 24 nm wide, one row of V7 bars, every wire written as one piece, M4 squares as bars. Now in `flow/pdn.tcl`.
- The kit's flow sources POST_PDN_TCL inside a procedure: scripts with global variables need `uplevel #0`.
- A clock line placed by hand must be left out of the clock tree (`CTS_ARGS -clk_nets`, see `hbf_die_pins_cts.tcl`), otherwise CTS-0137.
- Global routing of a band (30,000 nets, 1,296 x 199 um) takes 2.6 GB.
- `clock_tree_synthesis -clk_nets` stops at clock gates: the nets behind them have to be named, too (hold -16.7 ns, 1,152 registers on one small gate). `cts.tcl` sets the cells that must not be used after the PRE_CTS hook,
  so the hook has to change `DONT_USE_CELLS` in the environment.
- Data that run beside their own clock from macro to macro fail in hold (-243 ps): what goes down to the core dies is taken with the falling edge at the lower edge of every hbf_die_pins. Commands and reset stay on the
  rising edge, their registers stand at the upper edge.
- Slews after extraction: 187 over the limit in the first band (worst 590 of 320 ps), none before. The router puts long wires on M2 and M3, and wires side by side carry 0.26 instead of 0.17 fF/um. Cure: `hbf_die_band_grt.tcl`,
  `hbf_die_pins_grt.tcl` (M2 and M3 nearly closed for the global router) and SLEW_MARGIN 45 to 60.
- The way to the farthest strip and back takes 6.7 ns at TT, 8.6 at SS, 5.5 at FF (wires alone, after the clock trees), the reference clock is 100 to 200 MHz: `hbf_die_aon` takes everything from the channels through two flip-flops; what goes there leaves with the
  falling edge and travels with the clock. No test shows the need: with wires of 6.7 ns and a period of 6.246 ns, so that the edge falls between the early and the late bits, the same six tests pass
  with and without the flip-flops, because a simulator knows no edge that is caught in the middle. The reason is the arrival itself, which no period between 5 and 10 ns keeps away from the edge.
- A clock that leaves a macro (`create_generated_clock` at an output): `write_timing_model` writes its way as an arc of the pin to itself, the level above takes it as 0 ps. Here 380 ps per macro were missing
  (hold looked like +552 ps and was +142, set-up +196 instead of +605). `sta.py`, function `clock_through`, turns it into an arc from the clock input. The strip has the same kind of output (`pins_clk`).
- Parts that touch each other load each other: an output has to drive the wire inside its neighbour up to its first cell, up to 28 fF (`look/edge_load.py`), and neither part sees that in its own sign-off. With the
  smallest inverter as driver: 363 ps of 320 at 36 pins, 18 loads over the limit. Agreement for all parts of the die: `set_load 30` at every output, first cell within 150 um behind every input. `sta.sh` now
  counts slews and loads over the limit at all pins between the parts.
- A clock gate sees the clock before the registers behind it do (80 ps here): the valid that opens it needs a budget of its own (450 instead of 500 ps down, 300 instead of 350 up).
- `lay.py add --fresh` of a run whose job file still has the steps of a `redo` can be started with those (seen at 15:30): look at the state afterwards.

**State at 20:05 UTC** (after the clock trees, wires estimated, 25 December; TT 0.70 V 25 C, SS 0.63 V 100 C, FF 0.77 V 0 C)
- hbf_die_pins 43,000 cells, band ODD 0 54,205, band ODD 1 53,963, hbf_die_aon 17,218; the first three are correct on the netlist of their synthesis (30,000 cycles or 3,000 vectors with two seeds each, no difference).
- Between two hbf_die_pins, set-up / hold in ps: down 652 / 127 TT, 440 / 209 SS, 752 / 76 FF; commands 499 / 339, 239 / 520, 634 / 233; up -3 / 840, -308 / 1,052, 179 / 694. Up is the narrow one: 1,003 ps at TT. Those were estimates; with the extracted wires of the finished macro (26 December) up has 88 / 585, -145 / 757, 235 / 477 and down 610 / 46, 484 / 95, 681 / 19, so 913 ps are enough at TT.
- lclk from the PHY to the strip 223 to 434 ps TT (265 to 523 SS, 194 to 375 FF), data and control 80 to 431 ps TT; no slew and no load over the limit at any pin between the parts, in all three corners.
- The drawing with outlines: 8 bands x 68,158 nets and 5,159 always-on nets, no short, no open, no loose wire; 17,292 bumps, no rail mixed up; nine windows of the rule deck clean.
