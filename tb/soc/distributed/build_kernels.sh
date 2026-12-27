#!/bin/bash
set -eu
cd "$(dirname "$0")/../../.."
b="${BUILD_ROOT:-build}/kernels"
here="$PWD/tb/soc/distributed"
compile_kernel() {
    local module="$1" driver="$2"
    shift 2
    mkdir -p "$b/$module"
    verilator --cc --exe --build -j "${JOBS:-2}" --Mdir "$b/$module" --assert --top "$module" \
        --timescale 1ns/1ps -Wno-fatal -CFLAGS "-std=gnu++20" -MAKEFLAGS "OPT_FAST=-O1 OPT_SLOW=-O0" \
        "$@" rtl/ram_1r1w.sv "$here/$driver.cpp" > "$b/$module/build.log" 2>&1 || {
            tail -15 "$b/$module/build.log"; exit 1;
        }
}
compile_kernel attn_tile attn -GROWS=8 -GNR=8 rtl/attn/attn_pkg.sv $(find rtl/attn -name '*.sv' ! -name attn_pkg.sv |sort)
compile_kernel norm_rope_unit norm rtl/vec/*.sv
compile_kernel router_top4 route -GEXPERTS=40 rtl/vec/*.sv
compile_kernel route6 route6 rtl/vec/{vec_tables,vec_sigmoid}.sv "$here/route6.sv"
