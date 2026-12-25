> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Channel strip (key chan): notes

**Where things are.** Floor plan: `lay/plan/channel.py` (source of channel.json, channel.md tables, channel.svg/.png, `plan/pins/<block>.txt`, `flow/pins/hbf_base_die_ch.txt`,
`flow/hbf_base_die_ch_place.txt`). RTL of the strip: `lay/chan/rtl` (hbf_base_die_ch.sv, hbf_channel.sv, hbf_way.sv). `lay/chan/sync.sh` puts it together with the newest files of
the other engineers (`overlay.txt`) in `lay/rtl_chan`. Flow: `flow/hbf_base_die_ch.{mk,sdc}`, `_pdn.tcl`, `_pdn_post.tcl`, `_ways.tcl` (places of the registers on long ways), `_clock.tcl` (plan
of the clock), `_depths_<corner>.txt` (clock depth of every core, written by `trial.sh`); general: `way_plan.tcl`, `clock_plan.tcl`, `pdn_v7_bars.tcl`, `pins_window.tcl`.

**Commands**
- after a change of ports or sizes: `cd lay/chan && ./sync.sh; ./stubs.sh && ./boxes.sh $PWD/stub $PWD/b1 && python3 ../plan/channel.py && python3 outline.py $PWD/outl && ./sync.sh`
- a core is finished: `lay/chan/freeze.sh <block> <run>` copies its abstract, models and GDS to `chan/real/<block>`; from then on `trial.sh` takes it in place of its outline
- layout: `lay/chan/trial.sh IO_LATENCY=<ps> [STOP=<step>] QUICK_MEM=1800 -- --steps "synth finish" --prio 60 --mem 2400 --fresh --tag <t>`; STOP=DETAIL_ROUTE ends before the detailed router (then the state is failed:finish, on purpose)
- only its synthesis, at once (2 minutes): `lay/chan/syn.sh <run>`, result in `chan/syn/<run>`
- do all parts and the strip fit together: `lay/chan/real.sh` (lint without black boxes)
- tests: `lay/chan/all.sh <out file>` (new simulator with the newest sources, half an hour, then the 25 tests of the channel one by one, one hour); one test again: `KEEP=1 CASE='\.refresh$' lay/chan/test.sh keep hbf_top top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`
- netlist against RTL (2 to 3 minutes): `lay/chan/lec/equiv.sh <run> [netlist]`; power over all levels: `python3 lay/chan/power.py <run> [TT|SS|FF]`; what a model says about pins and clock: `python3 lay/chan/libsum.py [-d] <lib>`
- one step of a run by hand, on a copy of its database: `lay/chan/hand.sh <run> <make target>` (container chan_hand; stop it afterwards, `make` stays busy)
- the worst paths by groups, single paths in full, slews and loads: `lay/chan/see/paths.sh <run> <step> <number of groups> [pin or port ...]`
- pictures and places: `lay/chan/see/look.py <run> <step> <png>`, `see/cong.py <congestion report>`; rule check of the power grid alone: `cd lay/chan/pdn && POST=post.tcl ./run.sh s`

**Long ways round macros** (`flow/way_plan.tcl`, for every block with much macro and little free room). Placer and resizer see straight lines: they put registers and repeaters of long ways over the macros, and
the legaliser moves them to any side. First trial: 10,384 places without a track after 10 rounds of global routing. The plan places the registers of the ways before the placer (`wp_regs <box> <names>`), afterwards
finds the free rooms between the macros, moves cells off the macros and puts a repeater (BUFx12f, since t5) every 120 um along the free way. In the strip: 2,618 nets, 7,531 repeaters, 0 cells over a macro, 5 minutes.
The pairs of synchronisers have to stand together BEFORE the plan works, else it puts a repeater into their closed net (ODB-0373): `hbf_base_die_ch_post_gp.tcl` does it. The search for a free place in the
common `sync_pairs.tcl` looks at every row for every fixed cell: 5 hours in the strip (38,680 fixed cells, 13,004 rows); the hook has a sorted one, 22 s.
A chain of reset registers that stands completely at its far block gives its first register the whole way in one cycle (-78 ps over 1.5 mm): `wp_regs` takes names with an index, so the first ones stand half way.

**Clock of a block full of macros** (`flow/clock_plan.tcl`). One automatic tree over 2.5 mm is useless. The plan names lines of repeaters (BUFx16f every 120 um since t5, before BUFx24 every 170), a branch to every macro and to every
group of flat registers. clock_tree_synthesis builds only the trees of the groups (`-clk_nets`). Afterwards the arrival at the pin + the depth of the core (CLOCK_DEPTHS, made by `libsum.py -d` from the
Liberty model: the time from the clock pin to the tick that fits hold and set-up of all its pins) is made equal over all branches with delay cells (HB4xp67, then BUFx4f).
Traps: clock_tree_synthesis skips every net behind an instance with source type TIMING; it finds nothing behind a net with one sink, so the nets have to be named; dummy loads have an open output;
in a Tcl regular expression one lazy quantifier makes the whole expression lazy.

**Power grid.** M5 0.024 wide on a track, M6 to M7 with a cut pitch of 0.080, pieces of M4 along their direction (method of die), vias between M7 and M8 as bars as high as the strap (`pdn_v7_bars.tcl`,
V7.M8.AUX.2). 0 violations in all 266 rules of the kit on 30 x 27 um. The offset of M6 (4.509) puts a pair of stripes into every gap between the cores; with 1.053 the gaps over hbf_route and hbf_link_dev had none.

**Look-ups.** hbf_rd_core wants the answers of hbf_blk and hbf_wr_ctl exactly LK_LAT = 4 cycles after its question, at its pins. hbf_blk takes one, so the strip has one register in front of its question and two behind
its answer (`u_way_lq`, `u_way_la`); hbf_wr_ctl has the same three behind its own pins. Without them reads got the answer to another question (0x7 for written pages, wrong data for blank ones): found by the tests of
the channel, not by those of the blocks.

**The gate between link and channel.** One register "open" for all ports is too slow: the gap between hbf_link_dev and hbf_route is 0.63 mm long, -56 ps after the clock tree. Now every port has a copy for reads and one for writes, next
to its pins (`hbf_way_open`, kept by the synthesis; place: `wp_near` in the ways file). An assertion compares all copies with the state.

**Netlist against RTL** (`lec/equiv.sh`). The cores are black boxes; every register gets back the name it has in the RTL, then the inputs of all registers, cores and pins are compared by a proof: 3,310 registers, 41,137 points,
all proven for the synthesised netlist of t2; with one gate of another kind it names exactly the register behind it. Needs `SYNTH_ARGS = -nofsm`: otherwise the synthesis gives the state machines another code and their registers are not found.

**Benches.** With random start contents a chain of reset registers that begins low gives no edge, and Verilator sees a reset only as an edge or at a tick: the blocks behind are in reset some cycles after the first
tick. `tb_patch.py` switches the assertions on after the eighth tick. The flash model keeps contents and marks ("never correctable") from one test to the next: in one simulation refresh, no_spares_left and others
fail behind read_codes and write_codes, alone they pass. So every test gets a simulation of its own (`seq.sh`).

**Memory and time.** The legaliser keeps about 40 bytes for every site of the core, whether something stands there or not: 4.3 GB for 644 x 2,488 um, the clock step the same. `flow/dp_bands.tcl` lets it work on four horizontal
bands one after another (rows of the others taken away, cells outside held fast): 1.2 GB with four bands, now eight, 24,261 cells moved by 1.15 um on average, `check_placement` clean. It is in front of every step that legalises (PRE_DETAIL_PLACE, PRE_CTS,
PRE_GLOBAL_ROUTE, PRE_FILLCELL). The first phase of a job in the queue has its own limit, QUICK_MEM.

**What the first placed channel showed** (t3, after the clock tree, TT, estimated wires; hbf_blk and hbf_wr_ctl real, seven outlines): 66,492 cells, 25.8 mW, branches of the clock equal within 25 ps, hold +28 ps, but 738 MHz.
Causes and repairs: hbf_sbreg_mux 1,340 ps from x_rp to give (credits counted a cycle later, receiver of a packet decided when it is written, register behind the pins of the PHY); ib_ready of hbf_wr_ctl, 547 ps after its clock,
then 337 ps inside hbf_blk (`u_way_ib`: a request that stands until its answer, for ib_ready means "done", not "taken"); five idle signals that met in one gate far from its register (`idle_q`).

**lived / awake** (review of the die level): `lived` low = the channel has never lived since power came; it starts a reset through a chain of its own and nothing hangs on it but this and the first start of hbf_mgt (`first`). `awake` is the answer.

**Times at the pins in the three corners.** What the die gives (constraint.sdc: `$early` = 0.75 at FF, else 1) counts for the earliest arrival of what comes from the core dies; without it hold at FF looks better than it is.

**Real pins before the cores are finished** (`early.sh <block> <run> <corner>`). As soon as a core has its clock tree, its model with estimated wires stands in for the outline: 4 minutes for each corner. Outlines had assumed
200 ps at every pin; real pins need up to 760 ps before the tick. `trial.sh` takes for every core the finished layout, else the early model, else the outline. `fresh.sh` says when a core has a new clock tree.
`WHATIF=1 see/paths.sh <run> <step>` puts the newest models on the cells of an older trial with an ideal clock: the ways that are too slow for the real pins, in three minutes instead of a new trial.
Trap: with an ideal clock OpenSTA starts a way out of a macro at its first leaf and ends it at the last one, so ways that start in cores look too fast by the spread of the tree (up to 191 ps in hbf_dat). `paths.tcl` takes it off.

**What the real pins showed** (t4's cells, TT, 1,000 ps): adapter -> link -> adapter -500 ps (pl_state_sts to lp_valid through the link without a register; repaired in the adapter: its header stage loads with pl_trdy);
nc_ready of channel 0 -402 (508 um and 557 ps deep; hbf_dat v4 has a stage at the pins); hbf_dat's mp_valid -169 (the synthesis had merged it with an equal register 780 um away; v4 stores the inverse); the way
ad_op -> hbf_blk -> ad_ready -> hbf_mgt -46 (two cycles allowed, because ad_op stands still as long as ad_valid is high: assertion a_ad_op); reset of hbf_dat 1,435 ps before the tick (four cycles allowed).

**Repeaters.** ps per um of a long wire on M4 to M7 at TT (`see/repeat.py`): BUFx12f every 90 to 140 um 0.45, BUFx16f 0.47, BUFx6f and x10 0.50, BUFx24 0.51, BUFx8 0.55, BUFx4f 0.57.
Between pins that all stand fixed (`wp_fixed_net`: the 4,260 ways from hbf_dat to the lower edge) the way is cut into equal pieces, up - across at a height of its own - up; the synthesis has put buffers in front of ports, they count
as ends (`wp_port_buf`). Gaps too narrow for the general plan: `wp_gap <pin> <x> <y0> <y1> <number> <cell>`.

**Clock for the core dies.** It passes through hbf_dat, because nothing else can reach the lower edge. Up to t4 hbf_dat's pins drove the two ports over bare wires of 525 and 203 um; now `cp_out` gives each a way with repeaters and `cp_beside` makes both
arrive at the same time, 30 ps after the tick of hbf_dat. Delay cells pass the falling edge later than the rising one (HB4xp67 66 against 53 ps): t4 left 307 to 419 of 500 ps low at the cores (TT); an inverter behind every delay cell,
in pairs, makes it even. `CORNER=<c> see/paths.sh` prints tick and low phase at every core.

**Corners measured on finished blocks**: clock tree SS / TT 1.25 to 1.33, FF / TT 0.81 to 0.85; from the clock to an output 1.36 and 0.75 to 0.79.

**Whole channel.** `whole.py [file with the worst ways of the strip]`: MHz and hold of every block at three corners from the newest layout, and which block sets the clock. `same.py`: every file that the layouts read against the merged set, module by module.
