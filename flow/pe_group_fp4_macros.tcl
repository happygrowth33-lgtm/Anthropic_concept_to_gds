# Lane 0 on the left, row 0 at the top.
foreach m [find_macros] {
  regexp {lane\D*(\d+).*row\D*(\d+)} [$m getName] -> p t
  place_macro -macro_name [$m getName] -orientation R0 \
    -location [list [expr {5.184 + $p * 97.2}] [expr {0.432 + (7 - $t) * 92.88}]]
}
