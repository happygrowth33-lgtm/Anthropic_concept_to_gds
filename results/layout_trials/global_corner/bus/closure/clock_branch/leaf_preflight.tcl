# Apply the complete parent checks with the updated instance count.
set handle [open /tmp/code/closure/preflight.tcl r]
set common [read $handle]
close $handle
if {[regexp -all {!=64977} $common]!=1} {error "unexpected parent check"}
eval [string map [list !=64977 !=64980] $common]
if {[dict size $expected]!=987 || $count!=12550 || $taps!=1995} {error "guide totals"}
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
set f [open $root/add.tsv]
set nleaf 0
while {[gets $f line]>=0} {
    lassign [split $line "\t"] lead leg endpoint id model xx yy orient a b gy
    set gate [$block findInst $id]
    if {[[$gate getMaster] getName] ne $model || [$gate getLocation] ne [list $xx $yy] || [$gate getOrient] ne $orient} {error "leaf position $id"}
    set root_net [$block findNet $lead]
    set child_net [$block findNet $leg]
    if {[llength [$root_net getITerms]]!=5 || [llength [$child_net getITerms]]!=2 || [$root_net getSigType] ne [$child_net getSigType]} {error "leaf fanout"}
    connected $endpoint clk $child_net
    connected $id Y $child_net
    connected $id A $root_net
    foreach rail {VDD VSS} {connected $id $rail [$block findNet $rail]}
    incr nleaf
}
close $f
set drivers 0
foreach i {1 2 6 7} xy {{139914 106650} {262440 106650} {169776 72630} {55620 72360}} {
    set id [format {clkbuf_leaf_%d_clk} $i]
    set gate [$block findInst $id]
    if {[[$gate getMaster] getName] ne "BUFx24_ASAP7_75t_R" || [$gate getLocation] ne $xy} {error "leaf strength $id"}
    connected $id Y [$block findNet [format {clknet_leaf_%d_clk} $i]]
    incr drivers
}
if {$nleaf!=2 || $drivers!=4} {error "missing leaf"}
puts "VERIFIED_LEAVES [llength [$block getInsts]] $nleaf $drivers"
