# Channel checks using the routed flash abstract

The upper LEF comes from the routed npu_flash_end adapter experiment. The lower LEF remains the two-MAC 5-bit npu_strip abstract. The [interface comparison](measured/interface.json) found 6,593 identical signal pins, 311 VDD shapes and 312 VSS shapes. The reference PDN DEF and a new DEF generated with the routed upper abstract matched byte for byte. [Layout digests](measured/provenance.json) distinguish the three routed cases. All cases use the same outline and power grid.

| Case | Change since the first repair | Mean R on moved paths (Ω) | Mean wire C on moved paths (fF) | Mean R on 2,230 paths (Ω) | Mean C on 2,230 paths (fF) |
|---|---|---:|---:|---:|---:|
| repair | 546 bridges repair the original V6 spacing errors | — | — | 39.987768 | 0.517427 |
| short | Move 54 pairs of M6 tracks, shifting 11.008 µm from M5 to M7 | 41.938744 → 40.617017 | 0.478278 → 0.491636 | 39.955762 | 0.517896 |
| select | Keep 10 pairs, shifting 1.920 µm from M5 to M7 | 41.931950 → 40.687070 | 0.533787 → 0.521179 | 39.982186 | 0.517336 |

Use **select** for the next trial. All ten paths improved both metrics after re-extraction. Among 2,220 paths retaining their original shape, capacitance decreased on 20, rose on 16 and held on 2,184. The largest increase was 0.025739 fF on l_d[460]. The 54-move case lowers resistance more and raises total capacitance on 44 of the affected paths. Each case has its own [measurements](measured/choices.json). Coupling is counted on each participating net. The sums omit receiver pin loads and exclude child routing. These measurements alone cannot establish a change in path delay.

Both new databases reopened with 2,230 signal routes and 11,828 ports. Each DEF survived a byte-for-byte round trip. Both have 397,008 M8 to M9 power via arrays, one component on each supply and zero missing, duplicate or mixed crossings. KLayout read the seam GDS and checked the terminal and wire islands. The 266-rule deck ran on eight windows of this signal seam including terminal metal with zero markers. No final strip, whole-channel DRC, timing, IR or project acceptance is claimed.

## Reproduce

Use the parent directory instructions to produce the powered layout with the routed flash LEF and the same strip. Verify the LEF pair with interface.py. Keep identical copies of place.odb, the two LEFs, rail lists, terminal descriptions and pairs.tsv. Use separate directories for each variant. Bind each to /tmp/channel when running the Tcl tools.

1. Draw and reopen each plan with repair.tcl and reopen.tcl. Compare both DEF files, run verify_channel.py on fix and verify_power.py on its parent. Generate the signal seam with seam.py and run drc_asap7.py on signal_seam.gds with one worker.
2. Bind a separate rc directory at /work. Run rcx.tcl with CHANNEL_CASE=original on the initial placement and CHANNEL_CASE=repaired on each routed database. Reuse the identical original.spef. Run compare.py with the layout, rc and output directories. Preserve paths.csv and comparison.json. For the first case use first/grid for the layout, first/rc for RC and first for the output.
3. Run shorten.py on the first plan, specifying a separate alternate/fix/plan.txt and shift.json. Run steps 1 and 2 with alternate as both layout and output directory.
4. Run select_rc.py with first, alternate and the new selection directory. Repeat steps 1 and 2 for this plan. Use choices.py with first, alternate, selection and a fourth output directory to reproduce the three-way comparison. Gzipped CSVs in measured have the exact input bytes after decompression.
