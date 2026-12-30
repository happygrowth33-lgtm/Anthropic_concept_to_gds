# Prepare an independent, guide-only detailed routing input. In-memory copy.
set dest $::env(ACT_STAGE)
set mode $::env(ACT_MODE)
if {$mode eq "prepare"} {
    read_db $::env(ACT_INPUT)
} elseif {$mode eq "reopen"} {
    read_db $dest/clean.odb
} else {error "bad mode"}
set block [ord::get_db_block]
if {[$block getName] ne "npu_act_seg" || [llength [$block getInsts]]!=70708} {error "wrong block"}
check_placement -placeable -verbose
set n 0
set guided 0
set all 0
set other 0
set swires 0
set swshapes 0
set total 0
foreach net [$block getNets] {
    incr total
    if {[$net getSigType] in {POWER GROUND}} {
        if {[$net getName] ni {VDD VSS}} {error "unexpected rail"}
        foreach sw [$net getSWires] {
            incr swires
            incr swshapes [llength [$sw getWires]]
        }
        continue
    }
    if {[$net getSigType] ni {SIGNAL CLOCK}} {error "unsupported net"}
    set g [llength [$net getGuides]]
    if {$g} {
        incr guided
        incr all $g
    } else {
        incr other
        if {[llength [$net getITerms]]+[llength [$net getBTerms]]>1} {error "unguided [$net getName]"}
    }
    set w [$net getWire]
    if {$w ne "NULL"} {
        if {$mode ne "prepare" || !$g} {error "wire on [$net getName]"}
        incr n
        odb::dbWire_destroy $w
        if {[$net getWire] ne "NULL" || [llength [$net getGuides]]!=$g} {error "guide lost"}
    }
}
if {$n!=($mode eq "prepare"?44382:0) || $guided!=50587 || $all!=587834 || $other!=19 || $swires==0 || $swshapes==0} {error "verification $n $guided $all $other $swires $swshapes"}
puts "PHYSICAL $total $guided $all $other $swires $swshapes"
write_verilog -include_pwr_gnd $dest/$mode.v
write_guides $dest/$mode.guide
if {$mode eq "prepare"} {write_db $dest/clean.odb}
puts "ACT_WIRES_REMOVED $n"
