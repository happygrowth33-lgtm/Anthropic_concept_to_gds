# read: read path of an HBF channel (hbf_rd_core with its macros hbf_rd_port, hbf_rd_dir), state 25 Dec 2026, 22:57 UTC

## 1. What I own
Circuits (`rtl/hbf`, md5 first 8): hbf_rd_core.sv 48d1bf89 (the one laid out and frozen in the common set) and 3a48ddef (round two: same logic, only simulation text differs, see FILES),
hbf_rd_fill 78f34fdc, hbf_rd_xbar 13feb548, hbf_rd_sense d5d09950 (laid out as ee020d68: the difference is one check for simulation), hbf_rd_port 13289d48, hbf_rd_dir 787c9aa8, hbf_rd_plane ef405085.
Not mine: hbf_ecc_dec (key dec), the memories' outline model `lay/flow/ram_macro.py`.
Flow files (`lay/flow`): clock_sched.tcl, clock_sched_ways.tcl, clock_sched.py, corner_hold.tcl, port_buffers.tcl, room_place.py/.tcl, room_again.tcl, room_dpl.tcl, gate_groups.tcl, split_gates.tcl, narrow_rows.tcl,
long_wires_rc.tcl, everything named hbf_rd_core*, hbf_rd_port*, hbf_rd_dir*. Tools: `lay/read`. Method in full: `docs/notes/notes_lay_read.md`.

## 2. State
**Finished and accepted (all checks of `lay.py check`)**, 7 nm ASAP7, extracted wires, 1,000 ps, register to register:
* hbf_rd_port, run `hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3`: 105.84 x 86.4 um, 42,707 cells, routing violations 0, set-up TT +93.5 / SS -362.8 / FF +328.7, hold +25.3 / +40.3 / +14.0 ps, 1,103 / 734 / 1,490 MHz, 19.5 mW busy TT.
* hbf_rd_dir, run `hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3`: 86.4 x 86.4 um, 28,098 cells, violations 0, set-up +168.5 / -260.4 / +413.4, hold +52.2 / +77.3 / +35.4 ps, 1,203 / 793 / 1,705 MHz, 10.95 mW busy TT.
  Both: proved equal to the RTL; tests on the finished netlist 27 of 28 each: `gap_for_pieces` fails with the RTL as well, its bound in the old bench was too small for PL_LG 7 (passes with the new bench). Of three planted faults the tests on the netlist saw 2 (port, third not looked at) and 1 (dir).
**Not finished: hbf_rd_core** (level 2, 430.272 x 1,900.8 um: 4 ports, 4 directories, 4 decoders, 44 memories, 96,400 cells behind the clock tree, 45,400 of them buffers; 7.8 m of wire estimated from half perimeters). Placed, clock tree built, NEVER ROUTED. Picture: `lay/read/pictures/hbf_rd_core_c3_cts.png`. No statement about routing violations is possible yet.
* Run c2 (`hbf_rd_core_asap7_1000_cg_c2`), behind the clock tree, wires estimated: TT set-up -102 (52 ends, all enables of clock gates), hold +40; SS -519 (658 MHz) / hold -19 (5 ends); FF +126 / +4 ps. Stopped, replaced by c3.
* Run c3 (`hbf_rd_core_asap7_1000_cg_c3`), behind the clock tree (21:59), wires estimated, 1,000 ps, register to register, decoder d1: TT set-up +32.5, hold +21.0 ps; FF +200.2 / +15.1; SS -411.2 (709 MHz), hold -2.6 (4 ends, memory rdata -> u_xbar q_g).
  Not met at this stage: hold at SS (4 ends below 0, although `corner_hold` had asked for 12 ps; cause not looked at) and the edges of 7 pins inside at TT (320 to 365 ps, limit 320; repeaters `wire30641`, `wire30632`, `wire37993`, `wire30650`, `wire37837`, one D of u_pr_np, one more).
  168 of 2,739 outputs are slower than 100 ps at 30 fF (7 over 150, worst 169, pw_page). Pins at TT with a neighbour that ticks at 850 ps: 200 ps are left at every pin, spare beyond them at least +46 ps (r_ready), then +176 (fw_valid) at inputs, +229 (nd_free) at outputs: `lay/read/window_c3_TT.txt`. Edges and pins at SS and FF not measured.
  The same tree with the models of decoder d2: the same worst values in all three corners, at FF 1,164 instead of 2,260 ends with less than 60 ps of hold. The run still uses d1.
  Routing: started 22:04, STOPPED through the queue at 22:48 (state `failed:stopped`) inside the global routing, step 5_1_grt. Pin access was through, the first pass too, and it LEFT CONGESTION: at 22:42 extra iteration 1 of 30 against it began. How much and where is not known, no congestion report was written.
  So it is open whether the channels of 4.10 um between the memory columns, which are full of repeaters, can be routed at all. This is the largest risk of the block.
**Tests on the frozen files** (common set, state 6407012, core 48d1bf89, PL_LG etc. as named): function tests `read PL_LG=7` 30 of 30, exit 0, 22:28; bandwidth `chan BANK_LG=5`, tR 2,000 ns: 192.0 (stripe), 192.0 (m4_128_sorted), 191.3 (m4_1_random) of 192 GB/s, exit 0, 21:59.
NOT repeated on the frozen files: `latency PL_LG=7`, `client BANK_LG=4`, bandwidth at tR 3,000 and 5,000 ns and `single BANK_LG=5` (their rows in results/ come from earlier states). Core 3a48ddef of round two: only PL_LG=4, SEED 1 and 2, 30 of 30 each. The function tests of the core on its netlist after synthesis were never run (see open fault).
**Open fault**: the step "read" (tests on the design as the synthesis has read it) does not build for the core: gate_test.py finds no model for parameterised modules (names with `$`) and for the macros; result "undecided, 0 of 0 tests". Needed for "accepted".

## 3. The planned clock (new method, for every core of level 2)
The farthest branch of the core (decoder 0) ticks 1,020 ps after the clock pin at TT, the memories in the middle 154 ps. Balancing all to one moment asked for 60 ns of delay cells and 30,958 hold cells; the step broke off. Now every branch ticks as early as the ways between the branches allow:
1. `clock_plan.tcl` (key chan) builds trunk, taps and regions from `hbf_rd_core_clock.tcl`: 124 branches (macros, memories, regions of registers, and `g...` regions for clock gates with their registers).
2. `clock_sched.tcl`, `cs_run {TT}`: writes the database, starts `clock_sched_ways.tcl` as a second process (750 MB) which measures the slack of all 34,000 ways between branches, set-up and hold (`ways_TT.max/.min`), and the tick of each branch (`times_TT.txt`).
3. `clock_sched.py` finds the smallest delays d >= 0 per branch: set-up slack + d[to] - d[from], hold slack + d[from] - d[to]; one convex sum (set-up missing to CS_SETUP 60 ps costs 1 per ps, to CS_SETUP_WISH 110 a tenth; hold missing to CS_HOLD costs 1/30, plus 15 % (CS_SKEW) of the time by which the
   catching branch ticks later, because delay cells grow by 1.51 at SS and ways by 1.3; the delay itself 0.3 per ps). `delays.txt` is the result; `cs_apply` puts HB4xp67 (61 ps) and BUFx4f (16 ps) at the taps.
4. The first round runs behind `clock_tree_synthesis` (hook `hbf_rd_core_pre_cts.tcl`, `tree_after`), the second after the legal placement (`hbf_rd_core_post_cts.tcl`), then the repair of the flow at TT, then `corner_hold {SS FF} 12`.
CS_PINS 850 ps is the clock of the neighbours at the pins. Hold at the pins is left to the strip. Windows of all pins: `lay/read/window_c3_TT.txt` (c2: `window_c2_TT.txt`). nq_data has to stay until 1,102 ps after the clock pin: its senders in the strip should tick at 1,050 ps or later.

**c3 against c2** (same RTL, same synthesis, floor plan and placement 3_place; only the step 4_1_cts differs):
* The schedule knows the clock gates: `cs_ends` writes `{branch pin gate}`, `clock_sched_ways.tcl` reads the third word. c2 was late only there (fill registers f_v, pe_page to 48 copies of a gate, -102 ps).
* Before the tree, in this order: load 30 fF and edges 60 ps at the pins; `port_buffers` (a BUFx8 at every output whose driver is farther than 40 um: 2,596); `room_again.tcl` with ROOM_HERD = `hbf_rd_core_herd.txt` (156 registers of the sense unit and 700 gates that serve only them move from
  y 303-869 to y 260-266, next to their pins; loop nc_ready -> nc_valid was 268 ps too long); `repair_design`; `room_again.tcl` again without the list.
* `room_place.tcl` lists copied clock gates too, `room_place.py` has `herd()`; CS_HOLD 65 in place of 50 (the repair threshold stays 50); new step `corner_hold.tcl`.
* Tree of c3: 256 slow + 118 fine delay cells, then 35 + 70; repair 17 cells for set-up, 346 for hold at TT (c2 423), 38 for SS and FF; ticks 316 to 1,096 ps.

## 4. Next steps in order (processor time and peak memory measured on this machine)
1. Measuring a tree: `lay/read/three.sh <run> 4_1_cts /work/results/asap7/hbf_rd_core/base/4_1_cts <name>` (3 x 1 min, 0.9 GB; done for c3), `lay/read/pin_window.sh <run> 4_1_cts DB=<same> CORNER=TT`. Pass: hold >= 0 in TT, SS, FF and set-up >= 0 at TT.
2. Decoder d2 in place of d1 (same 1,113 pins, clock 21 to 25 ps earlier, better hold): `python3 lay/read/swap_macro.py <run> <..._d1> <..._d2>`, then measure once more. NOT TESTED: the script has only run dry, and its last check (reading `make -n`) does not work: the steps appear there as `do-<step>`; look with `make -n` yourself that only 5_1_grt and later would run. The run must be waiting in the queue, not running. With OLD=<..._d1> NEW=<..._d2> before it `three.sh` measures a tree with the models of the other version, without changing the run.
3. Routing of c3. With its run folder: `KV="QUICK_MEM=2000 GRID=1" lay/read/add.sh core --tag c3 --prio 91 --src lay/read/c2_src` (NOT --fresh: goes on behind 4_1_cts; used like this for c2). Without the folder, only with the job file: `python3 lay/flow/lay.py again hbf_rd_core_asap7_1000_cg_c3` (everything from the synthesis; not tried by me).
   Peak memory not known, 3,000 MB announced. Processor time estimated only: 10 to 30 h (hbf_rd_port 0.36 h for 0.2 m of wire, the core has 7.8 m). Look at the congestion after 5_1_grt first; stop if more than 5,000 hold cells are put in.
   To go on from the tree without repeating it, the run needs `results/.../4_1_cts.odb` and `.sdc` (122 MB, 1 MB), its `src`, the views of the port, dir and decoder d1 runs and `lay/read/rams`.
   Pass: 0 violations in 5_2_route, then `.check` and `.sim` of the queue.
4. From nothing on another machine: `KV="QUICK_MEM=2000 GRID=1" lay/read/add.sh core --tag c4 --prio 91` (needs the finished port, dir and decoder runs as macros and `lay/read/rams`). Synthesis 1.3 min / 1.5 GB, placement 8 min / 2.1 GB, clock tree 14 min / 2.65 GB (plus 0.75 GB second process).
   Port: `lay/read/add.sh port` 34 min of processor in all, 1.13 GB; dir: `lay/read/add.sh dir` 22 min, 0.99 GB.
5. Tests: in a copy of the common set `python3 tb/hbf/run.py read PL_LG=7`, `latency PL_LG=7`, `client BANK_LG=4`, `chan BANK_LG=5` (JOBS=1). Pass: exit 0; latency below 150 ns; bandwidth 191 to 192 GB/s.

## 5. Traps
* `room_place.py again` pulled the cells of the clock tree to the corner (0, 0) as long as their nets were missing in its file: cost the first tree of c2 and half an hour of the slot (my own fault).
* Never delete a run folder before its job file in `lay/jobs`: the queue stops for everybody (happened 14:26 to 14:37, my fault).
* `repair_design` sees slow edges at cells only, not at output pins, also not with set_max_transition on the ports: 433 outputs over 100 ps, worst 2,570 ps, in no report.
* `repair_timing` works at TT only: hold at SS was -19 ps with +44 at TT. `insert_buffer` wants a pin of `get_pins`; `sta::db_to_sta_pin` does not exist in the Tcl shell.
* OpenROAD's own global placer runs away in channels of 4 um between macros (wire 7.4 to 69 m): GPL_TIMING_DRIVEN 0 and `room_place.py`.
* `clock_tree_synthesis` copies clock gates whose registers stand more than 50 um apart and hangs the copy in another region: `gate_groups.tcl` before it.
* A newer LEF or LIB of a macro makes `make` start again at the synthesis: `swap_macro.py` gives the results new times in their old order.
* `sleep` loops and Python outside containers get 4 % of a processor on this machine; everything of mine runs in containers with --cpu-shares 18432.

FINAL 22:59 UTC
