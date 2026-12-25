# The worst paths between two groups of registers on a stage: STAGE, FROM, TO (patterns of instance names), N
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
if {[file exists /work/results/asap7/$::env(DESIGN_NAME)/base/6_final.spef] && $::env(STAGE) eq "6_final.odb"} { read_spef /work/results/asap7/$::env(DESIGN_NAME)/base/6_final.spef } else { estimate_parasitics -placement }
proc regs {pat clk} { set v {}; foreach i [[ord::get_db_block] getInsts] { if {[string match $pat [string map {\\ {}} [$i getName]]]} { lappend v $i } }; return $v }
set from {}; foreach i [regs $::env(FROM) 1] { foreach t [$i getITerms] { if {[$t isClocked]} { lappend from [get_pins [$i getName]/[[$t getMTerm] getName]] } } }
set to {}; foreach i [regs $::env(TO) 1] { foreach t [$i getITerms] { if {![$t isClocked] && [$t isInputSignal]} { lappend to [get_pins [$i getName]/[[$t getMTerm] getName]] } } }
puts "RESULT [llength $from] clock pins, [llength $to] ends"
report_checks -path_delay max -from $from -to $to -group_path_count [expr {[info exists ::env(N)] ? $::env(N) : 1}] -fields {slew capacitance fanout} -format full_clock_expanded
exit
