# Hand-over `link`: `hbf_link_dev`, the base die's end of the AXI-over-UCIe link

State 25 December 2026, 23:00 UTC. Background and measurements: `notes_lay_link.md` (this folder's brief), what is needed to go on stands here.

## 1. What I own
- **Circuit** `rtl/link/` (md5, first 8 digits; the same bytes are in the common set): hbf_link_cfg 7bfe3c07, hbf_link_core 35f1ffa1, hbf_link_ctl b94543f9, hbf_link_dev 48ef54e9,
  hbf_link_fifo 8c0a30aa, hbf_link_give b6396e38, hbf_link_host d6a0ea36, **hbf_link_rx 37ed890f** (changed today 21:14), hbf_link_rxq e92fcd54, hbf_link_rxw 5a64017a, hbf_link_slice 626643c7,
  hbf_link_tx ba21521e. Six files of the open core (Apache-2.0) are used unmodified, see FILES in `flow/hbf_link_dev.mk` / the command below.
- `npu_host_rx.sv` d3bf79f7 belongs to the compute die's end; I changed one line of it today (same fault as in hbf_link_rx).
- **Bench** `tb/link/` (function, wire format, bandwidth, planted bugs, netlist tests with `lay/flow/gate_test.py`).
- **Layout**: one level-2 core, 627.264 x 293.76 um, 83,100 cells after synthesis, 18,465 flip-flops, 57 memories; flow files `flow/hbf_link_dev*`, `flow/pins/hbf_link_dev.txt`. Parameters on the die:
  RX_AR = RX_AW = 44, RX_W = 168, PORTS 4.

## 2. State
| what | state | result |
|---|---|---|
| base die's end against a model of the NPU's end | finished today on the final files | 34 function + 300 random starts, 14 wire format, 12 bandwidth: all pass |
| against the open core as the NPU's end | finished on the final files: function 21:52, bandwidth 22:07 | 36 of 36, 12 of 12; 219.43 GB/s of read data over 4 ports at 1 GHz (`flow/link/results/link_bandwidth_open_core.json`) |
| 18 planted bugs of the open core's end | finished 22:51: **14 caught, 4 not caught** | the four lie in parts that only the base die's end of the open core used, and that end is a new circuit now: "upper ID bits lost on R" and "top address bit cut" change the master side of `hbf_link_core` (`m_r_id`, `m_aw_addr`), tied off in `hbf_link_host.sv:115-119`; "bursts still split" and "last port forgotten" change burst limits that only the splitter behind the receiver obeys. Found by reading, not by a run. Next: take the four off the list `BUGS` in `tb/link/mutate.py`. A 19th case, `host_read_buffer_of_one_flit` (build of its own, 15 minutes), was stopped: OPEN |
| planted bugs in the base die's end | finished 21:37 | 50 of 50 caught |
| `npu_host` against the base die's end | finished 21:45 | 36 of 36 |
| netlist of the synthesis (before the one-line change) | finished 18:48 | 33 of 33, 3 of 3 inverted gates seen |
| layout, run `hbf_link_dev_asap7_1000_RX_W168_cg_d19` | synthesis, placement, clock tree done; **global routing running since 22:50**, with the repaired circuit (peak 2.6 GB expected, about an hour here) | after the clock tree, wires estimated, typical corner, 1,000 ps: 1,068 MHz, set-up +63.5 ps, hold +39.7 ps, 124,097 cells, 182.8 mW (137 of them memory outlines that count an access in every cycle), 2 slews over 320 ps (`r_ready[1]`, `r_ready[2]`) |
| picture of d19 at this stage | cells by module, 57 memories, pins | `flow/link/hbf_link_dev_d19_clock_tree.png`, made by `picture.py` from the list of `map_box.tcl` |
| layout, run d18 (circuit with the index fault, stopped after global routing) | trial only | no overflow, 21.9 % of the tracks, 3.42 m of wire, 1,064 MHz, +60.6 / +39.5 ps |

**Not proven:** no detailed routing yet, so no rule check, no sign-off with extracted wires, no slow and fast corner, no voltage drop, no netlist = layout. The netlist with today's repair has not been
simulated; that only the two signals left the cone of the one register was checked by listing the whole cone (101 sources before, 99 after). The formal comparison RTL = netlist has not run for this block.

## 3. Next steps in order
1. **Layout from scratch on another machine (recommended there; today's RTL has every repair, no script needed):** `S=<folder that holds lay/> flow/link/lay_dev.sh "<tag>"`. First the outlines of the memories: `python3 lay/flow/ram_macro.py lay/link/rams 6x121 6x20 4x128 5x70 6x67` (address bits x data bits;
   today's version charges power per access, so the block will show less than the 182.8 mW of d19). Folders the scripts expect: `lay/flow` = `flow/`, `lay/link` = `flow/link/`, `lay/rtl_link` = the repository. The script places the 57 memories and adds the run
   (clock 1,000 ps, `RX_W 168`, clock gates, `IO_LATENCY 600`, job memory 3,000 MB, prio 90). Measured here: synthesis 1.6 processor minutes / 0.5 GB, floor plan and power grid 1.2 / 0.85 GB, placement 6.1 / 1.5 GB,
   clock tree 2.3 / 1.5 GB, global routing 16 / 2.6 GB (d17 was killed at 3.3 GB: give the container 4 GB). Detailed routing: never reached by this block, so neither time nor memory is known (3,000 MB for the job is an assumption).
   Passed when `python3 lay/flow/lay.py show <run>` shows: 0 routing violations, set-up >= 0 (TT, 200 ps for the neighbour at every pin), hold >= 0 at TT, SS and FF, no slew or capacitance over the limit at TT,
   and `connect sides lec rtl read drc drop` clean (drop <= 35 mV).
   The clock tree of d19 can be compared: worst set-up +63.5 ps, hold +39.7 ps at TT.
2. **Or go on with d19** (only where its databases are): its routing runs since 22:50, nothing has to be started. Its `4_cts.odb` holds the repair of today, made in the placed database by
   `flow/eco/hbf_link_dev_pending.tcl` (`IN=<4_cts.odb> OUT=<new file> openroad -exit ...`, 25 s, 1.1 GB; it finds the register and the two pins by itself, writes nothing if it meets another gate than an AND, ends with
   `check_placement`, and gives the same bytes when repeated). For the comparisons `lec` and `rtl` the same change stands since 22:56 in `1_2_yosys.v` (sha256 c7040bba74b8...), and `1_1_yosys_canonicalize.rtlil`
   (d8fe48ffcccc...) has been read again from today's `hbf_link_rx.sv`. Both comparisons are still to be run (`lay.py check`), and the reading test (`read`) is due again for these two files.
3. After the global routing: look at the slews of `r_ready[1..2]` and at the overflow. If it overflows, take `PRE_GLOBAL_ROUTE_TCL` out of `hbf_link_dev.mk` (it holds M2 and M3 back to 40 and 50 %; d18 without it had no overflow).
4. After the detailed routing: `lay.py check <run>`, the function tests on the finished netlist (`lay.py sim <run>`, entry in `plan/sims.json`: job memory 2,500 MB; 33 tests on the netlist of the synthesis took under 45 minutes here on the loaded machine), three planted gate faults.
5. Tests of the circuit again, any machine: `HOST=model python tb/link/run.py func|model|bw RX_W=168 WR_MO=128` (build under 1 minute of processor time, each set 1 to 2 minutes), the same without `HOST=model` for the open core as the NPU's end (build
   10 minutes of one processor, then function or bandwidth 13 to 14 minutes on the loaded machine), `HOST=model python tb/link/mutate.py` (50 planted bugs, 3 minutes when the build is not blocked), `HOST=core PARAMS="RX_W=168 WR_MO=128" python tb/link/mutate.py` (18 and one with a build of its own, 15 minutes each; a part of them with `ONLY=<regular expression>`). Passed: the last line says `failed: none`, or `n planted, n caught`.

## 4. Traps
- A flit is not a message. The open core sends an empty flit in every cycle until it is ENABLED; whoever counts it as "something waits here" never sends his own ActivateReq when the partner came up first (found today, 1 of 122 starts).
- A bench in which both ends come up in the same cycle hides every fault of the start. `d2d_model` has `cfg_skew`, `cfg_late`, `cfg_fill` for it since today.
- `x[2'(i + k)]` with `int` variables: the cast keeps the sign, index 3 becomes -1. The synthesis (slang) takes element -1 and drops the logic without a word, Verilator takes 3. Write `(i + k) % 4`.
- Before the first reset a netlist holds anything: keep the whole bench but the block in reset until then, else the bench's memory stores a write that never was.
- The clock tree copies clock gates but leaves all copies on one enable wire (up to 191): `split_gates.tcl` with GATE_SINKS 25 before, `repair_design` right after the tree (`hbf_link_dev_pre_cts.tcl`).
- Placement density 0.35 cannot be routed, 0.17 can. A constraint file without output loads ends in weak output gates: 30 fF at every output.
- `--fresh` with the same tag deletes a finished placement. A run of yosys or OpenROAD that is stopped and continued with SIGSTOP runs into its own time limit.
- After a finished clock tree the 2_* and 3_* databases of d17 to d19 were emptied to save room; those steps cannot be repeated in place, only with a new tag.
- `REUSE=1` runs the last build, whatever the sources say now.

FINAL 23:00 UTC
