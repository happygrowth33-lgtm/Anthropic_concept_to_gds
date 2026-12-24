# noc_wire: the bus enters on the left and leaves on the right
set_io_pin_constraint -pin_names {d_i[*]} -region left:*
set_io_pin_constraint -pin_names {d_o[*]} -region right:*
