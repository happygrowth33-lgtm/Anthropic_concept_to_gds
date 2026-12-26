# laydie: layout of the whole HBF base die (10,975 x 16,000 um, module hbf_base_die), 25 December 2026, 22:48 UTC

Corners everywhere: TT 0.70 V 25 C, SS 0.63 V 100 C, FF 0.77 V 0 C. Kit ASAP7, clock 1.0 GHz at TT. "First phase" = synthesis, placement, clock tree, wires only estimated.

## 1. What I own
Circuits (all byte for byte equal to `merge/repo`, md5, first 8 digits):
hbf_base_die 68597c01 (top, structural), hbf_die_pkg 55fc0fac, hbf_die_aon cb4bf23b (hbf_aon ae2c70f9 + hbf_rst 174cc16e + registers for 16 strips), hbf_die_band 691184ae, hbf_die_pins 18eb80df, hbf_die_chain 096f7516, hbf_die_kit f1e78689;
hbf_base_die_ch 561fb0ad is shared with the strip (from me: outputs pins_clk, pins_rst_n). Bench of the parts `tb/hbf_die_parts` (run.sh 3fea5c94, tb_aon d04c91c6, tb_band 6c3879fa, tb_chain dccf90dc, way 1524d5a0).
Flow files `lay/flow/hbf_die_*` (17 files). Die itself: `lay/die` (scripts), `lay/docs/notes/notes_lay_die.md` (all findings and choices; read it first).

How the die is put together (`lay/die/build.py`, geometry in `geo.py`, x = 0 in the middle, from the top):
16 PHY frames 388.8 x 1,043 (empty, RDI pins at the lower edge) - 8 bands 1,296 x 198.72 (each for two PHYs and two strips) - 8.64 um straight wires (`jog.py`) - 16 strips 643.68 x 2,488.32, pitch 648 - 8.64 um -
4 rows of hbf_die_pins 321.84 x 604.8 (two per channel and row, 128 in all) - field of vertical connections 1,235.52 high in the middle of the die. Always-on macro 30.24 x 198.72 in the corridor between the bands. Half of the parts mirrored, none turned.
`lay/die/runs.json` names the layout each macro is taken from:
- hbf_die_aon -> hbf_die_aon_asap7_5000_cg_hard
- hbf_die_band_0 -> hbf_die_band_asap7_1000_ODD0_hard_v2; hbf_die_band_1 -> hbf_die_band_asap7_1000_ODD1_hard (band 0/1 = parameter ODD, they alternate along the die)
- hbf_die_pins -> hbf_die_pins_asap7_1000_cg_hard (finished since 26 December as `hbf_die_pins_asap7_1000_cg_hard_e1`: same outline, same pins)
- strip: NOT entered yet (no strip is routed; trial t5 of the strip engineer has a clock tree). Until then `inside.py` draws it from the floor plan `lay/plan/channel.json`; `inside.json` names the run of every block in it: a routed block comes with its wires from M4 up,
  every other one as an outline with the stage it has reached, routed macros inside it at the places its run has given them. When the strip is finished add `"hbf_base_die_ch": "<run>"` to `runs.json`. If its pins moved: `pinmap.py <strip.lef>` first, then pins and bands have to be laid out again.
A macro of the die without a finished layout is drawn as outline with pins; as soon as its run is finished, `build.py` takes the layout, nothing has to be changed.

## 2. State
| part | state | numbers |
|---|---|---|
| hbf_die_pins | **routed on 26 December, see "After this note"**; at the time of this note: clock tree and global routing done; detailed routing stopped at 21:45 in track assignment by the container's memory limit (peak 2,972 MB); since 22:10 in the queue again with 2,400 MB announced (limit 3,600), goes on at 5_2_route | 43,000 cells, 967 MHz TT against its own budgets, 16.7 mW, no slew or load over the limit (estimated wires) |
| band ODD 0 (v2) | detailed routing running since 21:36: 12,187 violations after iteration 0 (normal there), iteration 1 at 22:40, peak 2.9 GB | 54,205 cells, set-up -43 ps against own budgets, hold +479, 23.4 mW (estimated) |
| band ODD 1 | first phase done, waits in the queue | 53,963 cells, set-up +10 TT / -227 SS / +104 FF, hold above +524, 31.3 mW (estimated) |
| hbf_die_aon | first phase done, waits in the queue | 17,218 cells, 5,000 ps clock: worst set-up slack +1,133 TT / +972 SS / +1,224 FF, hold +12.2 / +24.5 / +1.7 ps (estimated wires; FF is thin) |
| die drawing | built again at 22:41 with everything that is routed: `lay/die/out/hbf_base_die.gds.gz`, 10,891,995 bytes. 16 strips at their places, in each: hbf_wr_ctl (v2_e1, with 1 hbf_wr_dir), hbf_blk (v3) and, inside the outline of hbf_rd_core (c3), 4 hbf_ecc_dec (d1), 4 hbf_rd_dir (p3), 4 hbf_rd_port (p3), all with M4 to M7 and their cuts; outlines: ucie_adapter_wrap, hbf_link_dev, hbf_route, hbf_rd_core, hbf_mgt, hbf_boot, hbf_dat, all memories, all macros of the die. Complete layouts of the routed blocks: GDS of their runs | picture `lay/die/out/hbf_base_die_now.png` (541,582 bytes): whole die and one strip with the stage of every block |
No macro of the die has a finished layout in its present version. No ready.md line is written.

Proven (simulation):
- netlists of the synthesis beside the RTL, every output in every cycle, two seeds each, 0 differences: hbf_die_pins 60,000 cycles, bands 6,000 vectors each, hbf_die_aon 2,000,000 cycles; planted faults are found by the benches of aon and band; for the bench of the pins no fault was planted. The bands contain no logic, only repeaters, so their test says little. Marks in `lay/plan/synth_tests.json` (aon handed in 21:42). Results `lay/die/out/synth/*.txt`.
- die level before the merge (the circuits of section 1 are unchanged since, only hbf_base_die_ch and the channel below it have changed; the rows on the merged set are run by the die-level engineer): rst 9 of 9, func NCH=3 23 of 23, func with every always-on wire 6.7 ns long 23 of 23, real channel NCH=1 STAGES=4 all 6 (two after their expectation was corrected; those with 3 seeds).
Checked on the drawing with outlines: 8 bands x 68,158 nets and 5,159 always-on nets: 0 shorts, 0 opens, 0 loose wires, connected as the netlist of the RTL says (`out/check.json`, repeated at 22:20 on the drawing of 17:29; the drawing of 22:41 has the same wires between the parts, not checked again); 17,292 bumps, no rail mixed (`out/check_power.json`); nine windows of the kit's rule deck clean (`out/rules.json`).
Timing between the parts, early models, all four macros in, ps set-up/hold TT; SS; FF: down 652/127; 440/209; 752/76 - commands 499/339; 239/520; 634/233 - up -3/840; -308/1,052; 179/694 (up misses 1 GHz by 3 ps at TT, with estimated wires: 1,003 ps needed; the narrowest place of the die). With the extracted wires of the finished macro, 26 December: down 610/46; 484/95; 681/19 - commands 481/221; 249/357; 614/145 - up 88/585; -145/757; 235/477.
lclk PHY to strip 223..434 TT; reference clock to the strips 286..3,550 TT, up to 4,651 SS. Slews and loads over the limit at pins between the parts: 0 in all corners. File `out/sta/table.txt`.

NOT proven: anything with extracted wires; `real` with STAGES=4 on the merged channel (nobody has run it: with STAGES=0 the hbf_die_pins are only wires); rule check of the whole die (only windows); voltage drop with real strip power
(estimate 12 to 19 mV at the outermost strip for 0.3 to 0.5 W, `ir.py`); the way of rails VCCQ, VCC, VPPH, VPPL through the logic is not laid out (30 / 34 / 51 / 54 % of their bumps lie above logic; needs islands in the strips or a second thick metal).
Assumptions of ours: field of vertical connections in the middle, 4:1 serialisation to 4 Gb/s (758 connections per channel + as many supply, pitch 22.464 um, 12.7 mm2; serialisers and drivers left out), logic on rail VCCT 0.75 V, thick metal 0.02 ohm per square, seal ring, places of the global bumps, PHY as empty frame.

## 3. Next steps in order
Memory = peak of the container measured here, processor time from the logs. `cd lay/die`.
1. (Done on 26 December, see "After this note".) hbf_die_pins: stands in the queue (mem 2400), goes on at 5_2_route by itself. After a stop: delete `lay/runs/<run>/state`. Peak 2,972 MB in track assignment; global routing 3 min, detailed routing not measured yet. From the start on another machine: `./add_pins.sh` (6 min of processor time to 5_1_grt).
2. bands: `./add_band.sh 0 88`, `./add_band.sh 1 80`; placement 4 to 5 min and 1.1 GB, global routing 4 min and 2.8 GB; detailed routing is running, not measured yet. First band of an older version ended with 0 violations and 3.6 m of wire.
3. hbf_die_aon: `./add_aon.sh`; 1.6 min and 0.4 GB for the first phase. If hold fails at FF: `lay.py eco <run>`.
4. For each: `python3 lay/flow/lay.py wait <run> --max 540`, then `lay.py status` (accepted = connect sides lec rtl read drc drop); netlist: `tb/hbf_die_parts/run.sh chain <gl.v.gz>`, `ODD=0 run.sh band <gl.v.gz>`, `run.sh aon <gl.v.gz>`: must say "0 differences" or "0 wrong".
5. Timing between the parts from the finished models: `./sta.sh "TT SS FF"` (about 10 min at a load of 45, 0.6 GB). Must hold: hold >= 0 in all corners, set-up >= 0 at TT, 0 slews, 0 loads over the limit. The narrow place is "up".
6. Strip finished: enter it in `runs.json`, then `./c.sh build.py`, `./c.sh check.py`, `./c.sh check_power.py`, `./c.sh rules.py`, `./c.sh picture.py`, `./c.sh label.py`, `./sta.sh`, `python3 table.py`. build.py 3 min and 0.55 GB as it is now, check.py 4 min and less than 1 GB, check_power.py 10 min (load 45 to 50; `c.sh` prints the peak memory; `MEM=3000m ./c.sh ...` gives more). Full layouts of 128 pins and 8 bands will need more. All must report 0.
7. `real` with the pins in place: `./tests.sh real` (build about 50 min at a load of 50; takes the bench in `lay/rtl_die`, better the newer one of the die-level engineer).

## After this note: the bands, 26 December, 08:10 UTC (not by the author of this note)
**Neither band may be routed as it was: their output pins are too weak.** A band touches its neighbours, so each output also drives the wire inside the neighbour, up to 30 fF (section 4). The last cell of a way stands 143 µm from the pin on average, and nothing in the flow says so, because `repair_design` looks at the pins of cells only.
- Even band, routed (`ODD0_hard_v2`): laid out before `set_load 30` came into `flow/hbf_die_band.sdc`. With the load, 3,191 of its 9,093 outputs are slower than the 320 ps at which the library ends, the worst 531 ps (typical corner, extracted wires). Its stored sign-off shows a worst edge of 236 ps, without the load.
- Odd band, clock tree (`ODD1_hard`): has the load in its constraints and is no better, 4,742 outputs over 320 ps, the worst 646 (estimated wires).
- **Repair, in the flow since today:** `flow/hbf_die_band_grt.tcl` calls `flow/host_ports.tcl`, which puts a BUFx8 beside every output pin. Tried on the odd band behind its clock tree: the worst edge is 50 ps, the slack against the band's own budgets grows from 10.5 to 45.7 ps, 8,980 cells more, 6 seconds.
- **Next:** the odd band goes on from its clock tree. Its archive has the old script inside, so copy `hbf_die_band_grt.tcl`, `host_ports.tcl` and `port_buffers.tcl` from `flow/` into `lay/runs/hbf_die_band_asap7_1000_ODD1_hard/src/flow/` first. The even band starts from the beginning with today's files (`python3 flow/lay.py again hbf_die_band_asap7_1000_ODD0_hard_v2 --src .`); no database behind its clock tree is stored.
- `judge.py` refuses the even band for "set-up -307.7 ps". That number does not count: it leaves the neighbour a fifth of a 1 GHz period at pins whose wires belong to the 100 MHz reference clock. Against its own budgets (1,200 ps for each band) it keeps 47 ps with the load at the outputs, typical corner.
- The voltage drop of a band needs more than 9 GB of memory (the run was killed at 5 and at 9 GB). `drop.tcl` leaves out the filler cells since then; not tried again on a band. The rule check takes 301 windows of about 15 s each on one processor.

## After this note: the pins to the core dies, 26 December, 09:28 UTC (not by the author of this note)
**`hbf_die_pins` is finished: every check has passed. It keeps its routing (by another agent, commit fc1516a), but needed three repairs; the layout to use is the repaired copy `hbf_die_pins_asap7_1000_cg_hard_e1`.** It is clean in connections, pin sides, both formal comparisons and the rule check; its netlist and the RTL give the same outputs in 2 × 30,000 cycles.
- **Scripts.** The sign-off took the clock that leaves the macro (`clk_o`) as ideal and so left out its real way through the macro, about 200 ps. `signoff.tcl`, `eco.tcl`, `drop.tcl` and `edges.tcl` now let every clock with a source run through its cells. The 200 ps that the sign-off leaves to every neighbour do not count at these pins (`own_pins` in the .sdc): no neighbour ticks with them. The voltage drop stopped with "domain error", because the tool reports a period of 0 for a clock made from another one until it has settled it; `busy.tcl` does that first now.
- **Budgets at the pins**, in ps after the edge of `pins_clk`, typical corner. They were read off the finished macro, so they prove nothing alone:

| Signals | Until today | Now | The finished macro |
|---|---|---|---|
| `ni_*`, `nd_*` without their valid, from the strip | 50 to 500 | −50 to 400 | takes them from −269 to 406 |
| `nq_data`, up to the strip | 100 to 400 | 300 to 380 | sends 330 to 377 |
| `nq_valid` | 100 to 300 | 240 to 280 | sends 264 to 277 |
| `nc_ready` | 100 to 350 | 270 to 340 | sends 294 to 332 |
| `np_*`, `nr_ready` | 100 to 350 | 250 to 310 | sends 276 to 304 |

- **What counts instead**: two of these macros one below the other, every wire extracted and no budget in between; measured by two of us with separate scripts, equal to 0.1 ps. In the typical corner 1,000 ps leave 87.7 ps for what goes up (it just fits at 913 ps); what goes down holds by 46.2, 94.7 and 18.7 ps (typical, slow, fast). In the slow corner 144.5 ps are missing, as in most blocks (870 MHz).
- **Supply.** As routed, the supplies lose 35.2 mV (VDD) and 37.1 mV (VSS) where 35 are allowed on both together, all of it in the upper 10 µm: the last strap of M6 ends at 596.1 of 604.8 µm, so the 24 densest rows hang on the free ends of M5 straps 24 nm wide. Everywhere else VSS loses 14 mV or less. `flow/strap_more.tcl` (`python3 flow/lay.py straps <run>`) puts short pieces of M6 there, from each M7 strap to the M5 straps on both sides, where no signal lies on M6: 118 pieces, no cell and no signal moves. The copy loses 14.1 mV (VDD) and 14.0 mV (VSS) at the same 61.5 mW, 28.1 on both together. A new layout of this block needs the same step. The bands have the same grid but not this gap: their last strap ends 1.1 µm below the last row (calculated); their voltage drop has not been calculated yet.
- **The strip above** (`hbf_base_die_ch`) has the new times in its constraints. The macro takes `ni_*` and `nd_*` with the falling edge of `pins_clk`, so they are counted from there: 100 ps before it (needed: 94, 72 and 96 ps in the three corners), unchanged for 300 ps after it (needed: 231, 296 and 195). On the strip's trial t5 (clock tree, estimated wires) all of these pins are met in the typical corner with 150 ps in hand; `nc_ready` and `nr_ready` miss by 124 and 44 ps inside the strip.
- **The core dies** have to take what goes down with the falling edge or later: below the lowest macro it arrives only 12 ps before the next rising edge (typical corner, a clock that is high for half the period). Their registers are our assumption.
- **Hold between two macros is thin**, and a slower clock does not cure it: with 5 % spread on the chip it is −11.3 ps (typical) and −27.1 ps (fast), which our criteria do not ask for. A new layout with today's budgets is asked for only 20 ps there, this one has 46: ask for more then.

## 4. Traps
- Container memory is the first limit of these macros: many pins (6,000 to 27,000 per macro) cost memory in global and detailed routing, not cells.
- Pins of the parts follow from `channel.json` through `pinmap.py` into `lay/flow/*.pins`; never edit a `.pins` file by hand.
- `write_timing_model` writes the way of a clock that leaves a macro as an arc of the pin to itself, the level above takes 0 ps. `sta.py` (`clock_through`) repairs it; without it 380 ps per macro are missing and hold looks good when it is not.
- Parts that touch load each other with up to 28 fF inside the neighbour: `set_load 30` at every output and the first cell within 150 um behind every input. Neither part sees this in its own sign-off.
- Wires side by side for 100 to 200 um carry 0.26 fF/um after extraction, the estimate says 0.17: 187 slews over the limit in the first band. Cure: M2 and M3 nearly closed for the router (`hbf_die_*_grt.tcl`), SLEW_MARGIN 45 to 60.
- `clock_tree_synthesis -clk_nets` stops at clock gates, name the nets behind them too; `cts.tcl` sets the forbidden cells after the PRE_CTS hook.
- Data that run beside their own clock from macro to macro fail in hold; what goes down is registered with the falling edge. Do not "clean this up".
- `hbf_die_aon` takes everything from the channels through two flip-flops. No simulation shows the need (way there and back up to 8.6 ns, reference period 5 to 10 ns). Do not remove them.
- The kit's own power grid breaks its own rules; `lay/flow/pdn.tcl` holds the cure.
- Changing `inside.json` or a finished run changes nothing by itself: the die has to be built again; `build.py`, `check.py` and `table.py` read `runs.json` and never complain about an old picture.
- `lay.py add --fresh` of a run whose job still has the steps of a `redo` may start with those: look at the state afterwards.
- `lint_die.sh` answers with warning counts, "0 0 0" is clean.

FINAL 22:55 UTC

FINAL 22:55 UTC
