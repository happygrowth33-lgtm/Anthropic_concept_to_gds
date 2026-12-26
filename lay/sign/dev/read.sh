#!/bin/bash
# read.sh <run> <copy of the repository> <test command ...>: the step "read" by hand with the scripts of this folder; result in lay/sign/read/<run>.json
S=$(cd "$(dirname "$(readlink -f "$0")")/../../.." && pwd); r=$1 src=$2; shift 2; mkdir -p lay/sign/read/tree
[ $# = 1 ] && [ "$1" = none ] && shift; exec env MEM=${MEM:-2500} lay/sign/h.sh env MAKEFLAGS="OPT_FAST=-O1 OPT_SLOW=-O0 OPT_GLOBAL=-O1" JOBS=1 python3.13 lay/sign/dev/gate_test.py $r --read --src $src --tree lay/sign/read/tree/$r --json lay/sign/read/$r.json -- "$@"
