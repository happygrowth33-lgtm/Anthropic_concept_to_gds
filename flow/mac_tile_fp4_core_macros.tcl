# Group 0 at the top, 1.344 um between groups, 8.64 um on the left, 32.2 um for the control above, and below
# the last group room for the 932 cells that hold its result inputs at zero. Heights and step are multiples of 0.192 um, the common
# step of M4 and M6: place_macro moves a macro to the next one, and then the groups would have no common step for npu_act_seg beside them.
foreach m [find_macros] {
  regexp {grp8\D*(\d+)} [$m getName] -> g
  place_macro -macro_name [$m getName] -orientation R0 \
    -location [list 8.64 [expr {3.072 + (3 - $g) * 744.384}]]
}
