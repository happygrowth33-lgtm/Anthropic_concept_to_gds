# host: the smaller blocks of an HBF channel (UCIe adapter, hbf_route, hbf_mgt, hbf_boot, sideband, synchronisers)

State of 25 December 2026, 22:45 UTC. ASAP7, 0.70 V; TT 25 C, SS and FF from the kit. All clock numbers name their corner. "After the clock tree" = placed, clock tree built, wires estimated.

**26 December, 04:35 UTC (not by the author of this note):** another agent has routed `hbf_mgt` (run `hbf_mgt_asap7_900_cg_hard`, commit adeb909): 0 routing violations, 1,204 / 795 / 1,676 MHz (TT / SS / FF), hold met in all three corners. In 54 places a strap of its supply grid ended too early; they were made 12 nm longer in the finished layout (`lay.py ends`, run `hbf_mgt_asap7_900_cg_hard_e1`), and every check has passed since: **accepted**. `ucie_adapter_wrap` has the same fault in 162 places and needs the same step behind its routing: [HANDOVER.md](../../HANDOVER.md), section 4, step 3.

**26 December, 06:54 UTC (not by the author of this note):** the same agent has routed `hbf_boot` (run `hbf_boot_asap7_900_cg_hard`, commit fc1516a): 0 routing violations, 1,014 / 669 / 1,397 MHz (TT / SS / FF), hold met in all three corners, every check passed: **accepted**. The slow path of section 3, point 2 meets 1,000 ps with extracted wires, 14 ps to spare, so the synthesis without adder cells is not needed for 1 GHz. With 5 % for spread on the chip and 25 ps for the clock the block reaches 935 MHz, the lowest value of all finished blocks. Sign-off and all checks were repeated from the archive the same day: every value the same.

## 1. What I own
Blocks and circuit files (md5, first 8 digits; all equal to the common set `merge/repo`, channel part frozen as state 6407012):

| block (macro) | files |
|---|---|
| ucie_adapter_wrap, 435.456 x 86.4 um, 16 memories 64 x 127 | rtl/ucie: ucie_adapter aec6b7e2, _lsm 3172a28a, _pkg d1f06573, _sb 1b3e5de1, _rx b434a51c, _tx d1773439, _wrap cdb9b7bd |
| hbf_route, 627.264 x 45.36 um | hbf_route 234ecfae, hbf_route_join 9312f1b0, hbf_route_ord ad0a38de, hbf_adm_rt bd057039, hbf_tap 74545377, hbf_fifo 5c348da5 |
| hbf_mgt, 146.88 x 95.04 um = hbf_csr + hbf_log with its memory 256 x 128 + hbf_therm | hbf_mgt aff81ff3, hbf_csr b4add034, hbf_csr_job 3f66b286, hbf_csr_regs de93bde5, hbf_csr_tmr bdfc7bc7, hbf_csr_pkg abd6a108, hbf_log c6cc8981, hbf_therm 3e425b14, hbf_way f948a0b1, hbf_rr 8a10a616 |
| hbf_boot, 146.88 x 164.16 um | hbf_boot 2a0d4e7d, hbf_boot_io 8adab787, hbf_boot_tab 006d1014, hbf_boot_pkg 7204bb61, bch_dec_seq 83bf85da, bch_enc 6d23ecbb, bch_code_pkg 280aef4a |
| proof layouts, cells stand flat elsewhere | hbf_sync_all (hbf_sync 06b9618d, hbf_sync_rst 0a6615a0, hbf_sync_iso 910e0a4c, hbf_sync_bus 5958db17, hbf_sync_req 705439bc), hbf_sbreg f4a445ae, hbf_sbreg_host 25b019a3, hbf_sbreg_mux 098476e4, hbf_base_die_fdi 5d62f96e, hbf_cmd 2f098b04 |

Tools: `lay/host/*.sh, *.tcl`; flow files of these blocks in `lay/flow` (list at the end). `bash lay/host/runs.sh [adapter|route|mgt|boot|sync|sbreg|sbhost|fdi|cmd]` puts every layout into the queue again; `FRESH=--fresh` starts anew.

## 2. State
**Finished: one of nine.** hbf_sync_all (run hbf_sync_all_asap7_900): 0 routing violations, 3,270 / 2,226 / 4,475 MHz at TT / SS / FF, hold between registers +46.9 / +67.5 / +32.0 ps, connectivity clean, equal to its RTL (1,200 functions) and to the netlist of its synthesis (892), 29 synchroniser pairs side by side (wire at most 0.36 um, time to decide 806.9 / 754.1 / 833.9 of 900 ps), finished netlist 3 seeds 0 faults. 48 pins of one net are 3 % over the slew limit at SS.

**First phase done (synthesis to clock tree), routing NOT started, waiting for memory in the queue: the other eight.** Database of each: `results/asap7/<block>/base/4_1_cts.odb` in its run folder.

| run | cells | least slack register to register, TT | least slack at a pin, TT | clock tree at the registers, ps (first / median / last) | logic power, mW | is it the circuit of the RTL? |
|---|---|---|---|---|---|---|
| ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | 60,426 | +27 at 950 ps | +13 (RDI budget 350 ps) | 329 / 371 / 426 | 6.2 | NOT PROVEN. Test on the netlist of the synthesis ended by hand after 15 of 45: 12 passed, 3 failed, those fail on the RTL too. Step `read` undecided (its script was repaired after it had run) |
| hbf_route_asap7_900_cg_hard | 72,683 | +55 at 900 ps | +98 | 421 / 446 / 513 | 19.2 | 19 of 19 tests on the netlist, planted fault seen by all 19 |
| hbf_mgt_asap7_900_cg_hard | 30,956 | +81 at 900 ps | +166 | 172 / 201 / 235 | 10.3 | as read = RTL, 538 registers, 5,117,380 clocks, 38 of 38 tests |
| hbf_boot_asap7_900_cg_hard | 40,379 | **-81.5 at 900 ps** | +7 | 168 / 196 / 256 | 5.1 | as read = RTL, 228 registers, 20,835,798 clocks, 2 of 2 tests |
| hbf_cmd_asap7_900_cg (proof) | 15,280 | +305 at 900 ps | not looked at | 125 / 159 / 177 | 5.9 | not proven, the bench did not compile (see traps) |
| hbf_sbreg_asap7_900_cg (proof) | 6,861 | 1,628 MHz | not looked at | - | 1.9 | not proven, no test entered |
| hbf_sbreg_host_asap7_900_cg (proof) | 5,432 | 1,302 MHz | not looked at | - | 2.0 | not proven, no test entered |
| hbf_base_die_fdi_asap7_900_cg (proof) | 170 | 4,040 MHz | not looked at | - | 0.0 | not proven, no test entered |

**Register `age` of hbf_boot, the question of 21:43: SETTLED, neither a race of the bench nor a difference of the circuit.** tb/hbf_boot/tb_hbf_boot.sv line 23 has AGE_LG = 40 as its own default, rtl/hbf/hbf_boot.sv line 62 has 44 and so has the layout. The two registers (line 287) had 41 and 45 bits, the comparison aligned the shorter one on the left, and its first count 1 was shown as 0x10 (the values are hexadecimal: 16 against 1, not 2 against 1). The reset is released at 268.5 ns, one clock edge before 269.5 ns: 1 is right. With `AGE_LG=44` in the command (tb/gates.py) all 228 registers are equal. Proof: lay/host/results/hbf_boot_as_read.json.

**OPEN, hbf_boot, slow path:** register to register -81.5 ps at 900 ps, so only +18.5 at 1,000 ps before routing. The root counter of bch_dec_seq (loc -> found) goes through six full adder cells that exist in one size only (without wires -130.8 ps at 900). A synthesis without the adder map waits in the queue (hbf_boot_asap7_900_cg_hard_nofa); it is a trial, not a layout.

**NOT proven:** no macro of mine is routed. That `flow/host_ports.tcl` keeps its effect after routing (before it 2,201 / 2,249 / 117 / 127 outputs of adapter / route / mgt / boot had edges over 100 ps with 30 fF at the pins, behind it 0 / 104 / 3 / 5, wires estimated). Hold after extraction (reserve raised from 30 to 45 ps today). The long directed list of hbf_mgt with the real time constants on the reset values of today (TTTEMP, THCFG). The sideband blocks under the die bench with three channels.

Simulations with the parameters of the layout, all with result: hbf_mgt joined (regs, cmd, route, log, all) passed on the RTL before the two new reset values; hbf_boot at full size on the frozen files: 1,548.8 us new device, 700.0 given up, 8,401.1 kept, 242.1 warm, stop 9,695.2 (calculated 9,671.5); adapter 32 of 45 on the RTL, the other 13 wait for shorter time limits than the layout has (list `known` in lay/plan/sims.json); clock crossings: 3,813 flip-flops, 0 without a method, 16 of 16 planted holes found; three changes of the adapter proved equal at every pin for all inputs (lay/host/proofs).

## 3. Next steps in order
Processor time and memory measured here, first phase: adapter 4.0 min / 692 MB, route 6.1 / 829, mgt 2.9 / 519, boot 3.5 / 562, cmd 1.1 / 378. Long phase only known for hbf_sync_all: 0.7 min / 636 MB. Expected for the macros, NOT measured: 1.2 to 1.5 GB and one to two processor hours each.
1. Adapter, before its routing: `lay.py read ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard` (the repaired script can read its ports now; 2 GB). Needs the bench folder `bash lay/host/ucie_src.sh build/lay_host/ucie_gates gates`. Passed = "read equal" and no failed test outside the list `known`.
2. hbf_boot, slow path: `KV="ADDER_MAP_FILE=" MORE="--steps synth --tag nofa" bash lay/host/runs.sh boot`, then `bash lay/host/paths.sh hbf_boot_asap7_900_cg_hard_nofa 1_synth` (with adder cells: -130.8 ps without wires). If better, put `export ADDER_MAP_FILE =` into `lay/flow/hbf_boot.mk` and `FRESH=--fresh bash lay/host/runs.sh boot`. The circuit is frozen; one more register in front of the counter would be the clean way for round two.
3. Adapter, the same tests on the netlist of its synthesis (synthesis d4105cba7191, netlist 5e242add7e86, sha256): `bash lay/host/gates_early.sh ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard -- --src build/lay_host/ucie_gates --known <list in sims.json> --faults 1 -- tb/ucie/adapter/run.py func SB_REPEAT=1000000 SB_HOLD=4000000 SB_LIMIT=8000000` (350 MB; compiling took two hours at a load of 45, then two minutes per test). Passed = 32 tests, only the 13 known ones fail.
4. Long phases, one after the other: adapter, mgt, route, boot (`lay.py` does it by itself). Passed = 0 routing violations, set-up >= 0 at 1,000 ps TT with 200 ps for the neighbour, hold >= 0 in all corners, `.check` clean, `.sim` passed, no output edge over 100 ps. Hold below 0: `lay.py eco <run>`.
5. hbf_cmd: `lay.py read hbf_cmd_asap7_900_cg` (tb/hbf_blk/tb_hbf_cmd.sv is now the one of the common set).
6. `ADAPTER=<repository with rtl/ucie> python tb/hbf_die/run.py func NCH=3 IRQ_REPEAT=65536 CSR_LIMIT=65536 REG_LIMIT=8000000` with TESTCASE = the sideband tests, then the netlists of hbf_sbreg, hbf_sbreg_host, hbf_base_die_fdi under them.
7. `python tb/hbf_csr/run.py regs,all PL_LG=7 BLK_LG=10 LB_W=6 RST_GAP=1024 TMO_LG=16 OLD_LG=22 SEV_LG=12 S_US=1000000 MGT=2`: hbf_mgt with today's reset values.
8. Lines for lay/plan/ready.md and judged.md per finished block; look at every picture.

## 4. Traps
- The port buffers of the flow are BUFx3 and stand up to 160 um from their pin; no report shows the slow edge. `PRE_GLOBAL_ROUTE_TCL = host_ports.tcl` repairs it without a new placement.
- Flow files are copied into a run when it is added. A run that waits for its long phase keeps the old ones: copy the .mk and .tcl into its src/flow, and check with `make -n finish` that only 5_1_grt and later would run.
- One enable for 2,048 registers over 435 um becomes one clock gate and a second clock tree behind it, 100 to 150 ps late. `split_gates.tcl` copies such gates; registers that follow a pin signal should not use it as enable at all.
- IO_LATENCY must be the measured median of the clock tree (`lay/host/tree.sh`), a guess of 100 ps cost a whole run.
- Registers in modules that the synthesis keeps are called u.meta in one netlist and u/meta in the other: a comparison by name says NOT EQUAL (repaired in lec.py today).
- The step `read` is worth its time: it compares every register with the RTL in every clock and finds what tests at the pins do not see.
- hbf_cmd: the step `read` said "undecided" because lay/rtl_host had an older tb/hbf_blk/tb_hbf_cmd.sv with an undeclared signal; replaced by the one of the common set, not run again.
- A bench with a default of its own for a parameter hides that the layout has another value (`age` above): name every parameter in the test command and look for "the layout was made with" in the log, it is only a warning.
- The runs that wait hold their own copies of host_tree.mk, host_ports.tcl and port_buffers.tcl (20:59 to 21:34, compared with lay/flow at 22:50: equal); a later change in lay/flow does not reach them. In adapter, route, mgt, boot and cmd the databases of the steps before the clock tree are emptied to save room; 4_1_cts.odb is complete, and hbf_sync_all went on and finished from the same state. A repeat from an earlier step is not possible there, only `FRESH=--fresh bash lay/host/runs.sh <block>`.
- Tests with the time limits of the layout need the waiting times of the bench raised as well, otherwise they fail on the RTL too.
- Two simulations in one build folder destroy each other's trace file.
- The adapter -> hbf_base_die_fdi -> hbf_link -> adapter loop has no register between; at 1,000 ps TT about 270 ps are left for all its wires.
- Idle power: since the header stage of the adapter follows pl_trdy, the clock of 4,048 flip-flops does not stop at rest: 4.4 mW per adapter, 71 mW per die (calculated).

FINAL 22:52 UTC
