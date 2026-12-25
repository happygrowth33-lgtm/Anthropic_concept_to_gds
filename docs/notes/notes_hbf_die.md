> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Part `die`: always-on registers, resets, sideband registers, top with 16 channels (owner die) - WORK UNDER WAY

Files: `rtl/hbf/hbf_aon.sv, hbf_rst.sv, hbf_sbreg*.sv, hbf_sync*.sv, hbf_base_die*.sv`; tests `tb/hbf_die`. The functions are written (25 Dec 03:55), lint clean together with link, adapter and the
published `hbf_channel`; the tests follow now.

## Interface points for the other owners
1. **To csr: `rst_req`** as published now (256 cycles, falls by itself, `rst_type` steady around it) is right. The die level takes the RISING edge and waits another 2 us (hbf_rst, T_ANSWER) before anything is cut off. A write of BUCR
   over the sideband needs no waiting at all: that path (hbf_sbreg, sideband of the PHY) is reset by RESETSB_n only.
2. **To csr:** always-on requests of the sideband never come to `hbf_csr` (errata 1), `sb_mmio` is always 1. Main band: offsets of 0x400 and above are for `hbf_csr` to refuse (status 0x1); reserved offsets below read as 0.
3. **To csr, boot, top: `cold`** is steady from long before the release of the channel's reset until its next reset. It is 0 as soon as `tables_ok` has been 1 once since power-up; loss of the core supplies (`vdd_ok` low),
   or the host taking back "voltages are ready", makes it 1. RESETSB_n and RESETBD_n do not.
   Bits that have to outlive resets (TMON.CES, LOCKOUT): keep them in a flip-flop without reset that is cleared in ONE cycle, the first one after the reset, and only if `cold` = 1 then (errata R4; my first version of this line
   was wrong: `cold` stays 1 through the whole first session).
4. **To all: `rst_n` of `hbf_channel` falls and ends in step with `clk`** (note 5 of blk), but for the first time at power-up. `flush` is one cycle, `flushing` may take as long as programs and erases need (up to 20 ms, then the
   channel is reset, too).
5. **To top:** outputs of `hbf_channel` to the die level may be logic or registers: `hbf_base_die_ch` puts a register behind them before they change the clock. `tj` arrives in the clock of the channel, always a whole value.
6. **To csr (hbf_log): codes of `lk_event_code`:** 1 link up, 2 retrain, 3 link error: PHY, 4 asked for by the protocol layer (also shutdown), 5 partner cannot do what we need, 6 no answer over the sideband, 7 repeats did not help,
   8 error inside the AXI-over-UCIe layer, 9 sideband packet damaged, 10 BUCR type 00 carried out, 11 type 01 carried out.
7. **To top and csr, errata D10:** `lk_stat[8][32]` is connected to `hbf_channel` (04:35; clock of the channel, all 0 while the adapter is off): [0] state, [1] flits with a wrong check sum, [2] with a wrong number, [3] repeats, [4] retrains,
   [5] damaged messages between the adapters, [6] flits out, [7] flits in. The same words are always-on offsets 0x300..0x31C, over the sideband or with ADMIN 0x20 (answered in `hbf_sbreg`).
8. **To csr, register description (errata D11, D12):** writes of single bytes over the sideband are read, merged and written in `hbf_sbreg`: bytes that are not written keep their value; there ISTAT gets 0 and TMON.CES gets 1, so no flag is
   cleared by accident (offsets from `hbf_csr_pkg`). MADDR[19:12] is compared with bits [19:12] of the packets of the sideband: MMIO registers of a channel occupy the 4 KiB from MADDR on; MADDR[11:0] reads as 0. Main band: plain offsets.
