# The only pin of the image: the fan of the KV260 carrier (pin and standard as in the public starter design, repository Xilinx/kria-base-hardware)
set_property PACKAGE_PIN A12 [get_ports fan_en_b]
set_property IOSTANDARD LVCMOS33 [get_ports fan_en_b]
set_property SLEW SLOW [get_ports fan_en_b]
set_property DRIVE 4 [get_ports fan_en_b]
# Smaller file, faster to load
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
