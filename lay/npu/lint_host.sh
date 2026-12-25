#!/bin/bash
# Lint of the link end, or of another top named in TOP (npu_flash_end, npu_channel: the whole strip of the layout), with the modules of the open core.
S=$S; L=lay/rtl_link; A=$L/third_party/tt-oca-harness-aou/RTL; cd lay/rtl_npu
AOU="$A/packet_def_pkg.sv $(find $A \( -name 'AOU_FDI_BRINGUP_CTRL.*' -o -name 'AOU_TX_FDI_IF.*' -o -name 'AOU_ACTIVATION_CTRL.*' -o -name 'AOU_CORE_SFR.*' -o -name 'AOU_SYNC_FIFO_NS1M.*' \) | sort)"
H="$(for f in hbf_pkg hbf_mgt_pkg hbf_csr_pkg hbf_sbreg_pkg hbf_sync hbf_sync_iso hbf_sbreg_mux hbf_sbreg_host hbf_base_die_fdi; do echo rtl/hbf/$f.sv; done)"
[ "${TOP:-npu_link_host}" = npu_link_host ] || { U="rtl/ucie/ucie_adapter_pkg.sv $(ls rtl/ucie/ucie_adapter*.sv | grep -v _pkg)"
  X="rtl/engine/eng_pkg.sv $(ls rtl/engine/*.sv | grep -v eng_pkg) $(ls rtl/vec/*.sv rtl/*.sv) rtl/npu/*.sv"; }
PATH=$S/eda/bin:$PATH verilator --lint-only --timing --assert -Wall -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM -Wno-PINCONNECTEMPTY -Wno-BLKSEQ -Wno-DECLFILENAME --timescale 1ns/1ps \
  $L/tb/link/lint.vlt $AOU $H $U rtl/link/hbf_link_slice.sv rtl/link/hbf_link_cfg.sv rtl/link/npu_host*.sv rtl/link/npu_link_*.sv $X --top-module ${TOP:-npu_link_host} 2>&1
