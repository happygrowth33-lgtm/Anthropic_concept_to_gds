> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Block `hbm`: HBM4 as a specification-true model, and the NPU's controller for it

The DRAM is a model (`tb/hbm/hbm4_pc.sv`, one pseudo-channel, PC); the controller that issues its commands is RTL of the NPU
(`rtl/hbm/hbm_ctrl.sv`). One HBF channel owns one controller with eight PCs in lockstep: 8 x 32 bytes = one 256-byte word.

## 1. Requirements and where they come from

| Requirement | Source |
|---|---|
| HBM only modelled, but by the real HBM4 specification; the NPU real RTL | owner, 2026-12-24; brief `hbm.md`, introduction |
| 32 channels x 64 bits, 2 PCs x 32 bits, BL8 = 32 bytes, 1 KB page, 2 bank groups x 8 banks per PC and stack ID | JESD270-4 as quoted by Ramulator 2.1 `hbm4.py` lines 218-225 and by HBM-Power `docs/explanation/hbm4-power-prediction.md` |
| 36 GB twelve-high: 3 stack IDs of 4 dies, 24 Gb per die, 12,288 rows | brief step 1; three stack IDs and 24 Gb are own arithmetic (class `assumed`) |
| Rates 8.0, 9.375 (2.4 TB/s, 37.5 GB/s per PC), 9.6 and 11.0 Gb/s | brief step 1 |
| Every timing rule and every illegal sequence checked; second check in Python | brief step 2 |
| Port R = HBM port of `rtl/weight_stage.sv`; port K: 4 KiB blocks, tags, 32 outstanding, programmable share | brief step 3 |
| Flash stream 192 GB/s and ring reads in the pattern of `results/m4_ROWS2_HA_W17_gap_{a,b}.json` | brief step 3, `tb/tb_m4.sv` |
| 1 GHz, at least 1.15 GHz after synthesis without wires | `common.md` rule 3 |
| Slice with the port list of `tb/hbm_model.sv` | brief step 3 |

## 2. Parameters

`tb/hbm/hbm4_params.json` holds value, unit, source with place, and class for each number; where sources disagree the slower value is
the default and the others are listed. The JEDEC text was not available. Two papers (RoMe, arXiv 2512.01541; VG-HBM, 2612.36913) say
that the core timings of HBM4 are vendor data. So only these are `jedec-quoted`: structure, tCCDS, tCCDL, tRAS, tRC, tRTW formula,
tREFI, tRFCab, tRFCpb. tRCD, tRP, tRRD, tFAW, RL come from simulators and papers; tWR, tWTR, tRTP, WL are carried over from HBM3E.
Presets: `slow` (default), `ccdl4` (slow, but tCCDL = 4 clocks), `fast` (fastest published value of each).

**The one value that decides the bandwidth is tCCDL.** Ramulator quotes JESD270-4A Table 108 as max(4 nCK, 2.5 ns), HBM-Power uses
4 nCK. With only two bank groups per stack ID, reads alternate between them; at 9.375 Gb/s 2.5 ns are 6 clocks, a word pair needs
6 instead of 4 clocks, and a channel reads at most 200 instead of 300 GB/s. Writes escape by alternating between two stack IDs,
reads cannot (tCCDR = 4 clocks costs as much as it saves).

## 3. Architecture

```
 port R writes --> hbm_front ---- row jobs (8 write, 8 read, 8 K) ----+--> hbm_rows --> ACT / PRE / REFpb --+
 port R reads  --> address map,   words of one row = one job          |    one row operation at a time      |
 port K blocks --> order rules                                        +--> hbm_cols --> RD / WR ------------+--> PHY
        |            |                                                     phases, turns, clock-exact gaps   |   (fixed delay)
        |      write buffer 64 KB  <-------- read when a write goes out -------------------------------------+     |
        +<---- hbm_ret <------------ two return buffers (16 KB) <------------------------------------ read data ---+
```
- Clock: the controller runs at the NPU's 1 GHz. The device clock is a ratio in the PHY (2, 75/32, 12/5, 11/4 clocks per ns). Column
  commands are placed on exact device clocks inside the cycle; row timings are rounded up to whole cycles. A second clock domain
  in the controller would cost latency and synchronisers and gain nothing, because a word per ns is all the ports can take.
- Address map (word address a): bank group = a[0], column = a[5:1], stack ID = (a >> 6) mod 3, bank and row from the quotient. An even
  and an odd word form a pair in both bank groups; 64 words share one row in two banks; the next 64 lie in another stack ID.
- Page policy: a row is opened for a job (up to 64 successive words, or the blocks of port K that lie in it) and closed with it.
- Turns: writes first, because the flash stream stands behind them. A write phase starts at 96 waiting pairs (of 128) and has at most
  128 pairs; port R gets 16 pairs per read phase however many writes wait, port K its programmed share. Readers open no row in the four
  bank pairs before the write stream while a write phase is near: otherwise a fast stream follows a slow one from row to row.
- Refresh: one REFpb pair every tREFI / 24, hidden in idle banks, postponed by at most eight intervals.

## 4. Interface

`hbm_ctrl` (parameters `N_PC`, `A_W`, `N_SID`, `WB_LG`, `RB_LG`, `TAG_W`), RAM ports brought out, `hbm_ctrl_ram` adds the RAMs:
- `hw_valid/ready/addr/data`, `hr_valid/ready/addr`, `hd_valid/data`: port R as in `weight_stage`, data in order, no back-pressure.
- `kr_valid/ready/addr/tag` (4 KiB block address), `kd_valid/last/tag/data`: 16 words per block in order, no back-pressure.
- `cfg` (`hbm_cfg_t`, constants from `tb/hbm/hbm4_cfg_pkg.sv`, generated by `hbm4_cfg.py` from the JSON), `stat` (11 counters).
- `ph_*`: one row and one column operation per cycle for a bank pair; `ph_nck` tells how many device clocks the cycle has.
- Order: a read sees every write accepted before it; port K sees writes accepted before its request or in the same cycle.
- `tb/hbm/hbm4_slice.sv`: port list of `tb/hbm_model.sv`; `hbm_model_is_slice.sv` puts it under that name into `tb_m4.sv`.

**Results:** `results/hbm_efficiency.json`, `hbm_soak.json`, `hbm_model_check.json`, `hbm_m4.json` (25 December). Controller, staging circuit and tile have changed since, so the runs at full width have to be repeated.

## 6. Assumptions
- Three stack IDs, 24 Gb dies, 12,288 rows; refresh postponing by eight; one refresh interval of 3.9 us (half of it above 85 C);
  RFM after 1,024 activates: at most 9 x 3,900 / 48 = 731 activates fit between two refreshes of a bank, so no RFM is needed.
- PHY and interposer: 4 cycles for commands, 6 for read data. Energy: IDD values of HBM-Power, extrapolated from HBM2 measurements.
- Eight PCs in lockstep share one command stream; in the real stack each channel has its own pins, so the PHY repeats the commands.

## 7. Open points
- ECC bits (2 pins per 32 DQ, +6.25 % data path) are not carried; RFM, power-down, initialisation and training are not included.
- PREab and REFab exist in the model, the controller does not use them. Addresses above the capacity are not caught by the RTL.
- Bandwidth and most random runs use one PC instead of eight (same commands, an eighth of the data).
- Values to replace first once a vendor data sheet is at hand: tCCDL, tRCDRD, tRP, tWTR, tCCDR.
