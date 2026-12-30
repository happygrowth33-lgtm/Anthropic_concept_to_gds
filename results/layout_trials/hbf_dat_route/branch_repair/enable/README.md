# HBF_DAT address and read-enable trial

This candidate extends the two experiments in [the address repair directory](../README.md). It is still a global routing checkpoint. The unmodified v4 detailed routing pass has its own DRC markers.

* Read enable traversed 11 serial BUFx2 cells before its inverter. We retain the final two to keep the splice in distinct routing grid cells. The first nine cells are removed. Each of the eight data RAMs and the separate dr_v register are included in setup and hold checks.
* Address bit 3 loses two extra BUFx2 repeaters on a long branch. The two changes above bring the total to 93 removals across 14 local sections. Seventeen selected cell strengths are adjusted as in the previous trial. This leaves 100,088 placed instances and 94,732 nets.
* For the 14 affected sections, length measured along grid edges changes from 235.41 to 141.36 µm. Via transitions change from 395 to 63. Modeled overflow remains elevated and is unchanged. There is no claim of detailed routing completion.
* The preflight reloads the new database at the original SDC and verifies 87 guide lists, 183 flagged accesses and 1,671 guide rectangles. One local net has two terminals in the same global cell. No macro is repositioned.
* Local SAT proofs check Boolean equivalence of the bypassed chains and the resized cells. The complete Verilog change and the untouched guidance are independently compared. Formal signoff of the whole design is outstanding.

## Reproduction and evidence

Use extend.py with the first address work directory to create a list of 109 nets, save the initial choices as initial.json, then apply trim.py before planning. Run the same parent directory export, capacity planning, database patch, independent reload, structural checks, and equivalence checks. Use resize.tcl and reopen.tcl to repeat the verified 17 substitutions. The scripts adapt the expected instance and net counts for this checkpoint.

assess.py reuses the project 1 GHz constraints, appends read-only timing queries for the nine enable destinations, and checks that the warnings are unchanged. review.py compares all corners to the previous 17-cell trial and requires nondecreasing common setup WNS, TNS, and worst hold. Eligibility means that the checkpoint can be tried in the detailed router.

The measured directory contains endpoint tables, pin and guide descriptions, source checks, placement and SAT results, timing manifests, and logs. The 97 endpoints consist of 88 address inputs and nine destinations of the read-enable branch. The common setup values include the 200 ps pin budget. The SS control path from op[1] to ec_plane[0] is still below the 1 GHz target.
