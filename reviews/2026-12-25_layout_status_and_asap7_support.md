# Physical Layout Status Audit & Live ASAP7 7 nm Support (2026-12-25)

**Toolchain**: `openroad/orfs:latest` (`OpenROAD 26Q4-4490-g51b519df38`, identical build to `results/layout/pe_group_fp4_report.txt`) + KLayout Python API + ASAP7 7 nm predictive PDK.

> All three PDKs in `flow/run_orfs.sh` (ASAP7 7 nm, GT3 3 nm, GT2N 2 nm) are **predictive research PDKs that cannot be manufactured**. OpenROAD detailed-router DRC = 0 reflects router signoff; KLayout ASAP7 DRC checks 257 deck rules including PDN/stdcell markers.

---

## 1. Repository Physical Layout Status Audit

### Existing GDS Inventory (`gds/`, now 11 files)

| Block | Nodes in `gds/` | ASAP7 Die Size | Route DRC | KLayout DRC | Signoff Timing (ASAP7) & Key Gaps |
|---|---|---|---|---|---|
| `pe_group_fp4` (`wip/fp4_tile`, 32 FP4 rows) | ASAP7 | `389.2 × 743.0 µm` (94% util) | 0 | Not run | **No FF/TT/SS signoff** (router timing only). IR drop reports `1.06 mW` (~741× undercounted: macro `.lib` lacks power tables; actual 32 × `24.55 mW` ≈ `786 mW`). |
| `pe_row_fp4_macro` (`wip/fp4_tile`, `GATE=1`) | ASAP7 | `92.0 × 91.8 µm` (53% util) | 0 | Not run | FF `+48.1 ps`, **TT `-11.4 ps`** (`1,232 MHz` @ 800 ps), **SS `-431.6 ps`** (`812 MHz`); TT busy `24.55 mW` / idle `2.79 mW`; IR `0.26%`/`0.27%`. |
| `fp8_row` (`rtl/attn/fp8_row.sv`, 64 FP8 MACs) | ASAP7 | `79.3 × 79.3 µm` (66% util) | 0 | Not run | **TT `-26.7 ps`** (`1,128 MHz` @ 860 ps), **SS `-492.6 ps`** (`739 MHz`), **SS I/O hold `-21.0 ps`** (reg-to-reg `+49.5 ps`); TT busy `23.11 mW` / idle `4.95 mW`. |
| `pe_row_fp4` (v1) | ASAP7, GT2N | `87.0 × 87.0 µm` | 0 | Not run | ASAP7 TT `+84.5 ps` (`1,092 MHz`), SS `-370.8 ps` (`730 MHz`); GT2N TT `+357.4 ps` (`1,556 MHz`). |
| `pe_row` (INT8/INT4 legacy) | ASAP7, GT3, GT2N | `84.3 × 84.3 µm` | 0 | `17,861` markers | Latchup max `12.41 µm` (< 30 µm); ASAP7 TT `+174.6 ps` (`1,212 MHz`), SS `-252.7 ps` (`798 MHz`). |
| **`bch_enc`** (`rtl/hbf_ecc/bch_enc.sv`, `GATE=1`) **NEW** | **ASAP7** | **`53.9 × 53.9 µm`** (65% util) | **0** | **`9,375` markers** | **First HBF base-die GDS; closes 1.0 GHz at FF (`2,106 MHz`), TT (`1,550 MHz`), and SS (`1,023 MHz`)**; latchup `12.41 µm`; TT busy `7.16 mW` / idle `0.41 mW`. |
| **`hbf_rd_lane`** (`rtl/hbf_rd_lane.sv`) **REFRESHED (ASAP7)** | ASAP7 (HEAD), GT2N (pre-Dec 25) | **`81.4 × 81.4 µm`** (65% util) | **0** | Not re-run on HEAD | **Refreshed on Dec 25 HEAD RTL**: FF `+312.1 ps` (`1,506 MHz`), TT `+96.4 ps` (`1,107 MHz`), **SS `-378.7 ps` (`725 MHz`, `-144.4 ps` regression vs pre-Dec 25 GDS)**; TT busy `16.55 mW` / idle `11.61 mW`. |

### Remaining Unlaid-Out Subsystems & Signoff Gaps

- **HBF Base Die (`docs/img/src/base_floor.json`)**: Now **1 / 12 blocks laid out** (`bch_enc` completed; remaining synth-only: `adapter`, `ports`, `xbar`, `dec`; estimates: `link`, `regs`, `tables`, `pagebuf`, `writeram`, `write`, `pins`).
- **Vector Units (`results/vec_synth.json`)**: **0 / 5 blocks laid out** (`swiglu_q4`, `norm_rope_q8`, `block_topk`, `router_top4`, `expert_lists`).
- **Compute Hierarchy**: `flow/mac_tile_fp4_core.mk` + macro/PDN/pin TCLs exist (`398.7 × 3,009.3 µm`, 4 × `pe_group_fp4` macros), but no GDS/signoff run yet; full `attn_tile`, `m4_slice`, `weight_stage`, `hbm_ctrl`, and `wip/expert_engine` have no GDS.
- **SDC Margin Gap**: `flow/constraint.sdc` omits `set_clock_uncertainty` and `set_timing_derate` (quantified in Section 4 below).

---

## 2. Deliverable 1 — First HBF Base-Die Block GDS: `bch_enc` (`GATE=1`, ASAP7 7 nm)

Command: `FILES="rtl/hbf_ecc/bch_code_pkg.sv rtl/hbf_ecc/bch_enc.sv" GATE=1 flow/run_orfs.sh bch_enc asap7 1000 60 finish`

Artifacts: [`gds/bch_enc_7nm_asap7.gds.gz`](../gds/bch_enc_7nm_asap7.gds.gz), [`results/layout/bch_enc_report.txt`](../results/layout/bch_enc_report.txt), [`results/layout/bch_enc_signoff_{FF,TT,SS}.txt`](../results/layout/bch_enc_signoff_SS.txt), [`results/layout/bch_enc_drc.json`](../results/layout/bch_enc_drc.json).

![bch_enc ASAP7 7 nm routed metal layout](../results/layout/bch_enc_7nm_asap7.png)

| Metric | Synth Estimate (`results/ecc_synth.json`) | Post-PnR GDS (`GATE=1`, extracted SPEF) |
|---|---|---|
| Die / Core Area | — | `53.9 × 53.9 µm` (`2,901.4 µm²` die / `2,473.5 µm²` core) |
| Stdcells / Area / Util | `11,230` / `1,703.0 µm²` / — | `10,562` / `1,614.3 µm²` (`-5.2%`) / `65.3%` (`1,103` FFs, `64` ICGs) |
| Routing & Vias | — | **0 route DRC**, `94.35 mm` wirelength, `116,181` vias |
| IR Drop (VDD / VSS) | — | `0.33%` (`2.28 mV`) / `0.30%` (`2.08 mV`), all shapes connected |
| **FF** Setup / Hold / Fmax | — | `+525.2 ps` / `+16.2 ps` (reg `+16.2 ps`) / `2,106 MHz` |
| **TT** Setup / Hold / Fmax | `+589.8 ps` / — / `2,438 MHz` | `+355.0 ps` / `+28.6 ps` (reg `+28.6 ps`) / `1,550 MHz` |
| **SS** Setup / Hold / Fmax | — | **`+22.8 ps`** / `+16.6 ps` (reg `+46.1 ps`) / **`1,023 MHz`** |
| **Power (TT)** Busy / Idle | — | `7.16 mW` busy / **`0.41 mW` idle** (`17.6×` idle reduction; seq idle `0.0028 mW`) |
| **KLayout ASAP7 DRC** | — | `257` rules; `9,375` markers (`V4.M5.AUX.2` 3,700, `V2.M3.AUX.2` 1,850, `M4.S.5` 1,362, `V1.S.4` 1,127, `LIG.S.4-5` 1,101; **0 gate-spacing markers**) |
| **Latchup Tap Check** | — | **PASS**: `12.41 µm` max (< 30 µm) across 26,593 NMOS / 26,591 PMOS (461 taps) |

---

## 3. Deliverable 2 — Refreshed `hbf_rd_lane` GDS on HEAD RTL (ASAP7 7 nm)

Command: `flow/run_orfs.sh hbf_rd_lane asap7 1000 60 finish`

Artifacts: [`gds/hbf_rd_lane_7nm_asap7.gds.gz`](../gds/hbf_rd_lane_7nm_asap7.gds.gz), [`results/layout/hbf_rd_lane_report.txt`](../results/layout/hbf_rd_lane_report.txt), [`results/layout/hbf_rd_lane_signoff_{FF,TT,SS}.txt`](../results/layout/hbf_rd_lane_signoff_SS.txt).

![hbf_rd_lane HEAD ASAP7 7 nm routed metal layout](../results/layout/hbf_rd_lane_7nm_asap7.png)

| Metric | Stale Pre-Dec 25 GDS | Refreshed HEAD GDS | Delta |
|---|---|---|---|
| Stdcells / Area | `27,726` / `3,735.9 µm²` | `28,848` / `3,902.8 µm²` | `+4.0%` / `+4.5%` |
| Die Size / Area | `79.6 × 79.6 µm` (`6,342.7 µm²`) | `81.4 × 81.4 µm` (`6,628.6 µm²`) | `+4.5%` |
| Route DRC / Wirelength | `0` / `140.7 mm` | `0` / `116.2 mm` (`278,292` vias) | Clean / `-17.4%` wire |
| IR Drop (VDD / VSS) | — | `0.32%` (`2.26 mV`) / `0.27%` (`1.92 mV`) | Healthy |
| **FF** Setup / Hold / Fmax | `+315.2 ps` / `+26.8 ps` / `1,460 MHz` | `+312.1 ps` / `+29.2 ps` / `1,506 MHz` (`clk 1,544 MHz`) | `-3.1 ps` |
| **TT** Setup / Hold / Fmax | `+136.2 ps` / `+40.2 ps` / `1,158 MHz` | **`+96.4 ps`** / `+43.4 ps` / **`1,107 MHz`** | **`-39.8 ps` (`-51 MHz`)** |
| **SS** Setup / Hold / Fmax | `-234.3 ps` / `+40.0 ps` / `810 MHz` | **`-378.7 ps`** / `+45.8 ps` (reg `+64.5 ps`) / **`725 MHz`** | **`-144.4 ps` (`-85 MHz`)** |
| **Power (TT)** Busy / Idle | `16.76 mW` / `11.22 mW` | `16.55 mW` / `11.61 mW` | `-1.3%` / `+3.5%` (ungated) |

**Top SS critical paths on HEAD `rtl/hbf_rd_lane.sv`**:
1. `dr_slot[1] → used[6..3]` (`-378.7 ps` to `-256.2 ps`) — slot drain & occupancy counter update.
2. `retry_pend[0] → iss_page[2]` (`-259.2 ps`) — Dec 25 transient-retry selection mux into issue page register.

---

## 4. OCV + Clock-Uncertainty STA Sensitivity (`±5%` Derate, `40/20 ps` Uncertainty)

Re-timing both routed `.odb` + `.spef` databases in OpenSTA with `set_timing_derate -early 0.95`, `set_timing_derate -late 1.05`, `set_clock_uncertainty -setup 40 [all_clocks]`, and `set_clock_uncertainty -hold 20 [all_clocks]`:

| Block | Corner | Baseline Setup / Hold (Fmax) | With ±5% OCV + 40/20 ps Unc. | Impact |
|---|---|---|---|---|
| `bch_enc` (`GATE=1`) | **FF** | `+525.2` / `+16.2 ps` (`2,106 MHz`) | `+455.1` / **`-9.6 ps`** (`1,835 MHz`) | **FF reg-to-reg hold fails** without pre-CTS hold margin |
| `bch_enc` (`GATE=1`) | **TT** | `+355.0` / `+28.6 ps` (`1,550 MHz`) | `+274.5` / `+1.4 ps` (`1,378 MHz`) | Hold margin nearly exhausted (`+1.4 ps`) |
| `bch_enc` (`GATE=1`) | **SS** | `+22.8` / `+16.6 ps` (`1,023 MHz`) | **`-77.5`** / **`-13.4 ps`** (`928 MHz`) | `-100.3 ps` SS setup; reg-to-reg hold stays `+13.0 ps` |
| `hbf_rd_lane` HEAD | **FF** | `+312.1` / `+29.2 ps` (`1,506 MHz`) | `+247.7` / `+3.4 ps` (`1,376 MHz`) | Hold stays positive (`+3.4 ps`) |
| `hbf_rd_lane` HEAD | **TT** | `+96.4` / `+43.4 ps` (`1,107 MHz`) | **`+2.0`** / `+17.8 ps` (`1,002 MHz`) | Barely holds 1 GHz at TT (`+2.0 ps`) |
| `hbf_rd_lane` HEAD | **SS** | `-378.7` / `+45.8 ps` (`725 MHz`) | **`-499.0`** / `+14.3 ps` (`667 MHz`) | Drops below 700 MHz at SS; reg-to-reg hold stays `+38.6 ps` |

---

## 5. Phase 2 — Flow Signoff Hardening, RTL Re-Timing & 11 ASAP7 7 nm GDS Deliverables

Following the Phase 1 audit, all three workstreams were executed end-to-end on ASAP7 7 nm:
1. **Signoff margin & flow fixes**: Added realistic 7 nm defaults (`±5%` OCV derating `0.95/1.05`, `40 ps` setup / `20 ps` hold uncertainty, and `HOLD_SLACK_MARGIN ?= 20` on `asap7`) in `flow/constraint.sdc`, `flow/config.mk`, `flow/run_orfs.sh`, `flow/signoff.sh`, `flow/signoff.tcl`, and `flow/collect.py`, plus macro Liberty loading (`MACRO_RUN`/`MACRO_RUNS`/`RAMS`) in `flow/signoff.sh` + `flow/signoff.tcl` to unblock hierarchical multi-corner STA.
2. **7 new hardened ASAP7 GDS blocks**: Completed **5 / 5 HBF base-die read-path blocks** at full `PL_LG=7` (128 planes: `hbf_rd_dir`, `hbf_rd_xbar`, `hbf_rd_port`, `hbf_rd_sense`, `hbf_rd_fill` — joining `bch_enc` for **6 HBF base-die GDSs**) and **2 / 5 vector units** (`expert_lists`, `router_top4`), raising repository GDS count from **9 → 18 files**.
3. **4 refreshed blocks & signoff closure**: Re-timed and clock-gated `rtl/hbf_rd_lane.sv` (100% Verilator + Cocotb verified), closed `fp8_row` SS I/O hold + KLayout DRC, rebuilt `pe_row_fp4_macro` and `pe_group_fp4` with **first-ever FF/TT/SS OpenSTA signoff**, and diagnosed the 3 mm CTS blocker in `mac_tile_fp4_core`.

### Master Summary — All 11 Phase 2 ASAP7 7 nm GDS Builds (Full `±5%` OCV + `40/20 ps` Uncertainty)

All 11 builds achieved **0 OpenROAD detailed-route DRC** and extracted `.spef` multi-corner FF/TT/SS OpenSTA signoff:

| Block (`GATE=1` except `pe_group_fp4`) | Die (µm) / Area | Stdcells (ICG) / Util | Wire (mm) | FF Setup / Hold (Fmax) | TT Setup / Hold (Fmax) | SS Setup / Hold (Fmax) | TT Power Busy / Idle (mW) | IR VDD / VSS | KLayout DRC / Latchup |
|---|---|---|---|---|---|---|---|---|---|
| **`hbf_rd_lane`** (re-timed, `HOLD=20`) | `73.4 × 73.4` (`5,388 µm²`, `-18.7%`) | `22,011` (`248`) / `68.4%` | `95.8` | `+262.7` / `0.0 ps` (`1,511`) | **`+91.2`** / **`+18.6 ps`** (`1,100`) | `-357.2` / **`+38.3 ps`** (`737`, `+142 ps` vs ungated) | **`8.79`** / **`3.78`** (`-47%` / `-67%`) | `0.36%` / `0.39%` | Not run (v2d) |
| **`fp8_row`** (`IO_LATENCY=140`) | `79.3 × 79.3` (`6,291 µm²`) | `30,344` (`36`) / `64.9%` | `155.3` | `+270.1` / `-7.0 ps` (`1,370`) | `-4.2` / **`+5.3 ps`** (`996`) | `-505.1` / **`+23.1 ps`** (`664`; SS hold fixed!) | `19.52` / `4.23` (`-15.5%`) | `0.39%` / `0.41%` | **`18,614`** (0 gate), latchup **PASS `12.41 µm`** |
| **`hbf_rd_dir`** (`PL_LG=7`) | `77.3 × 77.3` (`5,982 µm²`) | `26,665` (`136`) / `63.3%` | `125.3` | `+233.8` / **`+7.3 ps`** (`1,415`) | **`+17.6`** / **`+22.0 ps`** (`1,034`) | `-425.2` / **`+42.6 ps`** (`702`) | `10.04` / `4.88` | `0.28%` / `0.33%` | Not run |
| **`hbf_rd_xbar`** (`PL_LG=7`, 6,675 pins) | `216.0 × 129.6` (`27,994 µm²`) | `23,638` (`195`) / `9.9%` | `384.2` | `+259.0` / `-0.9 ps` (`1,349` io / `1,638` clk) | **`+96.0`** / **`+15.7 ps`** (`1,176` io / `1,363` clk) | `-234.3` / `-2.1` (reg **`+37.0 ps`**) (`949`) | `13.11` / `1.67` (`7.8×` idle cut) | `0.54%` / `0.40%` | Not run |
| **`hbf_rd_port`** (`PL_LG=7`) | `92.2 × 92.2` (`8,509 µm²`) | `38,027` (`258`) / `64.5%` | `136.3` | `+268.5` / **`+0.3 ps`** (`1,367`) | **`+36.7`** / **`+15.7 ps`** (`1,038`) | `-413.9` / **`+33.8 ps`** (`707`) | `14.93` / `8.53` | `0.49%` / `0.50%` | Not run |
| **`hbf_rd_sense`** (`PL_LG=7`) | `17.5 × 17.5` (`306 µm²`) | `1,272` (`4`) / `82.2%` | `3.2` | `+416.9` / **`+8.0 ps`** (`2,166`) | **`+299.5`** / **`+21.5 ps`** (`1,582`) | **`+70.9`** / **`+40.5 ps`** (`1,076` — **6/6 PASS**) | `0.68` / `0.25` | `0.15%` / `0.13%` | **`1,307`** (0 gate), latchup **PASS `6.63 µm`** |
| **`hbf_rd_fill`** (`PL_LG=7`, 5,579 pins) | `162.0 × 129.6` (`20,995 µm²`) | `18,120` (`172`) / `10.5%` | `268.3` | `+296.1` / **`+5.6 ps`** (`1,619` io / `1,820` clk) | **`+155.6`** / **`+21.5 ps`** (`1,318`) | `-123.2` / **`+16.8 ps`** (reg `+47.4 ps`) (`890`) | `11.48` / `1.14` (`10.1×` idle cut) | `0.36%` / `0.36%` | Not run |
| **`expert_lists`** (Vec #1) | `22.0 × 22.0` (`484 µm²`) | `1,812` (`17`) / `71.7%` | `3.9` | `+453.2` / **`+8.0 ps`** (`2,232`) | **`+308.0`** / **`+21.2 ps`** (`1,684`) | **`+38.8`** / **`+39.1 ps`** (`1,126` — **6/6 PASS**) | `0.28` / `0.11` | `0.12%` / `0.13%` | **`1,921`** (0 gate), latchup **PASS `8.84 µm`** |
| **`router_top4`** (Vec #2) | `97.5 × 97.5` (`9,505 µm²`) | `42,957` (`90`) / `63.1%` | `131.4` | `+261.6` / **`+0.1 ps`** (`1,354`) | **`+9.5`** / **`+13.9 ps`** (`1,010`) | `-466.2` / **`+31.9 ps`** (`682`) | `22.97` / `10.64` | `0.42%` / `0.45%` | Not run |
| **`pe_row_fp4_macro`** (`800 ps`, M5 max) | `92.0 × 91.8` (`8,447 µm²`) | `39,642` (`104`) / `55.2%` | `164.9` | `+11.2` / `-5.5 ps` (`1,268` io / `1,507` clk) | `-89.2` / **`+10.3 ps`** (`1,125` clk, `+111 ps` vs 1 GHz) | `-511.8` / **`+38.7 ps`** (`762` > `750 MHz`!) | `25.37` / `2.78` | `0.25%` / `0.26%` | Not run |
| **`pe_group_fp4`** (32 macros, OCV) | `389.2 × 743.0` (`289,215 µm²`) | `32` macros + `22,101` cells / `94.0%` | `49.3` | `+188.0` / **`-30.3 ps`** (`1,297`) | **`+151.6`** / **`-39.1 ps`** reg (`1,179`) | `-254.5` / **`-51.6 ps`** reg (`797`) | `1.10` glue* (~`812`/`89` real) | `0.71%` / `0.74%`* | Not run |

*\*`pe_group_fp4` power & IR figures omit macro internals because `generate_abstract` produces `.lib` abstracts without power tables; estimated real active/idle power from 32 × `pe_row_fp4_macro` is ~`812 mW` / `89 mW`. Baseline `pe_group_fp4` signoff (`40 ps` setup unc, `0` hold unc, `1.0` OCV, saved in `results/layout/pe_group_fp4_signoff_base_{FF,TT,SS}.txt`) closes FF `+211.9` / `+22.6 ps` (`1,344 MHz`), TT `+224.8` / `+15.7 ps` (`1,290 MHz`), and SS `-153.8` / reg `+10.4 ps` (`867 MHz`).*

---

## 6. `hbf_rd_lane` RTL Re-Timing + `GATE=1` + `HOLD_SLACK_MARGIN=20`

Two cycle-preserving RTL transformations in [`rtl/hbf_rd_lane.sv`](../rtl/hbf_rd_lane.sv) broke both Dec 25 SS critical paths without changing cycle-level latency or external protocol:
1. **1-bit shadow flip-flop `dr_done`** (`dr_done == done[dr_slot]`, guarded by SVA `a_dr_done_shadow`): removes the 64:1 `done[dr_slot]` mux from `dr_go`, `buf_re`, `slot_free`, and the `used` counter update.
2. **2-level split priority select (`RG_LG`/`RS_LG`)** for `retry_pend` + `slot_page`/`retry_stage`: replaces the 64-way serial priority chain and 64:1 page mux with balanced 8-group parallel selection.

**Functional verification** (Verilator 5.54 + Cocotb on re-timed `rtl/hbf_rd_lane.sv`):
- `tb/run.py channel`: **11 / 11 PASS** (714,496 random stress beats, 0 mismatches, 0 SVA failures).
- `tb/hbf/run.py client`: **8 / 8 PASS** (3 expected SKIP, recorded in [`results/hbf_read_tests.json`](../results/hbf_read_tests.json)).

| Metric (ASAP7 7 nm, full `±5%` OCV + `40/20 ps` unc) | Phase 1 Ungated HEAD (OCV) | Phase 2 Re-timed + `GATE=1` (`HOLD=20`) | Improvement |
|---|---|---|---|
| Die Size / Area | `81.4 × 81.4 µm` (`6,628.6 µm²`) | **`73.4 × 73.4 µm`** (`5,387.9 µm²`) | **`-18.7%` area** |
| Stdcells / Wirelength | `28,848` / `116.2 mm` | `22,011` (`248` ICGs) / `95.8 mm` | `-23.7%` cells / `-17.6%` wire |
| **FF** Setup / Hold / Fmax | `+247.7` / `+3.4 ps` (`1,376 MHz`) | `+262.7` / **`0.0 ps`** (`1,511 MHz`) | `+135 MHz`, hold clean |
| **TT** Setup / Hold / Fmax | `+2.0` / `+17.8 ps` (`1,002 MHz`) | **`+91.2`** / **`+18.6 ps`** (`1,100 MHz`) | **`+89.2 ps` (`+98 MHz`)** |
| **SS** Setup / Hold / Fmax | `-499.0` / `+14.3 ps` (`667 MHz`) | **`-357.2`** / **`+38.3 ps`** (`737 MHz`) | **`+141.8 ps` (`+70 MHz`)** |
| **Power (TT)** Busy / Idle | `16.55 mW` / `11.61 mW` | **`8.79 mW`** / **`3.78 mW`** | **`-46.9%` busy / `-67.4%` idle** |

![hbf_rd_lane re-timed clock-gated ASAP7 7 nm layout](../results/layout/hbf_rd_lane_7nm_asap7.png)

---

## 7. `fp8_row` SS Hold Closure & KLayout DRC

Rebuilt [`rtl/attn/fp8_row.sv`](../rtl/attn/fp8_row.sv) at `1,000 ps` with `GATE=1`, `IO_LATENCY=140`, and full `±5%` OCV + `40/20 ps` uncertainty:
- **Closed SS hold**: improved from **`-21.0 ps`** (I/O hold violation on the old `860 ps` build) to **`+23.1 ps`** across both I/O and reg-to-reg paths; TT hold is `+5.3 ps` (FF reg hold dips `-7.0 ps` because `fp8_row` was built prior to raising `HOLD_SLACK_MARGIN ?= 20`).
- **Power**: TT busy dropped `23.11 → 19.52 mW` (`-15.5%`), idle `4.95 → 4.23 mW` (`-14.5%`).
- **KLayout ASAP7 DRC (`257` rules)**: `18,614` markers (`V4.M5.AUX.2` 7,812, `V2.M3.AUX.2` 3,906, `V1.S.4` 2,409, `LIG.S.4-5` 2,347; **0 `GATE.S.1` / active-gate spacing markers**); latchup **PASS `12.41 µm`** (< `30 µm`) across 56,536 NMOS / 56,536 PMOS.

![fp8_row clock-gated ASAP7 7 nm layout](../results/layout/fp8_row_7nm_asap7.png)

---

## 8. HBF Base-Die Read Path — 5 / 5 Hardened at Full `PL_LG=7` (128 Planes)

All five read-path RTL modules under `rtl/hbf/` are now hardened to ASAP7 7 nm GDS with `GATE=1` and full OCV signoff (joining `bch_enc` for **6 HBF base-die GDSs**). Two major **physical floorplanning discoveries** invalidate naive 60%-utilization cell-area estimates in `docs/img/src/base_floor.json`:

1. **`hbf_rd_xbar` (`6,675` I/O pins)** — A square 60%-util floorplan fails `PPL-0024` (needs ≥ `640.8 µm` perimeter), while a thin `345.6 × 27 µm` strip fails global-routing horizontal congestion (`~1,600` M2/M4/M6 tracks for `> 2,500` horizontal crossbar wires). Resolved in [`flow/hbf_rd_xbar.mk`](../flow/hbf_rd_xbar.mk) at **`216.0 × 129.6 µm` (`27,994 µm²`, `9.9%` util)** — **4.5×** larger than cell-only estimates, routing cleanly with `0` DRC and `1,176 MHz` TT / `949 MHz` SS (`7.8×` idle power cut via 195 ICGs).
2. **`hbf_rd_fill` (`5,579` I/O pins)** — Similarly pin-limited (`PPL-0024` needs ≥ `535.6 µm` perimeter; also depends on `rtl/hbf/hbf_scr.sv`). Resolved in [`flow/hbf_rd_fill.mk`](../flow/hbf_rd_fill.mk) at **`162.0 × 129.6 µm` (`20,995 µm²`, `10.5%` util)** — **~9.8×** its stdcell area (`2,136 µm²`), routing cleanly with `0` DRC, `1,318 MHz` TT / `890 MHz` SS, positive hold at all 3 corners, and **`10.1×` idle power reduction** (`11.48 → 1.14 mW` via 172 ICGs).
3. **`hbf_rd_sense` (`17.5 × 17.5 µm`)** — Closes **6 / 6 timing checks** across FF/TT/SS (`1,076 MHz` SS, `+70.9 ps` SS setup!) and passes KLayout latchup at `6.63 µm` (`1,307` standard ASAP7 DRC markers).
4. **`hbf_rd_dir` (`77.3 × 77.3 µm`)** and **`hbf_rd_port` (`92.2 × 92.2 µm`)** — Both close `> 1.0 GHz` TT (`1,034` / `1,038 MHz`) and positive hold at FF/TT/SS under full OCV.

| `hbf_rd_dir` (`77.3 × 77.3 µm`) | `hbf_rd_xbar` (`216.0 × 129.6 µm`) | `hbf_rd_port` (`92.2 × 92.2 µm`) |
|---|---|---|
| ![hbf_rd_dir](../results/layout/hbf_rd_dir_7nm_asap7.png) | ![hbf_rd_xbar](../results/layout/hbf_rd_xbar_7nm_asap7.png) | ![hbf_rd_port](../results/layout/hbf_rd_port_7nm_asap7.png) |

| `hbf_rd_sense` (`17.5 × 17.5 µm`) | `hbf_rd_fill` (`162.0 × 129.6 µm`) |
|---|---|
| ![hbf_rd_sense](../results/layout/hbf_rd_sense_7nm_asap7.png) | ![hbf_rd_fill](../results/layout/hbf_rd_fill_7nm_asap7.png) |

---

## 9. Vector Units (`expert_lists`, `router_top4`) — 2 / 5 Hardened to GDS

- **`expert_lists`** (`22.0 × 22.0 µm`, `1,812` cells, `17` ICGs): Closes **6 / 6 timing checks** under full OCV — FF `2,232 MHz`, TT `1,684 MHz`, SS **`1,126 MHz`** (`+38.8 ps` SS setup, `+39.1 ps` SS hold); KLayout DRC `1,921` markers (0 gate), latchup **PASS `8.84 µm`**.
- **`router_top4`** (`97.5 × 97.5 µm`, `42,957` cells, `90` ICGs): Closes `1,010 MHz` TT (`+9.5 ps` setup, `+13.9 ps` hold) and positive hold at FF (`+0.1 ps`) and SS (`+31.9 ps`) under full OCV; SS setup is `-466.2 ps` (`682 MHz`).

| `expert_lists` (`22.0 × 22.0 µm`) | `router_top4` (`97.5 × 97.5 µm`) |
|---|---|
| ![expert_lists](../results/layout/expert_lists_7nm_asap7.png) | ![router_top4](../results/layout/router_top4_7nm_asap7.png) |

---

## 10. Hierarchical FP4 Compute Tile: `pe_group_fp4` Multi-Corner Signoff & `mac_tile_fp4_core` CTS Blocker

### `pe_row_fp4_macro` → `pe_group_fp4` (32 FP4 Rows, `389.2 × 743.0 µm`)
- Rebuilt `pe_row_fp4` hard macro (`92.0 × 91.8 µm`, `GATE=1`, M5 max) under `±5%` OCV + `40/20 ps` uncertainty: achieves **`1,125 MHz` TT** (`+111 ps` margin to 1 GHz) and **`762 MHz` SS** (exceeding the `750 MHz` `swallow` requirement even with OCV).
- Rebuilt `pe_group_fp4` (`94.0%` macro utilization, `0` route DRC, `HOLD_SLACK_MARGIN=0` in [`flow/pe_group_fp4.mk`](../flow/pe_group_fp4.mk) because `1.08 µm` macro gaps cannot fit 3,673 hold buffers) and ran **first-ever FF/TT/SS OpenSTA signoff** using macro Liberty loading in `flow/signoff.sh`:
  - **Baseline (`40 ps` setup unc, `0` hold unc, `1.0` OCV)**: FF `+211.9` / `+22.6 ps` (`1,344 MHz`), TT **`+224.8`** / `+15.7 ps` (`1,290 MHz`), SS `-153.8` / reg `+10.4 ps` (`867 MHz`).
  - **Full OCV (`±5%`, `40/20 ps` unc)**: FF `+188.0` / **`-30.3 ps`** (`1,297 MHz`), TT `+151.6` / **`-39.1 ps`** reg (`1,179 MHz`), SS `-254.5` / **`-51.6 ps`** reg (`797 MHz`).
  - **Root cause & fix path**: Inter-row macro-to-macro hold deficit under OCV cannot be fixed in top-level `1.08 µm` channels; it requires adding `~45–55 ps` internal output hold padding inside `pe_row_fp4_macro`.

![pe_group_fp4 32-macro ASAP7 7 nm layout](../results/layout/pe_group_fp4_7nm_asap7.png)

### `mac_tile_fp4_core` (`398.7 × 3,009.3 µm`, 128 FP4 Rows) — Untested 3 mm CTS Blocker Diagnosed
Attempting full PnR of `wip/fp4_tile/mac_tile_fp4_core.sv` (`4 × pe_group_fp4` stacked vertically to `3.01 mm` at `97%` macro area) exposed a fundamental physical clock-architecture blocker:
- With the repo's single top-edge `clk` pin (`flow/mac_tile_fp4_core_pins.tcl`), TritonCTS produced `3.85 ns` max clock latency and **`-1,071 ps` skew** between the `clk` macro tree (4 `pe_group_fp4` pins) and the `clk_regs` tree (`7,001` top-level FFs spanning `2.15 mm`), causing `repair_timing` to insert `11,223` hold buffers and fail legalization (`RSZ-0060`).
- Centering `clk` at vertical midpoint cut latency by `-1.53 ns` (`3.85 → 2.32 ns`), yet separate `clk` vs `clk_regs` H-trees across `3 mm` of `97%` macro obstructions still suffered `~1.07 ns` skew (`> 1` full clock period) and up to `396 µm` clock-buffer displacement.
- **Honest verdict**: `mac_tile_fp4_core` was **not** faked with `SKIP_CTS_REPAIR_TIMING=1` and experimental edits to `flow/mac_tile_fp4_core*` were cleanly reverted. Closing a 3 mm tall macro-dominated compute tile requires a proper top-level H-spine / clock-mesh distribution (or wider central routing spine + per-group registered control).

