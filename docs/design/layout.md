> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Layout of every block of the HBF base die (7 nm kit ASAP7), then one channel, then the die

The user, 25 December 05:50 UTC: "go layout for all". HBF base die first, the NPU blocks after it. The UCIe PHY stays out (an outline).
Result wanted: GDS of every block, of a complete channel strip and of the 16-channel die, each with clean routing, timing in three corners,
a rule check and a simulation of the finished netlist. No invented values; what is an assumption says so.

S=$S   M=this repository (shared RTL and tests; other engineers still change it)

## 1. Levels and metals
| level | what | signals | power |
|---|---|---|---|
| 1 | hard macros of 10,000 to 70,000 cells | M2 to M5 | M5 stripes are its power pins |
| 2 | cores: hard macros + memories + flat cells between them | up to M7, also above macros and memories | M6 stripes feed the M5 of the macros and of the memories, M7 stripes are its power pins |
| 3 | channel strip: cores + bands of flat cells | up to M7, only in bands and gaps | M8 |
| 4 | die: 16 strips, always-on part, outlines of the PHYs, fields of vertical connections | M8, M9 | M9, bumps |
Memories are outlines (LEF, Liberty; no transistors: the kit has none with two ports). They are made by flow/ram_macro.py and stand in $S/lay/rams
(all sizes of the channel). Assumption: 1.5 times the area and 1.15 times the delay of the kit's placeholder with one port. Clock to output 251 ps,
set-up 50 ps. Metal 5 and up is free above them. More sizes: run ram_macro.py with the old and the new list together (list: first lines of rams.sv).

Measured facts (7 nm, typical): wire with repeaters 0.60 ps/um up to 200 um, 0.77 ps/um up to 500 um between registers; register to pin 25 ps + 0.55
to 0.69 ps/um. A cell takes 0.11 to 0.15 um2. SS is 1.52 times slower than TT, FF 0.72. Our FP4 row: 38,000 cells in 92 x 92 um with M2 to M5, 0 violations.

**Clock: 1.0 GHz at TT (0.70 V, 25 C) at every level.** Level-1 blocks aim at 900 ps where synthesis allows it, 1,000 ps otherwise. Always report
SS and FF as well: at SS (0.63 V, 100 C) the limit is lower, we say so. Hold must be met in all three corners.
A path that crosses a core (more than about 600 um) needs a register on the way. Latency is cheap here (a page takes 2 us, a few ns do not matter),
throughput is not: 192 GB/s per channel must stay.

## 2. Floor plan of die and strip, version 0 (owner chan publishes version 1 in $S/lay/plan/channel.json and .md; that one then counts)
Die 10,975 x 16,000 um, origin in the middle. The 16 UCIe modules stand at the edge towards the NPU in four groups of four (bump map of the specification:
x = -4.69 to -3.12, -2.10 to -0.52, +0.52 to +2.11, +3.12 to +4.69 mm, y = 6.09 to 7.15 mm). Each group has its four strips right behind it: pitch of the strips
648.0 um inside a group, groups centred at x = -3,905, -1,310, +1,315, +3,905 um; strip 643.68 um wide (1,490 x 0.432). The strips start at about y = +5,900 and
grow downwards; the field of vertical connections (assumption: 10.2 x 1.18 mm, arXiv 2607.10186) lies in the middle of the die, y = -590 to +590. Between PHY and strip a band for
the wires that spread from the module pitch (394 um) to the strip pitch. (First plan, with seven of twelve areas guessed; today's plan of a channel is `flow/plan/channel.json`, picture `docs/img/hbf_channel_floorplan.svg`.)
Inside a strip, v counts from its top edge (UCIe side) towards the core dies:
- v 0 to 340: ucie_adapter, FDI, hbf_link_dev, hbf_sbreg, clock-domain crossings of hbf_base_die_ch; RDI pins (2 x 2,048 data) on the top edge
- v 340 to 400: hbf_route
- v 400 to 2,300, left: hbf_rd_core, 430 wide. Right, 210 wide: hbf_wr_core, hbf_blk, hbf_csr, hbf_log, hbf_boot, hbf_therm
- v 2,300 to 2,380: hbf_cmd; pins to the core dies on the bottom edge; hbf_pins carries them on to the vertical connections
Macros may be mirrored (MX, MY, R180), never turned by 90 degrees. Convention for pins: host side = top edge, core-die side = bottom edge, memories and
settings left and right; between two neighbours the pins face each other.
Blocks with thousands of pins and few cells are not hard macros (a track of M4 or M5 per pin: 0.048 um, use at most half of an edge): hbf_rd_xbar (6,600 pins),
hbf_rd_fill (5,300), hbf_cmd (6,700), hbf_route (14,700 as one block) stay flat cells of the level above, or are cut per port.
hbf_pins holds STAGES registers on purpose: they stand along the way to the vertical connections, about 600 um apart.

## 3. Tools
`python3 $S/lay/flow/lay.py -h` : the queue. ALL runs of OpenROAD, Yosys or KLayout that take more than a minute go through it (4 processors and 16 GB for
everybody; the queue looks after the memory). Example: `lay.py add hbf_rd_dir 900 FILES="rtl/hbf/hbf_pkg.sv ..." PARAMS="PL_LG 7" GATE=1
HARD="$(python3 lay.py size 3528 50)" IO_LATENCY=120 --prio 80 --mem 1000`, then `lay.py wait <run> --max 540` (repeat), `lay.py show <run>`.
The sources are copied when the job is added, so later edits do not disturb it. `--steps synth` for area and clock limit after synthesis only.
Runs stand in $S/lay/runs/<run>: flow.log, logs/, reports/, results/asap7/<block>/base/6_final.{gds,odb,v,def,spef}, <block>.lef, <block>_typ.lib,
views/<block>_{TT,SS,FF}.lib, signoff_*.txt, gates/<block>_gl.v.gz, <block>.png, <block>.gds.gz. `make` inside goes on from the last finished step.
Priority: channel 95, cores 90, level-1 blocks 80, trials 60, NPU 30, rule checks 20. Give --mem honestly (peak in MB): 40,000 cells need about 1,100, 65,000
about 1,300; a run above 1.5 times its --mem is killed.
Files of a block: flow/pins/<block>.txt (pins by side), flow/<block>.mk (settings of ORFS, macro placement, own power grid: see pe_group_fp4.* and
mac_tile_fp4_core.* as worked examples of levels 2 and 3), flow/<block>.sdc (read after constraint.sdc). $S/lay/flow is shared: edit only files of your own blocks.
Common files (config.mk, constraint.sdc, all.sh, signoff.tcl, lay.py, ram_macro.py, collect.py) belong to `sign`: ask by a line in docs/design/layout_news.md.
Known traps: a module that is a macro must not be among FILES (its cell then comes from the .lib, without parameters); ASAP7 tracks of M4 lie at
y = 0.012 + 0.048 i; steps of macros 0.432 um in x and y; pins of macros on tracks; IO_LATENCY is the delay of your own clock tree in ps
(look into 4_1_cts.log and set it right); hold at pins looks bad if it is wrong: `hold_reg_wns_ps` counts register to register.
GATE=1 gives clock gates (power). CTS and routing repair hold by themselves.

## 4. RTL
The layout may ask for other RTL (registers on long ways, a block cut in two, a memory in place of thousands of flip-flops). You may write it, in your own copy
$S/lay/rtl_<key> (cp -r of $M/rtl, $M/tb, $M/third_party), never in $M. Function stays the same for the neighbours apart from latency; the tests of the block
must pass on your version (command lines: header of its tb/<name>/run.py; use BUILD_ROOT=$S/build/lay_<key>, JOBS=1, PATH=$S/eda/bin:$PATH). Write down what
changed and why. The main session merges it. Engineers still work on hbf_wr_*, hbf_blk*, hbf_boot*, hbf_base_die*: lay out what is there now;
`lay.py stale` shows later which runs have to be repeated, and your scripts must make that one command.

## 5. When a block counts as finished
routing violations 0; set-up slack >= 0 at TT for 1,000 ps (with 200 ps left for the neighbour at every pin); hold register to register >= 0 in TT, SS, FF; no unconnected
pins, no max-slew or max-capacitance violations worth naming; every pin on its side; the finished netlist passes the tests of the block (sign does that, or you);
rule check with the KLayout deck (sign). Not reached: say exactly what is missing. Look at the picture of every layout (Read shows .png files).

## 6. Who does what (keys)
- read: hbf_rd_core as level-2 core: hbf_rd_port x 4, hbf_rd_dir x 4, bch_dec x 4 as macros, 44 memories, crossbar, fill and sense flat. The buffer memories
  (8 of 2,048 x 514 bits, each four columns of 102.4 x 164.2 um) make it large: ways above 600 um need registers. Suggested: a level-1-like macro per group of planes
  (hbf_rd_dir + its two buffers) with registers at its edge.
- write: hbf_wr_core and hbf_blk as level-2 cores (their logic units as macros where it helps, 8 data memories, 30 small ones)
- host: hbf_route (cut per port or flat), hbf_csr, hbf_log + its memory, hbf_boot, hbf_therm, hbf_cmd, ucie_adapter, hbf_sbreg, hbf_base_die_fdi: hard macros
  where they are macros by their pins; for the flat ones a proof that they close timing (a run by themselves)
- link: hbf_link_dev (open AXI-over-UCIe core of Tenstorrent). As it is, its buffers are flip-flops and it is far too large for one run.
- chan: floor plan of the strip with real outlines, version 1 early; later the strip itself
- die: the die of 10.975 x 16 mm: 16 strips, hbf_aon + hbf_rst (reference clock), hbf_pins, PHY outlines, fields of vertical connections, bumps, wires between them; GDS and pictures
- npu: the blocks of the NPU die in the same way, at low priority (the base die goes first)
- sign: common flow files, fast rule check, connectivity check, simulation of finished netlists, judgement of every finished block
Names of runs that others may use as macros: one line per block in $S/lay/plan/ready.md: `<block> <run> <width> x <height> <what is still missing>`.
Notes: docs/notes/notes_lay_<key>.md (short, facts first). Never print whole logs. Take times from `date -u`.
Engineers who work on the RTL of these blocks read docs/design/hbf_die_errata.md; a fault you find in their RTL goes as one line into docs/design/layout_news.md.
