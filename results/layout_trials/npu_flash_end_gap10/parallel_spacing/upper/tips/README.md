# FLASH C3-U3 routed trial

The database and the GDS used for this report have layout ID a513e062a30b3038.
Preserve C3-U2 (6838c1aa9f5ea0f8) as the parent. The buffer-sizing experiment
in a separate database does not contribute to these results.

## Local rules and whole-block connectivity

The upper metal projection covers 198 windows above y = 1,096 µm. The
M4/M5 subset has 20 rules and excludes child macro interiors. Its marker
count fell from 8,802 through 398 and 62 to zero. Keeping all upper clocks
fixed leaves 24. The last step edited 18 signal nets and 11 clock nets.
There are 31 edits on 30 ends. One entirely redundant record was removed.
The remaining net increase on those ends is 150 nm, of which 54 nm is on
clock nets. No supply net was moved.

The upper projection from the delivered GDS matched the zero-marker
projection byte for byte. Its lower projection and coordinate table matched
C3, which had zero M4/M5 markers over 66 windows. The rest of the die, child
interiors and other rules require the separate 266-rule check.

A fresh OpenROAD readback retained all 358,799 instances and 29,430 logical
nets. The output DEF is identical to the target and the gate netlist matches
C3-U2. The whole-block GDS check matched 29,585 physical nets and 786,775
pins with no opens or shorts. There is one existing piece of M2 measuring
28 nm. Power integrity and a complete rule check are pending.

## Timing at 1 GHz

The 29,402 nominal SPEF entries match the original layout, excluding the
generation date. RECT edits alone do not change this extraction. The 6,064
sampled paths per corner and the negative internal endpoint lists match C3.
Internal hold is clear in all three corners. FF has only 0.127287 ps of
internal hold margin. SS has 443 negative internal setup endpoints, 2,448
transition violations and negative input hold. TT input setup is negative.

For a sensitivity check, we generated separate control and modified
centerline segments contained in their respective metal footprints. The
4,186 tested ends include one merged pair of successive extensions. Both
views were checked on all 29,430 DEF net records. The modeled capacitance
differed on 2,910 edited signal nets and 14 edited clocks. The sensitivity
SPEFs are applied to the same C3-U3 database. The centerlines are experimental
and were excluded from the GDS, DEF and nominal database. The FF minimum
internal hold changed from 0.136002 to 0.133615 ps in this model.

An earlier STA invocation resolved the read-lane Liberty directory to a
different revision. We excluded that entire invocation. Each of the nine
published timing logs has a record of the mounted files. The three macro
libraries, signoff setup and path query inputs match the prior C3 reference.
All results are engineering checks. This block is still awaiting acceptance.

## Review and replay

After extracting the evidence archive, run Python 3.11 or later with
assertions enabled. To include the compressed GDS and DEF in the check,
pass the directory containing both files.

    python3 -B verify.py
    python3 -B verify.py /path/to/layouts
    node parallel_spacing/upper/tips/test.cjs NPU-FLASH-END-C3-U3-KO.html

The viewer works offline. Select a stage to inspect the marker distribution
and a site to compare the two physical streams. The M4/M5 projection
generator, rule setup and C3-U2 source trial live in the parent directory.
From the project workspace, run tips.py with the C3-U2 trial directory,
the parent measurements and a new work directory. Use pick.py, select.py
and joint.py in order with the U2 upper GDS. Run the same 198-window check
between passes. Use emit.py with the U2 full directory, joint.edits and an
empty export directory. To materialize the ODB, run apply.tcl with U2
mounted as /tmp/input and the new operations table under /work. Rebuilding
the checks requires the project OpenROAD installation, macro views and
the original routing databases.

