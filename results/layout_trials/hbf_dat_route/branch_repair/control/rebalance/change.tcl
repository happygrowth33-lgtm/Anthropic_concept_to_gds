# Never change the 73-guide or first timing ECO database in place.
set reopen $::env(REOPEN)
set path /tmp/local/drive/drive.odb
if {$reopen} {
    read_db $path
} else {
    if {[file exists $path]} {error "would overwrite trial"}
    read_db /tmp/local/trial.odb
}
set block [ord::get_db_block]
if {[$block getName] ne "hbf_dat" || [llength [$block getInsts]]!=100088 ||
    [llength [$block getNets]]!=94732 || [llength [$block getBTerms]]!=4423} {error "bad input"}
set f [open /tmp/input/driver/changes.tsv]
set count 0
while {[gets $f row]>=0} {
    lassign [split $row "\t"] name old new x y dest width orient length loads new_y new_o
    set i [$block findInst $name]
    if {$i eq "NULL" || [$i getOrient] ne ($reopen ? $new_o : $orient)} {error "unknown or flipped $name"}
    if {![regexp {^(BUF|OR[45])x[0-9]+f?$} $old -> kind] ||
        ![regexp {^(BUF|OR[45])x[0-9]+f?$} $new -> other] || $kind ne $other} {error "logic change"}
    if {!$reopen} {
        set b [$i getBBox]
        if {[$b xMin]!=$x || [$b yMin]!=$y || [[$i getMaster] getName] ne "${old}_ASAP7_75t_R"} {error "mismatch $name"}
        set cell [[ord::get_db] findMaster "${new}_ASAP7_75t_R"]
        if {$cell eq "NULL"} {error "unknown $new"}
        $i swapMaster $cell
        $i setOrient $new_o
        $i setLocation $dest $new_y
    }
    set b [$i getBBox]
    if {[$b xMin]!=$dest || [$b xMax]!=$dest+$width || [$b yMin]!=$new_y || [$b yMax]!=$new_y+270 ||
        [$i getOrient] ne $new_o || [[$i getMaster] getName] ne "${new}_ASAP7_75t_R"} {error "drive change $name"}
    foreach it [$i getITerms] {
        if {[[$it getMTerm] getSigType] ne "SIGNAL"} {continue}
        set net [$it getNet]
        if {$net eq "NULL" || [$net getSigType] ne "SIGNAL" || [$net getWire] ne "NULL"} {error "unexpected wire $name"}
        lassign [$it getAvgXY] ok u v
        if {!$ok} {error "pin position $name"}
        puts "DRIVE_PIN $name [[$it getMTerm] getName] [$net getName] $u $v"
    }
    incr count
}
close $f
if {$count!=$::env(EXPECTED) || $count<1} {error "empty changes"}
if {$reopen} {
    write_guides /work/drive.guide
    write_verilog /work/drive.v
    set bad [check_placement -placeable -verbose]
    if {$bad ne "" && $bad ne "0"} {error "placement failed"}
    puts "DRIVE_PLACEMENT_OK $count"
} else {
    write_db $path
    puts "DRIVE_SAVED $count"
}
