> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# READ THIS FIRST (added 25 Dec 03:02 UTC, it overrides the text below and your task text where they differ)

> **From the main session, 25 December 07:52:** please read `ucie_repo/COORDINATOR.md` (more processor time for you; finding 9 of the die review: an old `Rsp.Active` counts for the next start, decision and wanted tests). Remove this line when done.

**The owner has put the PHY aside: do no work on `rtl/ucie/ucie_logphy*`, `ucie_sideband*`, `ucie_phy_pkg.sv`, `tb/ucie/phy/`, `tb/ucie/lane_model.sv`.** Leave those files as they are.
What counts now is the **die-to-die adapter** together with the protocol layer in `rtl/link`, because the HBF base die is built on it. The PHY below the RDI is a behavioural model
(the one of the adapter's own tests), with delay, bit errors, lost flits and link-down as inputs.
If your task text asks you to join adapter and PHY: join the adapter with that behavioural PHY instead (`rtl/ucie/ucie_d2d.sv` = adapter + retry RAM with the RDI as ports; `tb/ucie/d2d_rtl.sv` = two of them and the
model between them, ports of `tb/link/d2d_model.sv`), and do every measurement, attack, planted bug and synthesis for the adapter only. Say in the notes that the PHY is a model.

---

# Block `ucie`: die-to-die adapter and logical PHY of one UCIe-A x64 module, for both dies

The owner of the project decided on 2026-12-25: **the NPU and the HBF must be joined through UCIe**, and both dies are real designs down to RTL.
Today only the protocol layer is RTL (`rtl/link`, an open AXI-over-UCIe core with our wrapper). Everything below its FDI is a behavioural model,
`tb/link/d2d_model.sv`: both adapters, both PHYs, the wires. This block replaces that model by RTL down to the digital side of the serialisers.
The analog front end (drivers, samplers, PLL, delay lines) stays a model: no open kit for 7, 3 or 2 nm has what it needs. Say so wherever a number is quoted.

Repository for this block: the clone `$S/ucie_repo` (not the main clone of common.md). Folders `rtl/ucie/`, `tb/ucie/`, `results/ucie_*.json`, scratch `$S/work_ucie*`.
`rtl/link`, `tb/link` and `third_party/` there are a copy of another engineer's block that is nearly finished: use it, do not change it; if something in it is wrong, report it.

## Sources
- OCP HBF v0.7.0 `$S/spec/spec.txt`, lines 935-1075 (chapter 5.1): UCIe 3.0, UCIe-A x64, 32 GT/s, streaming protocol, **flit Format 6** (latency-optimised 256 B with optional
  bytes), adapter fills flit header and CRC, one RDI and one FDI, raw bit error rate 1e-15 at 16 GT/s and above, reach 2 mm, 64 data lanes + valid + clock each way, low-speed sideband,
  four stages of link initialisation.
- `docs/notes/notes_link.md` and `rtl/link/hbf_link_core.sv` for the FDI as our protocol layer uses it; `tb/link/d2d_model.sv` for the behaviour that has worked so far (also its assertions).
- `$S/link/tt-oca-harness-aou/DOC` (Apache-2.0): FDI sequences for bring-up, retrain, link error; how a cancelled flit and a NOP flit of the adapter must look to the protocol layer
  (`DOC/MAS/architecture.adoc`, around lines 900-925).
- `github.com/ucb-bar/ucie` (Berkeley, BSD-3-Clause, commit 179eb1a3): an open UCIe 3.0 stack in Chisel, but only for the standard package with up to 16 lanes and only in Raw Format (no CRC, no retry). Use it as the
  written source for scrambler polynomial and lane seeds, valid framing, byte-to-lane map, sideband packet format and message encodings, order of the training states, RDI state machine.
  You may port ideas and constants to SystemVerilog; a file that is derived from theirs says so in its header and keeps their copyright line, and `third_party/ucb-ucie/` gets LICENSE + README (repository, commit, what was taken).
- The UCIe specification itself cannot be downloaded from here. **Whatever you know of it from memory (bit positions in the flit header, CRC polynomial, sequence number rules, redundant lanes) is allowed, but mark it in
  the notes as "from memory, not checked against the document"**, and put such constants in one package file so that they are easy to correct.

## Shape
```
 hbf_link_host -FDI- ucie_adapter -RDI- ucie_logphy =lanes= [front-end and wire model] =lanes= ucie_logphy -RDI- ucie_adapter -FDI- hbf_link_dev
```
One clock `clk` of 1 GHz per die for FDI, RDI and logic; one 256-byte flit per cycle and direction. The receive side of the PHY gets words with a forwarded clock `rx_clk`: same average frequency, any phase.

### FDI (adapter towards the protocol layer)
Exactly the names, widths and meaning that `rtl/link/hbf_link_core.sv` has: `lp_valid lp_irdy lp_data[2047:0] lp_stallack lp_state_req[3:0] lp_wake_req lp_clk_ack lp_rx_active_sts lp_linkerror`,
`pl_valid pl_data[2047:0] pl_flit_cancel pl_trdy pl_stallreq pl_state_sts[3:0] pl_inband_pres pl_clk_req pl_wake_ack pl_rx_active_req`.

### RDI (between the two modules of this block), fixed so that two people can work at the same time
All signals synchronous to `clk`; the adapter's ports carry the prefix `r_`, the PHY's ports the plain names.
| signal | from | meaning |
|---|---|---|
| `lp_irdy, lp_valid, lp_data[2047:0]` / `pl_trdy` | adapter / PHY | a flit goes out in a cycle with all three set |
| `pl_valid, pl_data[2047:0]` | PHY | a flit has come in; no back-pressure |
| `pl_error` | PHY | the flit in this cycle had a framing error on the valid lane |
| `lp_state_req[3:0]` / `pl_state_sts[3:0]` | adapter / PHY | Reset 0, Active 1, LinkError A, Retrain B (UCIe encodings) |
| `pl_inband_pres` | PHY | training has finished, the other die is there |
| `lp_linkerror`, `pl_trainerror` | adapter, PHY | fatal |
| `pl_stallreq` / `lp_stallack` | PHY / adapter | stop at a flit boundary before Retrain |
| `pl_clk_req/lp_clk_ack`, `lp_wake_req/pl_wake_ack` | | as in UCIe; may be answered at once |
| `lp_cfg[31:0], lp_cfg_vld` / `lp_cfg_crd`, `pl_cfg[31:0], pl_cfg_vld` / `pl_cfg_crd` | | sideband packets of the adapter, 32 bits per cycle, low word first, 64-bit header then 64-bit data if any; a credit is one whole packet, four each way after reset |

### Lanes (PHY towards the front end), 32 bits per lane and cycle, bit 0 first on the wire
`tx_data[63:0][31:0], tx_vld[31:0], tx_red[3:0][31:0], tx_en` in `clk`; `rx_data, rx_vld, rx_red` in `rx_clk`; sideband `sb_tx_data, sb_tx_clk_en / sb_rx_data, sb_rx_clk_en` (one bit at a time; UCIe runs it at 800 MT/s: use a clock enable
or a clock of its own, and say what you did). A small `afe_*` request/acknowledge port stands for every analog calibration step (the model answers after some cycles, pass or fail per lane).

## What the adapter has to do (`rtl/ucie/ucie_adapter*.sv`)
1. Transmit: take 250 useful bytes of the FDI flit as they are, write flit header and the two CRCs (one per 128-byte half) into the bytes that Format 6 reserves for them, keep the flit in a retry buffer (RAM ports outside the module, `ram_1r1w` in a
   wrapper), give it a sequence number, send. One flit per cycle without gaps. When there is nothing to send but an acknowledgement is due, a NOP flit goes out; NOPs never enter the retry buffer.
2. Receive: hand the flit to the protocol layer at once and take it back with `pl_flit_cancel` in the next cycle if a CRC or the sequence number is wrong, as Format 6 allows (this is what `hbf_link_core` expects). Discard everything until the repeat arrives. Acknowledge, or ask for a
   repeat once per loss. Never hand over a flit twice, out of order, or one with a wrong CRC that is not cancelled. The CRC decides about both halves.
3. Replay: from the first unacknowledged flit; a timer starts it when acknowledgements stay away; after a fixed number of tries without progress ask the PHY for Retrain; after that LinkError.
4. Link management: parameter exchange over the sideband (streaming, Format 6, retry on), Active handshake with the other adapter, rx-active and stall handshakes at the FDI, Retrain, LinkError. The states at the FDI must follow what `hbf_link_core` and the assertions in `d2d_model.sv` demand.
5. Counters for software: flits, replays, CRC errors, sequence errors, cycles without a flit.

## What the logical PHY has to do (`rtl/ucie/ucie_logphy*.sv`)
1. Main band transmit: byte i of every 64-byte group goes to lane i, four groups per cycle; scrambler per lane (LFSR of 23 bits, eight seeds by lane number modulo 8); valid lane `1111 0000` per 8 bits with data, 0 when idle.
2. Main band receive: words arrive in `rx_clk` with an unknown bit offset per module (0-31 bits) and a skew between lanes (parameter, at least up to 8 bits); find both during training, align, descramble, check framing, cross into `clk` through a small FIFO that never over- or underflows with the same average
   frequency and slowly moving phase (state how much drift it takes).
3. Training: reset, sideband start, parameter exchange, clock/valid/data lane tests with patterns, lane repair with the redundant lanes of the advanced package (at least one bad data lane per direction), link start, active; retrain on request or on errors; train error. Follow the order and names of the UCIe states
   as far as they make sense without analog parts; an analog step is one `afe_*` request. List what a real PHY does in addition.
4. Sideband: packets of 64 bits header and optional 64 bits data, serial, parity, 32 bit-times of silence between packets, messages of the PHY and those of the adapter share the wire.

## Targets
- 256 bytes per cycle and direction, gapless, in the active state; **an HBF channel's 192 GB/s of read data at the AXI ports** through four ports of `hbf_link_host/dev` with 64-beat bursts (219.4 GB/s was measured with the model below the FDI).
- Latency FDI to FDI without errors: as low as is reasonable at 1 GHz; measure it. The retry buffer has to cover the round trip; show the sizing.
- Errors: single bits, bursts, a lane that sticks, lost words, errors in acknowledgements and in the replay itself. Nothing wrong, missing or doubled may ever come out uncancelled. Say with a calculation what a raw bit error rate of 1e-15 costs in bandwidth.
- 7 nm synthesis at 1,000 ps of adapter and PHY without RAMs and front end: area, period, the slowest path. Multiply by 16 modules per stack and compare with the module's own outline (388.8 um edge, 16 modules on 6.22 mm).

## Tests
- Unit tests for each module against an independent reference in Python (CRC, scrambler, lane map, sequence rules), own files in `tb/ucie/`.
- The pair of dies with a lane model `tb/ucie/lane_model.sv`: bit offset, skew per lane, delay, phase of `rx_clk`, random bit errors at a settable rate, bursts, dead lanes, sideband errors.
- A module `tb/ucie/d2d_rtl.sv` with **the ports of `d2d_model`** that contains two adapters, two PHYs and the lane model, so that every existing bench of the link (`tb/link/tb_link.sv`, `tb_link_lanes.sv`) runs on RTL down to the lanes by exchanging one module. All tests of `tb/link/run.py func` that make sense must pass with it.
