# Part `die`: always-on registers, resets, sideband registers, top with 16 channels (owner die) - @@STATE@@

Files: `rtl/hbf/hbf_aon.sv, hbf_rst.sv, hbf_sbreg*.sv, hbf_sync*.sv, hbf_base_die*.sv`; tests `tb/hbf_die`; results `results/hbf_die_*.json`. These notes describe the merged set of 25 Dec (circuits as they are laid out): there the top is put
together from macros, and `hbf_die_aon`, `hbf_die_band`, `hbf_die_chain`, `hbf_die_pins`, `hbf_die_pkg` (layout engineer of the die) and `hbf_way*` (layout engineer of the strip) belong to it. The function is unchanged by it; the bench runs on that set.

## Interface: what differs from the plan or was added
1. **`hbf_base_die`** has besides the pins of 3.8: `por_n` (always-on supply good), `vdd_ok` (the other supplies; tie to 1 without a detector), `tj[8]` (hottest sensor of base die **and core dies**, in the reference clock), `temp_range[2]` out, and **two resets for the
   PHYs**: `phy_sb_rst_n` (sideband of all modules, falls with RESETSB_n only) and `phy_mb_rst_n[c]` (main band). A PHY with one reset for both cannot answer a BUCR or show the voltage list. It has to deliver `lclk` as soon as its sideband
   lives, also while its main band is in reset, not slower than half the reference clock. RDI and core-die pins (3.1) are arrays with the channel as first index. `tj` wants a new value at least every ms, and one sensor at the hottest place
   (lowest flash die, 2 to 3 mm behind the edge at the compute die). `STAGES` = 4: registers on the way to the core dies and back, each way.
2. Modules that the plan does not name: `hbf_base_die_ch` (one channel with all crossings), `hbf_base_die_fdi` (keeps the link core alive while the adapter is reset; the NPU end needs one, too; since 25 Dec it also gets `lp_wake_req`,
   `lp_clk_ack`, `lp_rx_active_sts` of the link core), `hbf_sbreg_mux` (packets of adapter and registers on one sideband), `hbf_sbreg_host` (the NPU's requester and receiver of the interrupt), `hbf_sbreg_pkg`. The gate of errata 13 stands
   in `hbf_base_die_ch`, not in a module `hbf_base_die_gate`.
3. **`hbf_channel`**: port list as published by its owner, with `first` since 25 Dec. Its reset falls and ends in step with `clk`; `flush` is one cycle long.
4. **To csr: `rst_req`** (256 cycles, falls by itself) is right; the rising edge counts, and 2 us pass (T_ANSWER) before anything is cut off. Always-on requests of the sideband never come to `hbf_csr`; `sb_mmio` is always 1.
5. **Two levels tell what is still good after a reset.** `cold` (for `hbf_boot`): the tables in the RAMs are not valid; 0 once `tables_ok` has been 1 since the supplies came up; changes only while the channel is in reset. `first` (for
   `hbf_csr`, `hbf_log`, `hbf_therm`): LOCKOUT, TMON.CES, JOB.ERASE and the logs hold anything and must be cleared; 1 from the moment the supplies are in doubt until the channel has been out of reset for 128 of its cycles. It falls while the
   channel lives, and no reset raises it. `vdd_ok` low, however short, or the host taking back "voltages are ready" sets both; RESETSB_n and RESETBD_n do not. Built with the new ports `awake[NCH]` (in) and `lived[NCH]` (out) of `hbf_aon`.
6. **Codes of `lk_event_code`**: 1 link up, 2 retrain, 3 link error: PHY, 4 asked for by the protocol layer (also shutdown), 5 partner cannot do what we need, 6 no answer over the sideband, 7 repeats did not help, 8 error inside the
   AXI-over-UCIe layer, 9 sideband packet damaged, 10 / 11 BUCR type 00 / 01 carried out, 12 link error: the other die has reset its adapter alone (new).
7. **`lk_stat[8][32]`**: [0] state, [1] flits with a wrong check sum, [2] with a wrong number, [3] repeats, [4] retrains, [5] damaged messages between the adapters, [6] flits out, [7] flits in; all 0 while the adapter is off. The same words
   are always-on offsets 0x300..0x31C (vendor area), over the sideband or with ADMIN 0x20.
8. **For the register description (errata D11, D12):** a write of single bytes over the sideband is read, merged and written; ISTAT gets 0 and TMON.CES gets 1 in the bytes that are not written, so no flag is cleared by accident. MADDR counts in
   4 KiB and acts on packets of the sideband only: the MMIO registers of a channel occupy the 4 KiB from MADDR on, everything else is answered with "unsupported request"; MADDR[11:0] reads as 0.
9. **Parameters of the link** (`hbf_base_die`, `hbf_base_die_ch`): `RX_AR` = `RX_AW` = 44, `RX_W` = 168, the numbers of the hardened macro `hbf_link_dev` (its own default for `RX_W` is still 960). `RD_MO` and `WR_MO` have no function any more: the
   new link core has no table of open transactions.
10. Since the outside review (25 Dec): `hbf_rst` has the input `part_rst_n[NCH][3]`, `hbf_base_die_ch` the output `part_rst_n[3]` (the resets as the parts have them, back in the reference clock). Vendor registers of `hbf_aon`: 0x240 voltages
   ready, 0x244 state of the die, 0x248 run, 0x24C fatal, 0x250 stopped, 0x254 tables kept, 0x258 in reset, 0x25C last reset of the channel.
11. **Damaged sideband packets.** The opcode says how long a packet is, so behind a header with wrong parity nobody knows where the next one begins. `hbf_sbreg_mux` (and `ucie_adapter_sb`) drop everything behind it until the last 64 bits, read as
   a header, are sound and bring no data, or until a sound access with 32-bit data proves the cut. Dropped packets give their credit back and one event 9.

## What the NPU has to do
- **BUCR**: end the commands (7.3), write BUCR, get the answer, stop the own FDI keeper (`adp_on` = 0), **wait until the own link leaves Active** (the base die has gone), then reset the own adapter and PHY main band (for type 01 and 10 the link
  core, too) and bring them up again. If it resets first, the base die sees a lost partner: LinkError, and then only type 01 or 10 helps.
- After a LinkError: BUCR type 01 over the sideband. Commands under way are lost, their answers never appear in the new session. The readers of the channel (`hbf_rd_lane`) would wait for them for ever: reset them together with the NPU end
  of the link, before the step is repeated. If the commands do not end within T_DRAIN (5 ms), type 01 becomes a reset of the channel (CAUSE = 7).
- Interrupt: message 10010b (vendor-defined, without data) of the sideband, code 0xFF, subcode 0x48, level in the address field; sent at every change and again every 65,536 cycles, so a lost message heals. The NPU needs `hbf_sbreg_host` or the
  same decoder: one flip-flop per channel behind the sideband it has anyway.
- **After a sideband access without an answer** (LIMIT) send one packet without data, then repeat: written numbers can look like headers with data, and a plain repeat could then go wrong for ever. `hbf_sbreg_host` does it (vendor message, code 0xFF,
  subcode 0x49, no meaning).

## How it is built
```
 hbf_die_aon, middle of the die:  pins -- hbf_rst -- *_on first, resets 16 cycles later --+-- the parts tell when they are in reset     (reference clock)
                                       -- hbf_aon -- registers of table 15, READY, CATTRIP |
 hbf_die_band, one per two channels: wires only, from PHY to strip and along the die for the always-on part
 hbf_base_die_ch, one strip per PHY (clock c), then hbf_die_chain = STAGES registers each way (hbf_die_pins) to the core dies:
     PHY c -- RDI -- adapter -- hbf_base_die_fdi -- hbf_link_dev -- gate -- hbf_channel -- core dies
          `- cfg --- hbf_sbreg_mux -- hbf_sbreg -- registers of the channel, always-on registers, interrupt
```
- Between `hbf_die_aon` and a strip up to 5 mm away: what goes out leaves with the falling edge of the reference clock, which travels beside it, so the strip has half a period before and behind its edge whatever the way takes. What comes back (up to 13 ns)
  is taken like a level of another clock; type, address and data stand still around it.
- Four reset domains per channel, each inside the next one: adapter < link < channel < sideband. BUCR 00 / 01 / 10 reset one, two or three of them, RESETBD_n three in every channel, RESETSB_n and power-up all. The answer to a BUCR leaves
  through the sideband (never reset by a BUCR) or within T_ANSWER = 400 reference cycles over the main band.
- Nobody sees a neighbour in reset: `*_on` falls 16 reference cycles before a reset and rises after it; every signal from a domain that can be reset alone passes an `hbf_sync_iso` that this bit closes.
- A reset counts (register 0x25C, reset of the PHY's main band) only when every part has told from its own clock that it is in reset, so a clock that stands still delays a reset and cannot lose it.
- BUCR in a row (10 covers 01 covers 00): one that comes before the resets end is served by the pass under way. A stronger type takes over and gets a full T_ANSWER of its own; an equal or weaker one does not lengthen the wait, so its answer
  over the main band is not certain. What the pass does not cover is carried out afterwards.
- READY needs the first RESETBD_n pulse after "voltages are ready", then all channels running or declared dead, or BOOT_LIMIT; it stays up through BUCR and falls with RESETBD_n. CATTRIP is one pin for all channels, low until READY,
  static, and high through a shutdown until the reset. **READY and STS.RDY speak for the base die, not for the link** (main, 25 Dec; figure 31 has no training of the main band before READY): the state of the link is register 0x300.
- STRAP and CHIPID are taken over anew at every RESETSB_n, as at power-up, and kept through RESETBD_n and while the die runs (our reading; table 6, note 3 leaves it open).

## Clock and reset crossings: the complete list is in `results/hbf_die_cdc.json` (`tb/hbf_die/cdc.py`)
The script makes a netlist with yosys and follows the input of every flip-flop back to its sources: @@CDC@@
| From -> to | What | How |
|---|---|---|
| middle -> strip, both reference clock | resets, `*_on`, `cold`, `lived`, `tj`, answers | falling edge to rising edge, clock and signal on the same way |
| strip -> middle, both reference clock | all levels of a channel | `hbf_sync`; type, address, data stand still before their level is through |
| reference -> lclk | `adp_on link_on ch_on` | `hbf_sync`, two flip-flops, each with the reset of its own part |
| | `cold` | `hbf_sync`; changes only while the reader is in reset |
| | `lived` | `hbf_sync_rst`: `first` rises at once, also without a clock, and falls in step |
| | resets of the four domains | `hbf_sync_rst`: begin at once (sideband) or in step (the others), end in step |
| | `tj` | `hbf_sync_bus`, hand-shake, always a whole value |
| | answers of the always-on registers | `hbf_sync_req`, four-phase, data stand still |
| lclk -> reference | requests to the always-on registers | `hbf_sync_req` |
| | run, fatal, stopped, tables_ok, awake, CATTRIP, light, shutdown | gate, flip-flop, `hbf_sync`, each bit a level of its own |
| | reset request, its type, quiet | the same; the type is looked at one cycle after the request has been seen |
| | the resets as the parts have them | `hbf_sync` |
| pins -> reference | RESETSB_n, RESETBD_n | `hbf_sync` and a filter of 21 cycles (105 to 210 ns) |
| | por_n, vdd_ok | `hbf_sync_rst` (no pulse is too short), then `hbf_sync` for vdd_ok |
| | STRAP, CHIPID | `hbf_sync`; looked at only when the sideband comes out of its reset |
Assumed about the outside: `tj` comes from the reference clock, the PHY synchronises its two resets. For the layout: `set_max_delay` of one destination period on the data of `hbf_sync_bus` and `hbf_sync_req`; `flow/sync_rules.tcl` of the layout sets it.

@@REST@@
