#!/bin/bash
# The die with wires that take time between the always-on part and the channels: way.sh <ps> [<test>,<test> ...]
S=$S; cd lay/rtl_die; export PATH=$S/eda/bin:$PATH BUILD_ROOT=$S/build/lay_die JOBS=1 ADAPTER=$S/ucie_repo SIM_OPT=-O1 WAY_PS=$1
[ -n "${2:-}" ] && export TESTCASE=$2
date -u +"%H:%M:%S start way $1" >> lay/die/tests/log
python tb/hbf_die/run.py func NCH=3 > lay/die/tests/way$1${3:-}.log 2>&1
date -u +"%H:%M:%S end way $1, $(tail -1 lay/die/tests/way$1${3:-}.log | cut -c1-200)" >> lay/die/tests/log
