#!/bin/bash
# gl.sh <run> [number of planted faults]: the function tests on the netlist in <run>/gates, against the model of the NPU's end
S=${S:?the folder that holds lay/, build/ and eda/}
JOBS=1 nice -n 5 $S/eda/bin/python3 lay/flow/gate_test.py $1 --src lay/rtl_link --tree $S/build/lay_link_gl --json lay/link/results/gates_$1.json --faults ${2:-0} -- tb/link/run.py func HOST=model RX_W=168 WR_MO=0
