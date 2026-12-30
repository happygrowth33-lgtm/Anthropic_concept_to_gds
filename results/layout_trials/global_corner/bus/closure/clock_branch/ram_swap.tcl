# Switch only specified SRAM clock drivers in place. Their M1 rails
# and input/output access segments overlap the original pin shapes.
set db [ord::get_db_block]
set sz [open $::env(RAM_CHANGE)/resize.txt]
set targets [gets $sz]
close $sz
set master [[ord::get_db] findMaster BUFx24_ASAP7_75t_R]
if {$master eq "NULL" || [$master getWidth]!=1620} {error "wrong cell"}
foreach number $targets {
    if {$number ni {1 2 3 6 7}} {error "wrong index"}
    set id [format {clkbuf_leaf_%d_clk} $number]
    set gate [$db findInst $id]
    if {[[$gate getMaster] getName] ne "BUFx16f_ASAP7_75t_R" || [$gate isFixed]} {error "invalid swap $id"}
    set xy [$gate getLocation]
    set orient [$gate getOrient]
    set pins {}
    foreach p {A Y VDD VSS} {dict set pins $p [[$gate findITerm $p] getNet]}
    if {[[dict get $pins Y] getName] ne [format {clknet_leaf_%d_clk} $number]} {error "wrong driver"}
    $gate swapMaster $master
    if {[$gate getMaster] ne $master || [$gate getOrient] ne $orient || [$gate getLocation] ne $xy} {error "cell moved $id"}
    dict for {p net} $pins {if {[[$gate findITerm $p] getNet] ne $net} {error "pin moved $id $p"}}
    puts "CLOCK_STRENGTH $id $xy $orient"
}
if {[file exists $::env(RAM_CHANGE)/location.txt]} {
    set fh [open $::env(RAM_CHANGE)/location.txt]
    while {[gets $fh line]>=0} {
        lassign $line id x y u v
        set gate [$db findInst $id]
        if {$id ni {clkbuf_leaf_1_clk clkbuf_leaf_2_clk} || [$gate getLocation] ne [list $x $y] || [$gate getMaster] ne $master || $u%54 || $v!=$y} {error "invalid shift"}
        $gate setLocation $u $v
        foreach pin {A Y} {puts "CLOCK_ACCESS $id $pin [[$gate findITerm $pin] getAvgXY]"}
    }
    close $fh
}
