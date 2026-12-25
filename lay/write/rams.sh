#!/bin/sh
# Outlines of the memories of our three cores in lay/write/rams (flow/ram_macro.py). A folder of our own, so that a new size does not touch
# the files that runs of others read. hbf_blk | hbf_wr_ctl | hbf_dat
S=$(cd "$(dirname "$0")/../.." && pwd)
python3 lay/flow/ram_macro.py lay/write/rams 12x31 12x26 12x3 12x21 9x21 12x20 9x20 7x54  10x16 10x9 10x10 12x11 6x74 6x32 6x10  11x512 8x29 6x64m 8x14
