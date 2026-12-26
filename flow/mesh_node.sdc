# a node: four links in each plane
source /proj/flow/soc_links.tcl
set names {}
foreach p {m s} {
  foreach k {0 1 2 3} {
    soc_link_in  $p$k [get_ports "${p}_li_clk\[$k\]"] [get_ports [concat "${p}_li_v\[$k\]" "${p}_li_cr\[$k\]" [soc_part ${p}_li_d $k 4]]]
    soc_link_out $p$k [get_ports "${p}_lo_clk\[$k\]"] [get_ports [concat "${p}_lo_v\[$k\]" "${p}_lo_cr\[$k\]" [soc_part ${p}_lo_d $k 4]]]
    lappend names $p$k
  }
}
soc_crossings $names
# place of the tile, start values: static; the reset is released inside
set_false_path -from [get_ports {rst_ni x_i[*] y_i[*] die_i start[*]}]
set_false_path -to   [get_ports {x_o[*] y_o[*] die_o x[*] y[*] die}]
