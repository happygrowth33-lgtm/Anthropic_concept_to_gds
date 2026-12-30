# Reconstruct only the 126 documented swaps in a copy of the V53 database.
read_db /tmp/input.odb
set db [ord::get_db]
set b [ord::get_db_block]
if {[$b getName] ne "npu_flash_end" || [llength [$b getInsts]]!=358802 ||
    [llength [$b getNets]]!=29430 || ![design_is_routed]} {error "unexpected V53 database"}
set master [$db findMaster INVx2_ASAP7_75t_R]
set half [$db findMaster FILLERxp5_ASAP7_75t_R]
if {[$master getWidth]!=216 || [$half getWidth]!=54} {error "wrong pitch"}
set file [open /tmp/sites.csv r]
gets $file header
set count 0
set removed 0
set shifted 0
while {[gets $file row]>=0} {
    lassign [split $row ,] net inst x y orient slew cap neighbor old new
    set i [$b findInst $inst]
    set spacer [$b findInst $neighbor]
    set loc [list $x $y]
    if {[$i getLocation] ne $loc || [$spacer getLocation] ne [list [expr {$x+162}] $y]} {error "site $inst"}
    if {[$spacer getOrient] ne [$i getOrient] || [$i getOrient] ne [expr {$orient eq "N" ? "R0" : "MX"}]} {error "flip $inst"}
    if {[[$i getMaster] getName] ne "INVx1_ASAP7_75t_R" || [[$spacer getMaster] getName] ne "${old}_ASAP7_75t_R"} {error "master $inst"}
    foreach p {A Y VDD VSS} {
        set oldnet($p) [[$i findITerm $p] getNet]
        if {$oldnet($p) eq "NULL"} {error "open $inst $p"}
    }
    foreach p {VDD VSS} {
        if {$oldnet($p) ne [[$spacer findITerm $p] getNet] || [$oldnet($p) getName] ne $p} {error "supply $inst"}
    }
    if {[$oldnet(Y) getName] ne $net} {error "wrong driver $inst"}
    if {$new eq "removed" && $old eq "FILLERxp5"} {
        odb::dbInst_destroy $spacer
        incr removed
    } elseif {$old eq "FILLER" && $new eq "FILLERxp5"} {
        $spacer swapMaster $half
        $spacer setLocation [expr {$x+216}] $y
        if {[$spacer getLocation] ne [list [expr {$x+216}] $y] || [$spacer getMaster] ne $half} {error "filler $inst"}
        foreach p {VDD VSS} {
            if {$oldnet($p) ne [[$spacer findITerm $p] getNet]} {error "spacer disconnected $inst"}
        }
        incr shifted
    } else {error "unexpected spacer $inst"}
    $i swapMaster $master
    if {[$i getLocation] ne $loc || [$i getMaster] ne $master} {error "moved inverter $inst"}
    foreach p {A Y VDD VSS} {
        if {$oldnet($p) ne [[$i findITerm $p] getNet]} {error "net mismatch $inst $p"}
    }
    incr count
}
close $file
if {$count!=126 || $removed!=41 || $shifted!=85 || [llength [$b getInsts]]!=358761 ||
    [llength [$b getNets]]!=29430 || ![design_is_routed]} {error "rebuild mismatch"}
set bad [check_placement -verbose]
if {$bad ne "" && $bad ne "0"} {error "placement failure"}
set skip {}
foreach lib [$db getLibs] {
    foreach m [$lib getMasters] {
        if {[regexp {^(TAPCELL|DECAP|FILLER)} [$m getName]]} {lappend skip [$m getName]}
    }
}
write_verilog /work/6_final.v -remove_cells $skip
write_def /work/6_final.def
write_db /work/6_final.odb
puts "I126_PLACED $count $removed $shifted"
