> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Block `link`: AXI over UCIe between the NPU and the HBF base die

Files: `rtl/link/` (design), `tb/link/` (bench, tests, planted bugs, synthesis report), `third_party/tt-oca-harness-aou/` (open core,
unmodified), `results/link_*.json`. Spec = OCP HBF v0.7.0 (`$S/spec/spec.txt`, line numbers below). Upstream documents are those of
the clone at commit ac2a05c2 (`$S/link/tt-oca-harness-aou`).

## Result in one paragraph
The open core can be used. With four 512-bit ports and one 256-byte flit per 1 GHz cycle it carries **219.4 GB/s of read data per
direction (85.7 % of raw)** for bursts of 2 to 64 beats, above the 192 GB/s of the specification. **Single 64-byte reads stop at
128 GB/s**, and with a real NAND latency much lower, so our lanes must use bursts. What it is not: it implements the Basic Profile of
AoU, not the HBF profile. Our 14-bit IDs and 3-bit responses travel in its free FLEX bits, so it talks only to itself.

## Requirements and sources
| # | Requirement | Source | Status |
|---|---|---|---|
| 1 | UCIe-A x64, 32 GT/s, 256 B/ns raw per direction | Table 2, l. 582-586 | FDI 256 B x 1 GHz |
| 2 | Interface efficiency 75 % = 192 GB/s; "188 GB/s" in 5.1.2.3 | l. 588-589; l. 1216 | 219.4 GB/s measured |
| 3 | Flit format 6, latency-optimised 256 B with optional bytes, streaming | 5.1.1.3 l. 1008-1014, ch. 6 l. 3345 | met by the core |
| 4 | Four AXI ports per UCIe module, about 1000 MHz, 64 GB/s each | 5.1.2.3 option 3, l. 1260-1266 | met in simulation; clock of the core not proven |
| 5 | Signals and widths: ID 14, address 36, length 8, user 9, data 512, resp 3 | Tables 10/11, l. 2075-2200 | met at our ports |
| 6 | `irq`, 1 bit, base die to NPU | Table 11, row 1 | **no path in the core** |
| 7 | Independent flow control per AXI channel | ch. 6 l. 3359, 5.2.1 l. 1320-1330 | met, tested per channel |
| 8 | Hosts with other AXI data widths | ch. 6 l. 3362 | not built (core can, 256-1024) |
| 9 | AoU rev 0.8 with HBF profile: sync message, 8-bit SYNC, 9 USER, 14-bit ID, error message | l. 3364-3375 | **9 USER and 14 ID bits carried privately; rest missing** |
| 10 | 64-byte granularity, bursts of up to 64, order kept per ID only | 5.3.1 l. 2207-2229 | met |

188 = 256 x 47/48 x 3/4, i.e. the 192 less one granule of 48 for headers: our reading, the specification does not explain it.

## Architecture
```
 4 x hbf_rd_lane                                                                          base-die logic
 ar aw w  ->|slice|->  hbf_link_core  -> lp_* | D2D + PHY | pl_* ->  hbf_link_core  ->|slice|-> ar aw w
 r  b     <-|slice|<-  (AOU_TOP, RP0-3) <- pl_* | (model) | lp_* <-  (AOU_TOP, RP0-3) <-|slice|<- r b
                 hbf_link_cfg: APB                                        hbf_link_cfg: APB
          `---------- hbf_link_host ---------'                    `----------- hbf_link_dev -----------'
```
- `hbf_link_core` wraps `AOU_TOP`: one resource plane per port, `FDI_CFG_SP_256B`, registered flit output. It puts what the core does
  not know into the 16 free bits of each message: AR/AW `FLEX = {0, id[13:10], user}`, R/B `FLEX = {0, resp[2], id[13:10], user}`.
- `hbf_link_cfg` runs after reset: burst limit of every port to 256 beats (else the core cuts a page into 16-beat pieces and renames
  them), flit mode, activation, poll until both dies agree. After that its `csr_*` port gives software the registers of the core.
- `hbf_link_slice`: two-entry register slice on all 20 channels, so no AXI input reaches an output.
- Classes that never arrive (R/B at the die, AR/AW/W at the NPU) have the smallest buffers the core can build.

## Interface
- `hbf_link_host` / `hbf_link_dev`, parameters `PORTS`, buffer depths, `RD_MO`/`WR_MO` (bursts in service at the die), `CREDIT_GAP`.
- AXI: `[PORTS-1:0][w-1:0]` arrays `ar_ r_ aw_ w_ b_` with the names of `rtl/m4_slice.sv`; plus `r_resp[2:0]`, `r_last`, `w_last`.
  Strobes, size and burst type do not exist (width 0 in table 11): every beat is 64 bytes, every burst INCR and inside one 4 KiB page.
- FDI: `pl_*`/`lp_*` with the UCIe names, 2048-bit data, one flit per cycle; `pl_flit_cancel` one cycle after a broken flit.
  One path runs from input to output without a register, in the open core (`AOU_TX_FDI_IF.sv` l. 91, 119-120, found by reading): from
  `pl_state_sts` to `lp_valid` and `lp_irdy`. The core is unmodified, so the adapter has to send its state from registers.
- `link_ready` (traffic may start; requests wait before that), `link_down` (lost, sticky, reset both ends), `link_error`.
- `csr_valid` held until `csr_ready`, 16-bit byte address, 32-bit data; registers in the upstream MAS chapter 7.
- One clock for AXI and FDI (1 GHz). `rst_n` asynchronous. After `link_down` both ends have to be reset, and with the NPU end its four
  `hbf_rd_lane`: a lane frees a page only when its last beat has arrived, and those of the lost link never come.

## The open core, as found
| Question | Answer | Where |
|---|---|---|
| Status, licence | "pre-release", "evaluation quality"; Apache-2.0: keep LICENSE, NOTICE and COPYRIGHT, mark changed files (we changed none) | README.md l. 24, LICENSE s. 4 |
| Profile | AoU v0.7 plus FLEX and profile exchange of v0.8; "implements the Basic Profile only", announces 0/0/0 | MAS overview l. 39 |
| Widths | ID 10, USER 16 (= FLEX), address 64, data 256/512/1024 per plane, RESP 2 | RTL/AOU_TOP.sv l. 64-130 |
| Ports | 1-4 resource planes, each with its own credits per class (AW, AR, W, R, B) in 5-byte granules | MAS architecture |
| Bursts | up to 256 beats and 4096 bytes; no check for a crossed 4 KiB boundary | MAS overview l. 86-96 |
| FDI | 32, 64, 128 or 256 bytes per cycle of the one core clock, target 1 GHz | integration guide l. 391 |
| Flit | format 6: 48 granules of 5 bytes + 16 bytes of headers, starts and credits; a 512-bit R message is 14 granules, W 14, AR/AW 3, B 1 | RTL/packet_def_pkg.sv, checked in `tb/link/link_lib.py` |
| Gaps they list | no time-out for `pl_wake_ack`, no L2, L1 only when the PHY asks, no start by register | integration guide l. 2119-2153 |
| Open bugs | #127 request in the flit of an ActivateAck: not at 256 bytes. #132 a warning when AWREADY is low for 500 cycles: harmless. #136 counts wrap at 1024 bursts per port: we stay near 115 (44 buffered + 64 in service + slices, calculated) | dv/docs/AOU_VPLAN.adoc l. 62-70, dv/expected_fail.yaml l. 34-45, MAS architecture l. 473 |
| Not proven upstream | our build: four 512-bit planes on a 256-byte FDI | dv test plan |
| Other limits | after a link loss it needs a reset; the write watchdog fires once per reset | MAS software operation |

Missing for the HBF profile: sync message and 8-bit SYNC field, native 14-bit ID and 3-bit response, error message, the profile number in
ActivateReq, and a way for `irq`. AoU appendix D could not be read (openchipletatlas.org is outside the network allowed here), so nothing
was invented; the changes would go into the message structs, `AOU_TX_CORE`, `AOU_RX_CORE` and the profile registers. A 512-bit R message has
27 spare bits, enough for SYNC, ID and response, so 85.7 % could stay.

## Measured (1 GHz, one flit per cycle, wire latency 11 cycles each way unless stated)
Reproduce with `export PATH=$S/eda/bin:$PATH BUILD_ROOT=$S/build/link JOBS=1`, then `python tb/link/run.py bw` ->
`results/link_bandwidth.json`; `RX_R=480`, `CREDIT_GAP=1`, `CREDIT_GAP=7` after `bw` -> `results/link_bandwidth_<that>.json`.
| What | Result |
|---|---|
| 64-beat reads, 4 ports | 219.43 GB/s, 54.9 per port; 3/2/1 ports: 192/128/64 |
| Bursts of 2, 4, 8, 16, 32 beats | 219.4 each; **single 64-byte reads 128.0**: the core sends at most two messages of a request or response class per cycle (MAS architecture l. 63: "Two of each is the most on any build") |
| Reads with 2/5/10 % writes | 219.4 of reads plus 5.2/13.0/23.4 of writes; writes alone 218.7 |
| Bytes used, base die to NPU | 93.75 % messages (45 of 48 granules), 85.7 % data |
| Bytes used, NPU to base die | 0.24 % for the requests, but **a flit in every cycle** to return credits; `CREDIT_GAP=1` halves the flits at the same speed, 7 is too few (75.5 GB/s) |
| Latency added to a read | 44 cycles idle, 22 of them wire (24 with 1 cycle of wire); under full load the data take 26 instead of 23 cycles |
| Wire latency 5/11/20/30/40/60/83 | 219.4 up to 30, then 182.5/130.5/96.7 with 960 granules of buffer; with 480: 219.4 up to 11, 156.7 at 20 |
| Read buffer needed per port | 24 x wire latency + 158 granules of 5 bytes (calculated from the credit left in those runs). The sender counts at most 2,048 of them (`AOU_CORE.sv` l. 57-80, no parameter of `AOU_TOP`): full speed ends at about 78 cycles of wire |
| One flit in 1000 / 200 broken | 215.7 / 198.2 GB/s, no data lost; 21 flit slots per repeat, i.e. 4e-11 of the bandwidth at a bit error rate of 1e-15 (calculated) |
| One port blocked | the other three keep 192.0 GB/s; any blocked channel leaves the opposite direction running (`blocked_channel`) |

With four `hbf_rd_lane` and `tb/hbf_ch_model.sv` at the ends (`run.py lanes`, and `lanes WITH_LINK=0` for comparison ->
`results/link_lanes*.json`): fast NAND 212.9 GB/s (236.0 without the link), tR 3 us 174.8 (174.7; the 128 banks are the limit), single
reads with tR 200 ns 68.8 (256.0): the core serves `RD_MO` = 64 requests per port at a time, so single reads live on 16 KiB in flight.

## Synthesis (ASAP7, typical corner, 1,000 ps, no wires)
| Module | Cells | Area | Minimum period |
|---|---|---|---|
| `hbf_link_cfg`, 4 ports | 511 | 68.5 um2 | 371.6 ps |
| `hbf_link_slice`, 539 bits (the R channel; 20 slices per end) | 5,280 | 661.2 um2 | 369.4 ps |
| `hbf_link_host`, `hbf_link_dev` | **size: see the layout notes** | | |
There is **no figure for the open core**. The flat run of one port was ended by decision of the main session after the logic optimisation
(16 minutes of processor time), before the mapping to cells. The engineer of the layout replaces the core's data path at the die by one with
memories (same ports and messages, `$S/lay/rtl_link`); his parts are synthesised instead. The tests and `bw` have to be repeated with them.
Upstream names 97,000 um2 for one and 197,000 for two planes on a 64-byte FDI, technology not named (MAS, PPA appendix, table 10).
Files for `FILES=`: `packet_def_pkg.sv` first, the rest of the core without `AOU_TPSRAM.sv`, `rtl/link/*.sv`, `rtl/link/synth/aou_tpsram_edge.sv`
(flip-flops at the pins of the RAM, so that the paths to and from it are timed; `synth_report.py` takes them out of the area).
The RAMs stay inside the core because it is unmodified: 7 banks of 18 x 320 bits and 7 of 1 x 320 per port, 170,240 bits per end.

## Verification
`python tb/link/run.py func`: 18 test functions, 27 tests, all passed with the final files. `tb/link/link_lib.py` rebuilds the expected traffic from
the request list alone and decodes every flit by the AoU 0.7 formats as upstream wrote them down for its checker (`aou_fdi_wire_pkg.sv`), so it
shares nothing with the RTL. The AoU text itself was not at hand: nobody here has checked the core against it. Checked: all data, IDs, order
per ID, response codes, user bits, `last`; every credit handed out and used; handshake rules on 40 channels; the core's own assertions.
Planted bugs (`python tb/link/mutate.py`): 19 run, one at a time. 18 were caught at once; "ready before the other die" was missed, the test
`bring_up` now times both sides and catches it. Two more in the list (smaller buffer, fewer bursts in service) need builds of their own and
have not been run; a build with half the read buffer against the tests of the full one fails as it should.

## Assumptions
- One 256-byte flit per ns: the FDI runs at 1 GHz with 2048 bits, the same clock as AXI. A PHY with another FDI needs a gearbox.
- Wire latency 11 cycles per direction (adapter + PHY + PHY + adapter): upstream MAS figure 29. Their figure does not name the clock. The
  open UCIe PHY model of Berkeley has 83 cycles (`UcieLinkModel.scala` l. 20): 96.7 GB/s with our buffers, about 209 GB/s with the
  largest ones the core can use (2,048 granules, calculated). Get this number from the PHY supplier before the buffers are fixed.
- Lost flits are modelled at rates far above 1e-15 and scaled. The retry is a model here; an adapter in RTL came later (`notes_ucie_adapter.md`).
- Both ends are ours and of the same version; both are reset together.

## Open points for the next person
1. Use 64-beat bursts (`cfg_burst = 1` in `hbf_rd_lane`). Single reads lose 42 % at the link and far more behind a real NAND.
2. The base die has to drive `r_last` and `r_resp`; `hbf_rd_core` has both. It must accept 64 bursts per port at any time.
   Writes: the core hands over at most `WR_MO` bursts per port before the first answer. A die that answers complete pages needs 64 or more
   for a page sent as single writes; our default of 32 is for 4 KiB bursts. The base die sets 128: two open pages per port, three block.
3. `irq` needs a wire of its own, a sideband message, or polling by reads of the register window.
4. Replace `AOU_TPSRAM` (7 banks of 18 x 320 bits per port and direction of data) by a macro, and the cells in `RTL/LIB`.
5. Buy or build the die-to-die adapter and PHY behind `pl_*`/`lp_*`; `tb/link/d2d_model.sv` shows what the core expects from it.
6. HBF profile: needs AoU 0.8 appendix D. Until then this link cannot talk to a base die of another maker, and does not notice one:
   `hbf_link_cfg` should compare the profile that the other die announced (registers 0x110 to 0x11C) before `link_ready`. Found by the
   review of the base die; the engineer of the layout has this change in a copy, it is not in the files measured here.
7. The device end can be smaller: `RX_W` = 960 is for writes at full speed. The base die uses 168 (one port, slow NAND).
8. For less power on the idle direction set `CREDIT_GAP = 1`; it costs about 100 granules of buffer and sends flits also when idle.
