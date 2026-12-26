> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Part `die`: always-on registers, resets, sideband registers, top with 16 channels (owner die) - 25 Dec, 22:50 UTC: the circuits of this part are final; the start of the link was repaired at 21:27 (`hbf_link_rx`, `npu_host_rx`). What has not been run since then is named below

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
- **Reset of a link or a channel (BUCR): one order for every state of the link.** (1) No new orders or copies for the channel; end the commands (7.3). (2) Put the own end into reset and leave it there: register 0x00 of `npu_link_csr` (0x8000 of the link's registers) = 0x100.
  (3) Write BUCR over the sideband: type 01, or 10 if the whole channel has to start anew. An answer with status 4 means that the channel is in a reset just now: wait 1 µs and write again. (4) Wait 5 µs, then read always-on register 0x300 until bits [14:12] are 7 and [3:0] are 0;
  this takes up to 5 ms if commands do not end. (5) 0x8000 = 0x103, wait for bit 16 of 0x8004. (6) Read 0x25C: 6 or 7 means that the whole channel was reset, open it again.
  Tested 150 times on 26 December with both real link ends, from five states of the link (up, LinkError at both ends, own end reset first, base die reset before, BUCR written a moment ago), at random phases of the two clocks: back 149 times. The one miss was a refused BUCR; the form that
  repeats it, as in (3), has not run yet. Limits: two channels, T_ANSWER shortened. **The order that stood here before** (write BUCR, wait until the own link leaves Active, then reset the own end) works only while the link is up: 0 of 10 when the base die had been reset before, 3 of 10 when a BUCR had
  just been written. Register 0x25C is no signal to wait for, because it still shows an earlier reset.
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
The script makes a netlist with yosys and follows the input of every flip-flop back to its sources: merged set, die with two channels: 4,121 flip-flops, 289 kinds of crossings (292 in the newest run, `results/hbf_die_cdc.json`), none without a method; 21 of 21 planted holes found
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

## Tested (`python tb/hbf_die/run.py <kind> ...`; what passed: `results/hbf_die_tests.json`, `run.py check` says whether it belongs to the present files)
Every channel has a clock of its own (980 to 1,020 MHz) unrelated to the reference clock (100 to 200 MHz), every bit through an `hbf_sync` arrives one cycle later at random, registers start with random contents, the bench compares all data.
Switches: `LCLK=500|250` the speed grades 2 and 1 with a reference clock of 200 MHz, `AS_READ=1` the die level as the synthesis reads it (`as_read.py`: yosys + slang write it out, then the same tests). Each has entries of its own.
| Bench | Real | Stand-in | Contents |
|---|---|---|---|
| `rst` | `hbf_rst`, `hbf_aon`, reset roots | channels | 9 tests: every order of the pins and supplies, all pairs of resets, clocks that stand still, marks that outlive a reset, CATTRIP. Merged set: seeds 1 and 2 passed; before the merge seeds 1 to 6 and both slower clocks |
| `review` | the same and `hbf_csr` | rest of the channels | 44 questions of both outside reviews about resets, tables, marks and two BUCR in a row, at 100 and 200 MHz: passed on the merged set |
| `parts` | `hbf_base_die_fdi`; `hbf_sbreg_mux` | what is around them | 3 tests, passed on the merged set: the adapter goes away in every cycle of its start (2 x 468 cases), every bit of a sideband header damaged (1,043) |
| `func` | all of the die level, adapter | link core, flash channel, PHY | 23 tests with three channels: power-up, registers over both ways, BUCR, LinkError, heat, interrupt, damaged and lost sideband packets, random events. Merged set: 23 of 23 at 1,000, 500 and 250 MHz |
| `AS_READ=1 func` | the same as a netlist of the synthesis front end | the same | NOT run on the merged set |
| `stack NCH=2` | and the link core on both sides | flash channel, PHY | `test_link_start`, repaired files: 256 starts here and 1,024 with the kind `npu` (the compute die's own end), none dead (874 BUCR 01, 246 BUCR 10, 160 power-ups; first flit before the own Active in 429 at the base die, in 849 at the other end). With the old `hbf_link_rx` it fails at the very first power-up (flit 3 cycles before the own Active); the old `npu_host_rx` passes against this base die, which sends no empty flits. All six tests passed on 26 December with today's circuits, seed 1 |
| `stack NCH=16` | the same | the same | Passed with the repaired link on 25 December, 23:26 UTC: 3,509.3 GB/s, lowest channel 215.6, no dead link (`results/hbf_die_stack.json`). Before, at 19:50 with the old `hbf_link_rx`: all 16 channels at once 3,509 GB/s of read pages, the lowest 215.6 GB/s; 13 while 3 are reset 2,846 GB/s; then one link stayed dead after a BUCR (the fault repaired at 21:27) |
| `npu NCH=2`, `NCH=16` | the same, and at the compute side the die's own end `npu_host` | the same | 26 December: 6 tests with two channels, seeds 1 to 4; `test_stack` with 16 channels: 3,509.9 GB/s together, the lowest 215.6; 13 while 3 are reset 2,846.3 |
| `real` | flash channel, die level, adapter | link core, PHY, core dies `nand_full` | 4 tests passed before the merge (`hbf_channel` of 25 Dec, 14:57); all 6 passed at the layout engineer of the die on the set of 19:10; NOT repeated on the final set |
| `whole NCH=2` | everything on the base die; at the compute side adapter, open link core and a generator of traffic | PHY, core dies | 26 December, small sizes, `STAGES=4`: `test_whole` seeds 1 to 3, `test_whole_severe`, start, heat, counters of the link and always-on registers seed 1 ([chip_level](../handover/chip_level.md), section 1a) |
| `whole NCH=16` | the same | the same, with shorter flash times | 26 December, `test_whole` seed 1: 55.7 MB written, 47.3 MB read back and compared, none wrong; three channels reset in the three ways while 13 go on |
Planted bugs: 90 (`tb/hbf_die/mutate.py`), NOT run on the merged set. Lint of the complete die with every real part: no message about the die level (merged set, one channel, integration engineer, 25 Dec 17:42).

## Measured
One channel at 1 GHz with the link core of 19:14 (`run.py stack NCH=2`, `results/hbf_die_rate.json`), PHYs 8 cycles each way: read pages through four ports 219.4 GB/s, through one port 64.0, single beats 35.2; write pages through one port 17.3 GB/s, single beats 17.4, through four ports 64.0. With 16 cycles each way: write pages through one port 12.7, read pages through four ports 219.4. With the compute die's own end (`npu NCH=2`): reads the same through four ports and one, writes through one port 15.9 GB/s (pages) and 12.8 (single beats), through four 63.2. BUCR until the link is up again: type 00 2.6 to 2.9 us, 01 and 10 3.1 us.

## Synthesis (ASAP7 typical, 1,000 ps, 200 ps taken at each port, no wires; `tb/hbf_die/synth.py`, `results/hbf_die_synth.json`)
`hbf_aon` (16 channels) 911 um2, 604 ps; `hbf_rst` (16 channels) 744 um2, 3,171 ps with a clock of 5,000 ps (a net to a port that the synthesis leaves without a buffer); `hbf_sbreg` with its mux 1,107 um2, 454 ps; `hbf_sbreg_host` (NPU side) 969 um2, 560 ps; `hbf_base_die_fdi` 12 um2, 502 ps. No RAM bits. The strip: only from its layout.
The layout engineers have run the same modules at 900 ps with clock gates: `hbf_sbreg` 830 um2, `hbf_sbreg_host` 745 um2, `hbf_base_die_fdi` 10 um2, all met (before the last repairs); `hbf_rst` + `hbf_aon` for 16 channels are placed and routed as
`hbf_die_aon` (1,762 um2 of cells in 6,009 um2, before `lived`). `hbf_sync.sv` and `hbf_sync_rst.sv` are the layout side's versions (one module `hbf_sync_ff` per bit, its two flip-flops stand side by side).

## Limits and doubts
- The PHY is a model (`phy_model.sv`): 8 cycles each way for flits, 120 for a sideband word, both assumed. It becomes Active only when all sideband packets handed over before have been delivered (rule of the adapter's notes, section 3); the real PHY has to do the same. A PHY that stops `lclk` while its main band is in reset has been tried in the `rst` bench only.
- The layout of the sideband packets follows the open UCIe generator of UC Berkeley and tables 13/14 of the specification; the UCIe specification itself could not be compared. The interrupt uses opcode 10010b (message without data), because that generator does not
  know 10011b.
- MADDR: the text (l. 2741 to 2745) does not say in which unit it counts or whom it applies to; point 8 above is our reading. Which rail an entry of the voltage list means is not said there either: we list them in the order of 7.4.
- Which reset brings back a link after a LinkError is our choice (BUCR 01); a partner with another AXI-over-UCIe profile is accepted without a word (`hbf_link_cfg`, owner of the link has it on his list).
- `hbf_sbreg_host` writes whole words only (no byte enables); the target knows them.
- **`whole` and `stack` cannot be built with one channel:** Verilator 5.054 loops for ever in its constant folder at `hbf_aon.sv` line 150 when NCH = 1 (its memory grows to 7 GB, then the kernel stops it); with NCH = 2 it goes through.
- The filter of RESETSB_n and RESETBD_n is 21 cycles, 105 ns at 200 MHz against the 100 ns of the specification: right, but without margin for unequal edges in the pin's receiver. 22 is proposed for the next change of `hbf_rst`.
- An equal or weaker second BUCR does not lengthen the wait of the first. A mark (LOCKOUT, CES, log) set less than about 150 cycles after the very first start can be lost if a reset takes effect at the same moment.
- BOOT_LIMIT = 200 ms at 200 MHz (400 at 100): a normal start takes 0.24 to 8.4 ms at 1 GHz (results of `hbf_boot`), a silent table plane 16 ms more each, 64 ms at 250 MHz. After it READY comes without the silent channel; that still counts when it starts later.
- Severe throttling: credits stop only after the channel has answered what it holds with status 9, about 4 us after CATTRIP.
- Not reachable by a functional test: a last flit that is taken back exactly when the adapter is cut off; several link events in the same cycle.
- Not in this round: UCIe PHY, IEEE 1500 and the DA port, firmware download, BIST, repair of vertical connections, security, scratchpad; STRAP and CHIPID can be read and do nothing else.

## Waits that no time limit and no error bit ends (main, 21:08; input for the proof of the link's start)
Both ends have the first six. "Visible" says where the state can be read. Everything that is not listed has a limit (T_ANSWER, T_DRAIN, T_CUT, SB_LIMIT, CSR_LIMIT, REG_LIMIT, 2^18 cycles for ActivateAck and the first credits) or ends by itself.
| Place (state, line) | Waits for | Ended by | Visible |
|---|---|---|---|
| `ucie_adapter_lsm` S_RESET, S_WAKE, S_PHYUP 242-247; S_TRAIN 289 | PHY trained, RDI Active | PHY, its training error (E_PHY), reset | 0x300 [3:0] = Reset, Retrain |
| **S_PROTUP 260** (S_STALL 283, S_TRAIN too) | own link core asks for Active (stallack) | own core; meanwhile the partner hears "not yet" every SB_HOLD, which starts its limit anew: **both wait** | [3:0] = Reset at both |
| S_SHAKE 261 | Rsp.Active or a flit; own `lp_rx_active_sts` | SB_LIMIT, but not while the partner says "not yet", nor when the partner answers and never asks | [3:0] = Reset |
| `AOU_FDI_BRINGUP_CTRL` WAIT_PRESENCE, WAKE_WAIT_ACK, REQ_ACTIVE 219-300 | adapter: presence, wake, Active, `rx_active_req` | adapter only | [8] = 0 |
| `AOU_ACTIVATION_CTRL` DISABLED 428 | own start: FDI Active **and nothing pending in the receiver** | `pending` = 0; here the link died (`hbf_link_rx`, `npu_host_rx`, repaired 21:27) | [8] = 0 |
| **ACTIVATE 437** | **the partner's own ActivateReq** (Ack and first credits have a limit) | the partner only: nothing asks again, no error; here the other end hung | [8] = 0 at both, state Active |
| ENABLED 446 | credits of the partner; answers to commands | partner; wanted in severe throttling. DEACTIVATE (software only): the partner's request | NPU's own time-out |
| `hbf_link_cfg` S_POLL 121; another profile (S_PROFILE 126) | "enabled" reads 1 | the two above; another profile: reset only | [8] = 0; [10] = 1 |
| `hbf_base_die_fdi` K_STALL; K_HOLD | own core's stallack; adapter leaves Reset | own core; adapter and PHY, `link_down` stays 0 | [3:0] = Retrain |
| gates of `hbf_base_die_ch` 209-218: G_SHUT, G_DRAIN | link ready; `hbf_route` has got all answers to old commands | link; channel (BUCR 01 ends it after T_DRAIN, 10 at once) | [8]; 0x258 |
| `hbf_rst` S_RESET 183 | the parts say "in reset", which needs their `lclk` | PHY's clock; READY comes after BOOT_LIMIT without the channel | 0x258, 0x244 [6] |
| `hbf_sbreg` A_WAIT 199 | always-on part, needs `refclk` | the clock; the NPU ends its access with status 6 | - |
| `hbf_sbreg_host` H_SEND, H_ORDER; every sender in `hbf_sbreg_mux` 83 | a credit of the PHY's sideband | PHY only: the packet cannot be taken back; the adapter's own limit (E_TIME) still runs | `q_ready` = 0 |
Proposal for round two: count in `hbf_link_cfg` S_POLL (and in `npu_host`) while the FDI is Active and the core is not enabled; after 2^18 cycles set `link_error`. That covers rows 5, 6 and 8 whatever the reason; the partner may still be absent for ever.

## Memories and macros
No RAM in the modules of this part. The two packet memories of `hbf_sbreg_mux` (4 x 128 bits, 1 write 1 read, no bit enables; two per mux, 16 + 16 muxes on the die and on the NPU side) are flip-flops and stay flip-flops.
Below `hbf_base_die_ch`, owned by others: per channel one `ram_1r1w` of the adapter (64 words x 2,032 bits, 1 write 1 read, no bit enables), the buffers of the link core (its layout engineer moves them into memories), the memories of `hbf_channel`.
Macros: `hbf_die_aon` (1 x: `hbf_rst` + `hbf_aon` + synchronisers), `hbf_die_band` (8 x), `hbf_die_pins` (8 x per channel), the strip `hbf_base_die_ch` (16 x) and in it `ucie_adapter_wrap`, `hbf_link_dev` and the blocks of `hbf_channel` (their owners'
lists). Everything else of the die level is small glue inside the strip: `hbf_sbreg` with its mux, `hbf_base_die_fdi`, `hbf_way*`, `hbf_sync*`.
