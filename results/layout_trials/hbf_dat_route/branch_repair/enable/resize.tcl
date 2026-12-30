# Apply the same set of approved local cell replacements to the extended cut.
set sf [open /tmp/eco/drive/apply.tcl]
set code [read $sf]
close $sf
if {[string first {!=100099} $code]<0 || [string first {!=94743} $code]<0} {error "unexpected resizing script"}
eval [string map [list {!=100099} {!=100088} {!=94743} {!=94732}] $code]
