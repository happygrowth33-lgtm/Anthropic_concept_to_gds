# Group 0 at the top, 1.296 um between groups, 8.64 um on the left, 32.4 um for the control above, and below
# the last group room for the 932 cells that hold its result inputs at zero.
foreach m [find_macros] {
  regexp {grp8\D*(\d+)} [$m getName] -> g
  place_macro -macro_name [$m getName] -orientation R0 \
    -location [list 8.64 [expr {2.976 + (3 - $g) * 744.336}]]
}
