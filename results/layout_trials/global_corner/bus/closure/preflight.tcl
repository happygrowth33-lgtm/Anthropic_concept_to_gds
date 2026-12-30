# Run inside ORFS before detailed routing. Keep source GRT input read-only.
set block [ord::get_db_block]
if {[$block getName] ne "npu_edge_a" || [llength [$block getInsts]]!=64977} {error "wrong input"}
set root /tmp/edge
proc connected {name pin net} {
    set obj [[ord::get_db_block] findInst $name]
    if {$obj eq "NULL" || [[$obj findITerm $pin] getNet] ne $net} {error "bad pin $name/$pin"}
}
set f [open $root/links.tsv r]
gets $f
set data 0
set last {}
while {[gets $f row]>=0} {
    lassign [split $row "\t"] bit stage net driver x y sink u v pin model
    set n [$block findNet $net]
    set load [$block findInst $sink]
    if {$n eq "NULL" || $load eq "NULL" || [[$load getMaster] getName] ne $model} {error "missing $bit $stage"}
    connected $sink $pin $n
    if {$stage==0} {
        if {[llength [$n getBTerms]]!=1 || [llength [$n getITerms]]!=1 || [[$block findBTerm $driver] getNet] ne $n} {error "port $bit"}
    } else {
        if {[llength [$n getBTerms]] || [llength [$n getITerms]]!=2} {error "driver $bit $stage"}
        connected $driver Y $n
    }
    if {[$load isBlock]} {
        if {[dict exists $last $bit]} {error "duplicate data $bit"}
        dict set last $bit $pin
    }
    incr data
}
close $f
set valid 0
set memory {}
set f [open $root/valid.tsv r]
gets $f
while {[gets $f row]>=0} {
    lassign [split $row "\t"] lane depth name driver count length guides sink pin master type
    set n [$block findNet $name]
    if {$depth==0} {
        if {[[$block findBTerm $driver] getNet] ne $n || [llength [$n getITerms]]!=$count} {error "control port $lane"}
    } else {
        connected $driver Y $n
        if {[llength [$n getITerms]]!=$count+1} {error "control fanout $name"}
    }
    connected $sink $pin $n
    if {$type eq "memory"} {
        if {$pin ne "we" || [dict exists $memory $sink]} {error "duplicate enable $sink"}
        dict set memory $sink $lane
    }
    incr valid
}
close $f
set removed 0
set f [open $root/removed.tsv r]
while {[gets $f row]>=0} {
    lassign [split $row "\t"] inst net
    if {[$block findInst $inst] ne "NULL" || [$block findNet $net] ne "NULL"} {error "unapplied cut $inst"}
    incr removed
}
close $f
set added 0
set f [open $root/changes.tsv r]
while {[gets $f row]>=0} {
    set fields [split $row "\t"]
    lassign $fields op signal driver target
    set lead [$block findNet $signal]
    connected $driver Y $lead
    if {$op eq "ADD"} {
        foreach stage [lrange $fields 4 end] {
            lassign [split $stage ,] id next x y o
            set inst [$block findInst $id]
            if {[[$inst getMaster] getName] ne "BUFx2_ASAP7_75t_R" || [$inst getLocation] ne [list $x $y] || [$inst getOrient] ne $o} {error "cell mismatch $id"}
            connected $id A $lead
            foreach supply {VDD VSS} {connected $id $supply [$block findNet $supply]}
            set lead [$block findNet $next]
            connected $id Y $lead
            incr added
        }
    } elseif {$op ne "CUT"} {error "unknown change"}
    connected $target A $lead
}
close $f
set expected {}
set f [open $root/merged.tsv r]
gets $f
while {[gets $f row]>=0} {
    set name [lindex [split $row "\t"] 0]
    dict lappend expected $name $row
}
close $f
set count 0
set taps 0
dict for {name rows} $expected {
    set net [$block findNet $name]
    if {$net eq "NULL" || [$net getWire] ne "NULL"} {error "bad net $name"}
    set got {}
    foreach g [$net getGuides] {
        set b [$g getBox]
        set t [$g isConnectedToTerm]
        lappend got [join [list $name [[$g getLayer] getName] [[$g getViaLayer] getName] $t [$g isCongested] [$b xMin] [$b yMin] [$b xMax] [$b yMax]] "\t"]
        incr count
        incr taps $t
    }
    if {[lsort $got] ne [lsort $rows]} {error "guide mismatch $name"}
}
if {$data!=32019 || [dict size $last]!=2048 || $valid!=108 || [dict size $memory]!=16 || $removed!=4313 || $added!=51} {error "incomplete preflight"}
check_placement -verbose
puts "VALIDATED_CLOSURE $data [dict size $last] $valid [dict size $memory] $removed $added [dict size $expected] $count $taps"
