# The hook behind the global placement (synchronisers side by side, repeaters) on the database a run left when it broke off there: /gp/failed.odb -> /gp/ways.odb
read_db /gp/failed.odb
set f [open /proj/flow/way_plan.tcl]; set text [read $f]; close $f; set at [string first "# ---------------------------------------------------------------- the two calls" $text]
eval [string range $text 0 $at-1]
set ::wp_n 100000; set ::wp_skipped {}; set ::wp_gaps {}; set ::wp_planned 1; set ::wp_fixed {}
proc wp_near {args} {}; proc wp_regs {args} {}
source /proj/flow/hbf_base_die_ch_ways.tcl
source /proj/flow/hbf_base_die_ch_post_gp.tcl
write_db /gp/ways.odb
exit
