# Strengthen just the four buffers on the two observed critical select paths.
set mode $::env(GATHER_DRIVE)
if {$mode ni {six critical boost boost6}} {error "unknown drive plan"}
set fp [open /tmp/trial/gather/buffers_$mode.tsv r]
gets $fp header
set count 0
while {[gets $fp line]>=0} {
    if {$line eq ""} {continue}
    lassign [split $line "\t"] name x y x1 y1 o target distance
    set inst [$block findInst $name]
    set master [[ord::get_db] findMaster $target]
    if {$inst eq "NULL" || $master eq "NULL" || [$inst isFixed]} {error "cell $name"}
    if {[$inst getLocation] ne [list $x $y] || [$inst getOrient] ne $o} {error "stale location $name"}
    if {[[$inst getMaster] getName] ne "BUFx3_ASAP7_75t_R" || ![regexp {^BUFx(6|12)f_ASAP7_75t_R$} $target]} {error "type"}
    set old {}
    foreach pin [$inst getITerms] {dict set old [[$pin getMTerm] getName] [$pin getNet]}
    $inst swapMaster $master
    if {[$inst getMaster] ne $master || [llength [$inst getITerms]]!=[dict size $old]} {error "substitution $name"}
    foreach pin [$inst getITerms] {
        if {[$pin getNet] ne [dict get $old [[$pin getMTerm] getName]]} {error "wrong pin connection"}
    }
    $inst setLocation $x1 $y1
    if {[$inst getLocation] ne [list $x1 $y1] || [$inst getOrient] ne $o} {error "placement"}
    puts "GATHER_CHANGED $name $target $x1 $y1"
    incr count
}
close $fp
if {$count != [dict get {critical 4 six 4 boost 5 boost6 6} $mode]} {error "trial count"}
check_placement -verbose
puts "GATHER_DRIVE_LEGAL $mode $count"
