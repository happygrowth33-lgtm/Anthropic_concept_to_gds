# Verification Closure Plan: Formal Verification, Exception Cases, Spec Review & Full Functional Coverage

- **Target Repository**: `happygrowth33-lgtm/Anthropic_concept_to_gds` (`main` @ `7d29c18`)
- **Date**: 2026-12-25
- **Companion Documents**:
  - [2026-12-25_redteam.md](./2026-12-25_redteam.md) — Red-team technical review
  - [2026-12-25_verification_matrix.md](./2026-12-25_verification_matrix.md) — Full 39-suite + 53-finding audited verification matrix

---

## 1. Root-Cause Analysis: Why 42 Live RTL Bugs Escaped 39 Test Suites

Even though the repository already runs **39 simulation/checker suites**, **10 mutation scripts (`tb/*/mutate.py`)**, and **100+ inline assertions**, **42 live RTL bugs** escaped to `HEAD` (`7d29c18`). Every single escape traces back to **five structural blind spots**:

| Blind Spot | Concrete Evidence in This Repository | Live Bugs That Escaped Because of It |
|---|---|---|
| **1. Zero Formal Verification (FV)** | `0` `.sby` / SVA formal harnesses; assertions only checked under friendly dynamic testbenches. Worse, `bench.py` (`model.py`) forbade driving concurrent `WB_OPEN` page-0, leaving `hbf_blk_eng.sv:431-435` dead code. | **§1.1, §1.5, §1.9, §1.10, §1.12, §2.1, §2.2, §2.3, §2.8, §2.9a–c, §3.1a/b, §3.2a/b, §3.3, §3.6, §3.7, §4.1, §4.2** |
| **2. Friendly / Non-Adversarial Testbenches** | Tests rarely injected illegal protocol values (`ack_num=0`, `THPER=0`, keyless `BUCR`, `addr[5:0]!=0`, 1-bit `H0[0]` flips, masked `0x0C` IRQ, single surviving table pair, mixed ECC/status beats). | **§1.6, §1.7, §1.8, §2.4, §2.5, §2.6, §2.7, §3.1, §3.2, §3.4, §4.3, §4.4** |
| **3. Small-Only Parameterization & Stubs** | All `hbf_csr`/`hbf_log`/`hbf_blk`/`hbf_top` suites ran at `PL_LG=4, LB_W=2` (never full `PL_LG=8, BLK_LG=10, LB_W=6`); `tb/hbf_top` bypassed `hbf_wr_core` with `WR=easy` stub; no end-to-end `tb/whole/`. | **§1.4** (0/12 with real `hbf_wr_core`), **§1.14a** (`O_BLK` aliasing), **§1.14b** (`SELRANGE` compile crash + 13-bit truncation), **§3.5** (`WR_MO=32`) |
| **4. 2-State Zero-Init & Single-Clock Blindness** | Verilator default 2-state zero-init hid unreset control FFs (`u_there`, `w_at`, `r_at`, `pv_wr`, `pv_sid`); single-clock simulation hid async CDC/RDC isolation errors. | **§1.2**, **§2.8 (`k_type` skew)**, **§2.9d** (`c_shutdown`, `u_iso_lk`, `{ch_on,link_on,adp_on}`), **§4.5a/b** |
| **5. Broken Spec-to-Test Traceability** | `docs/hbf_spec_coverage.md` explicitly notes *"Built does not mean checked"*; `0/50` `ontology/hbf_requirements.toml` entries link to automated tests; `hbf_die_errata.md` items (`#2, #3, #12, R13, R15`) marked `*(seen)*` without regression tests; `ontology/build.py:61` defaults missing `"wrong"` key to `0`. | **§1.1, §1.6, §1.7, §1.13, §2.6, §5.1–§5.6, §6.1–§6.3, §7.1** |

---

## 2. Formal Verification (FV) Plan

### 2.1 Toolchain Strategy
- **Open-source immediate path** (runs locally on every PR in this Linux VM):
  - **Yosys + SymbiYosys (`sby`)** with `btormc` / `z3` / `bitwuzla` (via `oss-cad-suite`) for SystemVerilog-2005/SVA-subset bounded model checking (`bmc`), `k`-induction (`prove`), and reachability (`cover`).
  - Use `sv2v` (SystemVerilog-to-Verilog converter) where packed structs/interfaces need lowering before Yosys `read_verilog -formal`.
- **Commercial tapeout signoff path** (mandatory before GDS freeze):
  - **Cadence JasperGold** (FPV, FSV, UNR, CDC/RDC, X-Prop, SEC) or **Synopsys VC Formal** (FPV, FXP, Coverage Analyzer).

### 2.2 Target-by-Target Formal Property Matrix

Every module below is compact enough (`200–1,500` FFs) for **unbounded `k`-induction proofs** or deep BMC (`k = 64–256`) plus **liveness / deadlock-freedom proofs**:

| Priority | RTL Module(s) | Formal Goal (Safety / Liveness / Reset / X-Prop) | Concrete SVA Properties to Prove | Live Bugs Automatically Caught |
|---|---|---|---|---|
| **P0** | `rtl/weight_stage.sv` | **Data-coherence (RAW/WAW)** | Whenever `hr_valid && hr_ready` targets address `A`, no older write to `A` may still be buffered in `hw_valid` skid or pending ahead of HBM commit (`!(hr_valid && hr_ready && hw_valid && hr_addr == hw_addr)`). | **§4.1** |
| **P0** | `rtl/ucie/ucie_adapter_tx.sv`, `ucie_adapter_rx.sv` | **Sequence-number & replay invariants** | (1) `assume(valid_ack -> ack_num != 0)` vs defensive `assert(ack_num == 0 -> !evict_any && ackd == $past(ackd))`. (2) Single timeout event (`tmo == REPLAY_TMO`) asserts `ev_replay` for **exactly 1 cycle**, never back-to-back (`ev_replay |=> !ev_replay`). (3) Monotonic credit/window accounting (`cnt == mod255(newest - ackd)`). | **§3.1a, §3.1b, §3.7** |
| **P0** | `rtl/ucie/ucie_adapter_sb.sv`, `rtl/hbf/hbf_sbreg_mux.sv` | **Parity-before-commit & credit conservation** | (1) No `got_req`, `got_rsp`, or RX credit release may assert for a packet whose header+data parity fails (`!parity_ok |-> !got_req && !got_rsp`). (2) 1 physical packet received (`1..N` beats) emits `<= 1` credit (`$countones(credit_pulse) <= 1`). | **§3.2a, §3.2b** |
| **P0** | `rtl/ucie/ucie_adapter_lsm.sv`, `rtl/hbf/hbf_base_die_fdi.sv` | **UCIe v2.0 §8.2.7 FDI/LSM protocol** | (1) `pl_rx_active_req && !lp_rx_active_sts |=> pl_rx_active_req` (never drop during handshake). (2) `!up |=> !rsp_in` (no stale pre-retrain `Rsp.Active` latch). (3) `ST_ACTIVE` requires `heard && num_negotiated` (or bounded retry of `M_NUM`). | **§2.9a, §3.3, §3.6** |
| **P0** | `rtl/hbf/hbf_route.sv`, `hbf_route_join.sv`, `hbf_route_ord.sv` | **Deadlock freedom & flush cleanliness** | (1) **Flush completeness**: `flushing && !flushing_next |-> r_fifo_empty && b_fifo_empty && u_out_empty` (0 stale pre-flush beats after `flush` falls). (2) **Liveness under severe throttle**: ADMIN reads & `0x9` refusals always receive `ar_ready`/`aw_ready` within bounded `K` cycles (`s_eventually`). (3) **No circular wait** with `hbf_rd_port` on invalid 64-beat bursts. | **§1.12, §2.1, §2.2** |
| **P0** | `rtl/hbf/hbf_wr_core.sv`, `hbf_wr_dir.sv`, `hbf_wr_pln.sv` | **Reset cleanliness, invalidation & fairness** | (1) Reset invariant: after `!rst_n`, `u_there == '0`. (2) `over` and `scan3` align on the exact same unit index. (3) Retired `O_OPENED (0x8/1)` always transitions through `S_IV` (`ivo_valid == 1`). (4) **Liveness**: `O_LEND` on a busy plane never starves `O_TAKE` on idle planes (`lp_req && plane_busy(lp_plane) && |other_ready |-> ##[1:4] take_other`). | **§1.2, §1.4, §1.5, §2.3** |
| **P0** | `rtl/hbf/hbf_blk_eng.sv`, `hbf_blk_look.sv`, `hbf_blk_rdc.sv` | **FTL safety & endurance invariants** | (1) `WB_OPEN` busy (`ws == 4'h4`) must NOT mutate `md.failed` (`ws == 4'h4 |-> !mw || md.failed == m.failed`). (2) `rel()` on a blank physical block must keep `stale == 0` (`p_blank |-> !rel.stale`). (3) Back-to-back UECC on same block uses bypassed `lost + 1` (never double `ue_retire` or missed retirement). (4) Lowered `cfg_rd_limit` immediately triggers `over` when `reads >= cfg_rd_limit`. (5) `AD_SWAP` invalidates/stalls in-flight `S_NEED` reads before swapping physical mapping. | **§1.1, §1.9, §1.10, §1.11, §1.15** |
| **P0** | `rtl/hbf/hbf_boot.sv` | **Crash-consistency & Errata #2/#12** | (1) **Errata #2**: `run == 1` implies no NAND table copy has `stopped == 1` OR `fatal == 1` (`run |-> !any_stopped_copy_live`). (2) **Errata #12**: on a single surviving pair, consecutive live saves must strictly alternate sides (`live_save_0 |-> ##[1:$] live_save_1` on `side ^ 1`). (3) Warm reset preserves `t_bad` and `more`. | **§1.6, §1.7, §1.8** |
| **P1** | `rtl/hbf/hbf_aon.sv`, `hbf_rst.sv`, `hbf_therm.sv`, `hbf_csr_regs.sv`, `hbf_csr_job.sv` | **Safety pins, sticky regs & reset arbitration** | (1) `VOLT_OK == 0 |-> !kept_next`. (2) `shutdown |-> cattrip` (safety pin never de-asserts during thermal shutdown). (3) `cfg_period != 0` (reject or clamp `THPER=0`). (4) Keyless `BUCR` write leaves `rb_type` unchanged and reads `0` (Errata R13). (5) `lockout == 1` survives warm reset even before `tables_ok`. (6) `flushing == 1` aborts `ASK` and cancels remaining Zone Remap pairs. (7) `pend` cleared when superseded or accepted (no double reset). | **§1.3, §2.4, §2.5, §2.6, §2.8, §2.9b, §2.9c** |
| **P1** | `rtl/hbf/hbf_channel.sv`, `hbf_csr.sv`, `hbf_log.sv`, `hbf_rd_port.sv` | **Parameter-invariant addressing & Errata R15** | (1) Formalize at **both** `PL_LG=4` and full `PL_LG=8, BLK_LG=10, LB_W=6`: `bq_block == host_block` and `hbf_log.blk == host_block` (bijective, zero aliasing/truncation). (2) Errata R15: `RDCFG` commits only when `fl_idle && rd_idle`. (3) `addr[5:0] != 0 |-> status == ST_FIELD`. | **§1.13, §1.14a, §1.14b, §2.7** |
| **P1** | `rtl/hbm/hbm_rows.sv`, `hbm_cols.sv`, `hbm_front.sv` | **Reset-X cleanliness & QoS bounds** | (1) **JasperGold X-Prop / `verilator --x-initial unique` formal check**: every control register read before first write (`w_at`, `r_at`, `pv_wr`, `pv_sid`) has explicit async/sync reset (`!rst_n |-> known_0`). (2) Bounded Port K attention starvation (`k_req |-> ##[1:600] k_gnt`). | **§4.5a, §4.5b, §5.4** |
| **P1** | `rtl/hbf_rd_lane.sv` | **Error exclusivity & bounded timeout** | (1) `!(ev_fatal && ev_refresh)` (mutually exclusive events). (2) `cp_give_up`/`cp_fatal` does not reset `rounds` for remaining offline pages (total offline exit bounded by `<= 1x` timeout). (3) `ST_BLOCKED` does not count as `ST_RETRY` toward false `ST_UECC`. | **§4.2, §4.3, §4.4** |
| **P1** | `rtl/link/hbf_link_core.sv`, `hbf_link_dev.sv` | **Non-maskable link fault & 64-beat page liveness** | (1) `fdi_state == ST_LINKERROR |-> ##[1:4] link_down` regardless of APB `0x0C` IRQ mask. (2) `WR_MO >= 64` (or burst-split guarantee) so 64 single-beat writes reach base die before first `B` response. | **§3.4, §3.5** |

### 2.3 Mandatory Cover Properties (Vacuity Defense)
Every formal harness MUST pair its `assert` properties with `cover` witnesses to prove constraints (`assume`) did not over-constrain the DUT:
- `cover (st == S_NEED && ad_swap_fire)`
- `cover (ws == 4'h4 && m_nonblank)`
- `cover (flushing && rd_idle == 0 && rdcfg_wr)`
- `cover (ack_v && ack_num == 0 && wrap_active)`
- `cover (hw_valid && !hw_ready && hr_valid && hr_addr == hw_addr)`
- `cover (surviving_pairs == 1 && live_saves >= 5)`

---

## 3. Systematic Exception-Case Verification Matrix

To guarantee no corner case is left to ad-hoc testing, every subsystem must execute a standardized **8-Family Exception Suite** in CI:

| # | Exception Family | Required Fault / Stress Injections | Specific Repo Targets & Checks |
|---|---|---|---|
| **E1** | **Reset, Power-Cut & Brownout** | Async `rst_n` at every FSM state; warm reset mid-partial-write; warm reset before `tables_ok`; `VOLT_OK=0` brownout pulse; 2nd `BUCR` mid-`S_ANSWER`/`S_DRAIN`; `+verilator+rand+reset+{0,1,2}` | `hbf_aon`, `hbf_rst`, `hbf_wr_core` (`u_there`), `hbf_boot` (`t_bad`/`more`), `hbf_csr_regs` (`LOCKOUT`), `hbm_rows`, `hbm_cols` |
| **E2** | **Illegal / Malformed Protocol Inputs** | `ack_num == 0` at `255->1` wrap; keyless `BUCR`; `THPER = 0`; unaligned `addr[5:0] != 0`; out-of-range addresses; invalid `AxUSER` bits; burst crossing 4 KiB page boundary; masked IRQ `0x0C = 0x7FC` during link error | `ucie_adapter_tx/rx`, `hbf_csr_regs`, `hbf_rd_port`, `hbf_wr_in`, `hbf_link_core` |
| **E3** | **Bit-Flips, Parity & CRC Faults** | Single-bit flip in EVERY bit position of sideband `H0`/`H1` (specifically `H0[0]` opcode LSB before parity!); dropped `M_NUM` / `Rsp.Active` / `Req.Active` sideband messages; double-bit CRC flips; timeout replay under `REPLAY_TMO` | `ucie_adapter_sb`, `hbf_sbreg_mux`, `ucie_adapter_lsm`, `ucie_adapter_tx/rx` |
| **E4** | **Inter-FSM Concurrency & Ordering Races** | `AD_SWAP` during in-flight `S_NEED` reads; concurrent `WB_OPEN` page-0 on same plane; back-to-back UECC on same block (`lost = limit-1` & `limit-2`); `RDCFG` write during cut-through 1-beat read fill; `hw_valid` stall simultaneous with `hr_valid` same-addr read; 1-cycle `flush` with queued `u_out` beats | `hbf_rd_plane`, `hbf_blk_eng`, `hbf_blk_look`, `hbf_channel`, `hbf_route`, `weight_stage` |
| **E5** | **Backpressure, Starvation & Thermal Deadlock** | Severe throttle `> 8,192` cycles with mixed ADMIN + flash traffic; thermal shutdown (`tj = 215`) during active invalid 64-beat bursts (`cattrip` must stay `1`); `O_LEND` held on busy plane while all other planes request `O_TAKE`; 64 single-beat 4 KiB writes through `hbf_link_dev` with stalled `B`; `flushing=1` during `hbf_csr_job` `ASK` and multi-pair `RUN`; `N` consecutive `ST_OFF` pages in `hbf_rd_lane` | `hbf_route`, `hbf_therm`, `hbf_wr_pln`, `hbf_link_dev`, `hbf_csr_job`, `hbf_rd_lane`, `hbm_ctrl` (Port K latency) |
| **E6** | **Degraded & Compounded Multi-Fault Modes** | Kill 3 of 4 table pairs -> 16+ consecutive live saves on single surviving pair; fail `P_MARK` on 1 of 2 planes during stop write; fail program then Secure Erase already-blank block (`rel()`); mixed `ST_CECC` + `ST_UECC` and `ST_RETRY` + `ST_BLOCKED` beats inside same 4 KiB page; lower `RDLIM` below current read count; saturate `reads == 20'hFFFFF` | `hbf_boot`, `hbf_blk_eng`, `hbf_blk_rdc`, `hbf_rd_lane` |
| **E7** | **Full-Size Parameter Elaboration & Smoke** | Elaborate (`verilator --lint-only -Werror-SELRANGE -Werror-WIDTHTRUNC`) AND run addressing smoke tests at **both** compact (`PL_LG=4`) AND full product size (`PL_LG=8, BLK_LG=10, LB_W=6`, `NCH=16`, `ROWS=32`) | `hbf_base_die`, `hbf_channel`, `hbf_csr`, `hbf_log`, `hbf_blk`, `expert_engine` |
| **E8** | **Real-RTL End-to-End Integration & 4-State GLS** | Remove `WR=easy` from CI pass criteria; run full `tb/hbf_top` with real `hbf_wr_core`; build `tb/whole/` connecting real `NPU + hbf_rd_lane + weight_stage + hbf_link + ucie_adapter + hbf_base_die + hbm_ctrl`; run 4-state X-prop simulation (`iverilog` / `Xcelium -xprop`) + gate-level timing sim | Full chip integration |

---

## 4. Spec Review & Requirement Traceability Protocol

### 4.1 Audit Findings on Current Spec & Errata Process
1. **Unlinked Requirements**: `ontology/hbf_requirements.toml` lists 50 OCP HBF v0.7.0 requirements, with **0** linked to automated test verdicts; `docs/hbf_spec_coverage.md` conflates `"built"` with verified.
2. **Errata Drift**: `docs/design/hbf_die_errata.md` explicitly documented Errata `#2`, `#3`, `#7`, `#12`, `R13`, `R15`, `K4`, `K7`, `W1–W8` — yet marked several `*(seen)*` by code reading alone, leaving at least **7 errata broken** on `HEAD`.
3. **False-Green Automation**:
   - `ontology/build.py:61` reads JSON key `"wrong"` with `default=0`, unconditionally stamping `확인` (`VERIFIED`) when the key does not exist.
   - `model/package_model.py --check` silently filters out `35/91` `m4_ROWS2*` rows (`45/101` total `m4_ROWS*`) including failing `base3`.
   - `ontology/objects.toml:936-960` compares `TFLOPS >= TB/s` directly without unit conversion.

### 4.2 Mandatory Spec Review Checklist (Per Specification Source)
Every requirement in these **5 authoritative specs** must carry a unique `REQ-ID`, an owner, a **fail-closed** automated check, and a coverage witness:

1. **OCP HBF v0.7.0 Spec (`50` requirements + `hbf_die_errata.md` `#1–#13, W1–W8, K1–K10, R1–R17, D1–D13, T1–T5`)**:
   - Re-verify every status code in Table 12 (Read `0x0–0xA`) and Table 13 (Write `0x0–0x8`) under both normal and exception flows.
   - Audit every CSR bitfield in Table 15 (`hbf_aon`) & Table 16 (`hbf_csr`): reset domain (`cold` vs `warm` vs `always-on`), R/W/RW1C/keyed permissions (`BUCR` Errata R13), illegal-value rejection (`THPER=0`), and sticky retention (`LOCKOUT`, `CATTRIP`, `CES`).
   - Verify power-up 11-step sequence (§7.4–7.5), orderly stop (§7.6), glitch-filtered resets (§7.3), and sanitize semantics (§12.2 / Errata #3).
2. **UCIe v2.0 Spec (FDI §8.2.7, Sideband Framing/Parity, Link State Machine, Replay Buffer)**:
   - Audit every FDI signal transition (`lp_state_req`, `pl_state_sts`, `pl_rx_active_req`/`lp_rx_active_sts`, `lp_linkerror`, `pl_inband_pres`), `ack_num` legal range (`1..255`), retry timer non-reentrancy, and sideband parity-before-decode.
3. **AXI-over-UCIe v0.7 Spec (`rtl/link/`, `third_party/tt-oca-harness-aou/`)**:
   - Audit non-maskable `O_FDI_FSM_STATE` fault routing (never APB `0x0C` IRQ pins), `WR_MO`/`RD_MO` deadlock bounds (`>= 64` for 4 KiB single-beat pages), and `RP*_S_*_MO_CNT` backpressure visibility.
4. **JEDEC HBM4 & NPU Datapath Contracts (`rtl/hbm/`, `rtl/weight_stage.sv`, `rtl/hbf_rd_lane.sv`, `rtl/attn/`, `rtl/vec/`)**:
   - Verify Port K worst-case latency ceiling (`<= 600` cycles under mixed traffic, fixing the `1,098–52,771` cycle starvation in §5.4), `weight_stage` RAW coherence across skid registers, and `hbf_rd_lane` error-code exclusivity.
5. **System Architecture & Physical Signoff Spec (`model/`, `flow/`, `studies/`)**:
   - Fix MiniMax M4 KV-cache conservation (`554.4 GB` accounted in HBM/HBF), read-disturb erase overhead in `package_model.py`, `end_w` 7-pass draft weight accounting, full power budget (HBM4 standby + FP8/NoC/ECC), `pe_group_fp4` full-power IR drop (`785.5 mW`), real SDC uncertainty/derate (`0` setup/hold violations across SS/TT/FF), and `0` KLayout DRC.

### 4.3 Fail-Closed Traceability Gate (`ontology/build.py`)
Replace `default=0` lookups with strict schema enforcement:
- **Rule 1**: Missing JSON key, missing file (`results/quick.json`), stale source digest, or `failed > 0` MUST fail `ontology/build.py --check` with exit code `1`.
- **Rule 2**: Every `REQ-ID` can only reach `VERIFIED` when **all three** link to current-SHA artifacts: `(1) passing RTL sim test`, `(2) formal proof or explicit waiver`, `(3) functional cover-bin hit >= 1`.
- **Rule 3**: Enforce dimensional units in `ontology/objects.toml` (forbid comparing `TFLOPS` against `TB/s`).

---

## 5. How to Achieve Full Functional Coverage (Concrete Closure Roadmap)

True tapeout-grade functional coverage is **NOT** "all 39 suites pass" — it is the **intersection of 5 orthogonal coverage dimensions**, every one gated in CI:

```
Full Verification Closure
  = [1] 100% Spec/Errata RTM (fail-closed)
  ∩ [2] >=98% Structural Code Coverage (Line, Branch, Toggle, FSM)
  ∩ [3] 100% Functional Cross-Coverage (Covergroups / Cover Properties)
  ∩ [4] Formal Signoff (Safety + Liveness + X-Prop + CDC/RDC)
  ∩ [5] >=95% Mutation Kill Rate (Adversarial TB Quality Audit)
```

### Step 1: Instrument Structural Code Coverage in Verilator (Immediate — Day 1)
Add `--coverage-line --coverage-toggle --coverage-user` (or `--coverage`) to every `tb/*/run.py` and merge `.dat` files per subsystem using `verilator_coverage`:
```bash
# In tb/*/run.py build_args (when COV=1):
--coverage-line --coverage-toggle --coverage-user

# Merge & annotate across all seeds and tests:
verilator_coverage --write merged.dat build/*/logs/coverage_*.dat
verilator_coverage --annotate cov_annotated/ merged.dat
verilator_coverage --rank merged.dat
```
**Closure targets**:
- Line & Branch coverage: `>= 98%` (every uncovered branch like `hbf_blk_eng.sv:431-435` MUST either be hit by a test or formally proven unreachable via JasperGold UNR!).
- FSM State & Arc coverage: `100%` of legal states and transitions.
- Toggle coverage: `>= 95%` on all non-static datapaths and control signals (100% on reset/fault/status signals).

### Step 2: Build Explicit Functional Cross-Coverage Models (`cocotb-coverage` + SVA `cover property`)
Code coverage alone misses combinational interactions (e.g., `hw_valid=1` AND `hr_valid=1` AND `hw_addr==hr_addr` were all individually toggled, yet never occurred **simultaneously**!). Define explicit **cross-coverage bins** in Python (`cocotb-coverage`) and SystemVerilog (`cover property`):

| Subsystem | Mandatory Cross-Coverage Matrix (Every Bin Must Hit `>= 1`) |
|---|---|
| **`hbf_blk` + `hbf_rd` + `hbf_wr`** | `{WB_ASK, WB_OPEN, WB_DONE, WB_FAIL, WB_ERFAIL}` × `{blank, active, failed, retired, keep, j.op_v=1}` × `{p0, p>0, p_last}` + `AD_SWAP` × `{S_IDLE, S_NEED, S_SENSE, S_FILL}` + `rel()` × `{blank, valid, bad}` + `back_to_back_UECC` × `{lost = 0, limit-2, limit-1}` |
| **`hbf_boot`** | `{cold, warm, power_cut}` × `{4, 3, 2, 1, 0 surviving pairs}` × `{P_DATA fail, P_MARK partial fail (1 of 2 planes), P_MARK both fail}` × `{stop_write, live_save, restart}` |
| **`hbf_route` + `hbf_csr` + `hbf_therm`** | `{normal, light, severe, shutdown}` × `{flash_rd, flash_wr, admin_rd, admin_wr, invalid_64beat}` × `{0, 1, >4096 cycles}` + `flush (1-cyc, multi-cyc)` × `{u_out non-empty, csr_job ASK, csr_job RUN pair1/pair2}` + `RDCFG write` × `{fl_idle=1 & rd_idle=0}` + `warm_reset` × `{before tables_ok, after tables_ok}` × `LOCKOUT=1` |
| **`ucie_adapter` + `hbf_sbreg` + `hbf_link`** | `ack_num ∈ {0, 1, mid, 255}` × `{no_wrap, 255->1 wrap}` + `sideband 1-bit flip` × `{H0[0], H0[4:1], H0_parity, payload}` + `retrain` × `{stale Rsp.Active, dropped M_NUM, S_SHAKE adp_on drop}` + `REPLAY_TMO` × `{1 flit, full window}` + `ST_LINKERROR` × `{0x0C=0, 0x0C=0x7FC}` + `4 KiB write` × `{1x64B burst, 64x1B single writes}` |
| **`weight_stage` + `hbf_rd_lane` + `hbm_ctrl`** | `hw_valid && !hw_ready` × `hr_valid` × `{same_addr, diff_addr}` + `64-beat page` × `{all_OK, CECC+UECC, RETRY+BLOCKED, N×ST_OFF}` + `hbm_ctrl` × `{rand+reset+0, +1, +2}` × `{Port K mixed traffic worst-case gap}` |

### Step 3: Run Formal Closure + UNR + Static CDC/RDC
1. Prove all **P0** and **P1** formal properties in Section 2.2 (with `cover` witnesses for non-vacuity).
2. Run **Unreachability (UNR)** analysis to separate genuinely dead code (safe waiver) from untested real logic (like `hbf_blk_eng.sv:431-435`!).
3. Run static **CDC & RDC** signoff across all 4 clock domains (`refclk`, `sb_clk`, `fdi_clk`, `hbf_clk`) and all 4 reset domains (`rst_aon_n`, `rst_adp_n`, `rst_lk_n`, `rst_ch_n`), fixing every raw crossing (`§2.8`, `§2.9d`).
4. Run **4-state X-Propagation** (`iverilog` / commercial `-xprop` + Verilator `--x-initial unique` with `+verilator+rand+reset+{0,1,2}` across 10+ seeds) on every block.

### Step 4: Upgrade Mutation Testing & Remove Testbench Guardrails
1. Expand `tb/*/mutate.py` to cover all untested blocks (`hbf_wr_core`, `hbf_boot`, `hbf_blk`, `hbf_top`, `weight_stage`, `hbf_rd_lane`, `hbf_die`).
2. Add **protocol-adversarial mutants** (e.g., remove `ack_num != 0` check, drop `rd_idle` from `fl_idle`, drop `u_out` from `p_empty`, skip `S_IV` on retired `O_OPENED`, clear `t_bad` on warm reset, drop `cattrip` on shutdown).
3. Enforce **>= 95% mutation kill rate**; any surviving mutant MUST produce a new regression test or formal property.
4. **Critical rule**: Reference models (`tb/hbf_blk/model.py`, `tb/hbf_boot/test_hbf_boot.py`) must NEVER forbid driving inputs that real hosts or faulty peers can legally or illegally emit — defensive RTL error paths must be explicitly exercised!

### Step 5: Phased Execution & Tapeout Exit Gate

| Phase | Duration | Concrete Exit Criteria |
|---|---|---|
| **Phase 1 — Stop the Bleeding** | Week 1 | Fix **§1.4** (`hbf_wr_dir` 1-cyc skew), **§1.15** (`hbf_blk_eng` `rel()`), **§3.7** (`ucie_adapter_tx` double replay), **§2.1/§2.2** (`hbf_route` deadlocks), **§1.14b** (`hbf_log` `SELRANGE`), and `tb/hbf_boot` TB bugs -> **39/39 official suites PASS** with real `hbf_wr_core` (`WR=easy` retired). |
| **Phase 2 — Fix All 42 Live RTL Bugs + P0 Formal** | Weeks 2–3 | Close all remaining 36 live-proven RTL bugs; convert all 42 live reproducers into permanent CI regressions; achieve **100% pass** on P0 SymbiYosys/JasperGold formal properties + `+verilator+rand+reset+{0,1,2}` clean. |
| **Phase 3 — Coverage, CDC/RDC, X-Prop & `tb/whole/`** | Weeks 4–5 | Reach `>= 98%` line/branch, `100%` functional cross-coverage bins, `>= 95%` mutation score, clean CDC/RDC & 4-state X-prop, and passing full-stack `tb/whole/` (`NPU + Link + Base Die + HBM4`). |
| **Phase 4 — Model, Physical & Ontology Signoff** | Week 6 | Reconcile MiniMax M4 KV cache (`554.4 GB`), read-disturb model, Port K QoS (`<= 600` cyc), full power budget, `pe_group_fp4` real IR-drop (`785.5 mW`), `0` SS/TT/FF setup/hold violations with SDC uncertainty/derate, `0` KLayout DRC, and fail-closed `ontology --check` with **50/50** linked HBF requirements. |
