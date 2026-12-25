> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Layout of `hbf_link_dev`, the base die's end of the AXI-over-UCIe link (key `link`)

State 22:56 UTC: `hbf_link_rx.sv` changed once more at 21:14 (dead start, see below; md5 37ed890f), the other files as before (hbf_link_rxq.sv e92fcd54). On the
final files: base die's end against the model of the NPU's end 34 function, 14 wire-format, 12 bandwidth tests (21:39) and 300 random starts; all 50 planted
bugs caught (21:37); against the open core 36 function and 12 bandwidth tests (22:07), 14 of its 18 planted bugs caught, the other four change parts that only its base-die
side used; `npu_host` with its own repair (`npu_host_rx.sv` d3bf79f7) against the base die 36 of 36 (21:45). Layout run
`hbf_link_dev_asap7_1000_RX_W168_cg_d19` (`lay.py status d19`): stopped at 21:13, repaired in the placed database, in global routing since 22:50.
d18 had an RTL line that the synthesis read differently, see below. Outline 627.264 x 293.76 um.

## Why the open core could not be laid out
At the die's parameters (4 ports, RX_AR = RX_AW = 44, RX_W 168, WR_MO 128) it holds about 260,000 flip-flops, all behind wide multiplexers.
Counted in the RTL; "yosys" = confirmed at word level with `lay/link/count.sh`.

| part of the original | flip-flops, 4 ports | multiplexers |
|---|---|---|
| request FIFOs AR and AW, 44 x 113 bits, 17 writers | 39,800 (yosys: 4,992 per FIFO) | 176,000 bits per FIFO: every entry chooses among 17 writers |
| forward registers in front of them | 15,500 | |
| write-data store, 168 granules | 57,000 | 48 to 48 compaction, 56-slot shift, rotation of 7 x 320 bits |
| read-data store and write-response FIFO (never used on the die) | 34,000 | the same |
| `AOU_AXI_SPLIT_TR`, one entry of 111 bits per open read (64) and write (128) | 85,000 | 128 comparisons per cycle |
| `AOU_TX_AXI_BUFFER` | 17,600 (4,800 never used) | 4:1 per lane |
| `AOU_TX_CORE` | 9,300 | nine writers, 32-granule windows over 128 slots |
| `AOU_RX_CORE` | 2,750 | |

## What stands in its place (`lay/rtl_link/rtl/link`, 18,300 flip-flops, 57 memories)
- `hbf_link_rx`: input register, types decoded on the way in. `hbf_link_rxw`: write data in 16 memories of 64 x 121 (one per three granules, no
  compaction), folded and turned once at the read side, one beat per cycle, then 16 x 512 per port. `hbf_link_rxq`: requests through 16 ring
  memories and four columns; a request may pass one of another FIFO; one FIFO per port and kind.
- `hbf_link_tx`: whole beats at fixed places of the flit, planned one cycle ahead, two output registers. `hbf_link_give`: credits.
  `hbf_link_ctl`: activation (`AOU_ACTIVATION_CTRL`, `AOU_FDI_BRINGUP_CTRL`, `AOU_CORE_SFR`, `AOU_TX_FDI_IF` of the open core, unmodified).
- Size after synthesis (counted in the netlist of run d18): 83,114 cells, 18,465 flip-flops, 57 memories (16,799 um2):

  | module | flip-flops | memories |
  |---|---|---|
  | `u_tx` packing of read data and responses | 9,156 | |
  | `u_rx` input and unpacking | 3,526 | |
  | `u_rx.u_q` requests | 2,718 | 16 of 32 x 70, 8 of 64 x 67 |
  | `u_rx.u_w` write data | 1,868 | 16 of 64 x 121, 1 of 64 x 20, 16 of 16 x 128 |
  | `u_ctl` bring-up, credits, registers | 1,197 | |

  All module borders are registers. One flat core instead of several hard macros: with the buffers in memories the logic is small enough for one run, and
  the 2 x 2,048 wires of the FDI and the 4 x 1,222 of the AXI ports would have to cross every cut between macros.
- No table of open transactions: IDs travel with the answers, so any number of reads and writes may be open (test `many_open_writes`).
- Left out, because nothing on the die uses it: burst splitting, other data widths, strobes, port remapping, check of R/B IDs, more than one
  CrdtGrant per flit, the software reset bit. What does arrive of that kind is reported in `link_error`.

## Loss of the link, registers (outside review 3.4 and 3.5, since 11:53)
- `link_down` comes from the state of the FDI (`pl_state_sts`), found in `hbf_link_cfg` at both ends: LinkError at any time; LinkReset, Disabled, L2 or
  Reset once the link has been Active. At most 4 cycles, sticky until `rst_n`. Retrain and L1 are no loss.
- Software can read, but not write, register 0x0C (interrupt masks: they could hide errors) and 0x34 + 0x18 p (check of response IDs: its list of 32
  requests would hold the 33rd single write of a page, and the die answers a page only when it is complete).
- `hbf_link_cfg`, `hbf_link_core` (NPU end) and the files of the die end belong together: the port `lost` became `pl_state_sts`.

## Parameters the die has to set
**RX_AR = RX_AW = 44, RX_W = 168**, as in `hbf_base_die_ch.sv` and `hbf_base_die.sv` since 10:45. WR_MO has no function any more.
RX_W 168 = 12 beats per port brings 17.5 GB/s of writes through one port (review: 14), 64 GB/s through four.

## Repeat
`lay/link/lay_dev.sh "<tag>"` places the memories, adds the run. Tests: `lay/link/model_all.sh` (behavioural NPU end, 18 min),
`lay/link/new_all.sh` (original NPU end, 30 min), `lay/link/mutants_all.sh` (50 planted bugs in the die end: all caught at 21:37 on the final RTL; 18 in the NPU end),
`lay/link/gl.sh <run>` (function tests on the netlist). One fault was taken off the list because it changes nothing: header credits one cycle
before the CrdtGrant; `hbf_link_tx` sends the waiting CrdtGrant first in any case (`mc_go`).

## Dead start (found by `die` in the joined run, repaired 21:14)
`rx_pending` counted every flit, also an empty one (`pl_valid || fv`). `AOU_ACTIVATION_CTRL` sends the own ActivateReq only in a cycle without it, and the open
core at the other end sends an empty flit in every cycle until it is ENABLED. If its first flit came before our FDI was Active, both ends waited for ever,
without an error: 1 of 122 starts. Now only messages count that wait here (`late || w_pend || q_pend || |run || |k_s`), as in the open core
(AOU_CORE.sv:1345); assertion `a_start`: nothing waits before a message has come. `npu_host_rx.sv` had the same line.
Why 33 tests had not seen it: `d2d_model` let nobody send before both sides were Active. Now one side comes up `cfg_skew` cycles after the other, at the latest
when it hears a flit (as `ucie_adapter_lsm`), `cfg_fill` puts empty flits into all idle cycles, and three tests use it: `bring_up` (each side late),
`starts` (300 random starts), `second_session` (software ends the session and starts another one, needs registers at both ends). With the old line
`starts` fails at the fourth start and `second_session` at the first one.
In the layout: both signals entered the cone of the register at one AND5 of its own, so the two pins were moved to the net beside them in `4_cts.odb` and the
inverter of `pl_valid` was removed (`lay/link/eco/eco.tcl`); no cell moved, the clock tree is the same.

## Simulation and synthesis read one line differently (found 16:26, repaired 16:30)
The synthesised netlist of d18 passed 1 of 33 function tests, the RTL passes all. Cause: `head[2'(c + h)]` with `int` variables in `hbf_link_rxq.sv`. A
cast keeps the sign of what it casts (IEEE 1800, 6.24.1): 2'(3) is -1, the front end of the synthesis takes element -1, an x, and drops the logic without
a warning; Verilator takes element 3. Now `(c + h) % 4`. An equivalence check cannot find this: it reads the RTL with the same front end.
How to look for it before a layout: `lay/link/as_read.sh <run> read <file.v>` (the design as the synthesis reads it, 1 minute), `lay/link/swap.sh
<file.v> ""` (all function tests with it; with `DIFF=<file.v>` beside the RTL, 433 registers compared at every clock: no difference now),
`lay/link/pairmod.py` (one module beside its RTL with random inputs), `lay/link/xscan.py` (all blocks of the queue: an x as operand of the logic).
Since 18:00 the queue does this for every block (step "read", `lay/plan/sims.json`).
Netlist of d19 after the synthesis: 33 of 33 function tests at 18:48, 3 of 3 inverted gates seen (`csr_ready`, `link_ready`, `lp_valid`;
`lay/link/gl.sh d19`, `gl_again.sh`, `gl_faults.py`). Before the first reset the registers of a netlist hold anything: the bench must hold everything but
the block in reset until then, else its memory takes a write from the block's outputs, keeps it, and 14 tests fail for a wrong beat at address 0.

## What the layout runs taught
- Density 0.35 cannot be routed (packing and unpacking stand too close together), 0.17 can: global routing without overflow after 5 extra rounds,
  22 % of the tracks used, 3.4 m of wire.
- Clock gates: the clock tree copies them (141 became 2,534) and leaves all copies on the one wire of the enable, up to 191 per wire, edges of
  1,300 ps. That was 1,631 of the 1,696 pins above the slew limit (`lay/link/slews.sh`); the FDI buses had none. Cure: `split_gates.tcl` with
  GATE_SINKS = 25 before the slews are repaired, and `repair_design` once more right after the tree (`flow/hbf_link_dev_pre_cts.tcl`): 0 left, and 10
  ends in place of 66 needed a set-up repair.
- d18 after global routing (typical corner, estimated on the routes): 1,064 MHz, worst set-up +61 ps, worst hold +40 ps, no slew, capacitance or fan-out over
  the limit, 0 cells of the grid over their tracks, 179 mW. The routes brought 805 slews back over the limit (953 buffers): 53 % of the wire was on
  M2 and M3. d19: slew reserve 45 % in place of 25, and M2, M3 held back to 40 and 50 % for the global router (`flow/hbf_link_dev_grt.tcl`).
- Hold reserve 40 ps until the clock tree and 50 ps in global routing: two finished cores with 20 ps ended at -7.5 and +0.4 ps at FF, and the cores of the
  write path lost 17 to 20 ps from the global routing to the extraction and 11 to 21 ps more at FF.
- Memory: up to 1.5 GB until the clock tree, more than 3.3 GB in global routing (the second placement inside it).
- Power: 139 of 179 mW are in the 57 memory outlines, whose model charges an access in every cycle, used or not. Counted in the bandwidth tests
  (`lay/link/accesses.sh`, `accesses.py`; one access = 1.345 pJ x bits / 128 x 1.15 as in `flow/ram_macro.py`): the accesses need 0.2 mW at full read
  traffic (219 GB/s; only the requests pass memories here), 5 mW with 10 % writes, 26 mW with writes only (64 GB/s). So about 40 mW are realistic for
  the main use, if the memories have an enable that stops their clock.
- Load at the pins: a constraint file without a load lets the tools end outputs with weak gates (OA21x2, INVx1). The neighbours were placed, so it could be
  measured (`lay/link/pins_load.sh`, `seams.py`): their wires from the pin to the first cell are up to 90 um. d19 sets 30 fF at every output in the
  clock-tree step: 19 cells more, clock and hold as before (1,068 MHz, +39.7 ps, typical corner), 2 slews (`r_ready[1]`, `r_ready[2]`) left for the
  repair on the routes.
- Seams adapter / link / route, whole wires with the gaps: `lp_data` half of them 54 um, longest 228; `pl_data` 102 / 221; `r_data` 43 / 175; `w_data` 55 / 88.
  124 wires at the adapter and 20 at the route are longer than 160 um; the repair of the strip puts buffers into the gaps (chan, 17:44).
