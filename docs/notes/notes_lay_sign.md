> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Notes: common flow and judgement of the layouts (key sign)

All paths below `lay/`. Common files: `flow/`. Backups of every earlier state of a common file: `sign/old/`.

## What a block goes through
`flow/lay.py add ...` puts a layout into the queue, `lay.py daemon` starts it in a container of its own, `flow/all.sh` runs the steps:
`quick` (synthesis to clock tree) or `synth`, `finish` (all of it, then the ports are drawn as metal), `abstract`, `signoff`, `gates`, `picture`.
As soon as a layout is done the queue adds two jobs by itself:

| Job | Step | Question | Script | Proof that the script sees faults |
|---|---|---|---|---|
| `<run>.check` | connect | do the shapes connect what the netlist says; pins covered by metal; macros the checked ones | `connect.py`, `mdrc.cpp` | `connect_prove.py`: 150 planted faults, comparison with KLayout |
| | sides | pins where the plan wants them | `pin_sides.py` | - |
| | lec | finished netlist = netlist of the synthesis, all inputs and states | `lec.py` | planted faults in every run |
| | rtl | netlist of the synthesis = RTL, all inputs and states | `lec_rtl.py` | planted faults in every run |
| | drc | rules of the kit's deck, unchanged, on an own geometry engine | `drc_asap7.py`, `drc_own.py`, `mdrc.cpp` | `drc_prove.py`: 259 of 266 rules broken on purpose, same places as KLayout; the 7 others can never fire in the deck itself |
| | drop | voltage drop on VDD and VSS at 1.0 GHz, TT, every hard macro with the power of its own sign-off | `drop.tcl` | known states of the FP4 group with and without the rows' power |
| `<run>.read` | read | has the synthesis read the RTL as the simulator reads it (runs right after the synthesis, before the routing) | `gate_test.py --read`, `plan/sims.json` (key `read`) | a block with a misread index in it (`sign/lec/test`): its own test passes, `rtl` says equal, `read` names the register |
| `<run>.sim` | sim | the block's own tests with the finished netlist in place of the RTL | `gate_test.py`, `plan/sims.json` | up to three valid, ready or other one-bit outputs inverted, one per run, every one must be seen |

**What `rtl` does not say.** It compares the netlist with the RTL as slang, the reader of the synthesis, has understood it. Where slang and the simulator understand a line differently, both sides
of `rtl` are wrong in the same way and it says "equal" (found in the link block: `x[2'(i + k)]` with `int` variables is element -1 for slang and element 3 for the simulator). So there is the step `read`: the design as slang
has read it, written back as Verilog, runs beside its RTL in the tests of the block, and every register, array word and output is compared at every clock. The result says how many register bits the tests have moved: what stood still has
not been compared. Behind the tests both get the same random values at all inputs for a million clocks (own small driver, another habit every 256 clocks), which moves what the tests do not reach; a difference there wants an eye first, because
random values also do what no neighbour does. A block without a bench gets the line `"read": "none"` in `plan/sims.json`: random values only. The same answer give the tests of the block on the netlist of its synthesis (`1_2_yosys.v`); the owner sends the line, `sign/dev/synth_mark.sh <run> <block>` makes the mark of the netlist again, and only then it is entered in
`plan/synth_tests.json`. It holds for this netlist only: `lay.py` compares the mark. A misread run stops with the state `failed:misread:1` before its routing.

**Why no count of planted faults stands beside the simulation of a netlist** (changed 25 December, 16:45 UTC): a random inverted gate shows how much of the circuit a bench reaches, not whether the netlist is right.
The two short tests `mixed` saw 1 of 3 such gates in `hbf_rd_dir`; that says something about these tests (rare cases are not in them) and is no evidence for the netlist. Evidence is the chain rtl, lec, connect, whose
planted faults must all be found or be proved to change nothing. The simulation is a second look with the block's own bench; its self-check only shows that the bench looks at the netlist at all. The raw file `sim.json` keeps everything.

`python3 flow/judge.py` reads all of it and writes `plan/judged.md`, one line per block, against section 5 of `brief/layout.md`. What only eyes can judge
(picture, remarks) stands in `plan/judged_notes.json`. `FLOW_ROOT=<lay>/runs python3 flow/collect.py` writes the table `results/layout.json`.

## Rules for everybody
- More than 1 GB of memory only through the queue (`lay.py`), so that it is counted; that holds for simulations, builds, comparisons and scripts of one's own as well, not only for OpenROAD, Yosys and KLayout (main, 25 December, 20:41 UTC).
  `docker stats --no-stream` shows what every container takes. End what you no longer need, a paused container keeps its memory.
- A constraint file is read at global level. Whatever names it sets, `signoff.tcl` puts its own back behind it (since 20:50); names of `clock_plan.tcl` and of your own scripts are not protected.

## Commands
- one check again, the others stay: `flow/lay.py check <run> --steps "lec rtl drop"`; sign-off again: `flow/lay.py redo <run> --steps signoff`
- netlist tests of a new block: a line in `plan/sims.json` (`test`, `src`, `faults`, `pair`, `mem`), then `flow/lay.py sim <run>`; settings like `CASE=...` may stand in front of the test
- pins of any GDS file without LEF or netlist: `flow/pin_gaps.py <gds>`; repair `flow/mdrc.py pins <gds>`

## Numbers of the sign-off (`signoff_<corner>.txt`, lines SIGNOFF)
Two sets. The first is the kit as it is: no clock uncertainty, no spread, no load at the outputs. `strict_*`: 25 ps (set-up) and 10 ps (hold) clock uncertainty, 5 % spread
on cells and wires with the common part of the clock paths counted once, 5 fF at every output. The kit has no data for these, the values are ASSUMED; the reasons stand in
`signoff.tcl`. `setup_pins_rule_ps`: 200 ps of 1,000 for the neighbour at every pin, whatever the block's own .sdc says. `out_edges_over_100_ps`, `out_edge_worst_ps`: edges at our output pins with 30 fF behind them, a number for the level above, no criterion. `fmax_mhz` is the shortest period between own registers.

## Added on the last evening
* `lay.py eco <run>`: hold repaired in a finished layout. Delay cells go into free places beside the pins that miss 6 ps at FF, only the cut nets are routed again. hbf_wr_ctl v2: hold -11.3 -> +6.8 ps at FF, 14 cells, 28 nets,
  11 processor minutes; the run `<run>_e1` is checked like every other one.
* `lay.py again <run> --src <RTL>`: a run on another machine from its job file alone. Rehearsed in an empty folder with hbf_sync_all: same netlist, same 28 numbers at every corner, same check results.
* Energy of the memories: an access costs what it did before, a clock without access 3 % of it (assumed; before, every clock cost a full access). `power_full_memories_mw` in the sign-off = every memory accessed in every clock, and this is what
  the voltage drop is computed with. Sign-offs made before 21:15 on 25 December show too much power for blocks with memories (hbf_blk v3).
* `judged_notes.json`: `picture` (who has looked, what is there; without it a block is not accepted), `note`, `rtl_today` {file: first 8 digits of its md5}: a later text of the RTL that is proved to be still this netlist, `rtl_exception`: text for a block whose proof ended
  undecided (only the decoder has one). A newer version counts only when it is finished.
* Cells of the kit that the RTL names itself get their function from the Liberty files in `read` and `rtl`; modules that the synthesis keeps are made flat first, so that their registers are compared as well.
* KNOWN FAULT: the two numbers for edges at the output pins are too good at long wires, because the load is set after the wires have been read (`load_order.tcl` of the write path shows it).
