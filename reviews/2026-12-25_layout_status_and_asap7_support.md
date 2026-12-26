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
