# The trial image of the shell in Vivado 2022.2

**Never run.** Nobody who wrote this has Vivado. `tclsh dry_run.tcl` plays the script with stand-ins for all commands of Vivado: it finds mistakes of Tcl and wrong pin names of our top, and compares
widths and clock with the overlay (`board/xs-shell.dts`), nothing else.

    vivado -mode batch -source build.tcl -tclargs /path/to/out [/path/to/board_definitions]
    ./pack.sh /path/to/out /path/to/new_folder          # needs dtc

`build.tcl` ends with `PASS build` or with an error. `pack.sh` makes the folder that goes to the board.

The block design: processor (`ps`) → `axi_ctl` → registers of `xs_copy_top` at 0xA0000000; `xs_copy_top` → `axi_mem` → port HP0 of the processor; clock pl0 at 50 MHz; `proc_sys_reset`; the fan pin.

## What is known about each part, and what is not

| Part of build.tcl | Seen to work in public or in the other builds for this board | Open |
|---|---|---|
| project, board preset, HPM0 → SmartConnect, `proc_sys_reset`, module reference in Verilog, `synth_checkpoint_mode None`, wrapper, `synth_design` to `write_bitstream`, `bootgen` | the same commands built other images for this board with 2022.2 | SystemVerilog files below the Verilog top: done before, but not these files |
| `PSU__USE__S_AXI_GP2` and `SAXIGP2` are HP0; `saxihp0_fpd_aclk`; segments `SAXIGP2/HP0_DDR_LOW`, `HP0_DDR_HIGH`, `HP0_LPS_OCM`, `HP0_QSPI`; `exclude_bd_addr_seg` | Xilinx/kria-vitis-platforms, scripts config_bd.tcl | the script of kv260_bist maps the upper range for HP1 and HP2; the only one that names it for HP0 excludes it, so **HP0_DDR_HIGH itself has no example**. If the segment is missing, the script says what to set |
| `PSU__MAXIGP0__DATA_WIDTH 128`, register port HPM0 | name and value in Xilinx/Kria-PYNQ base.tcl; the value 2 = 128 bits of the matching register in Xilinx/embeddedsw psu_init.c (`afi_fs`, 0xFD615000) | Xilinx's own applications for this board use 32 bits on both sides; 128 with this overlay has not been tried |
| `assign_bd_address`, upper range 32 GiB at 0x8_0000_0000 | offset and range as kv260_bist uses them for HP1 and HP2 | that a master with 40 address bits gets the whole range |
| names `top/s_axi`, `top/m_axi`, `get_bd_addr_segs top/s_axi/*`, `get_bd_addr_spaces top/m_axi` | derived from Vivado's rule for ports s_axi_* and m_axi_* and the X_INTERFACE lines in `xs_copy_top.v` | all of it: the inference, the segment name, AXI4 without ID signals, the width of 40 address bits against 49 at HP0 |
| `PSU__CRL_APB__PL0_REF_CTRL__ACT_FREQMHZ` | occurs in Xilinx/Kria-PYNQ base.tcl | whether it is up to date after `set_property` |
| `fan.xdc`: pin A12, LVCMOS33 | Xilinx/kria-base-hardware, default.xdc of the KV260 starter design | **that 0 means "on"**: taken from the name `fan_en_b` only. Look at the fan |
| checks: latches, `ROUTE_STATUS`, slack | property names from UG912 by memory | the filters |
| `phys_opt_design`, `bootgen -w on` | common use | not tried for this design |

The image has no other pin and no second clock. The clock of the running board is set by the overlay, not by this file (see `board/README.md`).
