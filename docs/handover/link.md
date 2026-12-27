# Hand-over `link`: `hbf_link_dev`, the base die's end of the AXI-over-UCIe link

The project accepted the repaired layout on 27 December 2026. See the [GDS](../../gds/hbf_link_dev_7nm_asap7.gds.gz), [timing libraries and gate netlist](../../gds/views/hbf_link_dev), and [acceptance record](../../flow/plan/judged.md). The earlier circuit and bench notes below describe 25 December 2026.

## 1. What I own
- **Circuit** `rtl/link/` (md5, first 8 digits; the same bytes are in the common set): hbf_link_cfg 7bfe3c07, hbf_link_core 35f1ffa1, hbf_link_ctl b94543f9, hbf_link_dev 48ef54e9,
  hbf_link_fifo 8c0a30aa, hbf_link_give b6396e38, hbf_link_host d6a0ea36, **hbf_link_rx 37ed890f** (changed today 21:14), hbf_link_rxq e92fcd54, hbf_link_rxw 5a64017a, hbf_link_slice 626643c7,
  hbf_link_tx ba21521e. Six files of the open core (Apache-2.0) are used unmodified, see FILES in `flow/hbf_link_dev.mk` / the command below.
- `npu_host_rx.sv` d3bf79f7 belongs to the compute die's end; I changed one line of it today (same fault as in hbf_link_rx).
- **Bench** `tb/link/` (function, wire format, bandwidth, planted bugs, netlist tests with `lay/flow/gate_test.py`).
- **Layout** of one level-2 core measures 627.264 × 293.76 µm and contains 127,542 standard cells and 57 memory outlines. The equivalence proof compares 18,467 flip-flops. See `flow/hbf_link_dev*`, `flow/pins/hbf_link_dev.txt`. Parameters on the die:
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
| layout, run `hbf_link_dev_asap7_1000_RX_W168_cg_d19_e1` | accepted, 27 December 2026 | zero OpenROAD violations, 1,002 MHz typical and 748 MHz slow with pins, 7.77 mV combined voltage drop |
| picture of d19 before routing | cells by module, 57 memories, pins | `flow/link/hbf_link_dev_d19_clock_tree.png`, made by `picture.py` from the list of `map_box.tcl` |
| layout, run d18 (circuit with the index fault, stopped after global routing) | trial only | no overflow, 21.9 % of the tracks, 3.42 m of wire, 1,064 MHz, +60.6 / +39.5 ps |

### Checks on the routed block

[The clock repair](../../flow/eco/hbf_link_dev_clock.tcl) groups receive banks 4–7 and 8–11 on adjacent buffers and reroutes the address clock of ports 2 and 3. Only the clock pins of banks 7 and 8 changed in the final netlist. The worst memory clock transition at TT fell from 121 to 98 ps. The two M4.S.1 spacing markers near (361.83, 41.835) µm disappeared.

- [Functional comparison](../../results/layout_runs/hbf_link_dev_asap7_1000_RX_W168_cg_d19.read/read.json) used `HOST=core RX_W=168 WR_MO=0` and passed 36 cases including 300 starts and `second_session`. RTL and the synthesis input agreed through those tests and a million additional random clocks. The reported 115,475 directed clocks are the longest of 23 separate test processes. Both values appeared on 33,740 of 34,775 register bits across the directed and random runs. The simplified host passed its 35 supported cases. It has no host registers for session restart.
- [Proofs and physical checks](../../results/layout_runs/hbf_link_dev_asap7_1000_RX_W168_cg_d19_e1.check) cover 85,033 functions between RTL and synthesis and 60,255 between synthesis and the routed netlist. Each proof caught both of its planted faults. The reading test and RTL proof use the byte-identical d19 synthesis files. Connectivity is clean and all 9,095 pins are on the planned sides. The 57 RAMs are outlines.
- [Timing](../../results/layout_runs/hbf_link_dev_asap7_1000_RX_W168_cg_d19_e1) at 1 GHz has 2.4 ps of setup margin at TT. Register hold margins at TT, SS and FF are 26.8, 63.0 and 17.4 ps. At SS, setup misses by 336.8 ps. The optional stricter check misses setup by 86.7 ps at TT and hold by 25.7 ps at FF.
- Five signal transitions at TT exceed the limit by up to 4%. The 266-rule deck reports 29,509 markers on wires, zero on the supply grid and 69,917 inside kit cells. Project acceptance permits these spacing warnings. ASAP7 is a predictive kit. These checks establish project acceptance only.

## 3. Reproducing the layout and tests
1. **For a new layout**, use `S=<folder that holds lay/> flow/link/lay_dev.sh "<tag>"`. First the outlines of the memories: `python3 lay/flow/ram_macro.py lay/link/rams 6x121 6x20 4x128 5x70 6x67` (address bits x data bits;
   today's version charges power per access, so the block will show less than the 182.8 mW of d19). Folders the scripts expect: `lay/flow` = `flow/`, `lay/link` = `flow/link/`, `lay/rtl_link` = the repository. The script places the 57 memories and adds the run
   (clock 1,000 ps, `RX_W 168`, clock gates, `IO_LATENCY 600`, job memory 3,000 MB, prio 90). Measured here: synthesis 1.6 processor minutes / 0.5 GB, floor plan and power grid 1.2 / 0.85 GB, placement 6.1 / 1.5 GB,
   clock tree 2.3 / 1.5 GB, global routing 16 / 2.6 GB (d17 was killed at 3.3 GB: give the container 4 GB). The d19 detailed router took 5,388 seconds on four cores and peaked near 4 GB. Its clock repair took a separate run. The voltage-drop check used over 13 GB. Run it alone on a machine with at least 16 GB.
   Passed when `python3 lay/flow/lay.py show <run>` shows: 0 routing violations, set-up >= 0 (TT, 200 ps for the neighbour at every pin), hold >= 0 at TT, SS and FF, no capacitance violation, macro clock transitions at or below 100 ps and at most ten TT slew warnings up to 10% over the limit,
   and `connect sides lec rtl read drc drop` clean (drop <= 35 mV).
   The clock tree of d19 can be compared: worst set-up +63.5 ps, hold +39.7 ps at TT.
2. The saved d19 database already includes the change to `pending` in `hbf_link_rx.sv`, made with [the pending repair](../../flow/eco/hbf_link_dev_pending.tcl). A fresh synthesis of the current RTL includes that logic.
3. On a completed d19 database, run `python3 flow/lay.py eco hbf_link_dev_asap7_1000_RX_W168_cg_d19 --link-clock --mem 4500`. The queue writes a new run ending in `_e1`. The script checks the original loads and a common buffered clock source before changing the pins. It refuses other layouts.
4. Run `python3 flow/lay.py check hbf_link_dev_asap7_1000_RX_W168_cg_d19_e1 --mem 10000` on the result. Run `python3 flow/lay.py read hbf_link_dev_asap7_1000_RX_W168_cg_d19` for the shared synthesis input. The queue uses the real host for the reading test.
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
