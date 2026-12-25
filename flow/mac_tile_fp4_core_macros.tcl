# Group 0 at the top, 1.296 um between groups, 8.64 um on the left, 31.968 um for the control above.
foreach m [find_macros] {
  regexp {grp8\D*(\d+)} [$m getName] -> g
  place_macro -macro_name [$m getName] -orientation R0 \
    -location [list 8.64 [expr {0.864 + (3 - $g) * 744.336}]]
}
