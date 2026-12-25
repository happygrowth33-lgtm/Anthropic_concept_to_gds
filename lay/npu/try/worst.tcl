# worst path of every kind: names with the numbers taken out are one kind
foreach {n a b} {in_reg io clk  reg_out clk io  reg_reg clk clk  in_out io io} {
  puts "== $n"; array unset seen
  foreach p [find_timing_paths -from [get_clocks $a] -to [get_clocks $b] -path_delay max -group_path_count 3000 -endpoint_path_count 1] {
    set s [get_property [get_property $p startpoint] full_name]; set e [get_property [get_property $p endpoint] full_name]
    set k "[regsub -all {[0-9]+} $s #] -> [regsub -all {[0-9]+} $e #]"
    if {[info exists seen($k)]} { incr seen($k) } else { set seen($k) 1; lappend order($n) [list $k [format %.0f [get_property $p slack]] $s $e] }
  }
  if {[info exists order($n)]} { foreach o [lrange $order($n) 0 13] { puts "[lindex $o 1] x$seen([lindex $o 0])  [lindex $o 2] -> [lindex $o 3]" } }
}
