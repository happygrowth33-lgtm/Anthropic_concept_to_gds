# Apply the complete parent checks with the updated instance count.
set handle [open /tmp/code/closure/preflight.tcl r]
set common [read $handle]
close $handle
if {[regexp -all {!=64977} $common]!=1} {error "unexpected parent check"}
eval [string map [list !=64977 !=64978] $common]
if {[dict size $expected]!=982 || $count!=12436 || $taps!=1976} {error "guide totals"}
set clkbuf [$block findInst clk_edge_a_split]
set f [open $root/cell.txt]
lassign [gets $f] master x y o
close $f
if {$master ne "BUFx2_ASAP7_75t_R" || [[$clkbuf getMaster] getName] ne $master ||
    [$clkbuf getLocation] ne [list $x $y] || [$clkbuf getOrient] ne $o} {error "clock cell"}
foreach rail {VDD VSS} {connected clk_edge_a_split $rail [$block findNet $rail]}
set original [$block findNet clknet_1_0_0_clk_regs]
set repeated [$block findNet clk_edge_a_repeated]
if {[$original getSigType] ne [$repeated getSigType] || [llength [$original getITerms]]!=5 ||
    [llength [$repeated getITerms]]!=2 || [llength [$original getBTerms]] || [llength [$repeated getBTerms]]} {error "bad clock loads"}
connected clkbuf_1_0_0_clk_regs Y $original
foreach i {0 1 3} {connected [format "clkbuf_3_%d_0_clk_regs" $i] A $original}
connected clk_edge_a_split A $original
connected clk_edge_a_split Y $repeated
connected clkbuf_3_2_0_clk_regs A $repeated
puts "VERIFIED_CLOCK_BRANCH $x $y $o $count $taps"
