> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Layout of the smaller blocks of a channel: adapter, hbf_route, hbf_mgt, hbf_boot, sideband, synchronisers

Files: RTL and benches `lay/rtl_host` (copy of the shared state, newest version merged with `lay/host/update.sh`); adapter `ucie_repo/rtl/ucie` (its owner has taken over my two changes);
flow `lay/flow/{ucie_adapter_wrap,hbf_mgt,hbf_route,hbf_boot,hbf_sync_all,hbf_sbreg,hbf_sbreg_host,hbf_base_die_fdi,hbf_cmd}.mk`, pins `lay/flow/pins/`, power grid
the common one (`flow/pdn.tcl`). **Everything again for a newer RTL: `bash lay/host/runs.sh`** (or `runs.sh adapter`, `route`, `mgt`, `boot`, `sync`, `sbreg`, `sbhost`, `fdi`, `cmd`).

## State
Table at the end of the work; until then `lay.py status hbf_`, `lay/plan/ready.md`.

## Changes of the RTL and why
A wire with repeaters takes 0.60 ps/um (TT), so 1,000 ps reach about 700 um with logic at both ends; the strip is 644 x 2,488 um.

| block | change | why |
|---|---|---|
| hbf_mgt (new) | hbf_csr, hbf_log with its memory 256 x 128 and hbf_therm in one macro, a register at every pin that crosses the strip | otherwise all wires between them would be pins of three small macros; the memory of the log lets only metal 5 and up over it, so it belongs into a core with metal 6 and 7 |
| hbf_csr | settings of the read path change only when hbf_route has a gap and hbf_rd_core has been idle for 16 cycles in a row; the next command goes 16 cycles later | outside review 1.13, and up to eight registers in the wires `rd_idle` and `cfg_*`; the shared file does it with `fl_idle && rd_idle` in one cycle |
| hbf_route <-> hbf_csr | serial link of 32 bits each way (`hbf_adm_rt`, `hbf_way`) in place of 4,888 wires; a place per port and kind, so nobody waits for another port; settings of the read path change only in a gap (`cfg_ask`, `cfg_free`) | the two blocks stand 480 um apart. An ADMIN write holds up the write data behind it at its port for about 50 cycles |
| hbf_route | eight halves (port x direction), each with its own copies of the common state (`hbf_tap`), one register more on the way between the halves and what they share | the block is 627 um wide: a common state in the middle would reach 310 um in every cycle |
| hbf_boot | tables, sequencer and folded decoder stay in hbf_boot; what touches the 1,152-bit data of the core dies went to `hbf_boot_dat` inside write's hbf_dat; between them 100 + 90 wires with 2 registers (`MR_WAY`) | these cells stand at the pins of the core dies, over the whole width of the channel |
| bch_dec_seq (new) | decoder of the start-up: the same answer bit for bit (200,000 words compared, 0 different) in 88 cycles in place of 9 | an eighth of the area of `bch_dec`; it reads a few dozen pages per start |
| hbf_cmd | `MR_LAT`: cycles from `mp_valid` to `mr_phys`, 4 in write's hbf_dat | the table of the blocks (hbf_blk) stands outside the core, with registers on the way there and back |
| ucie_adapter_tx, ucie_adapter_rx | the two registers at the RDI output are used in turn, so `r_pl_trdy` moves a pointer (16 flip-flops) and no longer opens the clock gates of 4,096 registers; the register of the received flit loads with `rx_open`, not with `r_pl_valid` | PHY and die-level wires leave 350 ps at these pins. After the clock tree at 950 ps: `r_pl_trdy` +58 ps (before -65), `r_pl_valid` +250 (+3), register to register +68 (+19). Same pins in every cycle, proved by induction for all inputs (`build/lay_host/eq_tx`, `eq_rx`) |
| ucie_adapter_tx (chan, 17:44) | the 2,048 registers of the header stage and their selection follow `pl_trdy`, a register, not `take = lp_valid && lp_irdy && pl_trdy` | adapter -> hbf_base_die_fdi -> hbf_link_dev -> adapter has no register between: 376 ps too late at 1,000 ps, TT. Same pins in every cycle, proved for the whole sender with the parameters of the layout and all inputs (`eq_head/eq.py`, flit shortened to 128 bits, check sums open; a planted fault makes it fail). Price of this and the last line but one, calculated by the adapter's engineer: the clock of 4,048 flip-flops no longer stops when nothing comes, 4.4 mW per adapter, 71 mW per die |
| hbf_csr_pkg | reset values TTTEMP 0x00D0B028, THCFG 0x00AD80D2 | errata of 18:20, file of csr |
| hbf_sync, hbf_sync_rst | one kept module `hbf_sync_ff` per bit with registers `meta` and `q`; parameter STAGES gone | see "Synchronisers" |

The neighbours see the same function but for latency. The start-up takes longer with the folded decoder: 79.2 us from power-up to the first command in the small
configuration of the bench (PL_LG = 4, BLK_LG = 3), 66.5 us after a reset.
In the full size with the times of real core dies (`tb/hbf_boot/run.py time PL_LG=7 BLK_LG=10 LB_W=6 SPARES=4 LIMIT=16000000 REST_LG=10`, simulated; before the split by the formula of that test):

| start | split, us | before, us |
|---|---|---|
| new device (each of the 128 x 69 factory marks costs one question more over the link) | 1,548.8 | 898.5 |
| contents given up after a loss of power | 700.0 | 534.5 |
| after an orderly stop (two erases, one new copy) | 8,401.1 | 8,237.8 |
| warm, after a reset | 242.1 | 191.0 |

## hbf_route: one flat macro, not a macro per AXI port and not flat in the strip
Measured after its clock tree (`lay/host/cuts.sh hbf_route_asap7_900_cg_hard "107.6 215.2 322.7 431 479.5 527 574.5" 4_1_cts`, `edge.sh`, `tree.sh`; TT, wires estimated). The outline is as wide as the
channel, every port stands between its pins above and below: 627.264 x 45.36 um, 72,683 cells, 10,877 um2, 9,890 pins (14,700 before the serial link to hbf_csr).

| | one macro (chosen) | eight macros, one per port and direction | flat in the strip |
|---|---|---|---|
| pins | 9,890 | 15,636: at the seven borders 243, 352, 314, 608, 517, 445 and 394 signals cross, each with two more pins | 0 |
| cells | 72,683 in one run | about 9,100 each, below the 10,000 that a level-1 macro should have | the strip has 66,843 flat cells (chan, trial t4) and 2.4 GB of memory: more than twice as many |
| clock | 1,139 MHz after the clock tree; at every pin at least 98 ps beyond the 180 ps of the neighbour | the state that the ports share (tell, idle, empty, flush) would need a budget at two pins on every way | not tried |

## Output pins: a strong cell beside every pin
`flow/host_ports.tcl` (read's `port_buffers`, called by `host_tree.mk` before the global routing). The port buffers of the flow are BUFx3 and stand where the placement likes them;
nothing in the flow repairs an edge at a port. Outputs with edges over 100 ps, 30 fF at every pin, wires estimated, TT, behind the clock tree (`lay/host/ports_try.sh <run>`, 25 Dec):

| block | before | worst | after | worst | least set-up slack at a pin, before / after |
|---|---|---|---|---|---|
| ucie_adapter_wrap | 2,201 of 4,476 | 499 ps | 0 | 79 ps | 30.1 / 30.9 ps |
| hbf_route | 2,249 of 4,943 | 503 ps | 104 | 391 ps | 60.5 / 79.4 ps |
| hbf_mgt | 117 of 331 | 475 ps | 3 | 239 ps | 278.6 / 327.2 ps |

What is left are long ways in front of the new cells; those end at a cell now, so the repair behind the global routing sees them.

## Synchronisers
Every bit that crosses between two clocks ends in `hbf_sync_ff`, two flip-flops `meta` and `q` in a module of its own. How the pair stays together:
1. Synthesis: the module is kept (`keep_hierarchy`), so nothing is shared, doubled or moved across its border (no retiming, no clone).
2. Layout: `flow/sync_pairs.tcl` closes the wires between the two for every repair and puts flip-flop, inverter (the flip-flops of this library give out QN) and flip-flop side by side in one row before
   the detailed placement; they stay there.
3. Timing rules between the clocks: `flow/sync_rules.tcl`. A level has no limit in time; a number (`hbf_sync_bus`, `hbf_sync_req`) gets one period of the reader for its way, the second one is reserve.
   `set_clock_groups -asynchronous` would hide a bit of a number that comes too late, so it is not used.

`hbf_sync_all` (tb/hbf_die) holds every kind once and is laid out alone as proof: run `hbf_sync_all_asap7_900` (900 ps, 200 MHz on the other side; `lay/host/sync_check.sh <run folder>`,
`lay/host/sim_sync.sh gates <netlist>`), finished on 25 Dec, 21:19:

| | measured in the finished layout |
|---|---|
| pairs side by side, no gap | 29 of 29; the partner stands at most 1.674 um away, the wire between them has at most 0.36 um |
| time to decide for the first flip-flop | at least 806.9 ps TT, 754.1 SS, 833.9 FF, of 900 |
| routing violations, connectivity | 0, clean |
| proofs | equal to its RTL (1,200 functions) and to the netlist of the synthesis (892 functions); planted faults found |
| finished netlist, three seeds: 2,139 requests, 2,097 answers, 4,039 levels, 180 resets | 0 faults |
| clock, hold between registers | 3,270 / 2,226 / 4,475 MHz, +46.9 / +67.5 / +32.0 ps at TT / SS / FF |

In the RTL `tb/hbf_die/cdc.py` finds 3,813 flip-flops and
0 crossings without a method; 16 of 16 planted holes are found.

## Outside review (pull request 1)
Merged with `lay/host/update.sh` at 12:25, 12:46, 13:04 and 13:28 UTC: hbf_csr_job, hbf_csr, hbf_route, hbf_route_join, hbf_therm, hbf_boot, hbf_sbreg_mux, hbf_sbreg, hbf_sbreg_host,
hbf_base_die_fdi, the adapter. In the split hbf_route the repair of 1.12 stands in both halves of a port (`ra_empty`, `wa_empty`); the fault itself did not occur there, because the halves see
the flush for 7 cycles longer. The assertion `a_steady` of tb_hbf_csr.sv covers a read core that is still busy; with the old rule it fails after 1,553 ns (`settings_under_traffic`).

## Tests in lay/rtl_host
`MGT=1` puts hbf_mgt in place of its parts, heat set by hand; `MGT=2` with the real hbf_therm: the tests then set the temperature (85, 100, 105 C) and not the state. New: `heat_by_itself`
(temperature wanders over all thresholds, STAT, TMON and the log follow). `exchange_after_exchange` cannot bring the second exchange nearer than 50 cycles to the first one here, because the data of an
ADMIN write take that long over the link; the case that rule `a_rise` is about does not exist in this version.

## State at the end of the work (25 December, 22:50 UTC)
Finished: hbf_sync_all (1,374 cells, 21.655 x 21.655 um, 0 routing violations, all checks). Placed with clock tree, not routed: ucie_adapter_wrap, hbf_route, hbf_mgt, hbf_boot (hard macros), hbf_cmd, hbf_sbreg, hbf_sbreg_host, hbf_base_die_fdi (proofs). The table with all numbers, what is proven and what is not, and the next commands stand in the hand-over note of this key.

Faults found on the way to these layouts:
- The split hbf_route let a later request overtake an earlier one in the same cycle (my own cut, repaired, tested).
- Four clock gates of the adapter drove 2,048 flip-flops each, and r_pl_trdy / r_pl_valid opened 4,096 / 2,048 enables over 435 um (loads changed; equality at every pin proved for all inputs, lay/host/proofs).
- Data between clock domains in the strip was not checked by the timing constraints (sync_rules).
- No report shows the edge at an output pin with the load of the neighbour: half of the outputs of adapter and hbf_route were slower than 100 ps with 30 fF (flow/host_ports.tcl; estimated wires, not yet seen after routing).
- lec.py called kept sub-modules different because it wrote their flip-flops in two forms (repaired by its owner).
- hbf_boot stopped in the step `read` because the bench had AGE_LG = 40 and the layout 44: no fault of the circuit (tb/gates.py).
- hbf_boot, open: the root counter of bch_dec_seq goes through six full adder cells of one size, +18.5 ps left at 1,000 ps TT before routing.
