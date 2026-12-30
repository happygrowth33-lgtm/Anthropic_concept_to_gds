# Extract every signal pin in the channel separating the four lanes and link.
set out /work
read_db /tmp/resized.odb
set db [ord::get_db_block]
if {[$db getName] ne "npu_flash_end" || [$db getDbUnitsPerMicron]!=1000 || [llength [$db getInsts]]!=38290} {error "unexpected database"}
set m5 [[ord::get_db_tech] findLayer M5]
set m6 [[ord::get_db_tech] findLayer M6]
if {[$m5 getWidth]!=24 || [$m6 getWidth]!=32} {error "wire width"}
set pins [open $out/pins.tsv w]
puts $pins "net\tinst\tcell\tport\tdir\tx\ty\tlayer\twidth\theight\tn_iterm\tn_bterm"
set count 0
foreach i [$db getInsts] {
    if {![$i isBlock]} {continue}
    set cell [[$i getMaster] getName]
    if {$cell ni {npu_rd_lane npu_link_host}} {continue}
    foreach it [$i getITerms] {
        set mt [$it getMTerm]
        if {[$mt getSigType] ne "SIGNAL"} {continue}
        lassign [$it getAvgXY] ok x y
        if {!$ok || $y<1098966 || $y>1109034} {continue}
        set n [$it getNet]
        if {$n eq "NULL"} {continue}
        set shape {}
        foreach mp [$mt getMPins] {
            foreach box [$mp getGeometry] {
                lappend shape [list [[$box getTechLayer] getName] [expr {[$box xMax]-[$box xMin]}] [expr {[$box yMax]-[$box yMin]}]]
            }
        }
        if {[llength $shape]!=1} {error "multiple boxes [$mt getName]"}
        puts $pins [join [list [$n getName] [$i getName] $cell [$mt getName] [$mt getIoType] $x $y {*}[lindex $shape 0] [llength [$n getITerms]] [llength [$n getBTerms]]] "\t"]
        incr count
    }
}
close $pins
set straps [open $out/rails.tsv w]
puts $straps "net\tlayer\tx1\ty1\tx2\ty2"
foreach s {VDD VSS} {
    foreach w [[$db findNet $s] getSWires] {
        foreach b [$w getWires] {
            if {[$b yMax]<1097100 || [$b yMin]>1110900} {continue}
            if {[$b isVia]} {
                set layer VIA
            } else {
                set layer [[$b getTechLayer] getName]
                if {$layer ni {M4 M5 M6 M7}} {continue}
            }
            puts $straps [join [list $s $layer [$b xMin] [$b yMin] [$b xMax] [$b yMax]] "\t"]
        }
    }
}
close $straps
set guides 0
foreach n [$db getNets] {
    if {[$n getWire] ne "NULL"} {error "existing route [$n getName]"}
    incr guides [llength [$n getGuides]]
}
if {$guides} {error "existing global guides"}
# Cell placement checked at 12f save. Recheck after writing the routes.
write_def $out/base.def
puts "LINK_INSPECT pins=$count instances=[llength [$db getInsts]] guides=$guides"
