# NPU_FLASH_END lower metal routing

## Combined C3-U2

The [combined upper and lower trial](upper/README.md) is the current physical candidate. The [three-corner results](extracted/README.md) apply to the lower-only C3 database. Neither trial is approved.

## Lower-only three-clock trial

The lower-only C3 trial is NPU-FLASH-END-M45-C3. Its full GDS has layout ID e199964b7bde9cef. The matching DEF and GDS hashes are in measured/limited/summary.json. Both original and trial data are preserved. Selection for the next physical check does not imply approval.

We used DEF USE declarations to identify 431 clock nets. Holding all these nets and the supplies fixed leaves six markers at three sites under this local editing strategy. Allowing just three of the clock extensions resolves all six. The three clock nets increase in length by 92 nm in total, compared with 171 nm on six clocks in the first fully connected trial. The remaining 450 edited nets are signals. The total length added on all layers is 18.276 µm after two 1 nm trims. Reducing clock edits does not establish a timing improvement.

The updated GDS passed the complete connectivity comparison and matched the original 29,585 nets. The 28 nm M2 fragment remains unchanged. All 453 changed DEF routes round-tripped through OpenROAD, including 1,574 rectangle statements. The lower routing slice from the full trial GDS exactly matches the independent test below 77.640 µm. All 20 local rules returned zero markers. The combined C3-U2 stream is queued for the 990-window run. See the extracted directory for C3 corner results and limitations.

For this candidate, use fixed_clock.py PARENT_DEF WORK/band WORK/band/frozen.json and limited_clock.py PARENT_DEF WORK/band WORK/band/limited.json. Apply trial.py to the lower stream with each plan to make trial5.gds and trial6.gds. Run local.py on both. Apply the limited plan to the original full stream and original DEF, using the same steps as below under WORK/c3. Keep the common band directory in WORK. Run verify.py WORK/c3 WORK/parent OUTPUT and render.py WORK/c3 HTML_PATH. The first trial is provided for comparison.

## First six-clock trial

The two full-design outputs are matched DEF and GDS files at the parent level. The GDS has layout ID ccbe031c671b2dec. Decompress the user-facing trial files before comparing SHA-256 with measured/summary.json. The existing delay cells and the accepted macro geometries are preserved.

## Scope

The 66 lower windows span the width of the parent and extend to Y = 77.640 µm for the M4/M5 test. The boundary excludes the lower macro row starting at Y = 77.760 µm. The deck uses its normal 2 µm halo. All 1,044 markers in the original cropped test have matching rule identifiers and coordinates in the full parent data for these windows. A single pair of facing edges can produce more than one marker.

We extended 417 M4 and 93 M5 track ends by 2 to 80 nm, for 18,274 nm total. Two additional M4 patches beyond via enclosures were shortened by 1 nm each. Net added length is 18.272 µm. The added metal area on these 24 nm tracks is 0.438528 µm². The DEF USE attributes identify 448 modified signal nets and six modified clock nets. The six clock ends were extended by 171 nm in total. See measured/clock_edits.json. Clock skew and timing require a fresh extraction. No cells, macro positions, via placements or supply routes were edited. The full stream has only the two short trims and 510 named rectangles added to its top cell. The DEF has exactly the corresponding two trims and 510 new RECT statements.

The 20 M4/M5 shape and spacing rules on the lower routing subset returned 1,044, 58, 4 and finally 0 markers. The complete modified GDS independently passed the project's connectivity check for all 29,585 nets, with the same single isolated 28 nm M2 fragment on u_rd.e_d[1252] as before. Re-import of the changed routing clauses into a separate OpenROAD test containing 454 nets reproduced all of their paths, vias and 1,618 rectangles. The syntax test intentionally contains no logic or terminals. The full-stream check uses the original gate netlist and the macro LEFs.

## Reproduction

Use the original ASAP7 ORFS libraries and the project's mdrc, connect.py and drc_asap7.py. Python assertions must be enabled. Create separate parent, band, reload, full, test and readback directories beneath a new working directory. The inputs are the exact original 6_final.gds, 6_final.def and connect.json in parent.

1. Run slice.py on the parent GDS into band. Run local.py on band/lower.gds to write band/lower.json. Compare with compare.py using the original 66 parent window checkpoints. The deck layer coordinates are in quarter nanometres. The CSV geometry uses nanometres.
2. Run plan.py with band, 77640 and band/v3.json as arguments. The selected list is included in the evidence archive. The earlier comparison v2 and its reports are retained for reference. Apply overlay.py for the extension-only run and trial.py for the final GDS with the two M4 trims. Use local.py for each isolated stream. The filenames used by verify.py are lower, trial2, trial3 and trial4.
3. Run trial.py with the full GDS, band/v3.json and full/6_final.gds. Run def_patch.py with the full original DEF, band/v3.json and full. Run slice.py on the modified parent into reload. Confirm reload/lower.gds matches the tested trial4.gds byte for byte.
4. For roundtrip.tcl mount full/sample.def at /tmp/trial.def and readback at /work. For the independent complete check, use the same project connect.py inputs as the parent and substitute the modified GDS. Save the resulting connect.json under test.
5. Run verify.py WORK WORK/parent OUTPUT. Run render.py WORK HTML_PATH to render the interactive comparison. The aggregate report and measured changes are in measured.

The completed tests cover connectivity and the specified local metal rules. Approval still requires the complete rule run, routed database integration, fresh RC extraction and timing, supply checks and remaining project criteria. Existing extracted data from the original stream does not characterize the added geometry.
