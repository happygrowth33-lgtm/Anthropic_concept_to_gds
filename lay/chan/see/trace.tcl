# Which way does a cell belong to? From the instances named in WHO back to their source and forward to their sinks, through buffers and inverters.
read_db /in/$::env(DB)
set block [ord::get_db_block]
proc at {i} { set b [$i getBBox]; return [format "%.0f %.0f" [expr {([$b xMin]+[$b xMax])/2000.0}] [expr {([$b yMin]+[$b yMax])/2000.0}]] }
proc tpos {t} { set b [$t getBBox]; return [format "%.0f %.0f" [expr {([$b xMin]+[$b xMax])/2000.0}] [expr {([$b yMin]+[$b yMax])/2000.0}]] }
proc show {t} { if {[string match *BTerm* $t]} { return "port [$t getName] at [tpos $t]" }; set i [$t getInst]; return "[$i getName]/[[$t getMTerm] getName] ([[$i getMaster] getName]) at [expr {[$i isBlock] ? [tpos $t] : [at $i]}]" }
proc back {net n} {
  set d [$net getFirstOutput]; if {$d eq "NULL"} { foreach b [$net getBTerms] { puts "  source [show $b]" }; return }
  puts "  net [$net getName] driven by [show $d], [$net getITermCount] pins"
  set i [$d getInst]; if {$n == 0 || [$i isBlock] || ![regexp {^(BUF|INV|HB)} [[$i getMaster] getName]]} { return }
  foreach t [$i getITerms] { if {[$t isInputSignal]} { back [$t getNet] [expr {$n - 1}] } }
}
foreach w $::env(WHO) {
  set i [$block findInst $w]; if {$i eq "NULL"} { puts "no instance $w"; continue }
  puts "$w ([[$i getMaster] getName]) at [at $i]"
  foreach t [$i getITerms] { if {[$t isInputSignal]} { back [$t getNet] 12 } }
  foreach t [$i getITerms] { if {[$t isOutputSignal]} { set k 0; foreach s [concat [[$t getNet] getITerms] [[$t getNet] getBTerms]] { if {$s ne $t && [incr k] <= 4} { puts "  sink [show $s]" } } } }
}
exit
