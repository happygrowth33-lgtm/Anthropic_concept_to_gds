# Free-list write-address hold trial

This branch replaces one buffer, hold40648, in the filled hbf_dat stream. Its input is _000496_ and its output is net40649. The cell stays at (37.962, 86.670) µm in the FS orientation. The GDS reference uses the upper left of that cell because the master is reflected.

## Independent checks

- [Original control and clock comparison](measured/clock.json) links the 9.5248 ps gain from the eight-net routing repair to a 9.5247 ps later launch clock. The data delay from the launch clock pin moved by only 0.0001 ps. The receiving clock and the required arrival time were unchanged at the reported precision. The clock net has increased coupling to two of the repaired nets. The comparison does not isolate each coupling's effect.
- [Pin geometry](measured/contacts.json) screened all eight address buffers. The two VIA12 contacts on hold40648 fit completely in the new buffer's M1 pins. Supply pin shapes and cell dimensions match. Bits 3 and 6 also passed this conservative check. Only bit 0 was changed.
- [One-cell timing screen](measured/one.json) uses the same 24 libraries and extracted wire parasitics as the routing repair. The worst hold margin becomes +0.5698 ps on bit 6 and bit 0 becomes +15.6397 ps. Setup remains −19.6910 ps and total negative setup slack remains −52.7407 ps. All numbers are for 1 GHz TT with the routed SDC. The block is still unapproved.
- [Physical edit](measured/physical.json) changes one GDS reference and imports the leaf cell from the actual ASAP7 RVT standard-cell GDS. It verifies the same substitution in the DEF and Verilog. Reversing the edit reproduces all three original files byte for byte. [Cell function](measured/logic.json) is Y = A for both cells in TT, FF and SS. This local check does not replace complete equivalence and timing runs.
- [Geometry](measured/hgeometry.json) and [connectivity](measured/hconnect.json) were rerun on the changed GDS. The 226,311 cell transforms and 1,749,585 via origins match, and all 95,133 nets pass the connection check. Existing isolated patches and SRAM restrictions remain.
- [Local DRC](measured/regions.json) compared all 73 original markers in a 6 µm square around hold40648. There were no new or removed markers. Separately, the six windows at the earlier routing repair contain 1,462 routing markers on M4 and M5, 652 inside cells and none on power. All four routing rule identifiers appear in the project's ROUTER set. This GDS test uses 266 rules with a 2 µm margin. It excludes the full die and latch-up.

## Reproduction and limits

To reproduce the master change, run physical.py with the decompressed original trial GDS, the ASAP7 standard-cell GDS, the matching filled DEF, the original logic.v, the stream/measured directory and an empty output directory. The four SRAM types remain abstract. Use the same geometry and connectivity commands as in stream/README.md with hold.gds, hold.def and hold.v.

A fresh extraction and full verification are needed before promotion. No accepted checkpoint has been replaced.
