#!/bin/bash
# model.sh <kind>: the same with the model of the NPU's end
S=${S:?the folder that holds lay/, build/ and eda/}
export HOST=model BUILD_ROOT=$S/build/lay_link_model RESULTS=lay/link/results_model; mkdir -p $BUILD_ROOT
export PLUSARGS="${PLUSARGS-+verilator+rand+reset+2 +verilator+seed+7}"   # registers and memories start with anything, as in a chip
exec lay/link/new.sh "$@"
