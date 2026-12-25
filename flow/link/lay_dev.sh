#!/bin/bash
# lay_dev.sh [tag] [KEY=value ...]: the layout of hbf_link_dev as a level-2 core with the parameters of the die; repeats everything for newer RTL
S=${S:?the folder that holds lay/, build/ and eda/}; A=third_party/tt-oca-harness-aou/RTL; L=rtl/link; tag=$1; shift
python3 lay/link/place.py lay/link/place.svg || exit 1
F="$A/packet_def_pkg.sv $A/AOU_FDI_BRINGUP_CTRL.sv $A/AOU_TX_FDI_IF.sv $A/AOU_ACTIVATION_CTRL.sv $A/AOU_CORE_SFR.v
$(cd lay/rtl_link && find $A -name 'AOU_SYNC_FIFO_NS1M.sv')
$(for m in slice give cfg fifo rxw rxq rx tx ctl dev; do echo $L/hbf_link_$m.sv; done)"
python3 lay/flow/lay.py add hbf_link_dev 1000 FILES="$(echo $F)" PARAMS="RX_W 168" GATE=1 RAMS=lay/link/rams IO_LATENCY=${IO:-600} CORES=${CORES:-2} "$@" \
  --prio ${PRIO:-90} --mem ${MEM:-3000} --src lay/rtl_link --tag "$tag" --fresh
