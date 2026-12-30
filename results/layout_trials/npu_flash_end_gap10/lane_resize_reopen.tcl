# Read the saved two-driver variant under the same mount as the earlier four-buffer candidate.
source /tmp/code/lane_reopen.tcl
foreach i {1 2} instname {wire1584 wire1583} xy {{241272 1102140 MX} {401058 1099710 R0}} {
  set inst [$block findInst $instname]
  if {$inst eq "NULL" || [[$inst getMaster] getName] ne "BUFx12f_ASAP7_75t_R"} {error "wrong master"}
  if {[list {*}[$inst getLocation] [$inst getOrient]] ne $xy} {error "moved driver"}
  set left [[$inst findITerm A] getNet]
  set right [[$inst findITerm Y] getNet]
  set source [$left getFirstOutput]
  if {[[$source getInst] getName] ne "u_link" || [string map {\\ {}} [[$source getMTerm] getName]] ne [format {r_valid[%d]} $i]} {error "wrong driver input"}
  set target [format {u_rd.lane[%d].u_lane} $i]
  set count 0
  foreach it [$right getITerms] {
    if {[string map {\\ {}} [[$it getInst] getName]] eq $target && [[$it getMTerm] getName] eq "r_valid"} {incr count}
  }
  if {$count!=1 || [llength [$right getITerms]]!=2} {error "incorrect load"}
  foreach rail {VDD VSS} {
    if {[[[$inst findITerm $rail] getNet] getName] ne $rail} {error "bad rail"}
  }
  puts "DRIVER_VALID $i $instname $xy [$left getName] [$right getName]"
}
puts "DRIVER_REOPENED"
