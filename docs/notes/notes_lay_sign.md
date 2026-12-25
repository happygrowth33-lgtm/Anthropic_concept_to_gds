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
| `<run>.sim` | sim | the block's own tests with the finished netlist in place of the RTL | `gate_test.py`, `plan/sims.json` | one inverted gate per run, must be seen |

`python3 flow/judge.py` reads all of it and writes `plan/judged.md`, one line per block, against section 5 of `brief/layout.md`. What only eyes can judge
(picture, remarks) stands in `plan/judged_notes.json`. `FLOW_ROOT=<lay>/runs python3 flow/collect.py` writes the table `results/layout.json`.

## Commands
- one check again, the others stay: `flow/lay.py check <run> --steps "lec rtl drop"`; sign-off again: `flow/lay.py redo <run> --steps signoff`
- netlist tests of a new block: a line in `plan/sims.json` (`test`, `src`, `faults`, `pair`, `mem`), then `flow/lay.py sim <run>`; settings like `CASE=...` may stand in front of the test
- pins of any GDS file without LEF or netlist: `flow/pin_gaps.py <gds>`; repair `flow/mdrc.py pins <gds>`

## Numbers of the sign-off (`signoff_<corner>.txt`, lines SIGNOFF)
Two sets. The first is the kit as it is: no clock uncertainty, no spread, no load at the outputs. `strict_*`: 25 ps (set-up) and 10 ps (hold) clock uncertainty, 5 % spread
on cells and wires with the common part of the clock paths counted once, 5 fF at every output. The kit has no data for these, the values are ASSUMED; the reasons stand in
`signoff.tcl`. `setup_pins_rule_ps`: 200 ps of 1,000 for the neighbour at every pin, whatever the block's own .sdc says. `fmax_mhz` is the shortest period between own registers.
