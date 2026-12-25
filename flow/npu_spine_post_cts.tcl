# all branches equally late by estimated wires (clock_plan.tcl)
cp_balance
detailed_placement_helper -quiet
check_placement -placeable -verbose
estimate_parasitics -placement
