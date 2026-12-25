#!/bin/bash
# Black boxes for the parts of the strip out of the newest RTL of their engineers.
S=@ROOT@ C=lay/chan; mk() { python3 $C/mkstub.py "$@"; }
mkdir -p $C/stub; rm -f $C/stub/*.sv
new() { b=$1 f=$2; shift 2; [ -f $f ] && mk $f "$@" > $C/stub/$b.sv; }
new ucie_adapter_wrap rtl/ucie/ucie_adapter_wrap.sv
new hbf_link_dev  rtl/link/hbf_link_dev.sv
new hbf_route     rtl/hbf/hbf_route.sv
new hbf_mgt       rtl/hbf/hbf_mgt.sv
new hbf_rd_core   rtl/hbf/hbf_rd_core.sv
new hbf_wr_ctl    rtl/hbf/hbf_wr_ctl.sv
new hbf_dat       rtl/hbf/hbf_dat.sv
new hbf_blk       rtl/hbf/hbf_blk.sv
new hbf_boot      rtl/hbf/hbf_boot.sv
