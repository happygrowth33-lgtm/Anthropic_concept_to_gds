> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Part `die`: always-on registers, resets, sideband registers, top with 16 channels (owner die) - first state after the restart of 25 Dec, 11:05 UTC; the RTL is complete, the final runs are under way

Files: `rtl/hbf/hbf_aon.sv, hbf_rst.sv, hbf_sbreg*.sv, hbf_sync*.sv, hbf_base_die*.sv`; tests `tb/hbf_die`; results `results/hbf_die_*.json`.

## Interface: what differs from the plan or was added
1. **`hbf_base_die`** has besides the pins of 3.8: `por_n` (always-on supply good), `vdd_ok` (the other supplies; tie to 1 without a detector), `tj[8]` (hottest sensor, in the reference clock), `temp_range[2]` out, and **two resets for the
   PHYs**: `phy_sb_rst_n` (sideband of all modules, falls with RESETSB_n only) and `phy_mb_rst_n[c]` (main band). A PHY with one reset for both cannot answer a BUCR or show the voltage list. It has to deliver `lclk` as soon as its sideband
   lives, also while its main band is in reset, not slower than half the reference clock. RDI and core-die pins (3.1) are arrays with the channel as first index.
2. Modules that the plan does not name: `hbf_base_die_ch` (one channel with all crossings), `hbf_base_die_fdi` (keeps the link core alive while the adapter is reset; the NPU end needs one, too), `hbf_sbreg_mux` (packets of
   adapter and registers on one sideband), `hbf_sbreg_host` (the NPU's requester and receiver of the interrupt), `hbf_sbreg_pkg`. The gate of errata 13 stands in `hbf_base_die_ch`, not in a module `hbf_base_die_gate`.
3. **`hbf_channel`**: port list as published by its owner. `cold` changes only while the channel is in reset; its reset falls and ends in step with `clk`; `flush` is one cycle long.
4. **To csr: `rst_req`** (256 cycles, falls by itself) is right; the rising edge counts, and 2 us pass (T_ANSWER) before anything is cut off. Always-on requests of the sideband never come to `hbf_csr`; `sb_mmio` is always 1.
5. **`cold`** is 0 as soon as `tables_ok` has been 1 once since power-up. `vdd_ok` low, however short, or the host taking back "voltages are ready", makes it 1. RESETSB_n and RESETBD_n do not: the tables stay. It stays 1 through
   the whole first session: bits that outlive resets (TMON.CES, LOCKOUT) are cleared in ONE cycle, the first after the reset, and only if `cold` = 1 then (errata R4).
6. **Codes of `lk_event_code`**: 1 link up, 2 retrain, 3 link error: PHY, 4 asked for by the protocol layer (also shutdown), 5 partner cannot do what we need, 6 no answer over the sideband, 7 repeats did not help, 8 error inside the
   AXI-over-UCIe layer, 9 sideband packet damaged, 10 / 11 BUCR type 00 / 01 carried out.
7. **`lk_stat[8][32]`**: [0] state, [1] flits with a wrong check sum, [2] with a wrong number, [3] repeats, [4] retrains, [5] damaged messages between the adapters, [6] flits out, [7] flits in; all 0 while the adapter is off. The same words
   are always-on offsets 0x300..0x31C (vendor area), over the sideband or with ADMIN 0x20.
8. **For the register description (errata D11, D12):** a write of single bytes over the sideband is read, merged and written; ISTAT gets 0 and TMON.CES gets 1 in the bytes that are not written, so no flag is cleared by accident. MADDR counts in
   4 KiB and acts on packets of the sideband only: the MMIO registers of a channel occupy the 4 KiB from MADDR on, everything else is answered with "unsupported request"; MADDR[11:0] reads as 0.
9. **Parameters of the link** (`hbf_base_die`, `hbf_base_die_ch`): `RD_MO` 64, `WR_MO` 128, `RX_AR` = `RX_AW` = 44, `RX_W` = 168, the numbers of the hardened macro `hbf_link_dev` (its own default for `RX_W` is still 960).
10. Since the outside review (25 Dec): `hbf_rst` has the input `part_rst_n[NCH][3]`, `hbf_base_die_ch` the output `part_rst_n[3]` (the resets as the parts have them, back in the reference clock). Vendor registers of `hbf_aon`: 0x240 voltages
   ready, 0x244 state of the die, 0x248 run, 0x24C fatal, 0x250 stopped, 0x254 tables kept, 0x258 in reset, 0x25C last reset of the channel.

## What the NPU has to do
- **BUCR**: end the commands (7.3), write BUCR, get the answer, stop the own FDI keeper (`adp_on` = 0), **wait until the own link leaves Active** (the base die has gone), then reset the own adapter and PHY main band (for type 01 and 10 the link
  core, too) and bring them up again. If it resets first, the base die sees a lost partner: LinkError, and then only type 01 or 10 helps.
- After a LinkError: BUCR type 01 over the sideband. Commands under way are lost, their answers never appear in the new session. The readers of the channel (`hbf_rd_lane`) would wait for them for ever: reset them together with the NPU end
  of the link, before the step is repeated. If the commands do not end within T_DRAIN (5 ms), type 01 becomes a reset of the channel (CAUSE = 7).
- Interrupt: message 10010b (vendor-defined, without data) of the sideband, code 0xFF, subcode 0x48, level in the address field; sent at every change and again every 65,536 cycles, so a lost message heals. The NPU needs `hbf_sbreg_host` or the
  same decoder: one flip-flop per channel behind the sideband it has anyway.
- Single 64-byte writes: at most two units of 4 KiB open per port as long as the link hands on only WR_MO = 128 bursts (the die answers when a unit is programmed; the third unit would block the other two until the time limit).

## How it is built
```
 pins -- hbf_rst (reference clock) -- *_on first, resets 16 cycles later --+-- the parts tell when they are in reset
      -- hbf_aon (reference clock) -- registers of table 15, READY, CATTRIP |
 PHY c -- RDI -- adapter -- hbf_base_die_fdi -- hbf_link_dev -- gate -- hbf_channel -- core dies     (clock c)
      `- cfg --- hbf_sbreg_mux -- hbf_sbreg -- registers of the channel, always-on registers, interrupt
```
- Four reset domains per channel, each inside the next one: adapter < link < channel < sideband. BUCR 00 / 01 / 10 reset one, two or three of them, RESETBD_n three in every channel, RESETSB_n and power-up all. The answer to a BUCR leaves
  through the sideband (never reset by a BUCR) or within T_ANSWER = 400 reference cycles over the main band.
- Nobody sees a neighbour in reset: `*_on` falls 16 reference cycles before a reset and rises after it; every signal from a domain that can be reset alone passes an `hbf_sync_iso` that this bit closes.
- A reset counts (register 0x25C, reset of the PHY's main band) only when every part has told from its own clock that it is in reset, so a clock that stands still delays a reset and cannot lose it.
- BUCR in a row: each one that was answered is carried out, those that come during a reset together afterwards as one of the strongest type (10 covers 01 covers 00).
- READY needs the first RESETBD_n pulse after "voltages are ready", then all channels running or declared dead, or BOOT_LIMIT; it stays up through BUCR and falls with RESETBD_n. CATTRIP is one pin for all channels, low until READY,
  static, and high through a shutdown until the reset.

## Clock and reset crossings: the complete list is in `results/hbf_die_cdc.json` (`tb/hbf_die/cdc.py`)
The script makes a netlist with yosys and follows the input of every flip-flop back to its sources: 3,813 flip-flops of a die with two channels, 219 kinds of crossings, none without a method; 16 of 16 planted holes found.
| From -> to | What | How |
|---|---|---|
| reference -> lclk | `adp_on link_on ch_on` | `hbf_sync`, two flip-flops, each with the reset of its own part |
| | `cold` | `hbf_sync`; changes only while the reader is in reset |
| | resets of the four domains | `hbf_sync_rst`: begin at once (sideband) or in step (the others), end in step |
| | `tj` | `hbf_sync_bus`, hand-shake, always a whole value |
| | answers of the always-on registers | `hbf_sync_req`, four-phase, data stand still |
| lclk -> reference | requests to the always-on registers | `hbf_sync_req` |
| | run, fatal, stopped, tables_ok, CATTRIP, light, shutdown | gate, flip-flop, `hbf_sync`, each bit a level of its own |
| | reset request, its type, quiet | the same; the type is looked at one cycle after the request has been seen |
| | the resets as the parts have them | `hbf_sync` |
| pins -> reference | RESETSB_n, RESETBD_n | `hbf_sync` and a filter of 21 cycles (105 to 210 ns) |
| | por_n, vdd_ok | `hbf_sync_rst` (no pulse is too short), then `hbf_sync` for vdd_ok |
| | STRAP, CHIPID | `hbf_sync`; they do not change while the supplies are on |
Assumed about the outside: `tj` comes from the reference clock, the PHY synchronises its two resets. For the layout: `set_max_delay` of one destination period on the data of `hbf_sync_bus` and `hbf_sync_req`; `flow/sync_rules.tcl` of the layout sets it.

## Tested (`python tb/hbf_die/run.py <kind> ...`; what passed: `results/hbf_die_tests.json`, `run.py check` says whether it belongs to the present files)
Every channel has a clock of its own (980 to 1,020 MHz) unrelated to the reference clock (100 to 200 MHz), every bit through an `hbf_sync` arrives one cycle later at random, registers start with random contents, the bench compares all data.
| Bench | Real | Stand-in | Contents |
|---|---|---|---|
| `rst` | `hbf_rst`, `hbf_aon`, reset roots | channels | 6 tests, seeds 1 to 3 passed: every order of the pins and supplies, all pairs of resets, clocks that stand still |
| `review` | the same and `hbf_csr` | rest of the channels | the 32 questions of both outside reviews about resets, tables and two BUCR in a row, at 100 and 200 MHz: passed |
| `func` | all of the die level, adapter | link core, flash channel, PHY | 18 tests with three channels: power-up, registers over both ways, BUCR, LinkError, heat, interrupt, damaged and lost sideband packets, random events; passed on 25 Dec at 07:13, the run with the last files is under way |
| `stack NCH=2` | and the link core on both sides | flash channel, PHY | running; earlier with the same RTL of the link: BUCR of all types with traffic passed |
| `stack NCH=16` | the same | the same | still to be run |
| `real` | flash channel, die level, adapter | link core, PHY, core dies `nand_full` | running |
Planted bugs: 61 planted, run under way. Lint of the complete die with every real part: 0 messages about the die level, 0 errors, 0 warnings about other files.

## Measured
One channel, 8 cycles each way in the PHYs (25 Dec before 07:00, `run.py link NCH=2`): write pages through one port 22.7 GB/s, single 64-byte writes through one port 22.3 GB/s, read pages through four ports 219.4 GB/s. The runs with the last files follow.

## Synthesis (ASAP7 typical, 1,000 ps, 200 ps taken at each port, no wires; `tb/hbf_die/synth.py`, `results/hbf_die_synth.json`)
running
The layout engineers have run the same modules at 900 ps with clock gates: `hbf_sbreg` 830 um2, `hbf_sbreg_host` 745 um2, `hbf_base_die_fdi` 10 um2, all met; `hbf_rst` + `hbf_aon` for 16 channels are placed and routed as `hbf_die_aon`
(1,762 um2 of cells in 6,009 um2). Still to be merged from their folders, same function: `hbf_base_die.sv` made of the macros `hbf_die_aon`, `hbf_die_band`, `hbf_die_chain` (`lay/rtl_die`), `hbf_sync.sv` with one module `hbf_sync_ff` per bit (`lay/rtl_host`).

## Limits and doubts
- The PHY is a model (`phy_model.sv`): 8 cycles each way for flits, 120 for a sideband word, both assumed. A PHY that stops `lclk` while its main band is in reset has been tried in the `rst` bench only.
- The layout of the sideband packets follows the open UCIe generator of UC Berkeley and tables 13/14 of the specification; the UCIe specification itself could not be compared. The interrupt uses opcode 10010b (message without data), because that generator does not
  know 10011b.
- MADDR: the text (l. 2741 to 2745) does not say in which unit it counts or whom it applies to; point 8 above is our reading. Which rail an entry of the voltage list means is not said there either: we list them in the order of 7.4.
- Which reset brings back a link after a LinkError is our choice (BUCR 01); a partner with another AXI-over-UCIe profile is accepted without a word (`hbf_link_cfg`, owner of the link has it on his list).
- `hbf_sbreg_host` writes whole words only (no byte enables); the target knows them.
- Not reachable by a functional test: a last flit that is taken back exactly when the adapter is cut off; several link events in the same cycle.
- Not in this round: UCIe PHY, IEEE 1500 and the DA port, firmware download, BIST, repair of vertical connections, security, scratchpad; STRAP and CHIPID can be read and do nothing else.

## Memories and macros
No RAM in the modules of this part. The two packet memories of `hbf_sbreg_mux` (4 x 128 bits, 1 write 1 read, no bit enables; two per mux, 16 + 16 muxes on the die and on the NPU side) are flip-flops and stay flip-flops.
Below `hbf_base_die_ch`, owned by others: per channel one `ram_1r1w` of the adapter (64 words x 2,032 bits, 1 write 1 read, no bit enables), the buffers of the link core (its layout engineer moves them into memories), the memories of `hbf_channel`.
Macros: `ucie_adapter_wrap`, `hbf_link_dev`, the blocks of `hbf_channel` (their owners' lists), and `hbf_die_aon` = `hbf_rst` + `hbf_aon`. Everything else of the die level is small glue: `hbf_sbreg` with its mux, `hbf_base_die_fdi`, `hbf_sync*`.
