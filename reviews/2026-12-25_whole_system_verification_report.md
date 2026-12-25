# Whole-System Verification Report — `Anthropic_concept_to_gds` (`L0 → L6`)

- **Date**: 2026-12-25
- **Repository**: `happygrowth33-lgtm/Anthropic_concept_to_gds` (`main` @ `7d29c18`, PR #1 `review/2026-12-25-redteam`)
- **Scope**: Zero modifications to tracked `rtl/`, `tb/`, `wip/`, `third_party/`, or `results/`; all verification builds and JSON artifacts executed in isolated scratch workspaces.
- **Squad**: Coordinator + 4 parallel specialist agents (Deep RTL & Spec Research Auditor, Formal SMT/Z3 Engineer, L3 16-Channel Die Scale Verifier, Functional X-Prop / Mutation / Exception Verifier).
- **Toolchain**: Verilator 5.54 (`verilator_coverage`), Cocotb 2.1.0, Icarus Verilog 12.0, Yosys 0.33 + `yosys-smtbmc --unroll` + Z3 4.8.12, Python 3.12.

---

## Executive Verdict

| Level | Scope | Headline Result | Status |
|---|---|---|---|
| **L0.1** | Formal Verification (Yosys 0.33 + `smtbmc` + Z3) | **30 resolved properties** (`fv1–fv7, fv9–fv31`; `fv8` resolved by `fv11`): **17 PROVEN** (12 k-induction `UNSAT` + 5 `BMC`), **13 `CEX_FOUND` on real RTL**, **0 timeouts, 0 parse skips** | **FAIL (13 real RTL CEXs)** |
| **L0.2** | Quantitative Code Coverage (`verilator_coverage`) | **8/8 suites measured**: Aggregate **81.0% line** (`2,294/2,831`), **64.4% toggle** (`53,100/82,506`); proved `hbf_blk_eng.sv:431` `cnt=0`; `ucie_adapter` **99.6% line yet 7 live bugs** | **WARN / GAPS** |
| **L0.3** | 4-State Icarus + Verilator `--x-initial unique` | **6/6** Icarus 4-state HBF modules clean; Verilator `rand+reset+{0,1,2}` exposes **3 reset/X-init failures** (`hbm_ctrl` 0/18, `hbf_ecc` 1/18, `ucie_adapter` `mode=1` `retrain_any_time`) + `mac_tile_fp4` `BLKANDNBLK` | **FAIL (X-init & `mode=1`)** |
| **L0.4** | Full-Size Product Parameter Elaboration Lint | **15/19 CLEAN**, **4/19 COMPILE-FATAL at `PL_LG=8`** (16-die 64 GiB/ch) + **8 hidden silent-truncation bugs** (`PAGE_W=23` cap) | **FAIL (`PL_LG=8`)** |
| **L0.5** | Mutation Testing Inventory & Live Samples | **14 `mutate.py`** (`600` bugs, `31` rules, `10` refused); **6 `tb/` dirs & 44/59 (74.6%) `rtl/hbf/*.sv` have ZERO mutants**; live sample **20/20 killed (100.0%)** | **WARN (74.6% blindspot)** |
| **L1** | Functional Cross-Coverage & Exceptions (`E1–E8`) | Official `121/252` (**48.0%**); combined prior proofs `212/252` (**84.1%**); extra 12-suite exception run: **116 PASS / 4 LIVE RTL FAIL** (`hbf_boot` 3, `hbf_blk` 1) | **FAIL (4 live exceptions)** |
| **L2** | Real Whole-Channel Integration (`tb_whole`) | UCIe-only boundary **PASS (`24 RDI nets, 0 violations`)**; **8/8 clean runs PASS bit-exact** (M4, V4.1-Flash, RBER, HBM4 Port K `viol=0`); **9/10 planted faults caught** (`fault_02` equiv. no-op) | **PASS (read path)** |
| **L3** | Full 16-Channel Base Die + Real `hbf_channel` Refresh | `hbf_base_die NCH=16`: lint **PASS**, **15/15 scenarios PASS** (2 proven TB bugs, 2 scaled-epoch passes). Real `hbf_channel` (`tb_hbf_top` + real `hbf_wr_core`): **2 brand-new P0/P1 silicon RTL bugs** | **FAIL (`hbf_wr_dir`, `hbf_rd_plane`)** |
| **L4** | NPU Full Transformer Layer + Drift + SoC Gaps | **6/6 RTL stages PASS (47/47 tests)**; **11 diverged SV files** (`rtl/` vs `wip/`); **129-file map**; **7/8 chip-level SoC blocks missing RTL** | **WARN / MISSING SOC** |
| **L5** | Dual-Die 9-Model Correlation (`package_model.py`) | `package_model.py --check` **PASS** (1.5% max diff); L2 `tR=2/3µs` = `210.6/163.3 GB/s`; Power **`612 W → 945.4 W` (`1,038 W` worst vs `1,000 W` TDP)**; QLC **`2,861 erases/s → 0.53 yr`** | **FAIL (Power / QLC)** |
| **L6** | CDC/RDC, Physical Signoff & 50-Req OCP RTM | **9/9 CDC/RDC violations** (incl. `RDC-3..6`); **5/5 physical signoff gates FAIL** (48,574 DRC, 741× IR undercount, 0/4 SDC derate/uncert); OCP v0.7.0 RTM: **`0` PASS_CLEAN, `37` FAIL_LIVE_BUG, `6` UNLINKED, `7` OOS** | **FAIL (NO-GO)** |

**Tapeout Readiness Verdict: NO-GO.** Not a single OCP HBF v0.7.0 requirement has a clean, linked verification signoff (`0/50`), **4+ brand-new live RTL bugs** were uncovered during this multi-agent campaign beyond prior red-team findings (`hbf_wr_dir.sv` P0 timeout off-by-one, `hbf_rd_plane.sv`/`hbf_cmd.sv` P1 mid-retry `KEEP=1` remap UECC, `hbf_aon.sv:157-158` False Warm Boot, `ucie_adapter_lsm.sv:242-259` spurious `put_*` on `S_ERROR` entry — plus `ucie_adapter_sb.sv:59-60,78` mid-packet `want` corruption, `hbm_front.sv:412` unreset `a_kq`, `ucie_adapter` `mode=1` `retrain_any_time` drop, and 4 live `hbf_boot`/`hbf_blk` exception failures), 7/8 chip-level SoC blocks lack RTL, and `PL_LG=8` (64 GiB/ch) fails compilation in 4 modules with 8 silent truncation traps.

---

## Newly Discovered Bugs Beyond Prior Findings (Verified Live / Z3)

| ID | Severity | Location | Discovery Method | Root Cause & Impact |
|---|---|---|---|---|
| **NEW-WR-1** | **P0 Critical** | [`rtl/hbf/hbf_wr_dir.sv:583-584,658-672`](../rtl/hbf/hbf_wr_dir.sv#L583-L672) | L3 real `hbf_channel` (`tb_hbf_top` + real `hbf_wr_core`) | Write-collection timeout `over` aligns with `scan4` (1 cycle after `scan3`) due to synchronous `u_time` read latency; applies slot `K`'s uninitialized SRAM timeout to live slot `K+1`, killing valid writes with `0x5` (`W_TIME`) in **141–252 ns** instead of `1 ms`. Fails official `first_start`, `write_codes`, `refresh` when `WR=easy` is disabled. |
| **NEW-RD-1** | **P1 High** | [`rtl/hbf/hbf_rd_plane.sv:168,192,223-224`](../rtl/hbf/hbf_rd_plane.sv#L168-L224) + [`rtl/hbf/hbf_cmd.sv:136-154`](../rtl/hbf/hbf_cmd.sv#L136-L154) | L3 real `hbf_channel` (`KEEP=1` + Vt-shift) | Read retry advances `lvl=0→1→2` on old `phys_blk=1`; concurrent `KEEP=1` refresh commits `phys_blk=4`; retry `lvl=3` dynamically re-translates to `phys_blk=4` while keeping `lvl=3`, skipping `lvl=0..2` and returning spurious **`UECC (status 4/2)` on 11 valid refreshed beats**. |
| **NEW-AON-1** | **P1 High** | [`rtl/hbf/hbf_aon.sv:157-158`](../rtl/hbf/hbf_aon.sv#L157-L158) | Formal Z3 `fv21` (1.42s, BMC k=8) | **False Warm Boot**: When `vdd_ok==1`, writing `VOLT_OK=0` clears `kept<=0` on cycle T; on cycle T+1 while `volt_bit==0` and `ch_off` has not yet risen (3-cycle `hbf_rst` latency), line 157 re-sets `kept<=1`. |
| **NEW-LSM-1** | **P1 High** | [`rtl/ucie/ucie_adapter_lsm.sv:242-259`](../rtl/ucie/ucie_adapter_lsm.sv#L242-L259) | Formal Z3 `fv14` (1.44s, BMC k=8) | Entering `S_ERROR` (`st<=S_ERROR` at line 249) fails to clear registered `{put_cap, put_req, put_rsp, put_wait}` (line 259 checks pre-transition `st==S_ERROR`), emitting spurious sideband TX pulses on `LinkError`. |
| **NEW-SB-1** | **P2 Medium** | [`rtl/ucie/ucie_adapter_sb.sv:59-60,78`](../rtl/ucie/ucie_adapter_sb.sv#L59-L78) | Formal Z3 `fv17` (1.32s, BMC k=8) | `if (put_cap) want <= put_want;` mutates combinational `head[63:32]` between word 0 and word 1 while `busy && cur==M_NUM`. |
| **NEW-ADP-1** | **P1 High** | [`rtl/ucie/ucie_adapter_rx.sv`](../rtl/ucie/ucie_adapter_rx.sv) (`retrain_any_time`) | L0.3 Verilator `--x-initial unique` (`mode=1`, seed `1798203878`) | Deterministic `mode=1`-only failure (`4301` vs `4302` flits on side 0): post-retrain 20-flit burst `rx[273..292]` (seq 135..154) arrives while `rx_open/link_up=0` and is silently discarded until replay. |
| **NEW-HBM-1** | **P2 Medium** | [`rtl/hbm/hbm_front.sv:412`](../rtl/hbm/hbm_front.sv#L412) | L0.3 `rand+reset+2` (0/18) + Formal Z3 `fv29` (7.51s) | Built-in SVA `a_kq` lacks reset-seen guard; crashes 18/18 at `t=0` under `--x-initial unique` (`tb/hbm/run.py` omits it). Same pattern on [`tb/hbf_ecc/tb_ecc.sv:89`](../tb/hbf_ecc/tb_ecc.sv#L89) (`a_dec_lat`, 1/18 pass under `rand+reset+2`). |
| **NEW-BOOT-1..3** | **P1 High** | [`rtl/hbf/hbf_boot.sv:477-479,546`](../rtl/hbf/hbf_boot.sv#L477-L546) & [`tb/hbf_boot/test_hbf_boot.py`](../tb/hbf_boot/test_hbf_boot.py) | L1 Exception Suites (`agent_func_exceptions.json`) | `cuts` (`assert 5 > 25`: 0 flash saves in 30K cycles), `damage` (hangs: `st_copy` never reaches 8 in 4 ms), `levels` (`4` vs `5` `OLDER` copies: `owed` cleared to `0` instead of writing 2 live copies). |
| **NEW-BLK-1** | **P1 High** | [`rtl/hbf/hbf_blk_eng.sv:804-819,883,940`](../rtl/hbf/hbf_blk_eng.sv#L804-L819) | L0.2 & L1 Exception Suites (`test_hbf_blk.jobs`) | During concurrent `SWAP` + `CLEAR` + `Secure Erase` Phase 2, issues physical erase on already-empty block (`plane 3, block 2`, cycle 30,273 on official `tb/hbf_blk/run.py`). |
| **NEW-PL8-1..12** | **P0 (`PL_LG=8`)** | [`hbf_blk_look.sv:66`](../rtl/hbf/hbf_blk_look.sv#L66), [`hbf_log.sv:296,386,407`](../rtl/hbf/hbf_log.sv#L296), [`hbf_wr_dir.sv:406`](../rtl/hbf/hbf_wr_dir.sv#L406), [`hbf_wr_in.sv:97,106`](../rtl/hbf/hbf_wr_in.sv#L97), [`hbf_rd_port.sv:218`](../rtl/hbf/hbf_rd_port.sv#L218), [`hbf_csr.sv:422`](../rtl/hbf/hbf_csr.sv#L422), etc. | L0.4 Elaboration Lint + Deep Research Audit | 4 compile-fatal errors + **8 silent truncations** (`PAGE_W=23` caps HBF at 32 GiB/ch; `hbf_rd_port.sv:218` rejects upper 32 GiB with `ST_ADDR`; `hbf_csr.sv:422` XORs block index with `8192` even if `PAGE_W=24`; `u_log_ram` only stores 8,192 bitmap bits vs 16,384 blocks). |
| **NEW-RDC-3..6** | **P1 High** | [`rtl/hbf/hbf_base_die_ch.sv:174-257`](../rtl/hbf/hbf_base_die_ch.sv#L174-L257) | L6 Static CDC/RDC Scanner | 4 unisolated reset-domain crossings (`gate==G_SHUT`, combinational `& open` + unisolated >600b AXI payloads, unisolated `link->adp` FDI TX, unisolated `c_irq`). |

*(Note: 2 failures observed at `NCH=16` in `tb/hbf_die/test_die.py` — `test_always_on_registers` and `test_silent_registers` — were rigorously proven to be **100% testbench bugs**, NOT RTL bugs; see L3 section.)*

---

## L0.1 — Real Formal Verification (`Yosys 0.33 + yosys-smtbmc --unroll + Z3 4.8.12`)

Combining baseline `fv1–fv10` (`l0_formal_smt.json`) and expanded multi-agent `fv11–fv31` (`agent_formal_expanded.json`), with `fv8` (prior timeout) resolved by `fv11` via `--unroll` + `memory_map`:
**30 distinct resolved properties — 17 PROVEN (`12 PROVEN_UNSAT` k-induction + `5 PROVEN_BMC`), 13 `CEX_FOUND`, 0 timeouts, 0 parse skips, 0 stray `z3` processes.**

### Proven Theorems (17)
- **Baseline (4)**: `fv2_fdi_stable_proven` (`BMC k=20`, 0.37s), `fv3_sync_iso_proven` (`UNSAT` k-ind, 0.36s), `fv4_hbf_sync_proven` (`UNSAT` k-ind, 0.42s), `fv5_bch_enc_linearity_proven` (`BMC k=4`, 18.02s).
- **Expanded `PROVEN_UNSAT` (10, BMC base + k-Induction ∀t≥0)**:
  - `fv12_ucie_tx_window_invariants` (`ucie_adapter_tx.sv:257-261`, k=4, 24.38s — all 5 built-in SVAs under legal `ack_num != 0`)
  - `fv15_ucie_lsm_safety_invariants` (`ucie_adapter_lsm.sv:80-273`, k=4, 1.59s — legal FSM, `S_ERROR` lock, `a_stall_rdi`, `a_rx_req`)
  - `fv18_ucie_sb_loopback_proven` (`ucie_adapter_sb.sv:40-152`, k=5, 2.23s — exact 4-credit conservation `a_credit`, decode mutex)
  - `fv19_hbf_rst_seq_hierarchy_proven` (`hbf_rst.sv:80-206`, k=4, 3.67s — strict reset containment hierarchy)
  - `fv20_hbf_rst_glitch_filter_proven` (`hbf_rst.sv:59-73`, k=5, 2.61s — `tRSTF` rejects pulses `< FILTER`)
  - `fv22_hbf_aon_security_proven` (`hbf_aon.sv:78-179`, k=4, 3.47s — RO immutability, `MADDR[11:0]==0`, `vdd_ok` revocation, `$onehot0(rq_ack)`)
  - `fv24_hbf_sbreg_mux_clean_proven` (`hbf_sbreg_mux.sv:52-164`, k=5, 6.94s — TX grant mutex, RR fairness, zero RX misroute, `a_owed`)
  - `fv25_hbf_sbreg_protocol_proven` (`hbf_sbreg.sv:107-263`, k=4, 11.99s — parity drop, `SC_UR`, no silent drop, stable packets)
  - `fv28_hbf_fifo_ordering_proven` (`hbf_fifo.sv:16-31`, k=5, 1.50s — `0<=cnt<=DEPTH`, symbolic 2-item `$anyconst` FIFO ordering)
  - `fv30_hbm_front_kq_bound_proven` (`hbm_front.sv:295-313,412`, k=4, 13.24s — `a_kq` & pointer coherence under normal reset)
- **Expanded `PROVEN_BMC` (3)**:
  - `fv26_hbf_sync_req_cdc_proven` (`hbf_sync_req.sv:25-62`, multi-clock `clk2fflogic` k=20, 26.86s)
  - `fv27_hbf_sync_bus_cdc_proven` (`hbf_sync_bus.sv:18-40`, multi-clock `clk2fflogic` k=28, 3.85s)
  - `fv31_bch_zero_syndrome_proven` (`bch_enc.sv+bch_dec.sv:206-213`, k=4, 15.07s — all 60 `ENC_MASK`/`SYN_MASK` XOR trees)

### Automatic Z3 Counterexamples on Real Buggy RTL (13)
- **Baseline (5)**: `fv1_fdi_shake_cex` (§2.9a, 0.71s), `fv6_therm_thper0_cex` (§2.5, 24.95s), `fv7_cattrip_shutdown_cex` (§2.4, 0.42s), `fv9_ucie_tx_ack0_evict_cex` (§3.1a, 7.61s), `fv10_ucie_rx_ack0_fwd_cex` (§3.1b, 2.69s).
- **Expanded (8)**: `fv11_ucie_tx_double_replay_cex` (`ucie_adapter_tx.sv:121-143`, §3.7, 23.66s — resolves `fv8`), `fv13_ucie_lsm_stale_rsp_cex` (`ucie_adapter_lsm.sv:172,205-214`, §3.3, 3.26s), `fv14_ucie_lsm_err_spurious_put_cex` (`ucie_adapter_lsm.sv:242-259`, 1.44s), `fv16_ucie_sb_preparity_credit_cex` (`ucie_adapter_sb.sv:103-116,136`, §3.2a, 1.61s), `fv17_ucie_sb_midpkt_want_cex` (`ucie_adapter_sb.sv:59-60,78`, 1.32s), `fv21_hbf_aon_false_warm_boot_cex` (`hbf_aon.sv:157-158`, 1.42s), `fv23_hbf_sbreg_mux_credit_cex` (`hbf_sbreg_mux.sv:116-147,162`, §3.2b `a_owed 5>4`, 5.49s), `fv29_hbm_front_akq_unreset_cex` (`hbm_front.sv:412`, `a_kq 6>4` at `t=0`, 7.51s).

---

## L0.2 — Quantitative Code Coverage (`l0_code_coverage.json`)

| Suite | Domain | Line Coverage | Toggle Coverage | Key Insight |
|---|---|---:|---:|---|
| `hbf_ecc` | HBF ECC | **100.0%** (`110/110`) | **99.9%** (`17,168/17,182`) | Near-exhaustive on `bch_enc`/`bch_dec` |
| `vec_swiglu` | Vector Units | **100.0%** (`199/199`) | **99.5%** (`13,810/13,872`) | 7/7 pass |
| `vec_router` | Vector Units | **99.7%** (`310/311`) | **97.4%** (`11,675/11,986`) | 7/7 pass |
| `ucie_adapter` | UCIe Link | **99.6%** (`229/230`) | line-only | **Proof that 99.6% line cov still missed 7 live protocol bugs!** |
| `hbm_ctrl` | HBM4 Memory | **98.2%** (`388/395`) | line-only | Missed `a_kq` unreset bug (`rand+reset+2` omitted) |
| `npu_experts` | NPU Compute | **96.4%** (`403/418`) | line-only | 8-test filter (`y.hex` had partial line from prior canceled run) |
| `hbf_blk` | HBF Core | **96.1%** (`466/485`) | **78.7%** (`9,900/12,582`) | **`hbf_blk_eng.sv:431` `if (j.op_v)` = `cnt=0`** (`5,016` false); **`jobs` FAIL** |
| `hbf_csr_regs` | HBF Control | **27.7%** (`189/683`) | **2.0%** (`547/26,884`) | `test_regs` alone leaves 72.3% of CSR/route/log untouched |
| **Aggregate (8/8)** | **6 Domains** | **81.0%** (`2,294/2,831`) | **64.4%** (`53,100/82,506`) | Line cov masks concurrency/protocol/reset blindspots |

---

## L0.3 — 4-State Icarus Verilog & Verilator `--x-initial unique` (`l0_4state_xprop.json`)

- **Icarus Verilog 12.0 (6/6 HBF Control/Reset/Sync Modules)**:
  - `hbf_base_die_fdi`, `hbf_sync`, `hbf_aon`: `x_any=0` clean under X inputs on reset/cut-off channels (`~ch_off` masks X).
  - `hbf_sync_iso`: `on=0` clamps X cleanly (`x_in_q=0`); `on=1'bx, d=deadbeef` propagates X (`x_in_q=1`).
  - `hbf_fifo`: control signals clean (`x_ctrl=0`), unreset `mem[rp]` exposes `x_odata=1` only while empty (`o_valid=0`).
  - `hbf_rst` (`-DSYNTHESIS`): `RST_IN_POR x_any=0`, sustained `resetsb_n=1'bx` fails-safe cleanly (`aon=0, sb=0, bd_off=1, ch_on=00`).
- **Verilator `--x-initial unique --x-assign unique` Isolated `rand+reset+{0,1,2}` Sweep**:

| Subsystem | `mode=0` | `mode=1` | `mode=2` (`rand`) | Finding |
|---|---:|---:|---:|---|
| `hbm_ctrl` (18) | 18/18 | 18/18 | **0/18** | `hbm_front.sv:412` `a_kq` unguarded SVA crash at `t=0` |
| `hbf_ecc` (18) | 18/18 | 18/18 | **1/18** | `tb/hbf_ecc/tb_ecc.sv:89` `a_dec_lat` unguarded SVA crash at `t=0` |
| `hbf_csr` (11) | 11/11 | 11/11 | 11/11 | Clean across all 3 reset modes |
| `npu_experts` (20) | 20/20 | 20/20 | 20/20 | `mac_tile_fp4.sv:120` `BLKANDNBLK` fails default `--public-flat-rw`, passes with `public.vlt` |
| `ucie_adapter` (31) | **30/31** | **29/31** | **30/31** | `last_flits` fails all 3 (§3.7); **`retrain_any_time` deterministic `mode=1` drop (`4301` vs `4302`)** |

---

## L0.4 — Full-Size Product Parameter Lint (`l0_lint_fullsize.json`)

- **15/19 CLEAN**: `hbf_channel_PL7`, `hbf_csr_PL8`, `hbf_boot_PL8`, `hbf_rd_core_PL8`, `ucie_adapter_full`, `ucie_logphy_full`, `m4_slice_FULL`, `hbm_ctrl_ram_FULL`, `attn_tile_R16`, `vec_swiglu_FULL`, `vec_norm_FULL`, `vec_topk_FULL`, `vec_router_FULL`, `bch_dec_FULL`, `wip_expert_engine_N16R4`.
- **4/19 COMPILE-FATAL at `PL_LG=8` (16-Die, 64 GiB/ch)** — root cause `hbf_pkg.sv:6` hardcodes `PAGE_W=23` (32 GiB/ch cap):
  1. `hbf_blk_look.sv:66` (negative replication `H_W-B_W=-1`, `blk[13:0]` on 13b) — breaks `hbf_blk_PL8` & `hbf_channel_PL8`.
  2. `hbf_log.sv:296` (`SELRANGE 23:18` outside `22:0`) — breaks `hbf_log_PL8_BLK10` & `hbf_channel_PL8`.
  3. `hbf_wr_dir.sv:406` (`SELRANGE 23:0` outside `22:0`) — breaks `hbf_wr_core_PL8` & `hbf_channel_PL8`.
  4. `hbf_wr_in.sv:97,106` (negative range `[-1:0]` & reversed `[35:36]`) — breaks `hbf_wr_core_PL8` & `hbf_channel_PL8`.
- **8 Silent-Truncation Traps** (persist even if lint passes or after bumping `PAGE_W=24`): `hbf_rd_port.sv:216,218` (rejects upper 32 GiB with `ST_ADDR`), `hbf_csr.sv:195,300,422` (XORs block index with `8192` — missing `- O_BLK`), `hbf_log.sv:288,386,399,407` + `hbf_channel.sv:344` (`u_log_ram` holds 8,192 bitmap bits vs 16,384; drops `lg_beat[4]`), `hbf_cmd.sv:35,148`, `hbf_mgt_pkg.sv:75` + `hbf_blk_eng.sv:332` + `hbf_wr_pln.sv:403`, `hbf_wr_dir.sv:364,687` (false RAW hazard CAM aliasing), `hbf_wr_in.sv:109`, and `hbf_rd_{sense,dir,fill,xbar}.sv` (`ROW_W=15`).

---

## L0.5 — Mutation Testing Inventory & Live Samples (`l0_mutation_audit.json`)

- **Inventory**: **14 `mutate.py` scripts** (`10 tb/`, `4 wip/`), **600 `BUGS`** (`459 tb/`, `141 wip/`), **31 `RULES`**, **10 `REFUSED`**.
- **Blindspots**: **6 critical `tb/` dirs have ZERO `mutate.py`** (`tb/hbf_blk`, `tb/hbf_boot`, `tb/hbf_client`, `tb/hbf_die`, `tb/hbf_top`, `tb/link_stack`); **44/59 (74.6%) of `rtl/hbf/*.sv`** have zero mutations.
- **Stale Repo Records**: `results/ucie_adapter_mutants.json` still lists 5 survived (`42/47`); `ecc_mutate.json` records `22/36`; `hbf_read_bugs.json` records `47/57`.
- **Live Samples (5 Subsystems, 20/20 KILLED = 100.0%)**:
  - `tb/hbf_ecc/mutate.py` (`ONLY=0,1,2`): **3/3** (212.3s)
  - `tb/ucie/adapter/mutate.py` (incl. 4 historically-survived mutants!): **6/6** (108.5s)
  - `tb/vec/mutate.py` (`ONLY=swiglu`): **5/5 bugs + 1/1 rule + 1/1 refused** (465.3s)
  - `tb/hbf_csr/mutate.py` (4 regex-matched bugs): **4/4** (100.7s)
  - `tb/hbm/mutate.py` (2 bugs): **2/2** (110.3s)

---

## L1 — Functional Cross-Coverage & Exception Suites (`E1–E8`)

- **Cross-Coverage Baseline** (`l1_cross_coverage.json`): Official suites **121/252 (48.0%)**; combined with prior proofs **212/252 (84.1%)**; **40 bins uncovered**.
- **Additional 12-Suite Live Exception Campaign** (`agent_func_exceptions.json`): **116 PASS, 4 FAIL** across `E1–E7`:
  - **PASS**: `hbf_boot:therm` (5/5 — historical fix confirmed), `hbf_boot:nand_full` (5/5), `hbf_boot:wrong` (6/6), `hbf_blk:cmd` (5/5), `ucie_adapter:phy` (7/7), `ucie_phy:train` (16/16), `ucie_phy:data` (9/9), `hbf_csr:cmd` (12/12), `hbf_csr:route` (14/14 — historical fix confirmed), `hbf_csr:log` (15/15 — historical fix confirmed). *(Note: `tb/link_stack/` has only `run.sh`, no `run.py`; real integrated adapter+logphy+lane_model ran via `tb/ucie/adapter/run.py phy`.)*
  - **4 Live RTL Failures**: `hbf_boot:cuts` (12/15 in suite), `hbf_boot:damage`, `hbf_boot:levels`, and `hbf_blk:jobs` (10/11 in suite).

---

## L2 — Real Whole-Channel Integration (`tb_whole`, `l2_whole_channel.json`)

Built end-to-end with **REAL** `m4_slice` + `hbm4_slice` (`hbm_ctrl_ram` + `hbm4_phy` + 8× `hbm4_pc` + Port K + refresh) + `hbf_link_host` (AoU) + 2× `ucie_adapter_wrap` + `fdi_rules` + `rdi_rules` + `hbf_link_dev` (AoU) + `hbf_rd_core` (4× `bch_dec`) + `nand_model`.
- **Strict UCIe-Only Inter-Die Boundary Audit**: **PASS (`24 RDI nets, 0 violations`)**.
- **Link Training**: All 8 clean runs trained in **1,089 cycles** (`link_ready=3, fdi_active=3`).

| Run | Model | BW (GB/s) | Avg Lat | Staged | Outputs (`mis=0`) | Replays | Senses | HBM4 (`W/R/K/ref/viol`) |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `small_clean_sanity` | small | 187.54 | 862 ns | 0.346 | 128/128 | 0/0 | 72 | `1593 / 1593 / 0 / 76 / 0` |
| `m4_tr2_att0_st1` | M4 | 219.39 | 4,083 ns | 0.000 | 544/544 | 0/0 | 7,584 | `0 / 0 / 0 / 912 / 0` |
| `m4_tr2_att235_st0` | M4 | 195.42 | 3,992 ns | 0.000 | 544/544 | 0/0 | 7,584 | `0 / 0 / 0 / 1023 / 0` |
| `m4_tr2_att235_st1_k` | M4 | **210.63** | 3,529 ns | 0.191 | 544/544 | 0/0 | 7,584 | `23184 / 23184 / 37088 / 949 / 0` |
| `m4_tr3_att235_st1_k` | M4 | **163.28** | 4,764 ns | 0.137 | 544/544 | 0/0 | 7,584 | `16632 / 16632 / 49135 / 1214 / 0` |
| `m4_rber1x_d2derr` | M4 | **209.29** | 3,588 ns | 0.191 | 544/544 | **16/22** | 7,584 | `23184 / 23184 / 37627 / 955 / 0` |
| `m4_rber10x_shift20` | M4 | **112.55** (-46.6%) | 2,711 ns | 0.062 | 544/544 | 0/0 | **7,884** | `7560 / 7560 / 36560 / 1807 / 0` |
| `v41f_tr2_att235_st1_k` | V4.1-F | **202.00** | 3,136 ns | 0.184 | 304/304 | 0/0 | 2,304 | `6800 / 6800 / 12915 / 322 / 0` |

*(Honesty note: L2 `tR=2µs` exceeds nominal `192 GB/s` because `tb_whole` sets `cfg_tr_blk=0, cfg_tr_wl=0`.)*
- **Planted Boundary Glue Faults (`9/10` caught)**: `fault_01` (`mis=64`), `fault_03` (`mis=64`), `fault_04` (`mis=64`), `fault_05` (`mis=64`), `fault_06` (`mis=6`), `fault_07` (`mis=38`), `fault_08` (aborted by `mon_pages.sv:62` at `3,648 ns`), `fault_09` (`done=False, y=0/64`), `fault_10` (`LINK_TRAIN_FAIL`). `fault_02` (truncate `ar_id[13]`/`[1]` on port 0) is an **equivalent no-op mutant** because those bits are constant `0` for `lane_id=0`.

---

## L3 — Full 16-Channel Base Die (`NCH=16`) & Real `hbf_channel` Refresh (`l3_stack_16ch.json`, `agent_l3_rootcause.json`)

- **`hbf_base_die NCH=16` Verilator Lint**: **PASS (`rc=0`, 0 warnings/errors, 6.9s)** with `--timescale 1ps/1ps`.
- **All 15 `tb/hbf_die/test_die.py` Scenarios at FULL `NCH=16`**:
  - **11 FULL PASS**: `test_power_up`, `test_steps_left_out`, `test_maddr`, `test_sideband_packets`, `test_bucr`, `test_bucr_with_commands`, `test_link_error`, `test_interrupt`, `test_ready`, `test_heat`, `test_power_down`.
  - **2 PROVEN TESTBENCH BUGS (0 RTL Bugs)**:
    1. `test_always_on_registers` ([`tb/hbf_die/test_die.py:157,163-167`](../tb/hbf_die/test_die.py#L157-L167)): dead guard `a|4==VOLT_OK`; 64-bit aligned write from `0x244` (`DIE`) clears `0x240` (`VOLT_OK[0]`) with `P=1/810` per write (**19.9%** at `NCH=3`, **69.5%** at `NCH=16`). Proven down to `55,740.0 ns` (Ch 15 write → `56,510 ns` Ch 9 `dr_lost: 0->1`); **1-line TB fix passed exact seed `1798202004` at `NCH=16` (`216.4 µs`)**.
    2. `test_silent_registers` ([`tb/hbf_die/test_die.py:735-740`](../tb/hbf_die/test_die.py#L735-L740)): at `ref_half=2500 ps`, `ch_on` stays low only `480 ns`, so the 2nd SB read arrives at `~490 ns` after `S_FREE` restores `SC_OK`. Passes at `NCH=16` on `seed=1` (`ref_half=3123 ps`).
  - **2 Scaled-Epoch PASS (wall-clock cap only)**: `test_pins_during_bucr` (3-iter PASS, `192.8 µs`), `test_random` (1-epoch chaotic `clean=False` PASS, `237.4 µs`, 40 LinkErrors, 85 BUCRs, 97 IRQs).
- **Real `hbf_channel` Background Refresh / Write-Collision (`tb_hbf_top` + real `hbf_wr_core` + `nand_full`)**: Exposed **`NEW-WR-1` (P0)** and **`NEW-RD-1` (P1)** above! With `TMR0_BYPASS=1` + Phase-3 shift isolated: **PASS** (`226,940 ns`, `3,219` AR / `5,018` AW, `3,125` senses, `1,044` progs, `67` erases, `11,608` CECC beats, `KEEP=1`: `32,146` OK / `167` `PENDW` / `0` `ERASED`; `KEEP=0`: `26,134` OK / `246` `PENDW` / `6,965` `ERASED`; Phase 4 UECC→log→refresh clean).

---

## L4 — Compute Die Transformer Layer, `rtl/` vs `wip/` Drift & 129-File Map (`l4_npu_full_layer.json`)

- **6/6 Real RTL Transformer Layer Stages PASS (47/47 tests)**: `1_attn_tile_fp8` (18/18, 89.6s), `2_vec_norm_rope_q8` (7/7, 31.1s), `3_vec_block_topk` (6/6, 35.2s), `4_vec_router_top4` (7/7, 31.0s), `5_vec_expert_fp4_silu` (1/1, 57.2s), `6_wip_expert_engine` (8/8, 57.8s).
- **`rtl/` vs `wip/expert_engine/rtl/` Drift**: Out of 26 shared SV files (+1 `.py`): **15 identical SV** (+`gen_tables.py`), **11 diverged SV** (`hbf_rd_lane.sv` newer in `rtl/` with transient-retry `later` FSM; `weight_stage.sv`/`mac_tile_fp4.sv`/`m4_slice.sv` newer in `wip/` with `TAG_W`, `tk_ready`, `y_room`, 4-banked shared activation SRAM; 7 `vec/*.sv` elab/SVA-only), **18 `wip/`-only engine files**.
- **Unbuilt SoC Blocks**: **7/8 chip-level blocks MISSING RTL** (`compute_die_top`, 2D Mesh NoC, Control CPU, Inter-Die UCIe D2D All-Reduce, KV-Cache Paged DMA, Global Clk/Rst/DFX, Host PCIe/NIC).
- **129-File Verification Audit Highlights**: Zero TB coverage on `rtl/ucie/ucie_logphy_syn.sv` & `rtl/link/synth/aou_tpsram_edge.sv`; **zero unit TB** on `hbf_wr_*` (8 files); missing `tb/hbf_die/test_die_link.py` (referenced by `tb/hbf_die/run.py:37`); `tb/hbf_die` always stubs `hbf_channel`/`hbf_link_*`/`ucie_logphy`.

---

## L5 — Dual-Die 9-Model Correlation (`l5_9model_reconcile.json`)

- **`model/package_model.py --check`**: **PASS** (`channel model: largest difference 1.5%`, `HBM rule: 0.963–1.023`, `power within 0.6% in 16 runs`).
- **Dual-Die Reconciliation** (L2 measured `tR=2µs: 210.6 GB/s`, `tR=3µs: 163.3 GB/s`, read-disturb factor `0.965`, `1.6 ms` draft+D2D overhead):
  - **Hardware Limits**: `Qwen3.5-397B-A17B` (`topk=10 > 8`) and `Kimi-K3` (`topk=16 > 8, 896E > 512`) exceed RTL limits; **only MiniMax M4** stays closest on KV at 256×256K (`554.4 GB` > `~304 GB` avail HBM4 → `WARN_OOM_AT_256K_KV`); the other 8 exceed `1.5–10.3 TB` KV at 256×256K!
  - **Throughput Delta (M4)**: Repo headline `8.1 st/s` → L2 raw `tR=2µs` `8.4 st/s` (`+4.4%`, note `cfg_tr_blk=cfg_tr_wl=0` optimism), `tR=3µs` **`6.6 st/s`**; `gpt-oss-120b` `201.7 → 159.2 st/s` (`-21.1%` at `tR=2µs`, `130.9 st/s` at `tR=3µs`).
  - **Power Budget**: Repo claimed **`612.0 W`** → reconciled **`945.4 W`** (`+67.4 W` HBM4 standby missing, `240 W` HBF, `520 W` compute, `118 W` UCIe PHY); worst-case **`1,038.0 W > 1,000.0 W` TDP (`FAIL_THERMAL_MARGIN`)**.
  - **Read-Disturb Endurance (M4 full streaming)**: **`2,861 erases/s`** across 4 stacks → **`1,892 P/E cycles/yr`** → **`0.53 yr` (~6.3 months)** QLC lifetime (`FAIL_ENDURANCE_QLC_6MO`).

---

## L6 — CDC/RDC, Physical Signoff & 50-Req OCP HBF v0.7.0 RTM (`l6_signoff_audit.json`)

- **Static CDC/RDC Scanner (129 RTL files)**: 3 multi-clock files, 6 multi-reset files, 19 `hbf_sync*`, 12 `hbf_sync_iso` → **9/9 confirmed CDC/RDC violations** (incl. 4 brand-new `hbf_base_die_ch.sv` crossings `RDC-3..RDC-6`).
- **Physical Signoff Gates (5/5 FAIL)**:
  - **SDC Quality**: `0/4` SDCs contain `set_clock_uncertainty` or `set_timing_derate`.
  - **Timing Signoff**: `fp8_row` SS hold `-21.0 ps` / setup `-492.6 ps` (739.3 MHz), TT setup `-26.7 ps`; `pe_row_fp4` SS 730 MHz (<750 MHz); `pe_group_fp4` missing timing signoff files.
  - **IR Drop / Floorplan / DRC**: 7/12 `base_die_floorplan` blocks are `'guess'`, **48,574 DRC markers**, **741× IR power undercount**.
- **Fail-Closed 50-Req OCP HBF v0.7.0 RTM**: **`0` `PASS_CLEAN` | `37` `FAIL_LIVE_BUG` | `6` `UNLINKED_NO_BUG` | `7` `OUT_OF_SCOPE`** (`0` linked test IDs in TOML).

---

## Prioritized Remediation Roadmap
1. **Fix P0/P1 Live RTL Bugs (immediate)**: `hbf_wr_dir.sv:583-584,658-672` (`over` alignment), `hbf_rd_plane.sv:223-224` + `hbf_cmd.sv:153` (pin `phys` or reset `lvl` on remap), `hbf_aon.sv:157-158` (gate `kept` on `volt_ok`), `hbf_boot.sv:477-479,546` + `cuts`/`damage`, `hbf_blk_eng.sv:431-435,804-819,940`, `ucie_adapter_tx.sv:121-143`, `ucie_adapter_lsm.sv:172,205-214,242-259`, `ucie_adapter_sb.sv:59-60,103-116`, `hbf_sbreg_mux.sv:116-147`, `ucie_adapter_rx` post-retrain drop.
2. **Close Reset/X-Prop & `PL_LG=8` Blockers**: Add `--x-initial unique` to all `run.py` scripts + `began` guards on `hbm_front.sv:412` & `tb_ecc.sv:89`; fix `mac_tile_fp4.sv:120` `BLKANDNBLK`; widen `PAGE_W=24` and fix all 4 compile-fatal + 8 silent `PL_LG=8` bugs.
3. **Close Verification Infrastructure Gaps**: Build `tb/hbf_wr/` unit TB + stop defaulting `hbf_top` to `WR=easy`; fix 2 `test_die.py` TB bugs; add `mutate.py` to all 6 missing `tb/` dirs; reconcile 11 diverged `rtl/` vs `wip/` files; link all 50 OCP v0.7.0 requirements to real tests in TOML.
4. **Architecture & Signoff**: Address `945.4–1,038 W` TDP margin & QLC `0.53 yr` read-disturb endurance; build missing 7/8 SoC RTL blocks; add SDC uncertainty/derates and close physical DRC/IR/timing.
