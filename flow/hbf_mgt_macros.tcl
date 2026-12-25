# The memory of the log is written from the left and read on the right, so there is logic on both sides; it stands at the upper edge,
# which has fewer pins than the lower one
foreach m [find_macros] { place_macro -macro_name [$m getName] -orientation R0 -location {16.2 31.968} }
