# Read back the legal placement in isolation and check the saved global-connect
# rules. This is a netlist binding check, not physical power-grid signoff.
set stem $::env(STEM)
read_db /tmp/in/$stem.odb
set db [ord::get_db_block]
if {[$db getName] ne "hbf_base_die_ch"} {error "wrong top"}
if {[file exists /tmp/out/changes.tsv]} {source /tmp/diag/apply.tcl}
proc rails {label} {
    set db [ord::get_db_block]
    set loose 0; set gates {}; set others {}; set total 0
    foreach i [$db getInsts] {
        foreach p [$i getITerms] {
            set type [[$p getMTerm] getSigType]
            if {$type ni {POWER GROUND}} {continue}
            incr total
            set n [$p getNet]
            if {$n eq "NULL" || [$n getSigType] ne $type} {
                set master [[$i getMaster] getName]
                dict set gates [$i getName] $master
                dict incr others $master
                incr loose
            }
        }
    }
    puts "SUPPLY $label unbound_pins=$loose affected_cells=[dict size $gates] checked_pins=$total"
    puts "SUPPLY_TYPES $label $others"
    foreach key {VDD VSS} {
        set n [$db findNet $key]
        puts "SUPPLY_NET $label $key [$n getSigType] [llength [$n getITerms]] [llength [$n getSWires]]"
    }
    return $loose
}
set pre [rails before]
global_connect
set post [rails after]
if {$post!=0} {error "unbound supplies remain"}
set ::env(DP_BANDS) 8
source /tmp/flow/dp_bands.tcl
# Same movable-cell scope as ORFS scripts/detail_place.tcl.
set bad [check_placement -placeable -verbose]
puts "PLACEMENT_CHECK $bad"
if {$bad!=0} {error "placement not legal"}
puts "CHECK_DONE $stem"
