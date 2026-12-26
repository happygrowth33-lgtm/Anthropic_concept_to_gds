#!/bin/bash
# die.sh [name] [region]: rule check of the assembled die with the script in sign/dev; result sign/dev/die_<name>.json
S=$(cd "$(dirname "$(readlink -f "$0")")/../../.." && pwd); D=lay/sign/dev
MEM=${MEM:-2500} exec lay/sign/h.sh env MACROS="${MACROS-hbf_die_aon}" STEP="${STEP-30 30.24}" REGION="$2" $S/eda/bin/python3 $D/drc_asap7.py $D/die.gds $D/die_${1:-all}.json
