# The clock enters at the bottom of the spine, from the strip below. Up the spine to the gap under the adapter; a branch to each core, to the registers
# of the band in four parts and to those beside the adapter. All of them tick when the lanes do, whose tree is the deepest.
source /proj/flow/npu_clock_pairs.tcl
set y [expr {86.4 + 1021.248 + 1.296}]                          ;# lower edge of npu_link_host
set g [expr {$y + 138.24 + 5.4}]                                ;# middle of the gap above it
cp_line up clk {2.6 2} [list 2.6 $g]
foreach p {0 1 2 3} { cp_macro lane$p "*lane*$p*u_lane/clk" up [expr {76 - 4 * $p}] [list [expr {5.184 + 3.456 + 159.84 * $p + 79.5}] [expr {76 - 4 * $p}]] }
cp_macro link    *u_link/clk    up [expr {$y + 69}]
cp_macro adapter *u_adapter/clk up $g [list 546 $g] [list 546 [expr {$g + 30}]]
foreach p {0 1 2 3} { cp_region band$p [expr {162 * $p}] 0 [expr {162 * ($p + 1)}] 87 up [expr {34 - 4 * $p}] [list [expr {162 * $p + 81}] [expr {34 - 4 * $p}]] }
cp_region csr 0 [expr {$y + 138}] 650 1347 up [expr {$g - 1}] [list 590 [expr {$g - 1}]]
