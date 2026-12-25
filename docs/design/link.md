> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Block `link`: AXI over UCIe between the NPU and the HBF base die (folder rtl/link, tb/link, third_party/)

OCP HBF v0.7.0 (`$S/spec/spec.txt`): UCIe-A x64 at 32 GT/s = 256 bytes per ns raw per direction (table 2), flit Format 6 "latency-optimized
256B with optional bytes", streaming protocol, AXI over UCIe Protocol Specification (AoU) revision 0.8 with the **HBF profile of its
appendix D**: sync message, 8-bit SYNC field, 9 USER bits, 14-bit IDs, error message (chapter 6, lines 3344-3380); up to four AXI
ports per link, independent flow control per AXI channel; interface efficiency claimed 75 % = 192 GB/s (table 2; another section
says 188 GB/s, find it).

An open RTL implementation of AoU exists: `tenstorrent/tt-oca-harness-aou` (Apache-2.0), cloned at commit
ac2a05c2b9198d6647a7a5b4ba5bd571d32c3eb7 in `$S/link/tt-oca-harness-aou` (read-only for you; copy). The AoU specification itself is published
by the Open Chiplet Atlas (openchipletatlas.org, probably not reachable from here; look for a copy or enough detail in the repository's
documentation, on github.com or raw.githubusercontent.com).

Tasks
1. Read its documentation (`DOC/MAS`, `DOC/integration_guide`) and RTL. Establish: which profile it implements, ID/USER widths, number of ports
   (resource planes), data widths 512, bursts of 64 beats, FDI width and clock, flit format, credits, known bugs (its README and test plan name them),
   licence duties. What of the HBF profile is missing?
2. Bring the RTL subset you need to `third_party/tt-oca-harness-aou/` unchanged, with LICENSE, NOTICE and a short README.md that says
   repository, commit, files, and that they are unmodified. Changes needed for the HBF profile or for Verilator/yosys go into your own files or a
   patch file that is listed and explained, never silently.
3. `rtl/link/hbf_link_host.sv` (NPU side: four AXI read/write subordinate ports towards our `hbf_rd_lane`s, FDI on the other side) and
   `rtl/link/hbf_link_dev.sv` (base-die side: FDI in, four AXI manager ports towards the base die logic), port names and widths as in
   `rtl/m4_slice.sv` and table 11 (ar/r/aw/w/b, 14-bit ID, 36-bit address, 8-bit length, 9-bit user).
4. `tb/link/d2d_model.sv`: the D2D adapter and PHY of both sides as a model at the FDI: one 256-byte flit per ns per direction, latency as a
   parameter (state a source for the default), optional flit loss with replay latency for a raw bit error rate of 1e-15, activation handshake as the RTL needs it.
5. Measure, with the behavioural channel `tb/hbf_ch_model.sv` or a simple memory behind the device side with its link token bucket opened wide:
   sustained read bandwidth for 64-beat bursts on four ports (the number that the specification calls 75 %), for 64-byte single reads, for
   reads with 0-10 % writes, and per direction the share of flit bytes used; latency added to a read; data integrity (all bytes checked);
   back-pressure on one port must not stop the others; credits never exceeded. The clock may be 1 GHz with one flit per cycle, or whatever the RTL
   needs; if the open RTL cannot reach the rate, find the bottleneck, say what limits it, and give the best configuration.
   -> `results/link_bandwidth.json`
6. Synthesis of one side (asap7, 1,000 ps): cells, area, period. It is somebody else's design: report, do not redesign.
If the open RTL turns out to be unusable for this purpose, prove why with a minimal example, and then write a compact link layer of our own that
packs R data, R headers, AR, credits into 256-byte flits (documented format, clearly marked as not AoU compliant), and measure the same things.
