# Inspect the recurring M4 marker. Reuse the macro, terminal and rail assertions.
source /tmp/code/east_pair_check.tcl
set clock [$db findNet clknet_1_1_0_clk_regs]
set vss [$db findNet VSS]
if {$clock eq "NULL" || $vss eq "NULL" || [$vss getSigType] ne "GROUND"} {error "unexpected clock or supply"}
lassign {173538 32412 173622 32448} a b c d
set margin 1000
set f [open /work/gap.tsv w]
puts $f "MARKER M4 $a $b $c $d"
foreach pin [$clock getITerms] {
    set i [$pin getInst]
    puts $f "CLOCK [$i getName] [[$pin getMTerm] getName] [rect [$i getBBox]]"
}
foreach sw [$vss getSWires] {
    foreach box [$sw getWires] {
        if {[$box xMin]>$c+$margin || [$box xMax]<$a-$margin || [$box yMin]>$d+$margin || [$box yMax]<$b-$margin} {continue}
        if {[$box isVia]} {
            puts $f "VIA VSS [rect $box]"
        } else {
            puts $f "RAIL VSS [[$box getTechLayer] getName] [rect $box]"
        }
    }
}
close $f
if {[string match */5_2_route.odb $::env(INPUT_ODB)]} {
    if {![design_is_routed] || [$clock getWire] eq "NULL"} {error "incomplete detail wiring"}
    write_def /work/route.def
    puts "PAIR_WIRES_READ_BACK"
}
puts "PAIR_GAP_DONE"
