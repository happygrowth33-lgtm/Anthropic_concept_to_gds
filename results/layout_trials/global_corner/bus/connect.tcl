# Standalone read-back only. Match the global_connect step from final_connect.tcl.
# Never write this database over the GRT timing input.
read_db $::env(EDGE_DB)
set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_a"} {error "unexpected block"}
proc inspect_supplies {block phase} {
    set n 0
    set missing 0
    set wrong 0
    set count 0
    foreach inst [$block getInsts] {
        set seen {}
        foreach mt [[$inst getMaster] getMTerms] {
            if {[$mt getSigType] ni {POWER GROUND}} {continue}
            set pin [$mt getName]
            lappend seen $pin
            set net [[$inst findITerm $pin] getNet]
            if {$net eq "NULL"} {incr missing} elseif {[$net getName] ne $pin || [$net getSigType] ne [$mt getSigType]} {incr wrong}
            incr n
        }
        if {[lsort $seen] ne {VDD VSS}} {error "unexpected supply pins on [$inst getName]"}
        incr count
    }
    puts "SUPPLY_AUDIT $phase $count $n $missing $wrong"
    if {$n!=2*$count || $wrong || ($phase eq "after" && $missing)} {error "unresolved supply assignments"}
}
inspect_supplies $db before
global_connect
inspect_supplies $db after
puts "SUPPLY_DONE"
