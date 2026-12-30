# Clock changes for npu_edge_a

The starting point is the [upper-layer signal repair](../README.md). These are 1 GHz global-route estimates. The design keeps the original clock gates, 31 SRAMs, data bus and external interface. The detailed router still needs to finish and the timing must be checked again with extracted parasitics.

## Selection

The reduced clock network has 5,202 cells on 394 nets. We used it to screen branching points, drive strengths and the length of shared clock wire. The first split at x = 178.848 µm missed FF hold by 4.03 ps. Adjusting the common M2 segment restored FF hold to +7.38 ps. Seven TT SRAM clock pins still exceeded 100 ps. Candidates with an EST-0026 missing-pin warning were excluded.

The selected split6f design adds a BUFx2 and two BUFx6f clock buffers to the starting point, increases the drive of four existing buffers and shifts one leaf by 0.162 µm. The longest TT transition across the 31 clock pins fell from 246.88 to 95.29 ps in the clock model. The full-block run reports 95 ps. The preflight check includes 64,980 cells, 987 guided nets with 12,550 guides, 2,048 data bits and 16 write enables.

| Corner | Setup with 200 ps I/O budget (ps) | Setup with block constraints (ps) | Hold (ps) | Transition violations |
|---|---:|---:|---:|---:|
| TT | +17.72 | −270.55 | +27.59 | 2 |
| FF | +167.24 | −60.90 | +10.15 | 0 |
| SS | −384.03 | −684.03 | +85.00 | 220 |

Compared with the starting point, TT setup under the shared budget gained 3.46 ps and FF hold gained 7.03 ps. TT setup under the block constraints lost 56.96 ps and SS setup under the shared budget lost 26.13 ps. Two TT memory data pins have 337.2 ps transitions. The trial has no project approval.

[Measurements](measured/summary.json) include the three-corner comparisons, input hashes and structural checks. The measured folder includes compressed logs, pin reports and edits. Use review.py to compare full-block timing and the separate SRAM clock checks.

## Pin access and guide continuity

The first full detailed-routing attempt stopped in guide processing with [424 DRT-0218 errors](guide_fix/detail.log.gz) after 3,997 s. All 424 names belong to the 987 nets with edited guides. Each has an existing pair of vias that meet at one routing cell, with no primary guide on that cell's middle layer. Thirteen of these nets look connected in a graph that permits lateral motion on M1. Pin access on M1 alone cannot establish the missing M2 landing.

[The guide projection](guide_fix/project.py) found 431 such locations, including seven without a router error. For 428 locations the primary guide layers are M1 and M3, with both via references pointing to M2. Three have primary guides on M5 and M7 pointing to M6. A single nonterminal guide on the intermediate layer fills each missing location. The union of the existing projected via footprints is unchanged.

[The replay](guide_fix/apply.tcl) checks the original topology, removed and inserted cells, all original guides and SRAM clock branches before adding the new rectangles. It compares every resulting record with the expected list. [Preflight](guide_fix/preflight.log) passed with 64,980 cells, 12,981 guides on the checked nets, and the same 1,995 terminal guides. [The static graph](guide_fix/summary.json) connects all 987 nets without lateral M1 edges. The detailed-routing retry still has to complete pin access and guide processing. The timing table above covers the original global-route estimates.
