# Hand-over of `write`: layouts of the write path and the block management (HBF base die), 25 December 2026, 22:08 UTC

## 1. What I own
Four blocks, ASAP7, clock 1,000 ps (hbf_wr_dir 900 as aim). Everything is started by `lay/write/go.py`; longer notes with all traps: `docs/notes/notes_lay_write.md`.

| block | what is in it | outline um | memories | level |
|---|---|---|---|---|
| hbf_wr_dir | command directory of the write path, macro inside hbf_wr_ctl | 130.896 x 70.2 | 0 | 1 (M2 to M5) |
| hbf_wr_ctl | collects pages, answers commands (hbf_wr_in, hbf_wr_ans, hbf_wr_dir) | 190.08 x 241.92 | 12 | 2 (to M7) |
| hbf_dat | planes, loader with two encoders, forwarding, hbf_cmd, hbf_boot_dat; stands above the core dies | 209.952 x 803.52 | 11 | 2 |
| hbf_blk | block management as in the repository | 146.88 x 518.4 | 15 | 2 |

Circuit files (md5, first 8): hbf_wr_ans 3816eea1, hbf_wr_core bcb98899, hbf_wr_ctl 4f76f5e1, hbf_wr_dat e88cd3bc, hbf_wr_dir 99b59a0b, hbf_wr_fw 3370a5cb, hbf_wr_in f837beb3,
hbf_wr_ld 90eddafc, hbf_wr_pkg 487d0dbd, hbf_wr_pln 7cd02147, hbf_wr_way 5dcded93, hbf_dat 5fa7a3c4, hbf_blk 2b31eb90, hbf_blk_core a8eceb2d, hbf_blk_eng 01037ce5, hbf_blk_look 5a4d4271,
hbf_blk_ram 1d384afe, hbf_blk_rdc 949db1b8. All equal to the common set `merge/repo`. My copy of hbf_way.sv is older (c0ab9bbd, common set f948a0b1: one module more, which I do not use).

## 2. State
Numbers: TT / SS / FF, extracted wires, 1,000 ps, pins with 200 ps left for the neighbour. "accepted" is the word of the common judge (`lay/plan/judged.md`).

- **hbf_wr_dir `hbf_wr_dir_asap7_900_cg_hard_v4`: accepted.** 41,558 cells, routing 0, 1,100 / 792 / 1,384 MHz with pins, hold +25.1 / +42.2 / +13.1 ps, 15.4 mW busy at TT.
- **hbf_blk `hbf_blk_asap7_1000_cg_v3`: accepted.** 30,293 cells, routing 0, 1,094 / 738 / 1,499 MHz, hold +13.2 / +26.3 / +2.6 ps, 19.6 mW busy at TT (8.2 of it memories, booked as one access every clock).
  Flaw that no report of the flow shows: 3 output pins ad_left[*] have edges over the 320 ps of the library: 441 ps with 5 fF at the pin, 794 ps with 30 fF (TT). Only software reads that signal.
- **hbf_wr_ctl `hbf_wr_ctl_asap7_1000_cg_v2_e1`: accepted (22:54, remark: one slew 3 % over the limit at TT), the version that counts.** Check: connectivity clean, 0 pins wrong,
  netlist = RTL in 14,482 and layout = netlist in 9,629 functions (2 of 2 planted faults seen in both), 38,136 markers of the kit's deck (v2 had 38,130). Voltage drop 3.3 + 5.8 mV of the 35 allowed. v2 with 14 delay cells put in
  afterwards (`lay.py eco`). 22,927 cells, routing 0, 1,164 / 793 / 1,533 MHz, hold +23.9 / +47.4 / +6.8 ps, one slew 3 % over the limit at TT, 30.2 mW busy at TT. v2 itself passed all checks except hold at FF (-11.3 ps).
- **hbf_dat: NO FINISHED LAYOUT.** `hbf_dat_asap7_1000_cg_v4` has synthesis, placement and clock tree (20:48) and waits for memory. After the clock tree, estimated wires, TT: set-up +48.4, hold +43.6 ps,
  tree 606 to 724 ps, 89,456 cells (without tap cells), 13,979 registers, 415 slews that the repair in the global routing has to remove. No version was ever routed to the end; v3 stood at about 43,000 violations after the first pass
  (hbf_wr_ctl, a sixth of the wire, had some thousand there and ended with 0) when it was stopped for new RTL. Whether v4 routes clean is NOT known.
- hbf_wr_ctl v3: finished 22:39, NOT acceptable as it is: hold -2.4 ps at FF. 23,959 cells, routing 0, 1,139 / 775 / 1,541 MHz, hold +19.0 / +49.7 / -2.4 ps, no slew at TT (SS 2, v2_e1 has 67), 32.4 mW busy at TT.
  The larger reserve for hold (40 ps) was not enough at the macro hbf_wr_dir.
- hbf_blk v4: first phase over 21:52, waits in the queue. Only an improvement of v3, which is accepted: repairs the pins ad_left, more reserve for hold.
- What the synthesis reads equals the RTL at full size: hbf_wr_ctl 19 of 19 tests, hbf_dat v4 19 of 19 (550 registers at 801,268 clocks), hbf_blk v4 2 of 2 (336 registers at 815,941 clocks).
- Tests of the RTL (`lay/write/tests.txt`), write path at PL_LG=4 BLK_LG=3 LB_W=3: 46 of 46 with the parts of the layout (DAT=1), but with the hbf_wr_ld before 90eddafc; with the final one 46 of 46 without DAT=1
  (run of the merge). hbf_wr_ld old = new is proved for every pin in every cycle (5,973 of 5,973 points, RL=3; 5,911 of 5,911, RL=1; a planted fault is seen).
- NOT proven or not done: hbf_dat netlist = RTL by the formal step (tried on an earlier version, no end because of the XOR trees of the encoders); test `counters` of hbf_blk at full size (fails because of its own
  preparation); DAT=1 with the final hbf_wr_ld at small size; the two hooks of today (`hbf_wr_cores_pre_grt.tcl`, `hbf_dat_post_grt.tcl`) in a whole routing of hbf_dat.
- SS: no core reaches 1,000 MHz at SS (hbf_wr_ctl 793, hbf_blk 738). That is reported, not a criterion.

## 3. Next steps in order
Processor minutes and memory are measured (user time, peak of the step). Tool: OpenROAD 26Q4-4490-g51b519df38 in the image openroad/orfs.
1. **hbf_dat, the only core without a layout.** From the RTL: `python3 lay/write/go.py cores hbf_dat` (synthesis 3 min, 504 MB; placement 6 min, 800 MB; clock tree 6 min, 1,160 MB), then global routing with up
   to three repairs (estimate 30 to 60 min; announce 2,100 MB) and detailed routing (estimate 60 to 90 min: 2.46 m of wire, hbf_wr_ctl has 0.42 m and took 22 min). If this machine still runs, v4 goes on by itself.
   Going on from `4_1_cts.odb` on another machine is not tried: `make` looks at the times of the files; the whole first phase costs only 15 minutes.
   Passed: routing 0; TT set-up, hold and slews 0 or better; hold 0 or more at SS and FF. Look first at the lines `again, ...` in `5_1_grt.log` (rounds of `flow/hbf_dat_post_grt.tcl`).
   If detailed routing does not come below some hundred violations: `python3 lay/write/cong.py <run>` and the channel at y 274 to 283, x 0 to 30 um (full) are the first suspects.
2. hbf_wr_ctl v2_e1 replaces v2 in the strip (same pins, same outline).
3. hbf_wr_ctl v3: nothing to do, v2_e1 is accepted. If better slews at SS are wanted: `python3 lay/flow/lay.py eco hbf_wr_ctl_asap7_1000_cg_v3` (delay cells in the finished layout, about 10 min, announce 1,700 MB), then the check.
   hbf_blk v4, when it ends: take it only if routing 0, hold 0 or more at FF, no slews at TT and the check are all there; else v3 stays. From the RTL: `python3 lay/write/go.py cores --prio 81 hbf_blk`
   (detailed routing 16 min, 815 MB; report 1,700 MB).
4. Tests on the finished netlist of hbf_dat: `python3 lay/write/go.py gates hbf_dat`; then a look at the picture of every new layout.
5. Tell the owner of the strip (hbf_base_die_ch) the final delay of ck_th through hbf_dat (clock for the core dies): 560 ps in his model of the clock tree step.
After any change of RTL: `python3 lay/write/go.py all` (takes only what has changed); `python3 lay/flow/lay.py stale` names finished runs with old circuits.

## 4. Traps that are new today
- Edges at OUTPUT PINS of a block stand in no report: the repair looks at pins of cells only. hbf_dat had 35 pins over 320 ps (worst 741 with 5 fF) and at least 2,376 of 2,890 over 160 ps with 30 fF. Repair before the global
  routing: `lay/flow/hbf_wr_cores_pre_grt.tcl`; tried on hbf_dat behind the clock tree, 5 fF: none over 160 ps, worst 156, slacks unchanged (131 new cells, 2,410 stronger ones); 30 fF not measured correctly.
- A load that is set after the first timing query behind read_spef does not count on the wire, only at the driver: hbf_blk ad_left[1] with 30 fF shows 371 ps, right is 794 (load set first, wires read once). Reading
  the same SPEF a second time makes edges far too slow (1,164 ps). So: loads first, one reading. Checked by hand with `lay/write/spef_net.py`. The judged numbers are made that way and stand; the information
  numbers `out_edges_*` of `flow/signoff.tcl` (30 fF set later) are too good at long wires, `strict_*` (5 fF set later) a little.
- Putting 538 cells into the full channel between two memories moved others by 54 um and cost 80 ps of set-up. Strengthen drivers and move existing buffers first.
- clock_tree_synthesis leaves its balancing loads outside the core until they are placed: a buffer in the middle of such a group gets a negative place (RSZ-0086). Repaired in `hbf_wr_cores_pre_cts.tcl`.
- 5.2 um channel in hbf_dat: DPL-0701 unless the legaliser may go 100 um (`DETAIL_PLACEMENT_ARGS = -max_displacement {1000 400}`).
- Hold: 17 to 21 ps are lost from global routing to extraction, FF is another 11 to 21 ps worse. A reserve of 40 ps was NOT enough for hbf_wr_ctl v3 (-2.4 ps at FF): take 45 to 50, or repair the finished layout with
  `lay.py eco` (worked for v2: -11.3 to +6.8 ps). hbf_dat v4 has 45.
- A register at a pin can vanish: the synthesis merges registers with the same input, clock and reset (`lay/write/merged/merged.py <run>`); cure: store the inverse.
- Changes of flow files while a run waits for its second phase must also be copied into `<run>/src/flow`: the run works on its own copy. Done for hbf_wr_ctl v3, hbf_dat v4 and
  hbf_blk v4 (22:12).
- `go.py sync` (copies the RTL) must not run while a simulator reads the sources. The scripts in `lay/write` find their root by their own place; `REPO=<folder>` names the repository if it is not that root.

FINAL 22:55 UTC
