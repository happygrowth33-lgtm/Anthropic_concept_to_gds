#!/usr/bin/env bash
# Linux worker, run from an isolated private directory.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
case "$1" in attn_group|hbm_ctrl_ram) export LAYOUT_BLOCK=$1 ;; *) exit 2 ;; esac
case "$2" in check|route) export LAYOUT_STAGE=$2 ;; *) exit 2 ;; esac
cores=$(nproc)
if ((cores>4)); then cores=4; fi
export OMP_WAIT_POLICY=PASSIVE OMP_NUM_THREADS=$cores
export TCL_LIBRARY="$PWD/runtime/tcl8.6"
out="results/$1"
mkdir -p "$out"
if [[ -e "$out/5_2_route.odb" ]]; then echo "Existing checkpoint in $out"; exit 3; fi
exec runtime/lib/ld-linux-x86-64.so.2 --library-path "$PWD/runtime/lib" \
    "$PWD/runtime/bin/openroad" -no_init -no_splash -threads "$cores" \
    -metrics "$out/$2.json" -exit route.tcl
