#!/bin/bash
# new.sh <kind> [KEY=value ...]: tests of tb/link with the new device end at the parameters of the die
S=${S:?the folder that holds lay/, build/ and eda/}
export PATH=$S/eda/bin:$PATH BUILD_ROOT=${BUILD_ROOT:-$S/build/lay_link_new} JOBS=${JOBS:-1} RESULTS=${RESULTS:-lay/link/results}
mkdir -p $RESULTS; cd lay/rtl_link
python -u tb/link/run.py "$@" RX_W=168 WR_MO=128
