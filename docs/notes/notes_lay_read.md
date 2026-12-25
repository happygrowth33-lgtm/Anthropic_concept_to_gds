> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Layout of the read path of a channel: hbf_rd_core and its macros

Files: RTL `lay/rtl_read/rtl/hbf/hbf_rd_*.sv` (my copy, taken over by the strip), bench `lay/rtl_read/tb/hbf`; flow `lay/flow/hbf_rd_*.{mk,sdc}`,
`lay/flow/pins/hbf_rd_*_win.txt`, power grid the common one (`flow/pdn.tcl`); floor plan `lay/read/place.py` (writes and checks
`lay/flow/hbf_rd_core_place.txt`), memories `lay/read/rams`, stand-ins for macros that are not there yet `lay/read/stand_in.py`.

## Changes of the RTL and why
The first version answered across the whole core within one cycle. The core is 430 x 1,901 um, a wire with repeaters takes 0.60 ps/um (TT) up to
200 um and 0.77 up to 500 um, so 1,000 ps reach about 700 um with logic at both ends. Registers were added where a way is longer. All are
parameters of `hbf_rd_core`; the values of the first version stand in brackets.

| parameter | value | what it does | price |
|---|---|---|---|
| `XD` | 3 (0) | registers on the way of a beat through the crossbar and the field; the port sends without waiting for `bq_ready` and keeps what is not granted in a skid buffer of two | hits +3 cycles, one more place of 530 bits in every port |
| `XQ_LO` | 1 (0) | one of the `XD` registers stands behind the memories of groups 2 and 3 (lower half of the field); for groups 0 and 1 all of them stand in front of the memories | - |
| `CH_D` | 1 (0) | a register in the middle of the field of page buffers for everything between the top (ports, directories) and the bottom (senses, fills, decoders) | +1 per way |
| `W_UP` | 1 (0) | a register for writes to the page buffers of groups 0 and 1 above the middle | +1 |
| `PIN_R` | 1 (0) | a register at the pins (settings, `inv_*`, `np_*`, `wr_busy`, `rd_lat`, `rd_pend`, `bq_*`, `idle`), not at look-ups, `fw_*`, core dies, AXI | +1 |
| `RST_D` | 4 (0) | the reset is synchronised at its pin and reaches six places through registers of their own (top, middle, bottom; ports, directories, decoders, which spend 250 ps and more of the cycle on it inside), all units leave it in the same cycle | 4 cycles after `rst_n` |
| `LK_LAT` | 4 (1) | cycles from `lk_valid` at the pins to `lk_*`, `pw_hit`, `pw_part` | +3 per look-up |
| `UE_RET` | 0 (1) | `ue_retire` is not looked at (the block management always answers 0 since 07:15), 128 wires less over the field | - |

* `hbf_rd_dir` has `LAT_Q` (0 in the core): `rd_lat` and `rd_pend` come straight from the planes, because they meet registers on their way. With the register
  inside, the word "this plane has a sense for the reads" reached the write path a cycle after the sense itself, and the bench stopped at `a_sense`.
* `hbf_rd_fill` gives the notes for the directories one cycle early (`fn_*`), so that they cross the field in time. The page of the next decoded word is read out of
  registers a cycle ahead (`ot`, `dp`; the words come out in order, an assertion compares with the tag of the decoder): before, 12 gates followed the tag, -159 ps.
* `hbf_rd_sense` compares the distance of senses under throttling (`cfg_thr_gap`) in registers of its own; a new setting counts one cycle later.
* `ev_sense`, `ev_block` are no ports of the core any more (`hbf_cmd` reports the senses); new: `bq_own`, `bq_sel`, `bq_data` (72 of 1,152 bits for the start-up).
* Ways of the data from the lower half: memory 251 ps, half select 50, 1,743 um of wire (1,340 ps), last multiplexer 60, port 125 behind its clock tree:
  about 1,890 ps, so one register between memory and port (`XD` 2, tried first) is not enough at 1,000 ps with a reserve of 60 ps per cycle.
* Same cycles, faster pins (11:30): the skid buffer of the port takes a beat whether it has to wait or not, so `bq_ready` only reaches its counters (before: a
  clock gate, 540 ps behind the common tick); "all answers under way" is a register (`of_full`); the directory gets `fe_last` in place of `fe_pair[4:0]` and
  offers `xf_b` out of a register. In the crossbar every select of the 514-bit multiplexers has a register per column of memories (129 loads in one place).
* Copies of a register have to be modules of their own (`hbf_rd_own`, `keep_hierarchy`): `(* keep *)` on the signal did not stop synthesis from
  merging the three reset chains into one.
* The budgets of the pins of port and directory stand in `flow/hbf_rd_port.sdc` and `flow/hbf_rd_dir.sdc` (parts of the 900 ps outside); the stand-ins take them as timing.
* The arbiters of the crossbar give one bit per port (`hbf_rd_pick4`) and the multiplexers behind them are AND-OR: the answer has to be back at a port in the
  cycle of its request. Proven equal to `hbf_rr` for all states (Yosys `sat -tempinduct`, `build/lay_read/pick4/eq.ys`).
* The registers of the writes to groups 0 and 1 (`W_UP`) only move for their own group: half of 1,028 wires of 0.6 mm stay quiet.
* Merged from the repository: the change of the errata of 08:38 (a page is judged as a whole, 09:31), no door inside the read core and 0x3 for an address off 64
  bytes (11:50, outside review 2.1 and 2.7), the tests that belong to them (12:04), the decoder with the new root search (`bch_root.sv`, as in its layout d1).

## Floor plan (430.272 x 1,900.8 um, 56 macros take 91 %)
From the bottom: 10.8 um registers of `nq_data` | 4 decoders 105.84 x 237.6 | band of 17.28 (fills) | page buffers of groups 3, 2 (two rows of memories each) | 8.64 (registers
on the way up and down) | groups 1, 0 | 2.16 | 4 directories 86.4 x 86.4 | band of 17.28 (crossbar) | 4 ports 105.84 x 86.4 | 12 small memories of the ports. Four columns of
memories, three channels of 4.10 um for cells between them, 1.51 um at both edges (a repeater BUFx16f is 1.19 um wide; with 0.72 um at the left edge the
wires of the first column had no repeaters of their own). Rows end 0.54 um in front of a macro, pieces of rows under 0.9 um are taken out (`narrow_rows.tcl`).

## How the core is placed, and why not by OpenROAD's placer
Cells have 9 % of the area, in channels of 4.10 um and three bands. The global placer ran away there (wire length 7.4 -> 69 m, with and without its timing
driven steps), and `repair_design` puts the repeaters onto the wires, that is over the macros, up to 80 um from the next row, while the detailed placement looks
27 um far. `flow/room_place.py` (numpy and scipy, 220 lines, 5 to 10 minutes, 1 GB) does the three steps instead, called by hooks:
1. `room_place.tcl` replaces `global_placement`: wire length by a quadratic program with bound-to-bound springs; every piece of a row is a bin, cells are pushed
   out of full bins; registers of long ways have wished heights (`hbf_rd_core_rooms.txt`). Bins may be 0.75 full in the bands, 0.7 in the channels, 0.5 at the edges, with the
   repeaters that will come counted at the places where they will be wanted (one for every 100 um from the driver on). Without that the second pass threw gates up to 107 um
   aside out of crowded channels: worst way -77 ps in the estimate, -1,127 ps behind the repeaters.
2. A timing estimate inside it (gates 32 ps, wire 0.55 ps/um and 30 ps for its first repeater, pins of macros from their .lib with their own clock tree taken off): springs between driver and load of late ways. Without it the 512-bit
   ways were good and the small control loops bad: gates up to 1.7 mm from their registers, -1,708 ps.
3. `room_again.tcl` after `repair_design`, `room_dpl.tcl` before every later detailed placement: what stands over a macro goes to the nearest free room; a repeater slides
   along its wire nearly for nothing, gates and registers pay three times their way.

Measured on the way:
* The kit's estimate for signal wires is 26.6 Ohm/um (M2, M3). Its extraction rules have M4 18.0, M5 19.0, M6 11.9, M7 12.5: with 16.5 Ohm/um (`long_wires_rc.tcl`) the
  core needs 37,626 repeaters instead of 43,563.
* One clock gate for 1,152 registers over the whole width costs 600 ps on its enable: `split_gates.tcl` cuts gates by place into groups of 25 registers.

## Clock tree of the core
`clock_tree_synthesis` alone is not usable here: registers ticked 890 to 1,529 ps after the pin (run c1), because its buffers have to go round the memories. The clock goes by
plan (`flow/hbf_rd_core_clock.tcl` for the tool `flow/clock_plan.tcl` of the strip): from the pin along the middle band to the channel between the memory columns 2 and 3, a line
up and a line down, at every row of memories a branch to each of its four memories and to the registers of each channel: 124 branches.

**When does a branch tick?** Not all at the same time. The farthest one (decoder 0: 680 um down, 240 um over the decoders, 268 um to the left, 243 ps inside) ticks at 1,020 ps, the
memories next to the middle at 154 ps after the pin (TT). To make all equally late took some 60 ns of delay cells (every 600 ps chain differs by its corner) and 30,958 hold
buffers, the step gave up (c2, 17:46). `flow/clock_sched.tcl` measures the ways between all branches with the tree as it stands (a second process, 33,000 ways) and
`flow/clock_sched.py` computes the smallest delays with which they fit: set-up slack + d[to] - d[from], hold slack + d[from] - d[to], both in one convex sum. Hold gets 15 % of
the time by which the catching branch ticks later as a reserve, because delay cells grow by 1.51 at SS and the ways by 1.3. Twice: behind the tree, and with real places.
Measured in c2 at TT, before any hold repair: ways with hold below 0 from 3,429 to 24 (expected by the program; a dry run measured 101 for expected 21), 13.2 ns of delay in 83 branches.
* The clock of the pins (`CS_PINS` 850 ps) and hold at the pins are the business of the strip: hold there is a false path in this step and in the sign-off a number for the strip.
* Clock gates and plain registers of a region are branches of their own: registers behind a gate tick 70 to 220 ps after its pin.
* `flow/gate_groups.tcl` divides the registers of every gate again right before the tree (25 registers, 30 um): `clock_tree_synthesis` copies gates whose registers stand more
  than 50 um apart, and its copies then hang in the tree of another region (260 ps).
* Taps with a small input (BUFx5) and steps of 97 um: with BUFx12f taps and 120 um the line cost 0.73 ps/um, now 0.53, and the farthest decoder came 134 ps earlier.
* 900 ps for the latest register (the coordinator's wish) is not reachable: 243 ps are inside the decoder and its clock pin is at its lower edge.

## Traps found with this core
* `room_place.py again` took the buffers of the clock tree for repeaters without nets and pulled them towards the corner (0, 0): branches at 1,189 to 2,158 ps. Cells without nets in its file
  now cost 25 times their way.
* **Output pins get slow edges that no report shows.** `repair_design` looks at edges at cells only. With `DONT_BUFFER_PORTS = 1` and 30 fF at the pins 433 of 2,739 outputs were slower than 100 ps,
  the worst 2,570 ps, also with `set_max_transition` on the ports. `flow/port_buffers.tcl` puts a buffer at every pin whose driver is far away: worst 169 ps.
* The placer's estimate lets all registers and pins tick together. It left the sense unit 200 to 600 um above its wished height (97 of 104 registers), and `nc_ready` -> `nc_valid` -> pin was 268 ps too
  long as a loop, which no schedule can repair. A list of heights in mode `again` (`flow/hbf_rd_core_herd.txt`) places such a unit anew.

## Commands
`cd lay; read/add.sh port|dir|core --tag <tag>` queues a layout with its macros (`KV="KEY=value"` for changes), `read/paths.sh <run> <step>` lists the late ways by group with
the rows and macros they touch, `read/pins_time.py <lib>` compares the pins of a macro with the budgets, `read/room/dump.sh` and `run.sh` try the placer without the flow,
`read/plan_try.sh <run> 3_place [TIES=1] [WAY_ONLY=1]` the clock plan, `read/clock.sh <run> <step>` shows when the registers tick.
Tests: `lay/rtl_read/tb/hbf/run.py read|latency|chan|client`, logs in `build/lay_read/t_*.txt`.

## State of the core at the end of 25 December (runs c2 and c3): placed, clock tree built, never routed
Behind the clock tree, places legal, wires estimated, 1,000 ps, register to register, decoder d1; measured with `lay/read/three.sh`, `pin_window.sh`, `slew_now.sh`:

| run | set-up TT / FF / SS (ps) | hold TT / FF / SS (ps) | hold cells |
|---|---|---|---|
| c2 | -102.2 / +125.9 / -519.1 | +40.0 / +4.1 / -19.1 | 423 (TT) |
| c3 | +32.5 / +200.2 / -411.2 | +21.0 / +15.1 / -2.6 | 346 (TT) + 38 (SS, FF) |

c3 against c2: the schedule of the clock knows the clock gates (c2 was late only at enables of gates), 156 registers of the sense unit stand at their pins (`hbf_rd_core_herd.txt`), buffers at the outputs before the tree, and `flow/corner_hold.tcl` behind the repair:
it measures hold at SS and FF in a second process and puts HB1 to HB4 delay cells where 12 ps are missing (on c2: 10 cells, SS -19.1 to +12.5). In c3 4 ends stayed below 0 at SS, worst -2.6 ps, cause not looked at.
Open in c3 at TT: 7 pins with edges of 320 to 365 ps (limit 320), 168 of 2,739 outputs slower than 100 ps (worst 169). 200 ps are left for the neighbour at every pin (table `lay/read/window_c3_TT.txt`).

## What the neighbours have to keep
See the line of 10:24 in `layout_news.md`: look-up answers exactly 4 cycles after `lk_valid`, `fw_*` of a page not before the cycle after its answer, `rd_lat` and
`rd_pend` 8 or more cycles after `wr_busy`, `bq_data` 2 cycles after `bq_sel`, nothing to the core in the first 4 cycles after `rst_n`.
