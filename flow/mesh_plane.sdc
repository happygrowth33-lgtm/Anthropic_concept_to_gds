# one plane of a node: four links
source /proj/flow/soc_links.tcl
set names {}
foreach k {0 1 2 3} {
  soc_link_in  $k [get_ports "li_clk\[$k\]"] [get_ports [concat "li_v\[$k\]" "li_cr\[$k\]" [soc_part li_d $k 4]]]
  soc_link_out $k [get_ports "lo_clk\[$k\]"] [get_ports [concat "lo_v\[$k\]" "lo_cr\[$k\]" [soc_part lo_d $k 4]]]
  lappend names $k
}
soc_crossings $names
# place of the tile, start values: static
set_false_path -from [get_ports {x[*] y[*] start[*]}]
