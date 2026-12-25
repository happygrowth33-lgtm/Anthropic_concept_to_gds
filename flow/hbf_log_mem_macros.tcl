# logic on both sides of the memory (write pins left, read pins right), a band of 4.3 um above and below for the wires across
foreach m [find_macros] { place_macro -macro_name [$m getName] -orientation R0 -location {32.4 4.32} }
