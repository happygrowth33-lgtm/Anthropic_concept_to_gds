# Two-port attention tile trial

This trial uses the accepted head, trunk, spine and turn. Its 16 groups are outlines. Keep it out of the acceptance count and keep the production GDS unchanged. The connectivity check covers the metal between macros and their declared pins. It cannot establish connectivity inside the group outlines.

The previous tile had four disconnected components per supply. At the current macro locations M7 fits between the spine and the next group, or inside the clear margins at the ends of the trunk. Each bridge uses two bar vias to join adjacent full-width M8 rails of the same net. OpenROAD reported a connected grid for both supplies. The separate GDS check found one piece per supply and no opens or shorts. The pin check reported zero misplaced pins.

## Timing

Without forwarded clocks, OpenSTA left 26 register or latch pins unclocked. The trunk Liberty model had a timing arc from ck_h to itself. Re-exporting the model from the routed trunk after removing the generated clock for export fixes the arc to start at clk. The generated clock remains in the trunk's own timing checks. All 29 reported sign-off metrics matched the accepted trunk at each of TT, SS and FF.

The tile defines nine 1:1 generated clocks on the trunk and sixteen on the loaded spine outputs. With extracted interconnect and the new models, check_setup reported no unclocked pins or missing master paths. Negative setup and hold slack remain. The worst internal setup path goes through reset release. The trial leaves the internal path checks in place.

## Reproduction

Use the five macro inputs listed in trial.json, the updated gds/views/attn_trunk Liberty files, the RTL and the 1,000 ps flow. The outline's attn_group_typ.lib is the trial TT model. Use BANK_LG 6 with the RTL defaults ROWS=128 and NR=64. Run through finish and abstract, then run the connect and sides checks. For the timing diagnostic load the extracted 6_final.spef and the five TT models. Use flow/signoff.tcl and check_setup -no_clock -generated_clocks -verbose. Check the 25 create_generated_clock entries after writing constraints back out. The GDS was routed before the timing correction, then reanalysed with the corrected models and constraints.

Repeat placement, routing and all sign-off checks with the final group before publishing any tile view.


## Equivalence of the wiring

The tile instantiates 34 macros and has no ordinary logic gate on which to inject an error. The original fault generator stopped before running its negative controls. With the new scalar-input fallback, both [RTL versus synthesis](rtl.json) and [synthesis versus routed netlist](lec.json) proved all 38,122 functions. Each comparison detected a stuck-low x_bank and a disconnected blk_valid at u_head. The checks use the same 16 group outlines and treat macro contents as black boxes. Repeat both proofs with the actual group.
