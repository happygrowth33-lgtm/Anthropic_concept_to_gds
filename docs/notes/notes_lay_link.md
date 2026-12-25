> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Layout of `hbf_link_dev`, the base die's end of the AXI-over-UCIe link (key `link`)

State 13:35 UTC: new device end tested against the original NPU end, also with the repairs of the outside review (3.4, 3.5); layout runs
(`lay.py status hbf_link_dev`, final run `..._d18`). Outline 627.264 x 293.76 um.

## Why the open core could not be laid out
At the die's parameters (4 ports, RX_AR = RX_AW = 44, RX_W 168, WR_MO 128) it holds about 260,000 flip-flops, all behind wide multiplexers.
Counted in the RTL; "yosys" = confirmed at word level with `lay/link/count.sh`.

| part of the original | flip-flops, 4 ports | multiplexers |
|---|---|---|
| request FIFOs AR and AW, 44 x 113 bits, 17 writers | 39,800 (yosys: 4,992 per FIFO) | 176,000 bits per FIFO: every entry chooses among 17 writers |
| forward registers in front of them | 15,500 | |
| write-data store, 168 granules | 57,000 | 48 to 48 compaction, 56-slot shift, rotation of 7 x 320 bits |
| read-data store and write-response FIFO (never used on the die) | 34,000 | the same |
| `AOU_AXI_SPLIT_TR`, one entry of 111 bits per open read (64) and write (128) | 85,000 | 128 comparisons per cycle |
| `AOU_TX_AXI_BUFFER` | 17,600 (4,800 never used) | 4:1 per lane |
| `AOU_TX_CORE` | 9,300 | nine writers, 32-granule windows over 128 slots |
| `AOU_RX_CORE` | 2,750 | |

## What stands in its place (`lay/rtl_link/rtl/link`, 18,300 flip-flops, 57 memories)
- `hbf_link_rx`: input register, types decoded on the way in. `hbf_link_rxw`: write data in 16 memories of 64 x 121 (one per three granules, no
  compaction), folded and turned once at the read side, one beat per cycle, then 16 x 512 per port. `hbf_link_rxq`: requests through 16 ring
  memories and four columns; a request may pass one of another FIFO; one FIFO per port and kind.
- `hbf_link_tx`: whole beats at fixed places of the flit, planned one cycle ahead, two output registers. `hbf_link_give`: credits.
  `hbf_link_ctl`: activation (`AOU_ACTIVATION_CTRL`, `AOU_FDI_BRINGUP_CTRL`, `AOU_CORE_SFR`, `AOU_TX_FDI_IF` of the open core, unmodified).
- Size after synthesis (counted in the netlist of run d18): 83,114 cells, 18,465 flip-flops, 57 memories (16,799 um2):

  | module | flip-flops | memories |
  |---|---|---|
  | `u_tx` packing of read data and responses | 9,156 | |
  | `u_rx` input and unpacking | 3,526 | |
  | `u_rx.u_q` requests | 2,718 | 16 of 32 x 70, 8 of 64 x 67 |
  | `u_rx.u_w` write data | 1,868 | 16 of 64 x 121, 1 of 64 x 20, 16 of 16 x 128 |
  | `u_ctl` bring-up, credits, registers | 1,197 | |

  All module borders are registers. One flat core instead of several hard macros: with the buffers in memories the logic is small enough for one run, and
  the 2 x 2,048 wires of the FDI and the 4 x 1,222 of the AXI ports would have to cross every cut between macros.
- No table of open transactions: IDs travel with the answers, so any number of reads and writes may be open (test `many_open_writes`).
- Left out, because nothing on the die uses it: burst splitting, other data widths, strobes, port remapping, check of R/B IDs, more than one
  CrdtGrant per flit, the software reset bit. What does arrive of that kind is reported in `link_error`.

## Loss of the link, registers (outside review 3.4 and 3.5, since 11:53)
- `link_down` comes from the state of the FDI (`pl_state_sts`), found in `hbf_link_cfg` at both ends: LinkError at any time; LinkReset, Disabled, L2 or
  Reset once the link has been Active. At most 4 cycles, sticky until `rst_n`. Retrain and L1 are no loss.
- Software can read, but not write, register 0x0C (interrupt masks: they could hide errors) and 0x34 + 0x18 p (check of response IDs: its list of 32
  requests would hold the 33rd single write of a page, and the die answers a page only when it is complete).
- `hbf_link_cfg`, `hbf_link_core` (NPU end) and the files of the die end belong together: the port `lost` became `pl_state_sts`.

## Parameters the die has to set
**RX_AR = RX_AW = 44, RX_W = 168**, as in `hbf_base_die_ch.sv` and `hbf_base_die.sv` since 10:45. WR_MO has no function any more.
RX_W 168 = 12 beats per port brings 17.5 GB/s of writes through one port (review: 14), 64 GB/s through four.

## Repeat
`lay/link/lay_dev.sh "<tag>"` places the memories, adds the run. Tests: `lay/link/model_all.sh` (behavioural NPU end, 18 min),
`lay/link/new_all.sh` (original NPU end, 30 min), `lay/link/mutants_all.sh` (49 planted bugs in the die end, 18 in the NPU end),
`lay/link/gl.sh <run>` (function tests on the netlist). One fault was taken off the list because it changes nothing: header credits one cycle
before the CrdtGrant; `hbf_link_tx` sends the waiting CrdtGrant first in any case (`mc_go`).

## What the layout runs taught
- Density 0.35 cannot be routed (packing and unpacking stand too close together), 0.17 can: global routing without overflow after 5 extra rounds,
  22 % of the tracks used, 3.4 m of wire.
- Clock gates: the clock tree copies them (141 became 2,534) and leaves all copies on the one wire of the enable, up to 191 per wire, edges of
  1,300 ps. That was 1,631 of the 1,696 pins above the slew limit (`lay/link/slews.sh`); the FDI buses had none. Cure: `split_gates.tcl` with
  GATE_SINKS = 25 before the slews are repaired, and `repair_design` once more right after the tree (`flow/hbf_link_dev_pre_cts.tcl`): 0 left, and 10
  ends in place of 66 needed a set-up repair.
- Hold reserve 40 ps in place of 30: two finished cores with 20 ps ended at -7.5 and +0.4 ps at FF.
- Memory: up to 1.5 GB until the clock tree, more than 3.3 GB in global routing (the second placement inside it).
- Power: 78 % is in the 57 memory outlines, whose model charges one access in every cycle, used or not: an upper limit.
