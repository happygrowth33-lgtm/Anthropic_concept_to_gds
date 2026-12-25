# column c of the buffer holds bits 127 c .. 127 c + 126 of a flit: pair c / 2, row c % 2
foreach m [find_macros] {
  if {![regexp {col\D*(\d+)} [$m getName] -> c]} { error "unknown macro [$m getName]" }
  place_macro -macro_name [$m getName] -orientation R0 \
    -location [list [expr {17.712 + 54.432 * ($c / 2)}] [expr {$c % 2 ? 46.224 : 8.64}]]
}
