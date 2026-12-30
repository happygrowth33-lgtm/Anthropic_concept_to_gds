# GRT estimate only. Never write or load signoff evidence.
# Sign-off of a routed block at one corner: timing at the clock of the die, slews and loads, model for the level above,
# power busy and idle. Called by all.sh (or signoff.sh) with NODE, BLOCK, CORNER and CLK_PS set.
# CHECK_PS (default 1,000) is the period of the check, whatever period the block was laid out for. At every pin 20 % of
# it belong to the neighbour, whose clock is as late as our own tree at this corner.
set node $::env(NODE)
set block $::env(BLOCK)
set corner $::env(CORNER)
set plat /OpenROAD-flow-scripts/flow/platforms/$node
switch $node {
  asap7 {
    set l $plat/lib/NLDM/asap7sc7p5t
    set libs [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] \
      ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib]
  }
  gt3  { set libs [glob /proj/flow/platforms/gt3/lib/*.lib] }
  gt2n { set libs [glob $plat/lib/gt2_6t_*_tt_0p7v25c.lib] }
}
foreach f $libs { read_liberty $f }
# macros of ours at the same corner (their own sign-off has written the model), memories as outlines
if {[info exists ::env(MACROS)]} { foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_$corner.lib } }
source /proj/flow/busy.tcl
foreach f [glob -nocomplain /rams/*_$corner.lib] { read_ram $f }
set base /work/results/$node/$block/base/6_final
read_db /tmp/input/5_1_grt.odb

proc say {k v} { puts "GRT_ESTIMATE $::env(NODE) $::env(BLOCK) $::env(CORNER) $k $v" }
# the constraints of the layout once more, with other values of CLK_PS and IO_LATENCY; the tree is real now. They are read at global level and may set any
# name there (one block's file set "r" and would have lost the extracted wires without a word), so the names of this script are put back behind them
proc constrain {ps latency} {
  foreach n {node block corner plat base check_ps latency tree rule} { if {[info exists ::$n]} { set mine($n) [set ::$n] } }
  set ::env(DESIGN_NAME) $::env(BLOCK); set ::env(CLK_PS) $ps; set ::env(IO_LATENCY) $latency
  uplevel #0 source /proj/flow/constraint.sdc
  foreach {n v} [array get mine] { set ::$n $v }
  foreach c [all_clocks] { if {[llength [get_property $c sources]]} { set_propagated_clock $c } }      ;# clk, and what leaves with it (clk_o of hbf_die_pins: ideal, it was 200 ps wrong)
  # What drives our pins is a real buffer: 40 ps edges, at the clock too. Measured on hbf_wr_dir: with a clock edge of 0 / 40 / 100 / 300 ps the
  # whole macro runs 0 / 10 / 22 / 46 ps later, and a model made with an ideal edge hides that from the level above.
  set_input_transition 40 [all_inputs]
}
set check_ps [expr {[info exists ::env(CHECK_PS)] && $::env(CHECK_PS) ne "" ? $::env(CHECK_PS) : 1000}]
constrain $check_ps 0
source $plat/setRC.tcl
estimate_parasitics -global_routing
say check_ps $check_ps
with_output_to_variable tree { report_clock_latency -include_internal_latency -clocks clk }
set latency 0
if {[regexp {([\d.]+)\s+([\d.]+) latency} $tree -> a b]} {
  set latency [format %.1f [expr {($a + $b) / 2}]]; say tree_min_ps $a; say tree_max_ps $b
}
constrain $check_ps $latency

# Measure downstream paths of each branch before considering any hold-buffer change.
if {$block ne "hbf_dat" || $check_ps != 1000} {error "wrong address trial"}
set previous {}
foreach cell {hold40244 hold40248 hold37774 place21202 place21201 place21200} {
    set pin [get_pins $cell/Y]
    if {[llength $pin] != 1} {error "missing pin $cell/Y"}
    set which {}
    foreach mode {min max} {
        set seen {}
        set target 0
        set items [find_timing_paths -through $pin -path_delay $mode -group_path_count 512 -endpoint_path_count 1 -sort_by_slack]
        foreach item $items {
            set launch [string map {\\ {}} [get_full_name [get_property $item startpoint]]]
            set capture [string map {\\ {}} [get_full_name [get_property $item endpoint]]]
            if {[dict exists $seen $capture]} {error "duplicate endpoint $capture"}
            dict set seen $capture 1
            if {$capture eq {u_wr.bank[1].u_data.m.col[3].u_ram/raddr[1]}} {set target 1}
            puts "ADDRESS_PATH $corner $cell $mode [format %.5f [get_property $item slack]] $launch $capture"
        }
        if {!$target || [dict size $seen]>=512} {error "incomplete address scan on $cell"}
        puts "ADDRESS_COUNT $corner $cell $mode [dict size $seen]"
        lappend which [lsort [dict keys $seen]]
    }
    if {[lindex $which 0] ne [lindex $which 1]} {error "setup and hold sinks differ"}
    if {[llength $previous]} {
        foreach sink [lindex $which 0] {
            if {$sink ni $previous} {error "downstream sink outside parent branch $sink"}
        }
    }
    set previous [lindex $which 0]
}
puts "ADDRESS_COMPLETE $corner $latency"
