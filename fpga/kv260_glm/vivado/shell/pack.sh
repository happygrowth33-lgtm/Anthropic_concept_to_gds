#!/bin/bash
# pack.sh <output folder of build.tcl> <new folder>: collects what the board needs. Needs dtc (package device-tree-compiler).
# Copy the new folder to the board and start `sudo ./run_shell.sh` in it.
set -eu
[ $# = 2 ] || { sed -n 2,3p "$0"; exit 2; }
board=$(cd "$(dirname "$0")/../../board" && pwd)
[ -s "$1/xs-shell.bit.bin" ] || { echo "no $1/xs-shell.bit.bin" >&2; exit 2; }
mkdir "$2"
dtc -@ -I dts -O dtb -o "$2/xs-shell.dtbo" "$board/xs-shell.dts"
cp "$1/xs-shell.bit.bin" "$board/shell.json" "$board/shell_test.c" "$board/xs_regs.h" "$board/run_shell.sh" "$2/"
cd "$2"
sha256sum -- * >SHA256SUMS
echo "PASS pack: $2"
